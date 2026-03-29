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
  --deps-lock <path>           Path to deps lock file (default: .deps/deps.lock)
  --deps-lock-sha256 <path>    Path to deps lock checksum file (default: .deps/deps.lock.sha256)
  --workdir <path>             Temporary working directory for build files (default: .work/custom-unbound)
  --checkout-dir <path>        Directory for source checkouts (default: <workdir>/checkouts)
  --backup-dir <path>          Backup root directory (default: .deps/backups)
  --install-prefix <path>      Install prefix for custom build (default: <workdir>/install)
  --keep-workdir               Keep workdir after build
  --fail-on-missing-sha256     Hard fail when .sha256 file is missing (default: true)
  -h, --help                   Show this help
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

BUILD_OK=0
TIMESTAMP="$(date -u +'%Y%m%dT%H%M%SZ')"
BUILD_LOG=""
BACKUP_DIR=""

# lockfile storage
DEP_COUNT=0
DEP_ORDER=()
declare -A DEP_TYPE=()
declare -A DEP_URL=()
declare -A DEP_COMMIT=()
declare -A DEP_FROM=()
declare -A DEP_SOURCE_DIR=()

# selected deps for custom unbound
SELECTED_DEPS=()
UNBOUND_DEP_NAME=""

cleanup() {
  local rc=$?
  if [[ $rc -ne 0 ]]; then
    warn "Build failed with exit code $rc"
  fi

  if [[ -n "${WORKDIR:-}" && -d "$WORKDIR" && "$KEEP_WORKDIR" -eq 0 ]]; then
    log "Cleaning temporary workdir: $WORKDIR"
    rm -rf "$WORKDIR/tmp" "$WORKDIR/build" || true
  elif [[ -n "${WORKDIR:-}" && -d "$WORKDIR" ]]; then
    log "Keeping workdir because --keep-workdir was set: $WORKDIR"
  fi
}
trap cleanup EXIT

backup_file_or_dir() {
  local path="$1"
  [[ -e "$path" ]] || return 0

  mkdir -p "$BACKUP_DIR"

  local base
  base="$(basename "$path")"
  cp -a "$path" "$BACKUP_DIR/$base"
  log "Backup created: $path -> $BACKUP_DIR/$base"
}

verify_sha256_lockfile() {
  local lockfile="$1"
  local sha_file="$2"

  [[ -f "$lockfile" ]] || die "Missing lockfile: $lockfile"

  if [[ ! -f "$sha_file" ]]; then
    if [[ "$FAIL_ON_MISSING_SHA256" -eq 1 ]]; then
      die "Missing SHA256 file: $sha_file"
    fi
    warn "SHA256 file missing, but continuing due to configuration: $sha_file"
    return 0
  fi

  local expected_raw expected actual
  expected_raw="$(sed -e 's/#.*$//' -e '/^[[:space:]]*$/d' "$sha_file" | head -n1 || true)"
  [[ -n "$expected_raw" ]] || die "No checksum found in $sha_file"

  if [[ "$expected_raw" =~ ^([0-9A-Fa-f]{64})([[:space:]]+.+)?$ ]]; then
    expected="${BASH_REMATCH[1],,}"
  else
    die "Invalid SHA256 format in $sha_file"
  fi

  actual="$(sha256sum "$lockfile" | awk '{print tolower($1)}')"

  if [[ "$expected" != "$actual" ]]; then
    die "SHA256 mismatch for $lockfile (expected=$expected, actual=$actual)"
  fi

  log "SHA256 verified: $lockfile"
}

