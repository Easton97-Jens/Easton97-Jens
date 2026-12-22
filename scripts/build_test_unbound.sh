#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck source=lib/build-flags.sh
source "$SCRIPT_DIR/lib/build-flags.sh"
# shellcheck source=lib/build-toolchains.sh
source "$SCRIPT_DIR/lib/build-toolchains.sh"
load_build_flags "$REPO_ROOT/.deps/build-flags.conf" || exit 1

# --------------------
# Inputs
# --------------------
SSL_IMPL="${SSL_IMPL:-openssl}"  # openssl | aws-lc

DEPS_LOCK_PATH="${DEPS_LOCK_PATH:-.deps/deps.lock}"
DEPS_LOCK_SHA256_PATH="${DEPS_LOCK_SHA256_PATH:-.deps/deps.lock.sha256}"

PREFIX_OPENSSL="${PREFIX_OPENSSL:-/opt/openssl-git}"
PREFIX_AWS_LC="${PREFIX_AWS_LC:-/opt/aws-lc}"
PREFIX_UNBOUND="${PREFIX_UNBOUND:-/opt/unbound-${SSL_IMPL}}"

BUILD_DIR="${BUILD_DIR:-$PWD/_build_unbound}"
PORT="${PORT:-5353}"

ENABLE_DNSSEC_TEST="${ENABLE_DNSSEC_TEST:-1}"   # 0|1
ROOTKEY_PATH="${ROOTKEY_PATH:-$PWD/.ci-cache/root.key}"

# Shared central build flags: .deps/build-flags.conf
# Preserve the original test profile, including advanced OpenSSL options.
openssl_opt="${openssl_opt:-$OPENSSL_TEST_ENABLE_OPTIONS $OPENSSL_TEST_DISABLE_OPTIONS}"
cc_opt="${cc_opt:-$BUILD_CC_OPT}"
ld_opt="${ld_opt:-$BUILD_LD_OPT}"

# AWS-LC knobs
AWSLC_DISABLE_GO="${AWSLC_DISABLE_GO:-1}"            # 0|1
AWSLC_BUILD_SHARED="${AWSLC_BUILD_SHARED:-1}"        # 0|1
AWSLC_DISABLE_TESTS="${AWSLC_DISABLE_TESTS:-1}"      # 0|1
AWSLC_DISABLE_TOOL="${AWSLC_DISABLE_TOOL:-1}"        # 0|1

# "FIPS" note:
# This does NOT enable a FIPS-validated module build. It only selects the FIPS entropy source if relevant.
AWSLC_ENABLE_FIPS_ENTROPY_CPU_JITTER="${AWSLC_ENABLE_FIPS_ENTROPY_CPU_JITTER:-1}"  # 0|1

# --------------------
# Normalize paths (so later 'cd' won't break relative paths)
# --------------------
REPO_ROOT="${GITHUB_WORKSPACE:-$PWD}"

