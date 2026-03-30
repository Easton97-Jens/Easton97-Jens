#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_NAME="$(basename "$0")"

log() {
  printf '[%s] [INFO] %s\n' "$(date -u +'%Y-%m-%dT%H:%M:%SZ')" "$*"
}

warn() {
  printf '[%s] [WARN] %s\n' "$(date -u +'%Y-%m-%dT%H:%M:%SZ')" "$*" >&2
}

die() {
  printf '[%s] [ERROR] %s\n' "$(date -u +'%Y-%m-%dT%H:%M:%SZ')" "$*" >&2
  exit 1
}

require_cmd() {
  local cmd="$1"
  command -v "$cmd" >/dev/null 2>&1 || die "Required command missing: $cmd"
}

usage() {
  cat <<USAGE
Usage: $SCRIPT_NAME [options]

Options:
  --deps-lock <path>            Path to deps lock file (default: .deps/deps.lock)
  --deps-lock-sha256 <path>     Path to deps lock checksum file (default: .deps/deps.lock.sha256)
  --workdir <path>              Working directory for build files (default: .work/custom-unbound)
  --checkout-dir <path>         Directory for source checkouts (default: <workdir>/checkouts)
  --backup-dir <path>           Backup root directory (default: .deps/backups)
  --install-prefix <path>       Prefix root for dependency/unbound installs (default: <workdir>/install)
  --tls-provider <name>         TLS provider: openssl|aws-lc|boringssl|mbedtls
                                Default: aws-lc (explicit static default, no environment auto-detection)
  --keep-workdir                Keep workdir and temporary files
  --fail-on-missing-sha256      Hard fail when checksum file is missing (default: true)
  -h, --help                    Show this help
USAGE
}

REPO_ROOT="$(pwd)"
DEPS_LOCK=".deps/deps.lock"
DEPS_LOCK_SHA256=".deps/deps.lock.sha256"
WORKDIR=".work/custom-unbound"
CHECKOUT_DIR=""
BACKUP_ROOT=".deps/backups"
INSTALL_PREFIX=""
KEEP_WORKDIR=0
FAIL_ON_MISSING_SHA256=1
TLS_PROVIDER="aws-lc"

TIMESTAMP="$(date -u +'%Y%m%dT%H%M%SZ')"
BACKUP_DIR=""
BUILD_LOG=""
UNBOUND_CONFIG_LOG=""

DEP_COUNT=0
DEP_ORDER=()
declare -A DEP_TYPE=()
declare -A DEP_URL=()
declare -A DEP_COMMIT=()
declare -A DEP_FROM=()
declare -A DEP_SOURCE_DIR=()

declare -a SELECTED_DEPS=()
UNBOUND_DEP_NAME="unbound"
TLS_DEP_PREFIX=""

print_section() {
  printf '\n===== %s =====\n' "$1"
}

tail_if_exists() {
  local file="$1"
  local lines="${2:-100}"
  if [[ -f "$file" ]]; then
    log "Last $lines lines of $file"
    tail -n "$lines" "$file" || true
  else
    warn "File not found: $file"
  fi
}

find_unbound_binary() {
  local candidates=(
    "$INSTALL_PREFIX/unbound/sbin/unbound"
    "${DEP_SOURCE_DIR[$UNBOUND_DEP_NAME]:-}/unbound"
    "${DEP_SOURCE_DIR[$UNBOUND_DEP_NAME]:-}/.libs/unbound"
  )
  local c
  for c in "${candidates[@]}"; do
    if [[ -n "$c" && -x "$c" ]]; then
      printf '%s\n' "$c"
      return 0
    fi
  done
  return 1
}

build_failure_summary() {
  print_section "BUILD FAILURE SUMMARY"
  warn "FINAL ERROR SUMMARY"
  warn "TLS provider: $TLS_PROVIDER"
  warn "TLS dependency prefix: ${TLS_DEP_PREFIX:-<unset>}"
  warn "Build log: ${BUILD_LOG:-<unset>}"
  warn "Unbound config.log: ${UNBOUND_CONFIG_LOG:-<unset>}"
  if [[ -n "$UNBOUND_CONFIG_LOG" ]]; then
    tail_if_exists "$UNBOUND_CONFIG_LOG" 100
  fi
  print_section "CMAKE OUTPUT TAILS"
  local cmake_log
  while IFS= read -r cmake_log; do
    tail_if_exists "$cmake_log" 100
  done < <(find "$WORKDIR/build" -type f \( -name 'CMakeOutput.log' -o -name 'CMakeError.log' \) 2>/dev/null | sort)
  print_section "END BUILD FAILURE SUMMARY"
}