parse_deps_lock() {
  local lockfile="$1"
  local line trimmed no_comment from_ref
  local -a tokens

  [[ -f "$lockfile" ]] || die "Lockfile not found: $lockfile"

  DEP_COUNT=0
  DEP_ORDER=()

  while IFS= read -r line || [[ -n "$line" ]]; do
    trimmed="${line%%$'\r'}"
    [[ "$trimmed" =~ ^[[:space:]]*$ ]] && continue
    [[ "$trimmed" =~ ^[[:space:]]*# ]] && continue

    from_ref=""
    if [[ "$trimmed" == *"#"* ]]; then
      if [[ "$trimmed" =~ \#[[:space:]]*from:([^[:space:]]+) ]]; then
        from_ref="${BASH_REMATCH[1]}"
      fi
      no_comment="${trimmed%%#*}"
    else
      no_comment="$trimmed"
    fi

    read -r -a tokens <<<"$no_comment"

    if [[ ${#tokens[@]} -lt 5 ]]; then
      die "Invalid lockfile line (too few columns): $line"
    fi

    if [[ "${tokens[0]}" != "git" ]]; then
      warn "Skipping unsupported dependency type '${tokens[0]}' in line: $line"
      continue
    fi

    if [[ "${tokens[3]}" != "commit" ]]; then
      die "Invalid lockfile line (expected 'commit' in column 4): $line"
    fi

    local name url commit
    name="${tokens[1]}"
    url="${tokens[2]}"
    commit="${tokens[4]}"

    [[ "$commit" =~ ^[0-9a-fA-F]{7,64}$ ]] || die "Invalid commit hash for $name: $commit"

    DEP_TYPE["$name"]="git"
    DEP_URL["$name"]="$url"
    DEP_COMMIT["$name"]="$commit"
    DEP_FROM["$name"]="$from_ref"
    DEP_ORDER+=("$name")
    DEP_COUNT=$((DEP_COUNT + 1))
  done <"$lockfile"

  [[ "$DEP_COUNT" -gt 0 ]] || die "No dependencies parsed from $lockfile"
  log "Parsed $DEP_COUNT dependencies from lockfile"
}

resolve_required_dependencies() {
  local -a required optional tls_candidates
  required=("unbound")
  optional=("libevent" "nghttp2" "ngtcp2" "libsodium" "hiredis" "protobuf-c")
  tls_candidates=("openssl" "boringssl" "aws-lc" "mbedtls")

  SELECTED_DEPS=()

  local dep
  for dep in "${required[@]}"; do
    if [[ -n "${DEP_COMMIT[$dep]:-}" ]]; then
      SELECTED_DEPS+=("$dep")
    else
      die "Required dependency missing from lockfile: $dep"
    fi
  done

  UNBOUND_DEP_NAME="unbound"

  local tls_selected=""
  for dep in "${tls_candidates[@]}"; do
    if [[ -n "${DEP_COMMIT[$dep]:-}" ]]; then
      tls_selected="$dep"
      SELECTED_DEPS+=("$dep")
      break
    fi
  done

  if [[ -z "$tls_selected" ]]; then
    warn "No TLS provider pinned in lockfile (openssl/boringssl/aws-lc/mbedtls). Unbound build may use system TLS."
  else
    log "Selected TLS provider from lockfile: $tls_selected"
  fi

  for dep in "${optional[@]}"; do
    if [[ -n "${DEP_COMMIT[$dep]:-}" ]]; then
      SELECTED_DEPS+=("$dep")
    fi
  done

  log "Resolved custom-unbound dependencies: ${SELECTED_DEPS[*]}"
}

clone_dep() {
  local dep="$1"
  local dest="$CHECKOUT_DIR/$dep"
  local url="${DEP_URL[$dep]:-}"

  [[ -n "$url" ]] || die "Missing URL for dependency: $dep"

  if [[ -d "$dest/.git" ]]; then
    log "Reusing existing checkout for $dep at $dest"
    git -C "$dest" remote set-url origin "$url"
    git -C "$dest" fetch --tags --force --prune origin
  else
    log "Cloning $dep from $url"
    git clone --no-checkout "$url" "$dest"
    git -C "$dest" fetch --tags --force --prune origin
  fi

  DEP_SOURCE_DIR["$dep"]="$dest"
}

checkout_dep_commit() {
  local dep="$1"
  local src="${DEP_SOURCE_DIR[$dep]:-}"
  local commit="${DEP_COMMIT[$dep]:-}"

  [[ -d "$src/.git" ]] || die "Source directory for $dep is not a git repo: $src"
  [[ -n "$commit" ]] || die "Missing commit pin for dependency: $dep"

  log "Checking out $dep at commit $commit"
  git -C "$src" checkout --force "$commit"
  git -C "$src" submodule update --init --recursive || true

  local actual
  actual="$(git -C "$src" rev-parse HEAD)"
  [[ "$actual" == "$commit" ]] || die "Commit mismatch for $dep (expected $commit, got $actual)"
}

build_dependency_if_needed() {
  local dep="$1"
  local src="${DEP_SOURCE_DIR[$dep]:-}"
  local dep_install="$INSTALL_PREFIX/deps/$dep"
  local dep_build="$WORKDIR/build/$dep"

  [[ -d "$src" ]] || die "Missing source directory for $dep: $src"
  mkdir -p "$dep_install" "$dep_build"

  case "$dep" in
    openssl)
      log "Building openssl"
      (
        cd "$src"
        ./Configure --prefix="$dep_install" --libdir=lib linux-x86_64 shared
        make -j"$(nproc)"
        make install_sw
      )
      ;;
    boringssl|aws-lc)
      log "Building $dep (cmake)"
      cmake -S "$src" -B "$dep_build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$dep_install" -DBUILD_SHARED_LIBS=ON
      cmake --build "$dep_build" -j"$(nproc)"
      cmake --install "$dep_build"
      ;;
    mbedtls)
      log "Building mbedtls"
      cmake -S "$src" -B "$dep_build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$dep_install" -DUSE_SHARED_MBEDTLS_LIBRARY=ON
      cmake --build "$dep_build" -j"$(nproc)"
      cmake --install "$dep_build"
      ;;
    libevent|nghttp2|ngtcp2|libsodium|hiredis|protobuf-c)
      log "Building $dep"
      (
        cd "$src"
        if [[ -x ./autogen.sh ]]; then
          ./autogen.sh
        fi
        if [[ -x ./bootstrap ]]; then
          ./bootstrap
        fi
        if [[ -x ./configure ]]; then
          ./configure --prefix="$dep_install"
          make -j"$(nproc)"
          make install
        elif [[ -f CMakeLists.txt ]]; then
          cmake -S "$src" -B "$dep_build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$dep_install"
          cmake --build "$dep_build" -j"$(nproc)"
          cmake --install "$dep_build"
        else
          die "Unsupported build system for dependency '$dep'"
        fi
      )
      ;;
    unbound)
      # unbound is built in build_unbound()
      return 0
      ;;
    *)
      warn "Dependency '$dep' currently has no explicit builder; skipping"
      ;;
  esac
}

configure_unbound() {
  local src="$1"
  local build_dir="$WORKDIR/build/unbound"
  mkdir -p "$build_dir"

  local -a prefix_paths
  prefix_paths=()

  local dep
  for dep in "${SELECTED_DEPS[@]}"; do
    [[ "$dep" == "unbound" ]] && continue
    if [[ -d "$INSTALL_PREFIX/deps/$dep" ]]; then
      prefix_paths+=("$INSTALL_PREFIX/deps/$dep")
    fi
  done

  local joined=""
  if [[ ${#prefix_paths[@]} -gt 0 ]]; then
    joined="$(IFS=:; printf '%s' "${prefix_paths[*]}")"
    export PKG_CONFIG_PATH="$joined/lib/pkgconfig:${PKG_CONFIG_PATH:-}"
    export CPPFLAGS="${CPPFLAGS:-} $(printf ' -I%s/include' "${prefix_paths[@]}")"
    export LDFLAGS="${LDFLAGS:-} $(printf ' -L%s/lib' "${prefix_paths[@]}")"
  fi

  local -a cfg
  cfg=(
    "--prefix=$INSTALL_PREFIX/unbound"
    "--enable-dns64"
    "--enable-subnet"
    "--enable-tfo-client"
    "--enable-tfo-server"
    "--with-libevent=$INSTALL_PREFIX/deps/libevent"
  )

  [[ -d "$INSTALL_PREFIX/deps/nghttp2" ]] && cfg+=("--with-libnghttp2=$INSTALL_PREFIX/deps/nghttp2")
  [[ -d "$INSTALL_PREFIX/deps/ngtcp2" ]] && cfg+=("--with-libngtcp2=$INSTALL_PREFIX/deps/ngtcp2")
  [[ -d "$INSTALL_PREFIX/deps/libsodium" ]] && cfg+=("--with-libsodium=$INSTALL_PREFIX/deps/libsodium")
  [[ -d "$INSTALL_PREFIX/deps/hiredis" ]] && cfg+=("--with-hiredis=$INSTALL_PREFIX/deps/hiredis")
  [[ -d "$INSTALL_PREFIX/deps/protobuf-c" ]] && cfg+=("--with-protobuf-c=$INSTALL_PREFIX/deps/protobuf-c")
  [[ -d "$INSTALL_PREFIX/deps/openssl" ]] && cfg+=("--with-ssl=$INSTALL_PREFIX/deps/openssl")
  [[ -d "$INSTALL_PREFIX/deps/mbedtls" ]] && cfg+=("--with-mbedtls=$INSTALL_PREFIX/deps/mbedtls")

  log "Configuring unbound"
  (
    cd "$src"
    if [[ -x ./autogen.sh ]]; then
      ./autogen.sh
    fi
    ./configure "${cfg[@]}"
  )
}

build_unbound() {
  local src="$1"
  log "Building unbound"
  (
    cd "$src"
    make -j"$(nproc)"
    make install
  )
}

summarize() {
  log "========== BUILD SUMMARY =========="
  log "Lockfile: $DEPS_LOCK"
  log "SHA256:   $DEPS_LOCK_SHA256"
  log "Backup:   $BACKUP_DIR"
  log "Workdir:  $WORKDIR"
  log "Install:  $INSTALL_PREFIX/unbound"
  log "Selected dependencies: ${SELECTED_DEPS[*]}"
  if [[ -n "$BUILD_LOG" && -f "$BUILD_LOG" ]]; then
    log "Build log: $BUILD_LOG"
  fi
  log "Status:   SUCCESS"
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
  require_cmd make
  require_cmd awk
  require_cmd sed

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
  BUILD_LOG="$WORKDIR/build/custom-unbound-build.log"

  mkdir -p "$WORKDIR/tmp" "$WORKDIR/build" "$CHECKOUT_DIR" "$INSTALL_PREFIX" "$BACKUP_DIR"
  exec > >(tee -a "$BUILD_LOG") 2>&1

  log "Starting custom unbound build"
  log "Repository root: $REPO_ROOT"

  backup_file_or_dir "$DEPS_LOCK"
  backup_file_or_dir "$DEPS_LOCK_SHA256"
  backup_file_or_dir "$REPO_ROOT/.deps/nginx-patches.conf"
  backup_file_or_dir "$REPO_ROOT/.deps/nginx-patches.conf.sha256"
  backup_file_or_dir "$CHECKOUT_DIR"

  verify_sha256_lockfile "$DEPS_LOCK" "$DEPS_LOCK_SHA256"
  parse_deps_lock "$DEPS_LOCK"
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

  local unbound_src="${DEP_SOURCE_DIR[$UNBOUND_DEP_NAME]}"
  [[ -n "$unbound_src" ]] || die "Unbound source directory unresolved"

  configure_unbound "$unbound_src"
  build_unbound "$unbound_src"

  BUILD_OK=1
  summarize
}

main "$@"
