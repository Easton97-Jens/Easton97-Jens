#!/usr/bin/env bash
set -euo pipefail

# --------------------
# Inputs
# --------------------
SSL_IMPL="${SSL_IMPL:-openssl}"  # openssl | aws-lc

# Resolve paths to absolute (so 'cd' doesn't break them)
REPO_ROOT="${GITHUB_WORKSPACE:-$PWD}"
DEPS_LOCK_PATH="${DEPS_LOCK_PATH/#.\/ /}"   # no-op if not needed (safe)
DEPS_LOCK_SHA256_PATH="${DEPS_LOCK_SHA256_PATH/#.\/ /}"

# If paths are relative, make them relative to repo root
if [[ "$DEPS_LOCK_PATH" != /* ]]; then
  DEPS_LOCK_PATH="$REPO_ROOT/$DEPS_LOCK_PATH"
fi
if [[ "$DEPS_LOCK_SHA256_PATH" != /* ]]; then
  DEPS_LOCK_SHA256_PATH="$REPO_ROOT/$DEPS_LOCK_SHA256_PATH"
fi
if [[ "$ROOTKEY_PATH" != /* ]]; then
  ROOTKEY_PATH="$REPO_ROOT/$ROOTKEY_PATH"
fi
if [[ "$BUILD_DIR" != /* ]]; then
  BUILD_DIR="$REPO_ROOT/$BUILD_DIR"
fi


PREFIX_OPENSSL="${PREFIX_OPENSSL:-/opt/openssl-git}"
PREFIX_AWS_LC="${PREFIX_AWS_LC:-/opt/aws-lc}"
PREFIX_UNBOUND="${PREFIX_UNBOUND:-/opt/unbound-${SSL_IMPL}}"

BUILD_DIR="${BUILD_DIR:-$PWD/_build_unbound}"
PORT="${PORT:-5353}"

ENABLE_DNSSEC_TEST="${ENABLE_DNSSEC_TEST:-1}"   # 0|1
ROOTKEY_PATH="${ROOTKEY_PATH:-$PWD/.ci-cache/root.key}"

# --------------------
# Helpers
# --------------------
log() { echo "[$(date -u +'%Y-%m-%dT%H:%M:%SZ')] $*"; }
need_cmd() { command -v "$1" >/dev/null 2>&1 || { echo "Missing command: $1" >&2; exit 1; }; }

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

    # Your format: sha file contains ONLY the hash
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

anchor_with_retries() {
  local tries="${1:-6}"
  local delay="${2:-4}"

  for i in $(seq 1 "$tries"); do
    log "Running unbound-anchor (try $i/$tries)"
    if [[ -x "$PREFIX_UNBOUND/sbin/unbound-anchor" ]]; then
      sudo "$PREFIX_UNBOUND/sbin/unbound-anchor" -a "$ROOTKEY_PATH" && return 0
    elif [[ -x "$PREFIX_UNBOUND/bin/unbound-anchor" ]]; then
      sudo "$PREFIX_UNBOUND/bin/unbound-anchor" -a "$ROOTKEY_PATH" && return 0
    else
      echo "ERROR: unbound-anchor not found in $PREFIX_UNBOUND" >&2
      return 1
    fi
    log "unbound-anchor failed; sleeping ${delay}s"
    sleep "$delay"
  done

  return 1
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

need_cmd git
need_cmd make
need_cmd gcc
need_cmd dig
need_cmd perl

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
    ./Configure linux-x86_64 \
      --prefix="$PREFIX_OPENSSL" \
      --openssldir="$PREFIX_OPENSSL/ssl" \
      no-shared no-tests
    make -j"$(nproc)"
    sudo make install_sw
    popd >/dev/null

    SSL_PREFIX="$PREFIX_OPENSSL"
    ;;

  aws-lc)
    need_cmd cmake
    need_cmd ninja

    log "Building AWS-LC from deps.lock pin"
    clone_checkout_pinned "aws-lc" "aws-lc-src"

    rm -rf aws-lc-src/build
    mkdir -p aws-lc-src/build
    pushd aws-lc-src/build >/dev/null
    cmake -GNinja -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$PREFIX_AWS_LC" ..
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

pushd unbound-src >/dev/null
./autogen.sh
./configure --prefix="$PREFIX_UNBOUND" --with-ssl="$SSL_PREFIX"
make -j"$(nproc)"
sudo make install
popd >/dev/null

log "Unbound version info:"
"$PREFIX_UNBOUND/sbin/unbound" -V || true

# ---- DNSSEC root.key ----
if [[ "$ENABLE_DNSSEC_TEST" == "1" ]]; then
  log "DNSSEC enabled. root.key path: $ROOTKEY_PATH"

  if [[ -s "$ROOTKEY_PATH" ]]; then
    log "Using cached root.key"
  else
    log "No cached root.key -> generating with retries"
    anchor_with_retries 6 4
  fi

  sudo chown "$(id -u):$(id -g)" "$ROOTKEY_PATH" || true
  test -s "$ROOTKEY_PATH"
fi

# ---- Runtime tests ----
log "Writing unbound.conf"
cat > unbound.conf <<EOF
server:
  interface: 127.0.0.1
  port: ${PORT}
  access-control: 127.0.0.0/8 allow
  verbosity: 1
  do-ip6: no
  username: ""
  directory: "${BUILD_DIR}"
EOF

if [[ "$ENABLE_DNSSEC_TEST" == "1" ]]; then
  cat >> unbound.conf <<EOF
  auto-trust-anchor-file: "${ROOTKEY_PATH}"
  harden-dnssec-stripped: yes
EOF
fi

log "Starting Unbound on 127.0.0.1:${PORT}"
sudo "$PREFIX_UNBOUND/sbin/unbound" -d -c "$BUILD_DIR/unbound.conf" &
UNBOUND_PID=$!

sleep 2

log "Query test: example.com A"
dig @127.0.0.1 -p "$PORT" example.com A +time=2 +tries=1

if [[ "$ENABLE_DNSSEC_TEST" == "1" ]]; then
  log "DNSSEC positive test: ietf.org A (expect NOERROR)"
  POS_OUT="$(dig @127.0.0.1 -p "$PORT" ietf.org A +dnssec +time=2 +tries=1)"
  echo "$POS_OUT" | grep -q "status: NOERROR" || { echo "$POS_OUT"; exit 1; }

  log "DNSSEC negative test: dnssec-failed.org A (expect SERVFAIL)"
  NEG_OUT="$(dig @127.0.0.1 -p "$PORT" dnssec-failed.org A +dnssec +time=2 +tries=1 || true)"
  echo "$NEG_OUT" | grep -q "status: SERVFAIL" || { echo "$NEG_OUT"; exit 1; }

  log "DNSSEC tests passed ✅"
fi

log "All done ✅"