cleanup() {
  local rc=$?
  if [[ $rc -ne 0 ]]; then
    warn "Build failed with exit code $rc"
    build_failure_summary || true
  fi

  if [[ -d "$WORKDIR/tmp" && "$KEEP_WORKDIR" -eq 0 ]]; then
    log "Cleaning temporary directory: $WORKDIR/tmp"
    rm -rf "$WORKDIR/tmp" || true
  elif [[ "$KEEP_WORKDIR" -eq 1 ]]; then
    log "Keeping temporary directory because --keep-workdir was set"
  fi
}
trap cleanup EXIT

backup_file_or_dir() {
  local path="$1"
  [[ -e "$path" ]] || return 0
  mkdir -p "$BACKUP_DIR"
  cp -a "$path" "$BACKUP_DIR/$(basename "$path")"
  log "Backup created: $path -> $BACKUP_DIR/$(basename "$path")"
}

verify_sha256_lockfile() {
  local lockfile="$1"
  local sha_file="$2"
  [[ -f "$lockfile" ]] || die "Missing lockfile: $lockfile"

  if [[ ! -f "$sha_file" ]]; then
    if [[ "$FAIL_ON_MISSING_SHA256" -eq 1 ]]; then
      die "Missing SHA256 file: $sha_file"
    fi
    warn "Checksum file missing and --fail-on-missing-sha256 disabled"
    return 0
  fi

  local expected_line expected actual
  expected_line="$(sed -e 's/#.*$//' -e '/^[[:space:]]*$/d' "$sha_file" | head -n 1 || true)"
  [[ -n "$expected_line" ]] || die "No checksum value found in: $sha_file"

  if [[ "$expected_line" =~ ^([0-9A-Fa-f]{64})([[:space:]]+.+)?$ ]]; then
    expected="${BASH_REMATCH[1],,}"
  else
    die "Invalid checksum format in $sha_file"
  fi

  actual="$(sha256sum "$lockfile" | awk '{print tolower($1)}')"
  [[ "$expected" == "$actual" ]] || die "SHA256 mismatch for $lockfile (expected=$expected actual=$actual)"

  log "SHA256 verified: $lockfile"
}