to_abs() {
  local p="$1"
  if [[ "$p" == /* ]]; then
    echo "$p"
  else
    echo "$REPO_ROOT/$p"
  fi
}

DEPS_LOCK_PATH="$(to_abs "$DEPS_LOCK_PATH")"
DEPS_LOCK_SHA256_PATH="$(to_abs "$DEPS_LOCK_SHA256_PATH")"
ROOTKEY_PATH="$(to_abs "$ROOTKEY_PATH")"
BUILD_DIR="$(to_abs "$BUILD_DIR")"
toolchain_prepare "$BUILD_DIR" || exit 1

# --------------------
# Helpers
# --------------------
log() { echo "[$(date -u +'%Y-%m-%dT%H:%M:%SZ')] $*"; }
need_cmd() {
  local cmd="$1"
  command -v "$cmd" >/dev/null 2>&1 || { echo "Missing command: $cmd" >&2; exit 1; }
}

cleanup() {
  if [[ -n "${UNBOUND_PID:-}" ]]; then
    log "Stopping unbound (pid=$UNBOUND_PID)"
    sudo kill "$UNBOUND_PID" >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT

# deps.lock format:
# git <name> <url> commit <sha> <...>
deps_lock_url() {
  local name="$1"
  awk -v n="$name" '$1=="git" && $2==n {print $3; exit}' "$DEPS_LOCK_PATH"
}

deps_lock_commit() {
  local name="$1"
  awk -v n="$name" '$1=="git" && $2==n && $4=="commit" {print $5; exit}' "$DEPS_LOCK_PATH"
}

verify_deps_lock_checksum() {
  need_cmd sha256sum

  [[ -f "$DEPS_LOCK_PATH" ]] || { echo "Missing $DEPS_LOCK_PATH" >&2; exit 1; }
  [[ -f "$DEPS_LOCK_SHA256_PATH" ]] || { echo "Missing $DEPS_LOCK_SHA256_PATH" >&2; exit 1; }

  log "Verifying deps.lock checksum using $DEPS_LOCK_SHA256_PATH"

  local deps_dir lock_file sha_file expected actual
  deps_dir="$(dirname "$DEPS_LOCK_PATH")"
  lock_file="$(basename "$DEPS_LOCK_PATH")"
  sha_file="$(basename "$DEPS_LOCK_SHA256_PATH")"

  (
    cd "$deps_dir"

    # sha file contains ONLY the hash
    expected="$(tr -d '\r\n\t ' < "$sha_file" | head -c 64 | tr 'A-F' 'a-f')"
    [[ "$expected" =~ ^[0-9a-f]{64}$ ]] || { echo "ERROR: invalid sha256 in $sha_file" >&2; exit 1; }

    actual="$(sha256sum "$lock_file" | awk '{print $1}' | tr 'A-F' 'a-f')"

    if [[ "$expected" != "$actual" ]]; then
      echo "ERROR: deps.lock checksum mismatch" >&2
      echo "  expected: $expected" >&2
      echo "  actual:   $actual" >&2
      exit 1
    fi

    echo "$lock_file: OK"
  )
}

clone_checkout_pinned() {
  local name="$1"
  local dest="$2"
  local url commit

  url="$(deps_lock_url "$name")"
  commit="$(deps_lock_commit "$name")"

  [[ -n "$url" ]] || { echo "ERROR: '$name' url not found in $DEPS_LOCK_PATH" >&2; exit 1; }
  [[ -n "$commit" ]] || { echo "ERROR: '$name' commit not found in $DEPS_LOCK_PATH" >&2; exit 1; }

  log "Pinned dep: $name"
  log "  url=$url"
  log "  commit=$commit"

  if [[ ! -d "$dest/.git" ]]; then
    git clone "$url" "$dest"
  fi

  pushd "$dest" >/dev/null
  git fetch --all --tags --prune
  git checkout "$commit"
  git rev-parse HEAD | sed "s/^/${name} actual commit: /"
  popd >/dev/null
}

# Prove the private, shared OpenSSL exports the APIs used by Unbound.
# Do not accept a system OpenSSL or disable DNSSEC/ECDSA on a broken link.
verify_private_openssl_api() {
  local prefix="$1" tmp="$BUILD_DIR/openssl-api-check" cc_bin="${CC:-gcc}" linkage
  local -a cflags=() ldflags=()
  [[ -f "$prefix/lib/libssl.so" && -f "$prefix/lib/libcrypto.so" ]] || {
    echo "ERROR: Private shared OpenSSL libraries missing in $prefix/lib" >&2
    return 1
  }
  mkdir -p "$tmp"
  cat > "$tmp/api.c" <<'EOF'
#include <openssl/ssl.h>
#include <openssl/evp.h>
#include <openssl/ecdsa.h>
static int (*volatile evp_fromdata)(EVP_PKEY_CTX *, EVP_PKEY **, int, OSSL_PARAM *) = &EVP_PKEY_fromdata;
static int (*volatile ecdsa_sign)(int, const unsigned char *, int, unsigned char *, unsigned int *, EC_KEY *) = &ECDSA_sign;
static int (*volatile ssl_init)(uint64_t, const OPENSSL_INIT_SETTINGS *) = &OPENSSL_init_ssl;
int main(void) { return !evp_fromdata || !ecdsa_sign || !ssl_init; }
EOF
  read -r -a cflags <<< "$cc_opt"
  read -r -a ldflags <<< "$ld_opt"
  "$cc_bin" "${cflags[@]}" -I"$prefix/include" "$tmp/api.c" \
    "${ldflags[@]}" -L"$prefix/lib" -Wl,-rpath,"$prefix/lib" \
    -lssl -lcrypto -o "$tmp/api" || {
    echo "ERROR: Private OpenSSL missing EVP_PKEY_fromdata, ECDSA_sign or OPENSSL_init_ssl" >&2
    return 1
  }
  "$tmp/api" || {
    echo "ERROR: Private OpenSSL API smoke test failed" >&2
    return 1
  }
  linkage="$(ldd "$tmp/api")"
  printf '%s\n' "$linkage" | tee "$tmp/linkage.txt"
  grep -Fq "=> $prefix/lib/" <<< "$(grep -F "libcrypto.so" <<< "$linkage")" || {
    echo "ERROR: libcrypto does not resolve to the private prefix" >&2
    return 1
  }
  grep -Fq "=> $prefix/lib/" <<< "$(grep -F "libssl.so" <<< "$linkage")" || {
    echo "ERROR: libssl does not resolve to the private prefix" >&2
    return 1
  }
  log "Private OpenSSL API symbols and runtime linkage: OK"
}

# --------------------
# Start
# --------------------
log "=== Unbound CI build/test ==="
log "SSL_IMPL=$SSL_IMPL"
log "DEPS_LOCK_PATH=$DEPS_LOCK_PATH"
log "DEPS_LOCK_SHA256_PATH=$DEPS_LOCK_SHA256_PATH"
log "BUILD_DIR=$BUILD_DIR"
log "ROOTKEY_PATH=$ROOTKEY_PATH"
log "cc_opt=$cc_opt"
log "ld_opt=$ld_opt"

need_cmd git
need_cmd make
need_cmd gcc
need_cmd dig
need_cmd perl
need_cmd curl
if [[ " $ld_opt " == *" -fuse-ld=lld "* ]]; then
  need_cmd ld.lld
fi

verify_deps_lock_checksum

mkdir -p "$BUILD_DIR"
mkdir -p "$(dirname "$ROOTKEY_PATH")"
cd "$BUILD_DIR"

SSL_PREFIX=""

case "$SSL_IMPL" in
  openssl)
    log "Building OpenSSL from deps.lock pin"
    clone_checkout_pinned "openssl" "openssl-src"

    pushd openssl-src >/dev/null

    # Split openssl_opt into an array (safe quoting)
    openssl_opt_arr=()
    if [[ -n "${openssl_opt:-}" ]]; then
      read -r -a openssl_opt_arr <<< "${openssl_opt}"
    fi

    # Link Unbound against shared private libraries: static archives gave
    # misleading 'function not found' Autoconf checks for current OpenSSL.
    # Only for OpenSSL (NOT global)
    CFLAGS="$cc_opt" \
    CXXFLAGS="$cc_opt" \
    LDFLAGS="$ld_opt" \
    ./Configure linux-x86_64 \
      --prefix="$PREFIX_OPENSSL" \
      --openssldir="$PREFIX_OPENSSL/ssl" \
      --libdir=lib shared no-tests \
      "${openssl_opt_arr[@]}"

    CFLAGS="$cc_opt" \
    CXXFLAGS="$cc_opt" \
    LDFLAGS="$ld_opt" \
    make -j"$(nproc)"

    sudo make install_sw
    popd >/dev/null

    SSL_PREFIX="$PREFIX_OPENSSL"
    verify_private_openssl_api "$SSL_PREFIX"
    ;;

  aws-lc)
    need_cmd cmake
    need_cmd ninja
    need_cmd perl
    need_cmd go

    log "Go found: $(command -v go)"
    go version || true

    log "Building AWS-LC from deps.lock pin"
    clone_checkout_pinned "aws-lc" "aws-lc-src"

    rm -rf aws-lc-src/build
    mkdir -p aws-lc-src/build
    pushd aws-lc-src/build >/dev/null

    # FIPS braucht Go+Perl. Robust: selbst wenn irgendwo defaultmäßig AWSLC_DISABLE_GO=1 ist,
    # erzwingen wir für FIPS: Go NICHT deaktivieren.
    AWSLC_ENABLE_DILITHIUM="${AWSLC_ENABLE_DILITHIUM:-0}"

    AWSLC_DISABLE_GO="${AWSLC_DISABLE_GO:-0}"
    if [[ "$AWSLC_DISABLE_GO" == "1" ]]; then
      log "NOTE: AWSLC_DISABLE_GO=1 ist mit FIPS unvereinbar -> erzwinge AWSLC_DISABLE_GO=0"
      AWSLC_DISABLE_GO="0"
    fi

    cmake_args=(
      -GNinja
      -DCMAKE_BUILD_TYPE=Release
      -DCMAKE_INSTALL_PREFIX="$PREFIX_AWS_LC"
      -DFIPS=1
      -DCMAKE_C_FLAGS="$cc_opt"
      -DCMAKE_CXX_FLAGS="$cc_opt"
      -DCMAKE_EXE_LINKER_FLAGS="$ld_opt"
      -DCMAKE_SHARED_LINKER_FLAGS="$ld_opt"
    )

    # DISABLE_GO exakt einmal setzen (keine widersprüchlichen Flags mehr)
    if [[ "$AWSLC_DISABLE_GO" == "1" ]]; then
      cmake_args+=(-DDISABLE_GO=ON)
    else
      cmake_args+=(-DDISABLE_GO=OFF)
    fi

    # Shared/Tests/Tool/Entropy sauber aus Variablen ableiten (jeweils genau einmal)
    if [[ "$AWSLC_BUILD_SHARED" == "1" ]]; then
      cmake_args+=(-DBUILD_SHARED_LIBS=ON)
    else
      cmake_args+=(-DBUILD_SHARED_LIBS=OFF)
    fi

    if [[ "$AWSLC_DISABLE_TESTS" == "1" ]]; then
      cmake_args+=(-DBUILD_TESTING=OFF)
    else
      cmake_args+=(-DBUILD_TESTING=ON)
    fi

    if [[ "$AWSLC_DISABLE_TOOL" == "1" ]]; then
      cmake_args+=(-DBUILD_TOOL=OFF)
    else
      cmake_args+=(-DBUILD_TOOL=ON)
    fi

    if [[ "$AWSLC_ENABLE_DILITHIUM" == "1" ]]; then
      cmake_args+=(-DENABLE_DILITHIUM=ON)
    else
      cmake_args+=(-DENABLE_DILITHIUM=OFF)
    fi

    if [[ "$AWSLC_ENABLE_FIPS_ENTROPY_CPU_JITTER" == "1" ]]; then
      cmake_args+=(-DENABLE_FIPS_ENTROPY_CPU_JITTER=ON)
    else
      cmake_args+=(-DENABLE_FIPS_ENTROPY_CPU_JITTER=OFF)
    fi

    log "AWS-LC CMake args: ${cmake_args[*]}"
    cmake "${cmake_args[@]}" ..
    ninja
    sudo ninja install
    popd >/dev/null

    SSL_PREFIX="$PREFIX_AWS_LC"
    ;;


  *)
    echo "Unknown SSL_IMPL: $SSL_IMPL (expected openssl|aws-lc)" >&2
    exit 1
    ;;
esac

log "Building Unbound from deps.lock pin"
clone_checkout_pinned "unbound" "unbound-src"

# ----------------------------
# Helper: DNSSEC root.key bootstrap (2 Wege)
# ----------------------------
anchor_with_retries() {
  local tries="${1:-6}"
  local base_sleep="${2:-4}"
  local anchor_bin=""

  if [[ -z "${ROOTKEY_PATH:-}" ]]; then
    echo "ERROR: ROOTKEY_PATH is not set" >&2
    return 1
  fi
  mkdir -p "$(dirname "$ROOTKEY_PATH")"

  # AWS-LC: system unbound-anchor (OpenSSL-basiert), weil AWS-LC PKCS7_verify fehlt
  if [[ "${SSL_IMPL:-}" == "aws-lc" ]]; then
    anchor_bin="$(command -v unbound-anchor || true)"
    if [[ -z "$anchor_bin" ]]; then
      echo "ERROR: unbound-anchor not found in PATH (needed for aws-lc DNSSEC bootstrap)" >&2
      return 1
    fi
  else
    # OpenSSL: bevorzugt das im Prefix installierte Tool
    if [[ -x "${PREFIX_UNBOUND:-}/sbin/unbound-anchor" ]]; then
      anchor_bin="${PREFIX_UNBOUND}/sbin/unbound-anchor"
    else
      anchor_bin="$(command -v unbound-anchor || true)"
      if [[ -z "$anchor_bin" ]]; then
        echo "ERROR: unbound-anchor not found (needed for DNSSEC bootstrap)" >&2
        return 1
      fi
    fi
  fi

  log "anchor_with_retries using: $anchor_bin"

  local t
  for t in $(seq 1 "$tries"); do
    log "Running unbound-anchor (try ${t}/${tries})"
    if sudo "$anchor_bin" -a "$ROOTKEY_PATH"; then
      break
    fi
    local sleep_s=$((base_sleep * t))
    log "unbound-anchor failed; sleeping ${sleep_s}s"
    sleep "$sleep_s"
  done

  sudo chown "$(id -u):$(id -g)" "$ROOTKEY_PATH" 2>/dev/null || true

  if [[ ! -s "$ROOTKEY_PATH" ]]; then
    log "ERROR: root.key was not created at $ROOTKEY_PATH"
    return 1
  fi
  return 0
}

# ----------------------------
# Build Unbound
# ----------------------------
pushd unbound-src >/dev/null

unbound_conf_args=(
  "--prefix=$PREFIX_UNBOUND"
  "--with-ssl=$SSL_PREFIX"
  # The legacy GOST engine needs unsupported OpenSSL-1.0 APIs.
  "--disable-gost"
)

log "Unbound configure args: ${unbound_conf_args[*]}"

CPPFLAGS="-I${SSL_PREFIX}/include" \
LDFLAGS="-L${SSL_PREFIX}/lib -Wl,-rpath,${SSL_PREFIX}/lib ${ld_opt}" \
CFLAGS="${cc_opt}" \
CXXFLAGS="${cc_opt}" \
./configure "${unbound_conf_args[@]}"

if [[ "$SSL_IMPL" == "aws-lc" ]]; then
  log "AWS-LC: skipping unbound-anchor build (PKCS7_verify missing in AWS-LC)"

  CPPFLAGS="-I${SSL_PREFIX}/include" \
  LDFLAGS="-L${SSL_PREFIX}/lib -Wl,-rpath,${SSL_PREFIX}/lib ${ld_opt}" \
  CFLAGS="${cc_opt}" \
  CXXFLAGS="${cc_opt}" \
  make -j"$(nproc)" unbound unbound-control unbound-checkconf

  # Install nur die Executables/Libraries (vermeidet, dass install wieder anchor zieht)
  if make -n install-exec >/dev/null 2>&1; then
    sudo make install-exec
  else
    # Fallback: install, falls install-exec nicht existiert (sollte meist gehen, nachdem anchor nicht gebaut wurde)
    sudo make install
  fi
else
  CPPFLAGS="-I${SSL_PREFIX}/include" \
  LDFLAGS="-L${SSL_PREFIX}/lib -Wl,-rpath,${SSL_PREFIX}/lib ${ld_opt}" \
  CFLAGS="${cc_opt}" \
  CXXFLAGS="${cc_opt}" \
  make -j"$(nproc)"

  sudo make install
fi

popd >/dev/null

log "Unbound version info:"
"$PREFIX_UNBOUND/sbin/unbound" -V || true

log "Verify linked crypto/ssl libs:"
ldd "$PREFIX_UNBOUND/sbin/unbound" | grep -E 'ssl|crypto' || true


# ----------------------------
# Root hints (recommended, SSL-independent)
# ----------------------------
ROOT_HINTS_PATH="${ROOT_HINTS_PATH:-/var/lib/unbound/root.hints}"
log "Updating root hints: $ROOT_HINTS_PATH"
sudo mkdir -p "$(dirname "$ROOT_HINTS_PATH")"
curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
  https://www.internic.net/domain/named.root | sudo tee "$ROOT_HINTS_PATH" >/dev/null || true

# ----------------------------
# DNSSEC root.key (2 Wege)
# ----------------------------
if [[ "$ENABLE_DNSSEC_TEST" == "1" ]]; then
  log "DNSSEC enabled. root.key path: $ROOTKEY_PATH"

  if [[ -s "$ROOTKEY_PATH" ]]; then
    log "Using cached root.key"
  else
    log "No cached root.key -> generating with retries"
    anchor_with_retries 6 4
  fi
fi

# ----------------------------
# Runtime tests (robust)
# ----------------------------
mkdir -p "$BUILD_DIR"
BUILD_DIR="$(cd "$BUILD_DIR" && pwd)"

UNBOUND_CONF="$BUILD_DIR/unbound.conf"
UNBOUND_LOG="$BUILD_DIR/unbound.log"
UNBOUND_PIDFILE="$BUILD_DIR/unbound.pid"

rm -f "$UNBOUND_LOG" "$UNBOUND_PIDFILE"

log "Writing unbound.conf"
cat > "$UNBOUND_CONF" <<EOF
server:
  interface: 127.0.0.1
  port: ${PORT}
  access-control: 127.0.0.0/8 allow
  verbosity: 2
  do-ip6: no
  username: ""
  chroot: ""
  directory: "${BUILD_DIR}"
  use-syslog: no
  logfile: "${UNBOUND_LOG}"
  pidfile: "${UNBOUND_PIDFILE}"
  root-hints: "${ROOT_HINTS_PATH}"
EOF

if [[ "$ENABLE_DNSSEC_TEST" == "1" ]]; then
  cat >> "$UNBOUND_CONF" <<EOF
  auto-trust-anchor-file: "${ROOTKEY_PATH}"
  harden-dnssec-stripped: yes
EOF
fi

export LD_LIBRARY_PATH="${SSL_PREFIX}/lib:${LD_LIBRARY_PATH:-}"

cleanup_unbound() {
  if [[ -n "${UNBOUND_PID:-}" ]]; then
    log "Stopping unbound (pid=${UNBOUND_PID})"
    sudo kill "$UNBOUND_PID" 2>/dev/null || true
    sleep 0.5
    sudo kill -9 "$UNBOUND_PID" 2>/dev/null || true
  fi
  if [[ -f "$UNBOUND_PIDFILE" ]]; then
    local pfpid
    pfpid="$(cat "$UNBOUND_PIDFILE" 2>/dev/null || true)"
    if [[ -n "$pfpid" ]]; then
      sudo kill "$pfpid" 2>/dev/null || true
      sleep 0.5
      sudo kill -9 "$pfpid" 2>/dev/null || true
    fi
  fi
}
trap cleanup_unbound EXIT

log "Starting Unbound on 127.0.0.1:${PORT}"
sudo "$PREFIX_UNBOUND/sbin/unbound" -d -c "$UNBOUND_CONF" &
UNBOUND_PID=$!

log "Waiting for Unbound to listen..."
for i in {1..40}; do
  if ! kill -0 "$UNBOUND_PID" 2>/dev/null; then
    log "ERROR: Unbound exited early."
    break
  fi
  if grep -qE "127\.0\.0\.1:${PORT}\b" <<< "$(ss -ltn 2>/dev/null)"; then
    log "Unbound is listening on 127.0.0.1:${PORT}"
    break
  fi
  sleep 0.25
done

if ! grep -qE "127\.0\.0\.1:${PORT}\b" <<< "$(ss -ltn 2>/dev/null)"; then
  log "ERROR: Unbound is NOT listening on 127.0.0.1:${PORT}"
  ps -p "$UNBOUND_PID" -o pid,ppid,cmd || true
  if [[ -f "$UNBOUND_LOG" ]]; then
    echo "----- unbound.log -----"
    cat "$UNBOUND_LOG"
    echo "-----------------------"
  else
    log "No unbound.log found at ${UNBOUND_LOG}"
  fi
  log "ldd on unbound:"
  ldd "$PREFIX_UNBOUND/sbin/unbound" || true
  exit 1
fi

# Basic query test with retry
log "Query test: example.com A"
OK=0
for ((i = 1; i <= 5; i++)); do
  # dig endet auch bei SERVFAIL mit 0; gefordert sind NOERROR und eine A-Antwort.
  QUERY_OUT="$(dig @127.0.0.1 -p "$PORT" example.com A +time=2 +tries=1 2>&1 || true)"
  if grep -q "status: NOERROR" <<< "$QUERY_OUT" &&
     grep -qE '^example\.com\.[[:space:]].*[[:space:]]A[[:space:]]' <<< "$QUERY_OUT"; then
    OK=1
    break
  fi
  sleep 0.5
done
if [[ "$OK" != "1" ]]; then
  log "ERROR: basic query failed"
  dig @127.0.0.1 -p "$PORT" example.com A +time=2 +tries=1 || true
  [[ -f "$UNBOUND_LOG" ]] && { echo "----- unbound.log -----"; cat "$UNBOUND_LOG"; echo "-----------------------"; }
  exit 1
fi
dig @127.0.0.1 -p "$PORT" example.com A +time=2 +tries=1

if [[ "$ENABLE_DNSSEC_TEST" == "1" ]]; then
  log "DNSSEC positive test: ietf.org A (expect NOERROR)"
  POS_OUT="$(dig @127.0.0.1 -p "$PORT" ietf.org A +dnssec +time=2 +tries=1)"
  grep -q "status: NOERROR" <<< "$POS_OUT" || { echo "$POS_OUT"; [[ -f "$UNBOUND_LOG" ]] && cat "$UNBOUND_LOG"; exit 1; }

  log "DNSSEC negative test: dnssec-failed.org A (expect SERVFAIL)"
  NEG_OUT="$(dig @127.0.0.1 -p "$PORT" dnssec-failed.org A +dnssec +time=2 +tries=1 || true)"
  grep -q "status: SERVFAIL" <<< "$NEG_OUT" || { echo "$NEG_OUT"; [[ -f "$UNBOUND_LOG" ]] && cat "$UNBOUND_LOG"; exit 1; }

  log "DNSSEC tests passed ✅"
fi

log "All done ✅"
