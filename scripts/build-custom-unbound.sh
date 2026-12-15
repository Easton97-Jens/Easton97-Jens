#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_NAME="$(basename "$0")"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/build-flags.sh
source "$SCRIPT_DIR/lib/build-flags.sh"
# shellcheck source=lib/build-toolchains.sh
source "$SCRIPT_DIR/lib/build-toolchains.sh"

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
  --tls-provider <name>         TLS provider: openssl|aws-lc|boringssl
                                Default: aws-lc (explicit static default, no environment auto-detection)
                                mbedtls is unsupported by upstream Unbound and is rejected
  --keep-workdir                Keep workdir and temporary files
  --fail-on-missing-sha256      Hard fail when checksum file is missing (default: true)
  --require-system-registration Fail if TLS prefix is not in ldconfig cache (diagnostic check)
  -h, --help                    Show this help
USAGE
}

REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
DEPS_LOCK=".deps/deps.lock"
DEPS_LOCK_SHA256=".deps/deps.lock.sha256"
WORKDIR=".work/custom-unbound"
CHECKOUT_DIR=""
BACKUP_ROOT=".deps/backups"
INSTALL_PREFIX=""
KEEP_WORKDIR=0
FAIL_ON_MISSING_SHA256=1
TLS_PROVIDER="aws-lc"
REQUIRE_SYSTEM_REGISTRATION=0

TIMESTAMP="$(date -u +'%Y%m%dT%H%M%SZ')"
BACKUP_DIR=""
BUILD_LOG=""
BUILD_TMP_DIR=""

DEP_COUNT=0
DEP_ORDER=()
declare -A DEP_URL=()
declare -A DEP_COMMIT=()
declare -A DEP_SOURCE_DIR=()

declare -a SELECTED_DEPS=()
UNBOUND_DEP_NAME="unbound"
TLS_DEP_PREFIX=""
CMAKE_TLS_ARGS=()
TLS_SSL_LIBRARY=""
TLS_CRYPTO_LIBRARY=""

prepend_colon_path_once() {
  local prepend="$1"
  local current="${2:-}"
  local -a entries
  local entry out=""
  IFS=: read -r -a entries <<<"$current"

  out="$prepend"
  for entry in "${entries[@]}"; do
    [[ -z "$entry" ]] && continue
    [[ "$entry" == "$prepend" ]] && continue
    out="${out}:$entry"
  done
  printf '%s' "$out"
}

append_flag_once() {
  local current="${1:-}"
  local flag="$2"
  case " $current " in
    *" $flag "*) printf '%s' "$current" ;;
    *) printf '%s %s' "$current" "$flag" ;;
  esac
}

collect_matches() {
  local root="$1"
  local pattern="$2"
  [[ -d "$root" ]] || return 0
  find "$root" -maxdepth 1 -type f -name "$pattern" 2>/dev/null | sort
}