parse_deps_lock() {
  local lockfile="$1"
  local line trimmed content from_ref
  local -a fields

  DEP_COUNT=0
  DEP_ORDER=()

  while IFS= read -r line || [[ -n "$line" ]]; do
    trimmed="${line%%$'\r'}"
    [[ "$trimmed" =~ ^[[:space:]]*$ ]] && continue
    [[ "$trimmed" =~ ^[[:space:]]*# ]] && continue

    from_ref=""
    content="$trimmed"

    if [[ "$trimmed" == *"#"* ]]; then
      if [[ "$trimmed" =~ \#[[:space:]]*from:([^[:space:]]+) ]]; then
        from_ref="${BASH_REMATCH[1]}"
      fi
      content="${trimmed%%#*}"
    fi

    read -r -a fields <<<"$content"
    [[ ${#fields[@]} -ge 5 ]] || die "Invalid deps.lock line: $line"
    [[ "${fields[0]}" == "git" ]] || continue
    [[ "${fields[3]}" == "commit" ]] || die "Invalid deps.lock entry (expected column 4 to be 'commit'): $line"
    [[ "${fields[4]}" =~ ^[0-9a-fA-F]{7,64}$ ]] || die "Invalid commit hash in deps.lock entry: $line"

    DEP_TYPE["${fields[1]}"]="${fields[0]}"
    DEP_URL["${fields[1]}"]="${fields[2]}"
    DEP_COMMIT["${fields[1]}"]="${fields[4]}"
    DEP_FROM["${fields[1]}"]="$from_ref"
    DEP_ORDER+=("${fields[1]}")
    DEP_COUNT=$((DEP_COUNT + 1))
  done <"$lockfile"

  [[ "$DEP_COUNT" -gt 0 ]] || die "No dependency entries parsed from $lockfile"
  log "Parsed $DEP_COUNT lockfile dependency entries"
}

select_tls_provider() {
  case "$TLS_PROVIDER" in
    openssl|aws-lc|boringssl|mbedtls)
      ;;
    *)
      die "Unsupported --tls-provider '$TLS_PROVIDER' (allowed: openssl|aws-lc|boringssl|mbedtls)"
      ;;
  esac

  [[ -n "${DEP_COMMIT[$TLS_PROVIDER]:-}" ]] || die "Requested TLS provider '$TLS_PROVIDER' not found in deps.lock"

  log "Selected TLS provider (explicit): $TLS_PROVIDER"
  log "TLS provider lockfile commit: ${DEP_COMMIT[$TLS_PROVIDER]}"
}

resolve_required_dependencies() {
  local -a optional_deps
  optional_deps=("nghttp2" "ngtcp2" "libsodium" "hiredis" "protobuf-c")

  [[ -n "${DEP_COMMIT[$UNBOUND_DEP_NAME]:-}" ]] || die "Required dependency missing in deps.lock: $UNBOUND_DEP_NAME"

  SELECTED_DEPS=()
  SELECTED_DEPS+=("$UNBOUND_DEP_NAME")
  SELECTED_DEPS+=("$TLS_PROVIDER")

  local dep
  for dep in "${optional_deps[@]}"; do
    if [[ -n "${DEP_COMMIT[$dep]:-}" ]]; then
      SELECTED_DEPS+=("$dep")
    fi
  done

  log "Resolved build dependencies: ${SELECTED_DEPS[*]}"
}

clone_dep() {
  local dep="$1"
  local url="${DEP_URL[$dep]:-}"
  local dest="$CHECKOUT_DIR/$dep"

  [[ -n "$url" ]] || die "No URL in lockfile for dependency '$dep'"

  if [[ -d "$dest/.git" ]]; then
    log "Refreshing existing checkout for $dep"
    git -C "$dest" remote set-url origin "$url"
    git -C "$dest" fetch --prune --tags origin
  else
    log "Cloning $dep from $url"
    git clone --no-checkout "$url" "$dest"
    git -C "$dest" fetch --prune --tags origin
  fi

  DEP_SOURCE_DIR["$dep"]="$dest"
}

checkout_dep_commit() {
  local dep="$1"
  local src="${DEP_SOURCE_DIR[$dep]:-}"
  local commit="${DEP_COMMIT[$dep]:-}"

  [[ -d "$src/.git" ]] || die "Dependency checkout not found for '$dep': $src"
  [[ -n "$commit" ]] || die "Missing lockfile commit for '$dep'"

  log "Checking out $dep at pinned commit $commit"
  git -C "$src" checkout --force "$commit"
  git -C "$src" submodule update --init --recursive || true

  local actual
  actual="$(git -C "$src" rev-parse HEAD)"
  [[ "$actual" == "$commit" ]] || die "Pinned commit verification failed for '$dep' (expected=$commit actual=$actual)"
}

build_openssl() {
  local src="${DEP_SOURCE_DIR[openssl]}"
  local prefix="$INSTALL_PREFIX/deps/openssl"
  mkdir -p "$prefix"

  log "Building OpenSSL with user-provided Configure command"
  (
    cd "$src"
    ./Configure linux-x86_64 \
      --prefix="$prefix" \
      --openssldir="$prefix" \
      enable-quic \
      enable-ktls \
      enable-tls1_3 \
      enable-thread-pool \
      enable-tfo \
      no-ssl3 \
      no-tls1 \
      no-tls1_1 \
      no-weak-ssl-ciphers \
      shared
    make -j"$(nproc)"
    make install_sw
  )

  TLS_DEP_PREFIX="$prefix"
}

build_aws_lc() {
  local src="${DEP_SOURCE_DIR[aws-lc]}"
  local build_dir="$WORKDIR/build/aws-lc"
  local prefix="$INSTALL_PREFIX/deps/aws-lc"
  mkdir -p "$build_dir" "$prefix"

  log "Building AWS-LC"
  cmake -S "$src" -B "$build_dir" \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX="$prefix" \
    -DBUILD_SHARED_LIBS=ON \
    -DBUILD_TESTING=OFF
  cmake --build "$build_dir" -j"$(nproc)"
  cmake --install "$build_dir"

  TLS_DEP_PREFIX="$prefix"
}

build_boringssl() {
  local src="${DEP_SOURCE_DIR[boringssl]}"
  local build_dir="$WORKDIR/build/boringssl"
  local prefix="$INSTALL_PREFIX/deps/boringssl"
  mkdir -p "$build_dir" "$prefix/lib" "$prefix/include"

  log "Building BoringSSL"
  cmake -S "$src" -B "$build_dir" \
    -DCMAKE_BUILD_TYPE=Release \
    -DBUILD_SHARED_LIBS=ON
  cmake --build "$build_dir" -j"$(nproc)"

  cp -a "$src/include/." "$prefix/include/"
  find "$build_dir" -maxdepth 1 -type f \( -name 'libssl*.a' -o -name 'libssl*.so*' -o -name 'libcrypto*.a' -o -name 'libcrypto*.so*' \) -exec cp -a {} "$prefix/lib/" \;
  [[ -e "$prefix/lib/libssl.a" || -e "$prefix/lib/libssl.so" || -e "$prefix/lib/libssl.so.0" ]] || die "BoringSSL build artifacts missing under $prefix/lib"

  TLS_DEP_PREFIX="$prefix"
}

build_mbedtls() {
  local src="${DEP_SOURCE_DIR[mbedtls]}"
  local build_dir="$WORKDIR/build/mbedtls"
  local prefix="$INSTALL_PREFIX/deps/mbedtls"
  mkdir -p "$build_dir" "$prefix"

  log "Building mbedTLS"
  cmake -S "$src" -B "$build_dir" \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX="$prefix" \
    -DUSE_SHARED_MBEDTLS_LIBRARY=ON \
    -DENABLE_TESTING=OFF
  cmake --build "$build_dir" -j"$(nproc)"
  cmake --install "$build_dir"

  TLS_DEP_PREFIX="$prefix"
}

build_dependency_if_needed() {
  local dep="$1"
  local src="${DEP_SOURCE_DIR[$dep]:-}"
  local dep_build="$WORKDIR/build/$dep"
  local dep_prefix="$INSTALL_PREFIX/deps/$dep"

  [[ -d "$src" ]] || die "Missing source directory for dependency '$dep'"

  case "$dep" in
    openssl)
      build_openssl
      ;;
    aws-lc)
      build_aws_lc
      ;;
    boringssl)
      build_boringssl
      ;;
    mbedtls)
      build_mbedtls
      ;;
    nghttp2|ngtcp2|libsodium|hiredis|protobuf-c)
      mkdir -p "$dep_build" "$dep_prefix"
      log "Building optional dependency: $dep"
      (
        cd "$src"
        if [[ -x ./autogen.sh ]]; then
          ./autogen.sh
        fi
        if [[ -x ./bootstrap ]]; then
          ./bootstrap
        fi

        if [[ -x ./configure ]]; then
          ./configure --prefix="$dep_prefix"
          make -j"$(nproc)"
          make install
        elif [[ -f CMakeLists.txt ]]; then
          cmake -S "$src" -B "$dep_build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$dep_prefix"
          cmake --build "$dep_build" -j"$(nproc)"
          cmake --install "$dep_build"
        else
          die "Unsupported build system for dependency '$dep'"
        fi
      )
      ;;
    unbound)
      return 0
      ;;
    *)
      die "Dependency '$dep' is selected but has no build implementation"
      ;;
  esac
}

configure_unbound() {
  local src="$1"
  local -a pkg_paths include_paths lib_paths cfg

  [[ -d "$TLS_DEP_PREFIX" ]] || die "TLS dependency prefix does not exist: $TLS_DEP_PREFIX"

  pkg_paths=("$TLS_DEP_PREFIX/lib/pkgconfig" "$TLS_DEP_PREFIX/lib64/pkgconfig")
  include_paths=("$TLS_DEP_PREFIX/include")
  lib_paths=("$TLS_DEP_PREFIX/lib" "$TLS_DEP_PREFIX/lib64")

  local dep
  for dep in "${SELECTED_DEPS[@]}"; do
    [[ "$dep" == "unbound" ]] && continue
    [[ "$INSTALL_PREFIX/deps/$dep" == "$TLS_DEP_PREFIX" ]] && continue
    if [[ -d "$INSTALL_PREFIX/deps/$dep/lib/pkgconfig" ]]; then
      pkg_paths+=("$INSTALL_PREFIX/deps/$dep/lib/pkgconfig")
    fi
    if [[ -d "$INSTALL_PREFIX/deps/$dep/include" ]]; then
      include_paths+=("$INSTALL_PREFIX/deps/$dep/include")
    fi
    if [[ -d "$INSTALL_PREFIX/deps/$dep/lib" ]]; then
      lib_paths+=("$INSTALL_PREFIX/deps/$dep/lib")
    fi
  done

  local existing_pkg="${PKG_CONFIG_PATH:-}"
  local existing_ld="${LD_LIBRARY_PATH:-}"
  local existing_lib="${LIBRARY_PATH:-}"
  local existing_cinc="${C_INCLUDE_PATH:-}"
  local existing_cppflags="${CPPFLAGS:-}"
  local existing_ldflags="${LDFLAGS:-}"

  export PKG_CONFIG_PATH="$(IFS=:; echo "${pkg_paths[*]}")${existing_pkg:+:$existing_pkg}"
  export LD_LIBRARY_PATH="$(IFS=:; echo "${lib_paths[*]}")${existing_ld:+:$existing_ld}"
  export LIBRARY_PATH="$(IFS=:; echo "${lib_paths[*]}")${existing_lib:+:$existing_lib}"
  export C_INCLUDE_PATH="$(IFS=:; echo "${include_paths[*]}")${existing_cinc:+:$existing_cinc}"
  export CPPFLAGS="$(printf '%s' "$existing_cppflags")$(printf ' -I%s' "${include_paths[@]}")"
  export LDFLAGS="$(printf '%s' "$existing_ldflags")$(printf ' -L%s -Wl,-rpath,%s' "${lib_paths[@]}" "${lib_paths[@]}")"

  cfg=(
    "--prefix=$INSTALL_PREFIX/unbound"
    "--enable-subnet"
    "--enable-dns64"
    "--enable-tfo-client"
    "--enable-tfo-server"
  )

  [[ -d "$INSTALL_PREFIX/deps/nghttp2" ]] && cfg+=("--with-libnghttp2=$INSTALL_PREFIX/deps/nghttp2")
  [[ -d "$INSTALL_PREFIX/deps/ngtcp2" ]] && cfg+=("--with-libngtcp2=$INSTALL_PREFIX/deps/ngtcp2")
  [[ -d "$INSTALL_PREFIX/deps/libsodium" ]] && cfg+=("--with-libsodium=$INSTALL_PREFIX/deps/libsodium")
  [[ -d "$INSTALL_PREFIX/deps/hiredis" ]] && cfg+=("--with-hiredis=$INSTALL_PREFIX/deps/hiredis")
  [[ -d "$INSTALL_PREFIX/deps/protobuf-c" ]] && cfg+=("--with-protobuf-c=$INSTALL_PREFIX/deps/protobuf-c")

  case "$TLS_PROVIDER" in
    openssl|aws-lc|boringssl)
      cfg+=("--with-ssl=$TLS_DEP_PREFIX")
      ;;
    mbedtls)
      cfg+=("--with-mbedtls=$TLS_DEP_PREFIX")
      ;;
    *)
      die "Unexpected TLS provider in configure_unbound: $TLS_PROVIDER"
      ;;
  esac

  log "Configuring Unbound (TLS provider: $TLS_PROVIDER)"
  (
    cd "$src"
    if [[ -x ./autogen.sh ]]; then
      ./autogen.sh
    fi
    ./configure "${cfg[@]}"
  )
  UNBOUND_CONFIG_LOG="$src/config.log"
}