resolve_tls_openssl_libraries() {
  local -a ssl_matches crypto_matches
  TLS_SSL_LIBRARY=""
  TLS_CRYPTO_LIBRARY=""
  mapfile -t ssl_matches < <(collect_matches "$TLS_DEP_PREFIX/lib" "libssl.so*" && collect_matches "$TLS_DEP_PREFIX/lib64" "libssl.so*")
  mapfile -t crypto_matches < <(collect_matches "$TLS_DEP_PREFIX/lib" "libcrypto.so*" && collect_matches "$TLS_DEP_PREFIX/lib64" "libcrypto.so*")

  case "$TLS_PROVIDER" in
    mbedtls)
      log "TLS provider '$TLS_PROVIDER' does not require OpenSSL-style artifact resolution"
      return 0
      ;;
    openssl)
      [[ -f "$TLS_DEP_PREFIX/lib/libssl.so" || -f "$TLS_DEP_PREFIX/lib64/libssl.so" ]] || \
        die "Provider 'openssl' requires libssl.so under \$TLS_DEP_PREFIX/lib or lib64; found: ${ssl_matches[*]:-(none)}"
      [[ -f "$TLS_DEP_PREFIX/lib/libcrypto.so" || -f "$TLS_DEP_PREFIX/lib64/libcrypto.so" ]] || \
        die "Provider 'openssl' requires libcrypto.so under \$TLS_DEP_PREFIX/lib or lib64; found: ${crypto_matches[*]:-(none)}"
      TLS_SSL_LIBRARY="${TLS_DEP_PREFIX}/lib/libssl.so"
      TLS_CRYPTO_LIBRARY="${TLS_DEP_PREFIX}/lib/libcrypto.so"
      [[ -f "$TLS_SSL_LIBRARY" ]] || TLS_SSL_LIBRARY="${TLS_DEP_PREFIX}/lib64/libssl.so"
      [[ -f "$TLS_CRYPTO_LIBRARY" ]] || TLS_CRYPTO_LIBRARY="${TLS_DEP_PREFIX}/lib64/libcrypto.so"
      ;;
    aws-lc|boringssl)
      [[ ${#ssl_matches[@]} -gt 0 ]] || \
        die "Provider '$TLS_PROVIDER' expected OpenSSL-compatible SSL artifact(s) under \$TLS_DEP_PREFIX/lib{,64}; found none"
      [[ ${#crypto_matches[@]} -gt 0 ]] || \
        die "Provider '$TLS_PROVIDER' expected OpenSSL-compatible crypto artifact(s) under \$TLS_DEP_PREFIX/lib{,64}; found none"
      TLS_SSL_LIBRARY="${ssl_matches[0]}"
      TLS_CRYPTO_LIBRARY="${crypto_matches[0]}"
      ;;
    *)
      die "Unexpected TLS provider in resolve_tls_openssl_libraries: $TLS_PROVIDER"
      ;;
  esac

  log "Resolved TLS SSL artifact: $TLS_SSL_LIBRARY"
  log "Resolved TLS crypto artifact: $TLS_CRYPTO_LIBRARY"
}

setup_global_tls_env() {
  [[ -n "${TLS_DEP_PREFIX:-}" ]] || die "TLS_DEP_PREFIX is not set"
  [[ -d "$TLS_DEP_PREFIX" ]] || die "TLS_DEP_PREFIX does not exist: $TLS_DEP_PREFIX"

  unset OPENSSL_ROOT_DIR
  export OPENSSL_ROOT_DIR="$TLS_DEP_PREFIX"

  PKG_CONFIG_PATH="$(prepend_colon_path_once "$TLS_DEP_PREFIX/lib/pkgconfig" "${PKG_CONFIG_PATH:-}")" || return 1
  PKG_CONFIG_PATH="$(prepend_colon_path_once "$TLS_DEP_PREFIX/lib64/pkgconfig" "$PKG_CONFIG_PATH")" || return 1
  LD_LIBRARY_PATH="$(prepend_colon_path_once "$TLS_DEP_PREFIX/lib" "${LD_LIBRARY_PATH:-}")" || return 1
  LD_LIBRARY_PATH="$(prepend_colon_path_once "$TLS_DEP_PREFIX/lib64" "$LD_LIBRARY_PATH")" || return 1
  LIBRARY_PATH="$(prepend_colon_path_once "$TLS_DEP_PREFIX/lib" "${LIBRARY_PATH:-}")" || return 1
  LIBRARY_PATH="$(prepend_colon_path_once "$TLS_DEP_PREFIX/lib64" "$LIBRARY_PATH")" || return 1
  C_INCLUDE_PATH="$(prepend_colon_path_once "$TLS_DEP_PREFIX/include" "${C_INCLUDE_PATH:-}")" || return 1
  CPPFLAGS="$(append_flag_once "${CPPFLAGS:-}" "-I$TLS_DEP_PREFIX/include")" || return 1
  LDFLAGS="$(append_flag_once "${LDFLAGS:-}" "-L$TLS_DEP_PREFIX/lib")" || return 1
  LDFLAGS="$(append_flag_once "$LDFLAGS" "-L$TLS_DEP_PREFIX/lib64")" || return 1
  LDFLAGS="$(append_flag_once "$LDFLAGS" "-Wl,-rpath,$TLS_DEP_PREFIX/lib")" || return 1
  LDFLAGS="$(append_flag_once "$LDFLAGS" "-Wl,-rpath,$TLS_DEP_PREFIX/lib64")" || return 1
  export PKG_CONFIG_PATH LD_LIBRARY_PATH LIBRARY_PATH C_INCLUDE_PATH CPPFLAGS LDFLAGS

  resolve_tls_openssl_libraries

  CMAKE_TLS_ARGS=(-DCMAKE_PREFIX_PATH="$TLS_DEP_PREFIX")
  if [[ "$TLS_PROVIDER" != "mbedtls" ]]; then
    CMAKE_TLS_ARGS+=(
      -DOPENSSL_ROOT_DIR="$TLS_DEP_PREFIX"
      -DOPENSSL_INCLUDE_DIR="$TLS_DEP_PREFIX/include"
      -DOPENSSL_CRYPTO_LIBRARY="$TLS_CRYPTO_LIBRARY"
      -DOPENSSL_SSL_LIBRARY="$TLS_SSL_LIBRARY"
    )
  fi

  log "Global TLS environment configured:"
  log "  TLS_DEP_PREFIX=$TLS_DEP_PREFIX"
  log "  OPENSSL_ROOT_DIR=$OPENSSL_ROOT_DIR"
  log "  PKG_CONFIG_PATH=$PKG_CONFIG_PATH"
  log "  LD_LIBRARY_PATH=$LD_LIBRARY_PATH"
  log "  LIBRARY_PATH=$LIBRARY_PATH"
  log "  C_INCLUDE_PATH=$C_INCLUDE_PATH"
  log "  CPPFLAGS=$CPPFLAGS"
  log "  LDFLAGS=$LDFLAGS"
  log "  CMAKE_TLS_ARGS=${CMAKE_TLS_ARGS[*]}"
}

check_system_tls_registration() {
  local fail_if_missing="${1:-0}"
  log "System TLS registration diagnostic (build-local TLS enforcement remains separate)"
  if ! command -v ldconfig >/dev/null 2>&1; then
    warn "ldconfig not available; cannot inspect loader cache registration for $TLS_DEP_PREFIX"
    [[ "$fail_if_missing" -eq 0 ]] || die "System-registration diagnostic requested strict mode but ldconfig is unavailable"
    return 0
  fi

  local cache
  cache="$(ldconfig -p 2>/dev/null | grep -E 'libssl|libcrypto' || true)"
  if [[ -n "$cache" ]]; then
    printf '%s\n' "$cache"
  else
    warn "No libssl/libcrypto entries found in ldconfig cache output"
  fi

  if grep -Fq "$TLS_DEP_PREFIX" <<<"$cache"; then
    log "Diagnostic: TLS prefix appears in system loader cache: $TLS_DEP_PREFIX"
  else
    local msg="Diagnostic: TLS prefix is NOT system-registered in loader cache: $TLS_DEP_PREFIX"
    if [[ "$fail_if_missing" -eq 1 ]]; then
      die "$msg (strict system-registration mode enabled via --require-system-registration)"
    fi
    warn "$msg (continuing because this is diagnostic-only by default)"
  fi
}

find_dependency_validation_targets() {
  local dep="$1"
  local dep_prefix="$2"
  local file
  local emitted=0

  for d in "$dep_prefix/bin" "$dep_prefix/sbin" "$dep_prefix/libexec"; do
    [[ -d "$d" ]] || continue
    while IFS= read -r file; do
      [[ -f "$file" ]] || continue
      if [[ -x "$file" ]]; then
        printf '%s\n' "$file"
        emitted=1
      fi
    done < <(find "$d" -maxdepth 1 -type f 2>/dev/null | sort)
  done

  if [[ "$dep" == "$UNBOUND_DEP_NAME" ]]; then
    for d in "$dep_prefix/lib" "$dep_prefix/lib64"; do
      [[ -d "$d" ]] || continue
      while IFS= read -r file; do
        printf '%s\n' "$file"
        emitted=1
      done < <(find "$d" -maxdepth 1 -type f \( -name 'libunbound.so' -o -name 'libunbound.so.*' \) 2>/dev/null | sort)
    done
  fi

  if [[ "$dep" == "$TLS_PROVIDER" && "$TLS_PROVIDER" != "mbedtls" ]]; then
    printf '%s\n' "$TLS_SSL_LIBRARY"
    printf '%s\n' "$TLS_CRYPTO_LIBRARY"
    emitted=1
  fi

  [[ "$emitted" -eq 1 ]] || return 1
}

verify_target_tls_linkage() {
  local target="$1"
  local dep="$2"
  local context="$3"
  local out ssl_lines canonical_prefix library arrow resolved canonical_library signature=""

  [[ -e "$target" ]] || die "Validation target missing for dependency '$dep': $target"
  IFS= read -r -N 4 signature < "$target" || true
  if [[ "$signature" != $'\x7fELF' ]]; then
    log "Skipping non-ELF installation asset: $target"
    return 0
  fi

  out="$(ldd "$target" 2>&1 || true)"
  log "Linkage validation target [$dep][$context]: $target"
  printf '%s\n' "$out"
  if grep -qE '=>[[:space:]]+not found([[:space:]]|$)' <<<"$out"; then
    die "Unresolved shared-library dependency in $target"
  fi

  if [[ "$TLS_PROVIDER" == "mbedtls" ]]; then
    log "Skipping OpenSSL linkage enforcement for mbedtls provider (target: $target)"
    return 0
  fi

  ssl_lines="$(grep -E 'libssl|libcrypto' <<<"$out" || true)"
  if [[ -z "$ssl_lines" ]]; then
    [[ "$dep" != "$UNBOUND_DEP_NAME" ]] || die "Unbound target has no shared linkage to selected TLS provider '$TLS_PROVIDER': $target"
    log "No libssl/libcrypto linkage found in target: $target"
    return 0
  fi

  printf '%s\n' "$ssl_lines"
  canonical_prefix="$(realpath -e "$TLS_DEP_PREFIX")"
  while read -r library arrow resolved _; do
    [[ "$arrow" != "=>" || "$resolved" != "not" ]] || die "Unresolved TLS library '$library' in $target"
    [[ "$arrow" == "=>" ]] || resolved="$library"
    canonical_library="$(realpath -e "$resolved")" || die "Cannot resolve TLS library path '$resolved' in $target"
    [[ "$canonical_library" == "$canonical_prefix/"* ]] || \
      die "Build-local TLS linkage failure: target='$target' dependency='$dep' expected_provider='$TLS_PROVIDER' detected_path='$canonical_library'"
  done <<<"$ssl_lines"
}

validate_dependency_targets() {
  local dep="$1"
  local dep_prefix="$2"
  local target found=0

  while IFS= read -r target; do
    [[ -n "$target" ]] || continue
    found=1
    verify_target_tls_linkage "$target" "$dep" "build-local"
  done < <(find_dependency_validation_targets "$dep" "$dep_prefix" || true)

  if [[ "$found" -eq 0 ]]; then
    log "No concrete validation targets found for dependency '$dep' under $dep_prefix"
  fi
}

cleanup() {
  local rc=$?
  if [[ $rc -ne 0 ]]; then
    warn "Build failed with exit code $rc"
  fi

  if [[ -d "$BUILD_TMP_DIR" && "$KEEP_WORKDIR" -eq 0 ]]; then
    log "Cleaning temporary directory: $BUILD_TMP_DIR"
    rm -rf -- "$BUILD_TMP_DIR" || true
  elif [[ "$KEEP_WORKDIR" -eq 1 ]]; then
    log "Keeping temporary directory because --keep-workdir was set"
  fi
}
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
  local line trimmed content
  local -a fields

  DEP_COUNT=0
  DEP_ORDER=()

  while IFS= read -r line || [[ -n "$line" ]]; do
    trimmed="${line%%$'\r'}"
    [[ "$trimmed" =~ ^[[:space:]]*$ ]] && continue
    [[ "$trimmed" =~ ^[[:space:]]*# ]] && continue

    content="${trimmed%%#*}"

    read -r -a fields <<<"$content"
    [[ ${#fields[@]} -ge 5 ]] || die "Invalid deps.lock line: $line"
    [[ "${fields[0]}" == "git" ]] || continue
    [[ "${fields[3]}" == "commit" ]] || die "Invalid deps.lock entry (expected column 4 to be 'commit'): $line"
    [[ "${fields[4]}" =~ ^[0-9a-fA-F]{7,64}$ ]] || die "Invalid commit hash in deps.lock entry: $line"

    DEP_URL["${fields[1]}"]="${fields[2]}"
    DEP_COMMIT["${fields[1]}"]="${fields[4]}"
    DEP_ORDER+=("${fields[1]}")
    DEP_COUNT=$((DEP_COUNT + 1))
  done <"$lockfile"

  [[ "$DEP_COUNT" -gt 0 ]] || die "No dependency entries parsed from $lockfile"
  log "Parsed $DEP_COUNT lockfile dependency entries"
}

select_tls_provider() {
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
    if [[ "$dep" == "ngtcp2" && ( "$TLS_PROVIDER" == "aws-lc" || "$TLS_PROVIDER" == "boringssl" ) ]]; then
      warn "Skipping ngtcp2: this Unbound version does not support DNS over QUIC with $TLS_PROVIDER; DNS over TLS keeps the selected provider"
      continue
    fi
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

  local -a openssl_options=()
  build_flags_words OPENSSL_UNBOUND_OPTIONS openssl_options
  log "Building OpenSSL with shared Unbound Configure options: ${openssl_options[*]}"
  (
    cd "$src"
    ./Configure linux-x86_64 \
      --prefix="$prefix" \
      --openssldir="$prefix" \
      "${openssl_options[@]}"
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
    -DBUILD_TESTING=OFF \
    -DCMAKE_C_FLAGS="$CFLAGS" \
    -DCMAKE_CXX_FLAGS="$CXXFLAGS" \
    -DCMAKE_EXE_LINKER_FLAGS="$LDFLAGS" \
    -DCMAKE_SHARED_LINKER_FLAGS="$LDFLAGS" \
    -DCMAKE_PREFIX_PATH="$prefix"
  cmake --build "$build_dir" -j"$(nproc)"
  cmake --install "$build_dir"

  TLS_DEP_PREFIX="$prefix"
}

build_boringssl() {
  local src="${DEP_SOURCE_DIR[boringssl]}"
  local build_dir="$WORKDIR/build/boringssl-clang"
  local prefix="$INSTALL_PREFIX/deps/boringssl"
  require_cmd clang
  require_cmd clang++
  mkdir -p "$build_dir" "$prefix/lib" "$prefix/include"

  log "Building BoringSSL with Clang"
  cmake -S "$src" -B "$build_dir" \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX="$prefix" \
    -DCMAKE_C_COMPILER=clang \
    -DCMAKE_CXX_COMPILER=clang++ \
    -DBUILD_SHARED_LIBS=ON \
    -DCMAKE_C_FLAGS="$CFLAGS" \
    -DCMAKE_CXX_FLAGS="$CXXFLAGS" \
    -DCMAKE_EXE_LINKER_FLAGS="$LDFLAGS" \
    -DCMAKE_SHARED_LINKER_FLAGS="$LDFLAGS" \
    -DCMAKE_PREFIX_PATH="$prefix"
  cmake --build "$build_dir" -j"$(nproc)"
  cmake --install "$build_dir"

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
    -DENABLE_TESTING=OFF \
    -DCMAKE_C_FLAGS="$CFLAGS" \
    -DCMAKE_CXX_FLAGS="$CXXFLAGS" \
    -DCMAKE_EXE_LINKER_FLAGS="$LDFLAGS" \
    -DCMAKE_SHARED_LINKER_FLAGS="$LDFLAGS" \
    -DCMAKE_PREFIX_PATH="$prefix"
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
      local dep_rpath="$dep_prefix/lib;$dep_prefix/lib64;$TLS_DEP_PREFIX/lib;$TLS_DEP_PREFIX/lib64"
      # Only this dependency's child commands receive these extra runtime paths.
      local LDFLAGS="${LDFLAGS:-}" runtime_dir
      for runtime_dir in "$dep_prefix/lib" "$dep_prefix/lib64" "$TLS_DEP_PREFIX/lib" "$TLS_DEP_PREFIX/lib64"; do
        LDFLAGS="$(append_flag_once "$LDFLAGS" "-Wl,-rpath,$runtime_dir")" || return 1
      done
      export LDFLAGS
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
          [[ -d "$TLS_DEP_PREFIX" ]] || die "TLS_DEP_PREFIX missing before CMake dependency build for '$dep'"
          cmake -S "$src" -B "$dep_build" \
            -DCMAKE_BUILD_TYPE=Release \
            -DCMAKE_INSTALL_PREFIX="$dep_prefix" \
            "-DCMAKE_INSTALL_RPATH=$dep_rpath" \
            "-DCMAKE_C_FLAGS=$CFLAGS" \
            "-DCMAKE_CXX_FLAGS=$CXXFLAGS" \
            "-DCMAKE_EXE_LINKER_FLAGS=$LDFLAGS" \
            "-DCMAKE_SHARED_LINKER_FLAGS=$LDFLAGS" \
            "${CMAKE_TLS_ARGS[@]}"
          cmake --build "$dep_build" -j"$(nproc)"
          cmake --install "$dep_build"
        else
          die "Unsupported build system for dependency '$dep'"
        fi
      )
      validate_dependency_targets "$dep" "$dep_prefix"
      ;;
    "$UNBOUND_DEP_NAME")
      return 0
      ;;
    *)
      die "Dependency '$dep' is selected but has no build implementation"
      ;;
  esac
}

apply_unbound_boringssl_compatibility_patch() {
  local src="$1"
  local patch_file="$REPO_ROOT/ci/patches/unbound-boringssl-hmac.patch"
  require_cmd autoconf
  [[ -f "$patch_file" ]] || die "Missing BoringSSL compatibility patch: $patch_file"

  if git -C "$src" apply --check "$patch_file" 2>/dev/null; then
    git -C "$src" apply "$patch_file"
    log "Applied explicit HMAC header compatibility patch for BoringSSL"
  elif git -C "$src" apply --reverse --check "$patch_file" 2>/dev/null; then
    log "BoringSSL HMAC header compatibility patch is already applied"
  else
    die "BoringSSL HMAC compatibility patch does not match the selected Unbound source"
  fi
  (
    cd "$src"
    autoconf -f
  )
}

configure_unbound() {
  local src="$1"
  local -a pkg_paths include_paths lib_paths cfg

  [[ -d "$TLS_DEP_PREFIX" ]] || die "TLS dependency prefix does not exist: $TLS_DEP_PREFIX"

  pkg_paths=()
  include_paths=()
  lib_paths=()

  local dep lib_dir
  for dep in "${SELECTED_DEPS[@]}"; do
    [[ "$dep" == "$UNBOUND_DEP_NAME" ]] && continue
    for lib_dir in "$INSTALL_PREFIX/deps/$dep/lib" "$INSTALL_PREFIX/deps/$dep/lib64"; do
      if [[ -d "$lib_dir/pkgconfig" ]]; then
        pkg_paths+=("$lib_dir/pkgconfig")
      fi
      if [[ -d "$lib_dir" ]]; then
        lib_paths+=("$lib_dir")
      fi
    done
    if [[ -d "$INSTALL_PREFIX/deps/$dep/include" ]]; then
      include_paths+=("$INSTALL_PREFIX/deps/$dep/include")
    fi
  done

  if [[ ${#pkg_paths[@]} -gt 0 ]]; then
    local p
    for p in "${pkg_paths[@]}"; do
      PKG_CONFIG_PATH="$(prepend_colon_path_once "$p" "${PKG_CONFIG_PATH:-}")" || return 1
    done
    export PKG_CONFIG_PATH
  fi
  if [[ ${#include_paths[@]} -gt 0 ]]; then
    local i
    for i in "${include_paths[@]}"; do
      CPPFLAGS="$(append_flag_once "${CPPFLAGS:-}" "-I$i")" || return 1
    done
    export CPPFLAGS
  fi
  if [[ ${#lib_paths[@]} -gt 0 ]]; then
    local l
    for l in "${lib_paths[@]}"; do
      LDFLAGS="$(append_flag_once "${LDFLAGS:-}" "-L$l")" || return 1
      LDFLAGS="$(append_flag_once "$LDFLAGS" "-Wl,-rpath,$l")" || return 1
    done
    export LDFLAGS
  fi

  cfg=(
    "--prefix=$INSTALL_PREFIX/unbound"
    "--enable-subnet"
    "--enable-dns64"
    "--enable-tfo-client"
    "--enable-tfo-server"
    # OpenSSL 4 / AWS-LC / BoringSSL do not provide the legacy GOST ENGINE.
    "--disable-gost"
  )

  [[ -d "$INSTALL_PREFIX/deps/nghttp2" ]] && cfg+=("--with-libnghttp2=$INSTALL_PREFIX/deps/nghttp2")
  [[ -d "$INSTALL_PREFIX/deps/ngtcp2" ]] && cfg+=("--with-libngtcp2=$INSTALL_PREFIX/deps/ngtcp2")
  [[ -d "$INSTALL_PREFIX/deps/libsodium" ]] && cfg+=("--with-libsodium=$INSTALL_PREFIX/deps/libsodium")
  [[ -d "$INSTALL_PREFIX/deps/hiredis" ]] && cfg+=("--with-hiredis=$INSTALL_PREFIX/deps/hiredis")
  [[ -d "$INSTALL_PREFIX/deps/protobuf-c" ]] && cfg+=("--with-protobuf-c=$INSTALL_PREFIX/deps/protobuf-c")

  case "$TLS_PROVIDER" in
    openssl)
      cfg+=("--with-ssl=$TLS_DEP_PREFIX")
      ;;
    aws-lc|boringssl)
      cfg+=("--with-ssl=$TLS_DEP_PREFIX" "--without-libngtcp2")
      ;;
    mbedtls)
      die "Upstream Unbound does not support mbedTLS; refusing to fall back to OpenSSL"
      ;;
    *)
      die "Unexpected TLS provider in configure_unbound: $TLS_PROVIDER"
      ;;
  esac

  log "Configuring Unbound (TLS provider: $TLS_PROVIDER)"
  log "Final PKG_CONFIG_PATH for Unbound: ${PKG_CONFIG_PATH:-}"
  log "Final CPPFLAGS for Unbound: ${CPPFLAGS:-}"
  log "Final LDFLAGS for Unbound: ${LDFLAGS:-}"
  (
    cd "$src"
    if [[ "$TLS_PROVIDER" == "boringssl" ]]; then
      apply_unbound_boringssl_compatibility_patch "$src"
    fi
    if [[ -x ./autogen.sh ]]; then
      ./autogen.sh
    fi
    ./configure "${cfg[@]}"
  )
}

build_unbound() {
  local src="$1"
  log "Building Unbound"
  (
    cd "$src"
    if [[ "$TLS_PROVIDER" == "boringssl" ]]; then
      warn "BoringSSL does not support Unbound's PKCS7 trust-anchor updater; omitting unbound-anchor (use the distribution's unbound-anchor for bootstrapping)"
      make -j"$(nproc)" unbound unbound-checkconf unbound-control unbound-host unbound-control-setup
      make install-lib
      local prefix="$INSTALL_PREFIX/unbound"
      install -d "$prefix/sbin" "$prefix/etc/unbound" "$prefix/share/man/man1" "$prefix/share/man/man5" "$prefix/share/man/man8"
      ./libtool --mode=install install -m 755 unbound unbound-checkconf unbound-control unbound-host unbound-control-setup "$prefix/sbin/"
      install -m 644 doc/unbound.8 doc/unbound-checkconf.8 doc/unbound-control.8 "$prefix/share/man/man8/"
      install -m 644 doc/unbound-control.8 "$prefix/share/man/man8/unbound-control-setup.8"
      install -m 644 doc/unbound.conf.5 "$prefix/share/man/man5/"
      install -m 644 doc/unbound-host.1 "$prefix/share/man/man1/"
      if [[ ! -e "$prefix/etc/unbound/unbound.conf" ]]; then
        install -m 644 doc/example.conf "$prefix/etc/unbound/unbound.conf"
      fi
    else
      make -j"$(nproc)"
      make install
    fi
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
  local option
  while [[ $# -gt 0 ]]; do
    option="$1"
    case "$option" in
      --deps-lock|--deps-lock-sha256|--workdir|--checkout-dir|\
      --backup-dir|--install-prefix|--tls-provider)
        (($# >= 2)) || die "Missing value for $option"
        case "$option" in
          --deps-lock) DEPS_LOCK="$2" ;;
          --deps-lock-sha256) DEPS_LOCK_SHA256="$2" ;;
          --workdir) WORKDIR="$2" ;;
          --checkout-dir) CHECKOUT_DIR="$2" ;;
          --backup-dir) BACKUP_ROOT="$2" ;;
          --install-prefix) INSTALL_PREFIX="$2" ;;
          --tls-provider) TLS_PROVIDER="$2" ;;
          *) die "Unsupported value option: $option" ;;
        esac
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
      --require-system-registration)
        REQUIRE_SYSTEM_REGISTRATION=1
        shift
        ;;
      -h|--help)
        usage
        exit 0
        ;;
      *)
        die "Unknown argument: $option"
        ;;
    esac
  done

  case "$TLS_PROVIDER" in
    openssl|aws-lc|boringssl)
      ;;
    mbedtls)
      die "Upstream Unbound does not support mbedTLS; refusing to fall back to OpenSSL"
      ;;
    *)
      die "Unsupported --tls-provider '$TLS_PROVIDER' (allowed: openssl|aws-lc|boringssl)"
      ;;
  esac

  require_cmd git
  require_cmd sha256sum
  require_cmd awk
  require_cmd sed
  require_cmd make
  require_cmd cmake
  require_cmd realpath

  # Centralized flags, not evaluated as shell code. Override inherited build flags.
  load_build_flags "$REPO_ROOT/.deps/build-flags.conf" ||
    die "Cannot load the shared build flags"
  export CFLAGS="$BUILD_CC_OPT" CXXFLAGS="$BUILD_CC_OPT" LDFLAGS="$BUILD_LD_OPT"
  if [[ " $BUILD_LD_OPT " == *" -fuse-ld=lld "* ]]; then
    require_cmd ld.lld
  fi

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

  mkdir -p "$WORKDIR/build" "$CHECKOUT_DIR" "$INSTALL_PREFIX" "$BACKUP_DIR"
  if mkdir -- "$WORKDIR/tmp" 2>/dev/null; then
    BUILD_TMP_DIR="$WORKDIR/tmp"
  elif [[ ! -d "$WORKDIR/tmp" ]]; then
    die "Cannot create temporary directory: $WORKDIR/tmp"
  fi
  trap cleanup EXIT
  exec > >(tee -a "$BUILD_LOG") 2>&1

  toolchain_prepare "$WORKDIR" || die "Selected Go/Python toolchain unavailable"
  log "Starting custom-unbound build"
  log "Repo root:      $REPO_ROOT"
  log "deps.lock:      $DEPS_LOCK"
  log "deps.lock.sha:  $DEPS_LOCK_SHA256"
  log "TLS provider:   $TLS_PROVIDER"
  log "Build flag source: $REPO_ROOT/.deps/build-flags.conf"
  log "Compiler flags: $CFLAGS"
  log "Linker flags:   $LDFLAGS"

  backup_file_or_dir "$DEPS_LOCK"
  backup_file_or_dir "$DEPS_LOCK_SHA256"
  backup_file_or_dir "$REPO_ROOT/.deps/build-flags.conf"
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

  build_dependency_if_needed "$TLS_PROVIDER"
  [[ -d "$TLS_DEP_PREFIX" ]] || die "TLS provider did not produce an install prefix: $TLS_PROVIDER"
  setup_global_tls_env
  check_system_tls_registration "$REQUIRE_SYSTEM_REGISTRATION"
  validate_dependency_targets "$TLS_PROVIDER" "$TLS_DEP_PREFIX"

  for dep in "${SELECTED_DEPS[@]}"; do
    [[ "$dep" == "$UNBOUND_DEP_NAME" || "$dep" == "$TLS_PROVIDER" ]] && continue
    build_dependency_if_needed "$dep"
  done

  configure_unbound "${DEP_SOURCE_DIR[$UNBOUND_DEP_NAME]}"
  build_unbound "${DEP_SOURCE_DIR[$UNBOUND_DEP_NAME]}"
  validate_dependency_targets "$UNBOUND_DEP_NAME" "$INSTALL_PREFIX/unbound"

  summarize
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  main "$@"
fi