debug_tls_info() {
  local stage="$1"
  local unbound_bin="${2:-}"

  print_section "TLS DEBUG INFO ($stage)"
  log "TLS provider: $TLS_PROVIDER"
  log "TLS dependency prefix: $TLS_DEP_PREFIX"
  log "PKG_CONFIG_PATH=${PKG_CONFIG_PATH:-<unset>}"
  log "LDFLAGS=${LDFLAGS:-<unset>}"
  log "CPPFLAGS=${CPPFLAGS:-<unset>}"
  log "LD_LIBRARY_PATH=${LD_LIBRARY_PATH:-<unset>}"
  log "LIBRARY_PATH=${LIBRARY_PATH:-<unset>}"
  log "C_INCLUDE_PATH=${C_INCLUDE_PATH:-<unset>}"
  log "which openssl: $(command -v openssl || echo 'not found')"
  if command -v openssl >/dev/null 2>&1; then
    openssl version -a || true
  fi
  if command -v pkg-config >/dev/null 2>&1; then
    log "pkg-config --libs openssl:"
    pkg-config --libs openssl || true
  else
    warn "pkg-config is not available"
  fi
  if [[ -n "$unbound_bin" && -x "$unbound_bin" ]]; then
    log "ldd on $unbound_bin"
    ldd "$unbound_bin" || true
  else
    warn "Unbound binary not available yet for ldd check"
  fi
  print_section "END TLS DEBUG INFO ($stage)"
}

assert_non_system_openssl() {
  local target="$1"
  local detected=""
  if [[ -n "$target" && -x "$target" ]]; then
    detected="$(ldd "$target" 2>/dev/null | awk '/libssl|libcrypto/ {print $3}' | paste -sd ' ' -)"
  fi

  if [[ -z "$detected" && -n "$UNBOUND_CONFIG_LOG" && -f "$UNBOUND_CONFIG_LOG" ]]; then
    detected="$(grep -Eo '/[^[:space:]]*lib(ssl|crypto)[^[:space:]]*' "$UNBOUND_CONFIG_LOG" | paste -sd ' ' - || true)"
  fi

  log "Detected TLS library paths: ${detected:-<none>}"
  if [[ "$detected" == *"/usr/lib"* ]]; then
    die "ERROR: System OpenSSL is used instead of custom TLS build"
  fi
  if [[ -n "$detected" && "$detected" != *"$TLS_DEP_PREFIX"* ]]; then
    die "ERROR: TLS library paths do not point to custom TLS prefix ($TLS_DEP_PREFIX)"
  fi
}

post_build_linking_check() {
  local bin="$1"
  print_section "LINKING CHECK"
  if [[ -n "$bin" && -x "$bin" ]]; then
    local ldd_out
    ldd_out="$(ldd "$bin" 2>/dev/null || true)"
    printf '%s\n' "$ldd_out"
    local ssl_lines
    ssl_lines="$(printf '%s\n' "$ldd_out" | awk '/libssl|libcrypto/ {print}')"
    if [[ -n "$ssl_lines" ]]; then
      log "Linked SSL libraries:"
      printf '%s\n' "$ssl_lines"
    else
      warn "Could not find libssl/libcrypto lines in ldd output"
    fi
    if [[ "$ssl_lines" == *"/usr/lib"* ]]; then
      die "ERROR: System OpenSSL is used instead of custom TLS build"
    fi
    if [[ "$ssl_lines" != *"$TLS_DEP_PREFIX"* ]]; then
      die "ERROR: libssl/libcrypto are not linked from $TLS_DEP_PREFIX"
    fi
  else
    die "Unable to run post-build linking check: unbound binary not found"
  fi

  print_section "SYSTEM INTEGRATION CHECK"
  if command -v ldconfig >/dev/null 2>&1; then
    local ldconfig_ssl
    ldconfig_ssl="$(ldconfig -p | grep -E 'libssl|libcrypto' || true)"
    printf '%s\n' "$ldconfig_ssl"
    if [[ "$ldconfig_ssl" == *"$TLS_DEP_PREFIX"* ]]; then
      log "Custom TLS path appears registered in ldconfig cache"
    else
      warn "Custom TLS path is not registered in ldconfig cache"
    fi
  else
    warn "ldconfig is not available"
  fi
  print_section "END LINKING CHECK"
}

build_unbound() {
  local src="$1"
  log "Building Unbound"
  (
    cd "$src"
    make -j"$(nproc)"
    make install
  )
}

summarize() {
  log "========== CUSTOM UNBOUND BUILD SUMMARY =========="
  log "TLS provider:            $TLS_PROVIDER"
  log "TLS commit in lockfile:  ${DEP_COMMIT[$TLS_PROVIDER]}"
  log "TLS install prefix:      $TLS_DEP_PREFIX"
  log "Unbound commit:          ${DEP_COMMIT[$UNBOUND_DEP_NAME]}"
  log "Unbound install prefix:  $INSTALL_PREFIX/unbound"
  log "Selected dependencies:   ${SELECTED_DEPS[*]}"
  log "Backup directory:        $BACKUP_DIR"
  log "Build log:               $BUILD_LOG"
  log "Status:                  SUCCESS"
}

main() {
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --deps-lock)
        DEPS_LOCK="$2"
        shift 2
        ;;
      --deps-lock-sha256)
        DEPS_LOCK_SHA256="$2"
        shift 2
        ;;
      --workdir)
        WORKDIR="$2"
        shift 2
        ;;
      --checkout-dir)
        CHECKOUT_DIR="$2"
        shift 2
        ;;
      --backup-dir)
        BACKUP_ROOT="$2"
        shift 2
        ;;
      --install-prefix)
        INSTALL_PREFIX="$2"
        shift 2
        ;;
      --tls-provider)
        TLS_PROVIDER="$2"
        shift 2
        ;;
      --keep-workdir)
        KEEP_WORKDIR=1
        shift
        ;;
      --fail-on-missing-sha256)
        FAIL_ON_MISSING_SHA256=1
        shift
        ;;
      -h|--help)
        usage
        exit 0
        ;;
      *)
        die "Unknown argument: $1"
        ;;
    esac
  done

  require_cmd git
  require_cmd sha256sum
  require_cmd awk
  require_cmd sed
  require_cmd make
  require_cmd cmake

  [[ "$DEPS_LOCK" = /* ]] || DEPS_LOCK="$REPO_ROOT/$DEPS_LOCK"
  [[ "$DEPS_LOCK_SHA256" = /* ]] || DEPS_LOCK_SHA256="$REPO_ROOT/$DEPS_LOCK_SHA256"
  [[ "$WORKDIR" = /* ]] || WORKDIR="$REPO_ROOT/$WORKDIR"
  [[ "$BACKUP_ROOT" = /* ]] || BACKUP_ROOT="$REPO_ROOT/$BACKUP_ROOT"

  if [[ -z "$CHECKOUT_DIR" ]]; then
    CHECKOUT_DIR="$WORKDIR/checkouts"
  fi
  if [[ -z "$INSTALL_PREFIX" ]]; then
    INSTALL_PREFIX="$WORKDIR/install"
  fi

  [[ "$CHECKOUT_DIR" = /* ]] || CHECKOUT_DIR="$REPO_ROOT/$CHECKOUT_DIR"
  [[ "$INSTALL_PREFIX" = /* ]] || INSTALL_PREFIX="$REPO_ROOT/$INSTALL_PREFIX"

  BACKUP_DIR="$BACKUP_ROOT/$TIMESTAMP"
  BUILD_LOG="$WORKDIR/build/custom-unbound-${TLS_PROVIDER}.log"

  mkdir -p "$WORKDIR/tmp" "$WORKDIR/build" "$CHECKOUT_DIR" "$INSTALL_PREFIX" "$BACKUP_DIR"
  exec > >(tee -a "$BUILD_LOG") 2>&1

  log "Starting custom-unbound build"
  log "Repo root:      $REPO_ROOT"
  log "deps.lock:      $DEPS_LOCK"
  log "deps.lock.sha:  $DEPS_LOCK_SHA256"
  log "TLS provider:   $TLS_PROVIDER"

  backup_file_or_dir "$DEPS_LOCK"
  backup_file_or_dir "$DEPS_LOCK_SHA256"
  backup_file_or_dir "$REPO_ROOT/.deps/nginx-patches.conf"
  backup_file_or_dir "$REPO_ROOT/.deps/nginx-patches.conf.sha256"
  backup_file_or_dir "$CHECKOUT_DIR"

  verify_sha256_lockfile "$DEPS_LOCK" "$DEPS_LOCK_SHA256"
  parse_deps_lock "$DEPS_LOCK"
  select_tls_provider
  resolve_required_dependencies

  local dep
  for dep in "${SELECTED_DEPS[@]}"; do
    clone_dep "$dep"
    checkout_dep_commit "$dep"
  done

  for dep in "${SELECTED_DEPS[@]}"; do
    [[ "$dep" == "$UNBOUND_DEP_NAME" ]] && continue
    build_dependency_if_needed "$dep"
  done

  configure_unbound "${DEP_SOURCE_DIR[$UNBOUND_DEP_NAME]}"
  debug_tls_info "POST-CONFIGURE"
  assert_non_system_openssl ""
  build_unbound "${DEP_SOURCE_DIR[$UNBOUND_DEP_NAME]}"
  local unbound_bin=""
  if unbound_bin="$(find_unbound_binary)"; then
    debug_tls_info "POST-BUILD" "$unbound_bin"
    assert_non_system_openssl "$unbound_bin"
    post_build_linking_check "$unbound_bin"
  else
    die "Unbound binary not found after build"
  fi

  summarize
}

main "$@"
