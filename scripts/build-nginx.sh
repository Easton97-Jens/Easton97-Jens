#!/usr/bin/env bash
# Native Ubuntu 26.04/x86-64. Upstream builds run unprivileged.
set -Eeuo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck source=lib/native-config.sh
source "$SCRIPT_DIR/lib/native-config.sh"
log() { printf '==> %s\n' "$*"; }
die() {
  printf 'ERROR [%s]: %s\n' "${CURRENT_STEP:-startup}" "$*" >&2
  [[ -z "${CI_DIR:-}" ]] || printf 'Protokolle: %s\n' "$CI_DIR" >&2
  exit 1
}
as_root() { if (( EUID == 0 )); then "$@"; else sudo -- "$@"; fi; }
CURRENT_STEP=startup
run_step() {
  CURRENT_STEP="$1"; shift
  local started=$SECONDS
  log ">>> $CURRENT_STEP"
  "$@"
  log "<<< $CURRENT_STEP abgeschlossen ($((SECONDS - started)) s)"
}
build_error() {
  local code="$1" line="$2"
  printf 'FEHLER: %s, Exit %s, Skriptzeile %s. Protokolle: %s\n' \
    "$CURRENT_STEP" "$code" "$line" "${CI_DIR:-noch nicht angelegt}" >&2
  return "$code"
}

setup_defaults() {
  WORKDIR="${WORKDIR:-$REPO_ROOT/.build/nginx}"
  PREFIX="${PREFIX:-/opt/nginx}"
  OPENSSL_PREFIX="${OPENSSL_PREFIX:-$PREFIX/openssl}"
  LUAJIT_PREFIX="${LUAJIT_PREFIX:-$PREFIX/luajit}"
  MODSECURITY_PREFIX="${MODSECURITY_PREFIX:-$PREFIX/modsecurity}"
  APPSEC_PREFIX="${APPSEC_PREFIX:-$PREFIX/openappsec}"
  CI_DIR="${CI_DIR:-$WORKDIR/ci}"
  DEPS_DIR="${DEPS_DIR:-$REPO_ROOT/.deps}"
  DEPS_LOCK_FILE="${DEPS_LOCK_FILE:-$DEPS_DIR/deps.lock}"
  DEPS_LOCK_SHA256_FILE="${DEPS_LOCK_SHA256_FILE:-$DEPS_DIR/deps.lock.sha256}"
  PATCHES_CONF_FILE="${PATCHES_CONF_FILE:-$DEPS_DIR/nginx-patches.conf}"
  PATCHES_CONF_SHA256_FILE="${PATCHES_CONF_SHA256_FILE:-$DEPS_DIR/nginx-patches.conf.sha256}"
  PATCH_ORDER_FILE="${PATCH_ORDER_FILE:-$REPO_ROOT/deps/nginx-patch-order.tsv}"
  CC="${CC:-clang}"; CXX="${CXX:-clang++}"; JOBS="${JOBS:-$(nproc)}"
  NGINX_USER="${NGINX_USER:-www-data}"; NGINX_GROUP="${NGINX_GROUP:-www-data}"
  RUST_TOOLCHAIN="${RUST_TOOLCHAIN:-system}"
  local key
  for key in FIPS HTTP3 BROTLI ZSTD GEOIP2 ACME HTTP_LUA MODSECURITY OPENAPPSEC CET; do
    key="ENABLE_$key"; printf -v "$key" '%s' "${!key:-1}"
  done
  for key in VTS STS LTO OPENRESTY_PATCHES TLS_DYN_SIZE; do
    key="ENABLE_$key"; printf -v "$key" '%s' "${!key:-0}"
  done
  TLS_DYN_PATCH="${TLS_DYN_PATCH:-}"
  NGINX_BIN="$PREFIX/sbin/nginx"
  export WORKDIR PREFIX CI_DIR CC CXX JOBS OPENSSL_PREFIX LUAJIT_PREFIX
  export MODSECURITY_PREFIX APPSEC_PREFIX NGINX_BIN ENABLE_FIPS
}

validate_settings() {
  local key value other
  for key in PREFIX OPENSSL_PREFIX LUAJIT_PREFIX MODSECURITY_PREFIX APPSEC_PREFIX WORKDIR CI_DIR; do
    value="${!key}"
    [[ "$value" =~ ^/[a-zA-Z0-9_./+-]+$ && "$value" != / ]] ||
      die "$key must be an absolute path without spaces or shell metacharacters"
    [[ "$(realpath -m -- "$value")" == "$value" ]] ||
      die "$key must be canonical (no symlinks, '..' or trailing slash)"
  done
  for key in FIPS HTTP3 BROTLI ZSTD GEOIP2 ACME HTTP_LUA MODSECURITY OPENAPPSEC CET VTS STS LTO OPENRESTY_PATCHES TLS_DYN_SIZE; do
    key="ENABLE_$key"; [[ "${!key}" =~ ^[01]$ ]] || die "$key must be 0 or 1"
  done
  [[ "$JOBS" =~ ^[1-9][0-9]*$ ]] || die "JOBS must be a positive integer"
  [[ "$NGINX_USER" =~ ^[a-z_][a-z0-9_-]*$ && "$NGINX_GROUP" =~ ^[a-z_][a-z0-9_-]*$ ]] ||
    die "Invalid NGINX_USER/NGINX_GROUP"
  for key in PREFIX OPENSSL_PREFIX LUAJIT_PREFIX MODSECURITY_PREFIX APPSEC_PREFIX; do
    value="${!key}"
    case "$value" in
      /usr|/usr/local|/opt|/etc|/bin|/lib|/lib64|/sbin|/var|/home|/root)
        die "Use a dedicated $key, not $value" ;;
      *) : ;; # Other canonical dedicated prefixes continue through the checks below.
    esac
    [[ "$WORKDIR/" != "$value/"* && "$value/" != "$WORKDIR/"* ]] ||
      die "WORKDIR and installed code must be separate"
  done
  for key in OPENSSL_PREFIX LUAJIT_PREFIX MODSECURITY_PREFIX APPSEC_PREFIX; do
    value="${!key}"
    [[ "$PREFIX/" != "$value/"* ]] || die "$key must not contain the NGINX prefix"
    for other in OPENSSL_PREFIX LUAJIT_PREFIX MODSECURITY_PREFIX APPSEC_PREFIX; do
      [[ "$key" == "$other" ]] && continue
      [[ "$value/" != "${!other}/"* ]] || die "Component prefixes must not overlap: $key and $other"
    done
  done
  [[ "${REMOTE_DEPS:-0}" == 0 ]] ||
    die "Remote mutable metadata is disabled; check out reviewed .deps files."
  [[ -z "${OPENSSL_CONF:-}" && -z "${OPENSSL_MODULES:-}" && -z "${LD_LIBRARY_PATH:-}" ]] ||
    die "Unset OPENSSL_CONF, OPENSSL_MODULES and LD_LIBRARY_PATH; private compiled-in paths are used."
}

interactive_settings() {
  [[ -t 0 ]] || die "--interactive requires a terminal"
  local old_prefix="$PREFIX" old_workdir="$WORKDIR"
  native_ask PREFIX "NGINX-Installationsordner"
  [[ "$OPENSSL_PREFIX" != "$old_prefix/openssl" ]] || OPENSSL_PREFIX="$PREFIX/openssl"
  [[ "$LUAJIT_PREFIX" != "$old_prefix/luajit" ]] || LUAJIT_PREFIX="$PREFIX/luajit"
  [[ "$MODSECURITY_PREFIX" != "$old_prefix/modsecurity" ]] || MODSECURITY_PREFIX="$PREFIX/modsecurity"
  [[ "$APPSEC_PREFIX" != "$old_prefix/openappsec" ]] || APPSEC_PREFIX="$PREFIX/openappsec"
  native_ask OPENSSL_PREFIX "OpenSSL-Installationsordner"
  native_ask LUAJIT_PREFIX "LuaJIT-Installationsordner"
  native_ask MODSECURITY_PREFIX "ModSecurity-Installationsordner"
  native_ask APPSEC_PREFIX "open-appsec-Installationsordner"
  native_ask WORKDIR "Beschreibbarer Build-Ordner"
  [[ "$CI_DIR" != "$old_workdir/ci" ]] || CI_DIR="$WORKDIR/ci"
  native_ask CC "C-Compiler"; native_ask CXX "C++-Compiler"; native_ask JOBS "Parallele Build-Prozesse"
  printf 'FIPS aktiviert Provider-Prüfungen; ein eigener OpenSSL-4.1-Build ist damit nicht zertifiziert.\n' >&2
  local feature
  for feature in FIPS HTTP3 BROTLI ZSTD GEOIP2 ACME HTTP_LUA MODSECURITY OPENAPPSEC VTS STS CET; do
    native_ask_bool "ENABLE_$feature" "$feature aktivieren"
  done
  native_ask_bool ENABLE_OPENRESTY_PATCHES "Festgelegte OpenResty-Patches anwenden (Abbruch bei Fehlern)"
}

verify_checksum() {
  local label="$1" target="$2" checksum_file="$3" expected actual
  local -a lines=()
  [[ -f "$target" && -s "$checksum_file" ]] || die "$label: target or mandatory SHA256 file missing"
  mapfile -t lines < <(sed '/^[[:space:]]*$/d' "$checksum_file")
  (( ${#lines[@]} == 1 )) || die "$label: checksum file must contain exactly one digest"
  [[ "${lines[0]}" =~ ^([a-fA-F0-9]{64})([[:space:]].*)?$ ]] ||
    die "$label: invalid SHA256 format"
  expected="${BASH_REMATCH[1],,}"
  actual="$(sha256sum -- "$target")"; actual="${actual%% *}"
  # Hash the consumed target, never the filename embedded in a .sha256.
  [[ "$actual" == "$expected" ]] || die "$label: SHA256 mismatch for $target"
}

ensure_deps_lock() {
  verify_checksum deps.lock "$DEPS_LOCK_FILE" "$DEPS_LOCK_SHA256_FILE"
  awk -F '\t' '
    /^#/ || /^[[:space:]]*$/ { next }
    $1!="git" || $4!="commit" || length($5)!=40 || $5 !~ /^[0-9a-fA-F]+$/ ||
    $2 !~ /^[A-Za-z0-9_.-]+$/ || $3 !~ /^https:\/\/github.com\/[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+(\.git)?$/ { exit 1 }
    seen[$2]++ { exit 1 }
  ' "$DEPS_LOCK_FILE" || die "Invalid or duplicate entry in deps.lock"
}
deps_get() {
  local dependency="$1" property="$2" field=5
  [[ "$property" == url ]] && field=3
  awk -F '\t' -v name="$dependency" -v field="$field" '$1=="git" && $2==name {print $field}' "$DEPS_LOCK_FILE"
}
clone_pinned() {
  local name="$1" dest="$2" url sha head
  url="$(deps_get "$name" url)"; sha="$(deps_get "$name" sha)"
  [[ -n "$url" && "$sha" =~ ^[a-fA-F0-9]{40}$ ]] || die "Missing pinned dependency: $name"
  log "Quelle $name: $url @ $sha"
  if [[ -e "$dest" ]]; then
    [[ -d "$dest/.git" ]] || die "Existing non-repository directory: $dest"
    head="$(git -C "$dest" rev-parse HEAD)"
    [[ "$head" == "$sha" ]] || die "$name has another revision; select a fresh WORKDIR"
    git -C "$dest" diff --quiet && git -C "$dest" diff --cached --quiet ||
      die "$name contains source changes; use its individual build step or a fresh WORKDIR"
    [[ "$(git -C "$dest" remote get-url origin)" == "$url" ]] || die "Unexpected origin for $name"
    log "Reuse pinned, unmodified $name $sha"
    return
  fi
  mkdir -p "$(dirname "$dest")"
  git init -q "$dest"; git -C "$dest" remote add origin "$url"
  git -C "$dest" fetch --depth=1 origin "$sha"
  git -C "$dest" checkout --detach -q "$sha"
  [[ "$(git -C "$dest" rev-parse HEAD)" == "$sha" ]] || die "Wrong revision: $name"
  git -C "$dest" -c protocol.file.allow=never submodule update --init --recursive --depth=1
}

assert_root_owned_path() {
  local path="$1" mode uid
  while [[ "$path" != / ]]; do
    [[ ! -L "$path" ]] || die "Installation path contains symlink: $path"
    if [[ -e "$path" ]]; then
      uid="$(stat -c %u "$path")"; mode="$(stat -c %a "$path")"
      [[ "$uid" == 0 ]] && (( (8#$mode & 8#022) == 0 )) ||
        die "Installed code needs root-owned, non-writable ancestors: $path"
    fi
    path="$(dirname "$path")"
  done
}
install_stage() {
  local stage="$1" prefix source_path relative target
  [[ "$stage/" == "$WORKDIR/"* ]] || die "Staging directory is outside WORKDIR"
  # Only allowed private prefixes, never stage /usr. Most prefixes nest in PREFIX.
  local -a installed=()
  for prefix in "$PREFIX" "$OPENSSL_PREFIX" "$LUAJIT_PREFIX" "$MODSECURITY_PREFIX" "$APPSEC_PREFIX"; do
    local covered=0 previous
    for previous in "${installed[@]}"; do
      [[ "$prefix/" != "$previous/"* ]] || covered=1
    done
    (( covered == 0 )) || continue
    source_path="$stage$prefix"
    [[ -d "$source_path" ]] || continue
    assert_root_owned_path "$prefix"
    log "Installiere geprüfte Staging-Dateien nach $prefix (root-eigen)"
    as_root install -d -m 0755 -o root -g root "$prefix"
    while IFS= read -r -d '' relative; do
      relative="${relative#"$source_path/"}"; target="$prefix/$relative"
      if [[ "$prefix" == "$PREFIX" && ( "$relative" == conf/* || "$relative" == html/* ) && -e "$target" ]]; then
        assert_root_owned_path "$target"
        continue
      fi
      if [[ -d "$source_path/$relative" && ! -L "$source_path/$relative" ]]; then
        assert_root_owned_path "$target"
        as_root install -d -m 0755 -o root -g root "$target"
      else
        assert_root_owned_path "$(dirname "$target")"
        if [[ -L "$target" && ! -L "$source_path/$relative" ]]; then
          die "Review existing destination symlink: $target"
        fi
        as_root cp --remove-destination -P --no-preserve=ownership -- "$source_path/$relative" "$target"
        [[ -L "$source_path/$relative" ]] || as_root chmod go-w "$target"
      fi
    done < <(find "$source_path" -mindepth 1 -print0)
    installed+=("$prefix")
  done
}
new_stage() {
  local component="$1"
  mkdir -p "$WORKDIR/stage"
  mktemp -d "$WORKDIR/stage/$component.XXXXXX"
}

probe_flag() {
  local language="$1" flag="$2" compiler="$CC" temp result=0
  [[ "$language" == c++ ]] && compiler="$CXX"
  temp="$(mktemp -d "$WORKDIR/flag-probe.XXXXXX")"
  printf 'int main(void) { return 0; }\n' > "$temp/test.c"
  "$compiler" -x "$language" -Werror "$flag" "$temp/test.c" -o "$temp/test" >/dev/null 2>&1 || result=$?
  rm -rf -- "$temp"; return "$result"
}
setup_hardening_flags() {
  command -v "$CC" >/dev/null && command -v "$CXX" >/dev/null || die "Install the selected compiler first (deps command)"
  local flag
  HARDEN_CC_FLAGS="-O2 -g -march=x86-64 -mtune=generic -fstack-protector-strong -fstack-clash-protection -D_FORTIFY_SOURCE=3 -Wformat -Wformat-security -Werror=format-security -fno-plt -ffunction-sections -fdata-sections"
  for flag in -fstack-protector-strong -fstack-clash-protection -D_FORTIFY_SOURCE=3; do
    probe_flag c "$flag" && probe_flag c++ "$flag" || die "Compiler rejects required flag $flag"
  done
  for flag in -ftrivial-auto-var-init=zero -fstrict-flex-arrays=3; do
    if probe_flag c "$flag" && probe_flag c++ "$flag"; then HARDEN_CC_FLAGS+=" $flag"
    else log "Optional compiler flag unavailable: $flag"; fi
  done
  if [[ "$ENABLE_CET" == 1 ]]; then
    probe_flag c -fcf-protection=full && probe_flag c++ -fcf-protection=full ||
      die "Compiler rejects requested CET flag"
    HARDEN_CC_FLAGS+=" -fcf-protection=full"
  fi
  HARDEN_LD_FLAGS="-Wl,-O1 -Wl,--gc-sections -Wl,-z,relro -Wl,-z,now -Wl,-z,noexecstack -Wl,--as-needed"
  if [[ "$ENABLE_LTO" == 1 ]]; then
    probe_flag c -flto && probe_flag c++ -flto || die "Requested LTO compiler/linker probe failed"
    HARDEN_CC_FLAGS+=" -flto"; HARDEN_LD_FLAGS+=" -flto"
  fi
  LIB_CC_FLAGS="$HARDEN_CC_FLAGS -fPIC"
  export HARDEN_CC_FLAGS HARDEN_LD_FLAGS LIB_CC_FLAGS
  printf 'CC=%s\nCXX=%s\nCFLAGS=%s\nLDFLAGS=%s\n' "$CC" "$CXX" "$LIB_CC_FLAGS" "$HARDEN_LD_FLAGS" |
    tee "$CI_DIR/hardening-flags.txt"
}
check_build_profile() {
  local key digest candidate existing
  if [[ ! -f "$WORKDIR/build-profile.sha256" ]]; then
    existing="$(python3 - "$WORKDIR" <<'PY'
import os
from pathlib import Path
import subprocess
import sys
magic = (b"\x7fELF", b"!<arch>\n", b"!<thin>\n", b"BC\xc0\xde", b"\xde\xc0\x17\x0b")

def pristine_source_fixture(path):
    # Pinned repositories can ship ELF test inputs (for example BoringSSL's
    # ar tests). Only byte identity with HEAD, not mere index membership,
    # distinguishes those from a stale or modified native build artifact.
    try:
        committed = subprocess.run(
            ["git", "-C", str(path.parent), "rev-parse", "--verify", "HEAD:./" + path.name],
            text=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False,
        )
        current = subprocess.run(
            ["git", "-C", str(path.parent), "hash-object", "--no-filters", "--", str(path)],
            text=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False,
        )
    except OSError:
        return False
    return committed.returncode == current.returncode == 0 and committed.stdout == current.stdout

for directory, children, files in os.walk(sys.argv[1]):
    children[:] = [child for child in children if child != ".git"]
    for name in files:
        if not (name.endswith((".o", ".a", ".so")) or ".so." in name or name == "nginx"):
            continue
        path = Path(directory) / name
        if not path.is_file():
            continue
        with path.open("rb") as stream:
            if stream.read(8).startswith(magic):
                if pristine_source_fixture(path):
                    continue
                print(path)
                raise SystemExit(0)
PY
)"
    [[ -z "$existing" ]] || die "Unstamped native artifacts exist ($existing); use a fresh WORKDIR"
  fi
  candidate="$(mktemp "$WORKDIR/profile.XXXXXX")"
  {
    for key in PREFIX OPENSSL_PREFIX LUAJIT_PREFIX MODSECURITY_PREFIX APPSEC_PREFIX \
      CC CXX HARDEN_CC_FLAGS HARDEN_LD_FLAGS RUST_TOOLCHAIN NGINX_USER NGINX_GROUP \
      ENABLE_FIPS ENABLE_HTTP3 ENABLE_BROTLI ENABLE_ZSTD ENABLE_GEOIP2 ENABLE_ACME \
      ENABLE_HTTP_LUA ENABLE_MODSECURITY ENABLE_OPENAPPSEC ENABLE_VTS ENABLE_STS \
      ENABLE_OPENRESTY_PATCHES ENABLE_TLS_DYN_SIZE TLS_DYN_PATCH; do
      printf '%s=%s\n' "$key" "${!key}"
    done
    "$CC" --version
    "$CXX" --version
    sha256sum "$DEPS_LOCK_FILE" "$SCRIPT_DIR/build-nginx.sh" \
      "$SCRIPT_DIR/lib/native-config.sh" "$SCRIPT_DIR/build-openappsec-native.sh"
    if [[ "$ENABLE_OPENRESTY_PATCHES" == 1 ]]; then
      sha256sum "$PATCHES_CONF_FILE" "$PATCH_ORDER_FILE" "$SCRIPT_DIR/order-nginx-patches.py" \
        "$REPO_ROOT/deps/nginx-patch-overrides.json"
    fi
  } > "$candidate"
  digest="$(sha256sum "$candidate")"; digest="${digest%% *}"
  if [[ -f "$WORKDIR/build-profile.sha256" && "$(cat "$WORKDIR/build-profile.sha256")" != "$digest" ]]; then
    rm -f "$candidate"
    die "Build inputs/flags changed; use a fresh WORKDIR so cached objects cannot bypass new hardening"
  fi
  mv "$candidate" "$CI_DIR/build-profile.txt"
  printf '%s\n' "$digest" > "$WORKDIR/build-profile.sha256"
}
build_environment() {
  export CPPFLAGS=
  unset CARGO_ENCODED_RUSTFLAGS
  export LUAJIT_LIB="$LUAJIT_PREFIX/lib" LUAJIT_INC="$LUAJIT_PREFIX/include/luajit-2.1"
  export LIB_MODSECURITY="$MODSECURITY_PREFIX"
  export MODSECURITY_LIB="$MODSECURITY_PREFIX/lib" MODSECURITY_INC="$MODSECURITY_PREFIX/include"
  export OPENSSL_DIR="$OPENSSL_PREFIX" OPENSSL_LIB_DIR="$OPENSSL_PREFIX/lib"
  export OPENSSL_INCLUDE_DIR="$OPENSSL_PREFIX/include" OPENSSL_NO_VENDOR=1 OPENSSL_STATIC=0
  unset X86_64_UNKNOWN_LINUX_GNU_OPENSSL_DIR X86_64_UNKNOWN_LINUX_GNU_OPENSSL_LIB_DIR
  unset X86_64_UNKNOWN_LINUX_GNU_OPENSSL_INCLUDE_DIR X86_64_UNKNOWN_LINUX_GNU_OPENSSL_STATIC
  export PKG_CONFIG_PATH="$OPENSSL_PREFIX/lib/pkgconfig:$LUAJIT_PREFIX/lib/pkgconfig:$MODSECURITY_PREFIX/lib/pkgconfig"
  export CFLAGS="$LIB_CC_FLAGS" CXXFLAGS="$LIB_CC_FLAGS" LDFLAGS="$HARDEN_LD_FLAGS"
  export RUSTFLAGS="-C relocation-model=pic -C force-frame-pointers=yes -C overflow-checks=yes"
  export NGX_RUSTC_OPT=--locked
  export CARGO_PROFILE_RELEASE_OPT_LEVEL=2 CARGO_PROFILE_RELEASE_INCREMENTAL=false
}

step_deps() {
  # shellcheck source=/etc/os-release
  source /etc/os-release
  [[ "$ID" == ubuntu && "$VERSION_ID" == 26.04 && "$(uname -m)" == x86_64 ]] ||
    die "The package installer supports Ubuntu 26.04 x86-64"
  as_root apt-get update
  as_root apt-get install -y --no-install-recommends \
    build-essential clang lld libclang-dev cmake ninja-build git ca-certificates \
    curl python3 perl pkgconf autoconf automake libtool libtool-bin patch \
    binutils file rustc cargo zlib1g-dev libpcre2-dev libbrotli-dev libzstd-dev \
    libmaxminddb-dev libyajl-dev libxml2-dev libcurl4-openssl-dev liblmdb-dev
}
step_rust() {
  [[ "$ENABLE_ACME" == 1 ]] || return 0
  if [[ "$RUST_TOOLCHAIN" != system ]]; then
    [[ "$RUST_TOOLCHAIN" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] ||
      die "RUST_TOOLCHAIN must be system or an installed exact version"
    command -v rustup >/dev/null || die "Install the selected Rust toolchain separately"
    rustup run "$RUST_TOOLCHAIN" rustc --version >/dev/null || die "Requested Rust toolchain is not installed"
    export RUSTUP_TOOLCHAIN="$RUST_TOOLCHAIN"
    export NGX_CARGO="$(rustup which --toolchain "$RUST_TOOLCHAIN" cargo)"
    export RUSTC="$(rustup which --toolchain "$RUST_TOOLCHAIN" rustc)"
  else
    export NGX_CARGO=/usr/bin/cargo RUSTC=/usr/bin/rustc
  fi
  [[ -x "$NGX_CARGO" && -x "$RUSTC" ]] || die "Selected cargo/rustc required for nginx-acme"
  { "$RUSTC" --version; "$NGX_CARGO" --version; } > "$CI_DIR/rust-toolchain.txt"
}
step_clone() {
  clone_pinned nginx "$WORKDIR/nginx"
  mkdir -p "$WORKDIR/nginx/objs/lib"
  local lib="$WORKDIR/nginx/objs/lib" module
  clone_pinned openssl "$WORKDIR/deps-src/openssl"
  clone_pinned pcre2 "$lib/pcre"
  clone_pinned headers-more-nginx-module "$lib/headers-more-nginx-module"
  if [[ "$ENABLE_HTTP_LUA" == 1 ]]; then
    clone_pinned luajit2 "$WORKDIR/deps-src/luajit2"
    for module in ngx_devel_kit lua-nginx-module lua-resty-core lua-resty-lrucache lua-cjson lua-resty-string; do
      clone_pinned "$module" "$lib/$module"
    done
  fi
  if [[ "$ENABLE_MODSECURITY" == 1 ]]; then
    clone_pinned ModSecurity "$WORKDIR/deps-src/ModSecurity"
    clone_pinned ModSecurity-nginx "$lib/ModSecurity-nginx"
  fi
  [[ "$ENABLE_BROTLI" == 0 ]] || clone_pinned ngx_brotli "$lib/ngx_brotli"
  [[ "$ENABLE_ZSTD" == 0 ]] || clone_pinned zstd-nginx-module "$lib/zstd-nginx-module"
  [[ "$ENABLE_GEOIP2" == 0 ]] || clone_pinned ngx_http_geoip2_module "$lib/ngx_http_geoip2_module"
  [[ "$ENABLE_ACME" == 0 ]] || clone_pinned nginx-acme "$lib/nginx-acme"
  [[ "$ENABLE_VTS" == 0 ]] || clone_pinned nginx-module-vts "$lib/nginx-module-vts"
  if [[ "$ENABLE_STS" == 1 ]]; then
    clone_pinned nginx-module-sts "$lib/nginx-module-sts"
    clone_pinned nginx-module-stream-sts "$lib/nginx-module-stream-sts"
  fi
  [[ "$ENABLE_OPENAPPSEC" == 0 ]] || clone_pinned openappsec-attachment "$WORKDIR/openappsec-attachment"
  [[ "$ENABLE_OPENRESTY_PATCHES" == 0 ]] || clone_pinned openresty "$WORKDIR/deps-src/openresty"
  [[ "$ENABLE_TLS_DYN_SIZE" == 0 ]] || clone_pinned ngx_http_tls_dyn_size "$WORKDIR/ngx_http_tls_dyn_size"
  local archive="$WORKDIR/deps-src/zlib-1.3.2.tar.gz"
  mkdir -p "$WORKDIR/deps-src"
  if [[ ! -f "$archive" ]]; then
    curl --fail --location --proto '=https' --proto-redir '=https' --retry 3 \
      https://github.com/madler/zlib/releases/download/v1.3.2/zlib-1.3.2.tar.gz -o "$archive"
  fi
  printf '%s  %s\n' bb329a0a2cd0274d05519d61c667c062e06990d72e125ee2dfa8de64f0119d16 "$archive" | sha256sum -c -
  if [[ ! -d "$lib/zlib" ]]; then
    mkdir "$lib/zlib"
    tar --extract --gzip --file="$archive" --directory="$lib/zlib" --strip-components=1 --no-same-owner --no-same-permissions
  fi
}
step_luajit() (
  [[ "$ENABLE_HTTP_LUA" == 1 ]] || exit 0
  cd "$WORKDIR/deps-src/luajit2"
  local stage
  stage="$(new_stage luajit)"
  make clean PREFIX="$LUAJIT_PREFIX" CC="$CC" HOST_CC="$CC"
  # LuaJIT removes FORTIFY in its own Makefile; preserve and document that exception.
  make -j"$JOBS" PREFIX="$LUAJIT_PREFIX" CC="$CC" HOST_CC="$CC" \
    CFLAGS="$LIB_CC_FLAGS" LDFLAGS="$HARDEN_LD_FLAGS -Wl,-rpath,$LUAJIT_PREFIX/lib" TARGET_LDFLAGS=-pie \
    2>&1 | tee "$CI_DIR/luajit-build.log"
  make install PREFIX="$LUAJIT_PREFIX" DESTDIR="$stage"
  install_stage "$stage"
)
step_openssl() (
  cd "$WORKDIR/deps-src/openssl"
  local stage
  [[ ! -L "$OPENSSL_PREFIX/ssl/openssl.cnf" ]] || die "OpenSSL policy must not be a symlink"
  if [[ -f "$OPENSSL_PREFIX/ssl/openssl.cnf" ]] &&
     ! grep -q '^# Managed by build-nginx.sh; private OpenSSL only.$' "$OPENSSL_PREFIX/ssl/openssl.cnf"; then
    die "Review existing $OPENSSL_PREFIX/ssl/openssl.cnf before replacing its policy"
  fi
  [[ ! -f Makefile ]] || make clean
  stage="$(new_stage openssl)"
  local -a options=(linux-x86_64 shared threads enable-pie no-ktls no-comp
    no-ssl3 no-tls1 no-tls1_1 no-weak-ssl-ciphers no-legacy no-engine
    "--prefix=$OPENSSL_PREFIX" "--openssldir=$OPENSSL_PREFIX/ssl" --libdir=lib)
  [[ "$ENABLE_FIPS" == 0 ]] || options+=(enable-fips)
  # Feature options only on CLI; raw flags there can suppress environment flags.
  env CC="$CC" CXX="$CXX" CFLAGS="$LIB_CC_FLAGS" CXXFLAGS="$LIB_CC_FLAGS" \
    LDFLAGS="$HARDEN_LD_FLAGS -Wl,-rpath,$OPENSSL_PREFIX/lib" \
    ./Configure "${options[@]}" 2>&1 | tee "$CI_DIR/openssl-configure.log"
  make -j"$JOBS" 2>&1 | tee "$CI_DIR/openssl-build.log"
  env OPENSSL_CONF=/dev/null make test 2>&1 | tee "$CI_DIR/openssl-tests.log"
  make DESTDIR="$stage" install_sw install_ssldirs
  [[ "$ENABLE_FIPS" == 0 ]] || make DESTDIR="$stage" install_fips
  rm -f "$stage$OPENSSL_PREFIX/ssl/openssl.cnf"
  install_stage "$stage"
  if [[ "$ENABLE_FIPS" == 1 ]]; then
    # Bind MAC/self-tests to the final installed module, on this machine.
    # Never strip or modify fips.so after this step.
    env OPENSSL_CONF=/dev/null "$OPENSSL_PREFIX/bin/openssl" fipsinstall \
      -module "$OPENSSL_PREFIX/lib/ossl-modules/fips.so" -out "$stage/fipsmodule.cnf" -pedantic \
      2>&1 | tee "$CI_DIR/openssl-fipsinstall.log"
    as_root install -m 0644 -o root -g root "$stage/fipsmodule.cnf" "$OPENSSL_PREFIX/ssl/fipsmodule.cnf"
    cat > "$stage/openssl.cnf" <<EOF
# Managed by build-nginx.sh; private OpenSSL only.
config_diagnostics = 1
openssl_conf = openssl_init
.include $OPENSSL_PREFIX/ssl/fipsmodule.cnf
[openssl_init]
providers = provider_sect
alg_section = algorithm_sect
[provider_sect]
fips = fips_sect
base = base_sect
[base_sect]
activate = 1
[algorithm_sect]
default_properties = fips=yes
EOF
  else
    cat > "$stage/openssl.cnf" <<'EOF'
# Managed by build-nginx.sh; private OpenSSL only.
config_diagnostics = 1
openssl_conf = openssl_init
[openssl_init]
providers = provider_sect
[provider_sect]
default = default_sect
[default_sect]
activate = 1
EOF
  fi
  if [[ -f "$OPENSSL_PREFIX/ssl/openssl.cnf" ]] &&
     ! grep -q '^# Managed by build-nginx.sh; private OpenSSL only.$' "$OPENSSL_PREFIX/ssl/openssl.cnf"; then
    die "Review existing $OPENSSL_PREFIX/ssl/openssl.cnf before replacing its policy"
  fi
  as_root install -m 0644 -o root -g root "$stage/openssl.cnf" "$OPENSSL_PREFIX/ssl/openssl.cnf"
  "$OPENSSL_PREFIX/bin/openssl" version -a > "$CI_DIR/openssl-version.txt"
)
step_modsecurity() (
  [[ "$ENABLE_MODSECURITY" == 1 ]] || exit 0
  cd "$WORKDIR/deps-src/ModSecurity"
  local stage
  stage="$(new_stage modsecurity)"
  [[ ! -f Makefile ]] || make distclean
  sh build.sh
  # ModSecurity Lua rules are independent of NGINX Lua/CrowdSec.
  env CC="$CC" CXX="$CXX" CFLAGS="$LIB_CC_FLAGS" CXXFLAGS="$LIB_CC_FLAGS" \
    LDFLAGS="$HARDEN_LD_FLAGS -Wl,-rpath,$MODSECURITY_PREFIX/lib" \
    ./configure "--prefix=$MODSECURITY_PREFIX" --disable-static --disable-debug-logs \
      --with-pcre2 --with-lmdb --with-libxml --without-lua --with-curl=/usr/bin/curl-config --with-yajl \
      2>&1 | tee "$CI_DIR/modsecurity-configure.log"
  make -j"$JOBS" 2>&1 | tee "$CI_DIR/modsecurity-build.log"
  make DESTDIR="$stage" install
  install_stage "$stage"
)
prepare_patch() {
  local file="$1"
  [[ -f "$file" ]] || die "Requested patch is missing: $file"
  # Preserve pinned originals. A final LF makes upstream's truncated final
  # context line parseable; --recount below handles inaccurate hunk counts.
  # Neither operation relaxes context or ignores whitespace mismatches.
  python3 - "$file" "$CI_DIR/normalized-patches" "$REPO_ROOT" "$DEPS_LOCK_FILE" <<'PY'
from pathlib import Path
import hashlib
import json
import sys
source, directory = Path(sys.argv[1]), Path(sys.argv[2])
root, lock = Path(sys.argv[3]), Path(sys.argv[4])
data = source.read_bytes()
if not data or b"\0" in data:
    raise SystemExit("Expected a nonempty text patch: " + str(source))
manifest = root / "deps/nginx-patch-overrides.json"
if manifest.is_file():
    overrides = json.loads(manifest.read_text())
    entry = overrides["patches"].get(source.name)
    if entry is not None:
        pins = {}
        for line in lock.read_text().splitlines():
            if line.startswith("git\t"):
                fields = line.split("\t")
                pins[fields[1]] = fields[4]
        if any(pins.get(name) != overrides[name + "_commit"] for name in ("nginx", "openresty")):
            raise SystemExit("Patch override needs review for changed dependency pins: " + source.name)
        if hashlib.sha256(data).hexdigest() != entry["upstream_sha256"]:
            raise SystemExit("Patch override upstream digest mismatch: " + source.name)
        relative = Path(entry["replacement"])
        if relative.is_absolute() or ".." in relative.parts or relative.parts[:2] != ("patches", "nginx"):
            raise SystemExit("Patch override must name a repository-local NGINX patch")
        replacement = root / relative
        if replacement.is_symlink() or not replacement.resolve().is_relative_to(root.resolve()):
            raise SystemExit("Patch override escapes its repository: " + str(relative))
        data = replacement.read_bytes()
        if hashlib.sha256(data).hexdigest() != entry["replacement_sha256"]:
            raise SystemExit("Patch override replacement digest mismatch: " + str(relative))
        print("Geprüfte Patch-Kontextanpassung: " + str(relative), file=sys.stderr)
directory.mkdir(parents=True, exist_ok=True)
target = directory / source.name
target.write_bytes(data if data.endswith(b"\n") else data + b"\n")
print(target)
PY
}
apply_required_patch() {
  local file="$1" status=applied prepared
  prepared="$(prepare_patch "$file")"
  if git -C "$WORKDIR/nginx" apply --recount --reverse --check "$prepared" >/dev/null 2>&1; then
    status=already-in-source
    log "Patch changes already present; leaving source intact: $(basename "$file")"
  else
    log "Patch anwenden: $(basename "$file")"
    git -C "$WORKDIR/nginx" apply --recount --check "$prepared" ||
      die "Patch does not apply to this exact NGINX revision: $file"
    git -C "$WORKDIR/nginx" apply --recount "$prepared"
  fi
  printf '%s\t' "$status" >> "$CI_DIR/applied-patches.txt"
  sha256sum "$file" >> "$CI_DIR/applied-patches.txt"
  if ! cmp -s "$file" "$prepared"; then
    log "Vorbereitete Patchkopie protokolliert; gepinntes Original bleibt unverändert"
    printf 'prepared-copy\t' >> "$CI_DIR/applied-patches.txt"
    sha256sum "$prepared" >> "$CI_DIR/applied-patches.txt"
  fi
}
step_patches() {
  local version patch_dir key path pending ordered prepared
  local -A selected=()
  version="$(awk '/^#define NGINX_VERSION/ {gsub(/"/,"",$3);print $3}' "$WORKDIR/nginx/src/core/nginx.h")"
  [[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "Cannot determine NGINX version"
  : > "$CI_DIR/applied-patches.txt"
  if [[ "$ENABLE_OPENRESTY_PATCHES" == 1 ]]; then
    verify_checksum nginx-patches.conf "$PATCHES_CONF_FILE" "$PATCHES_CONF_SHA256_FILE"
    patch_dir="$WORKDIR/deps-src/openresty/patches/nginx/$version"
    [[ -d "$patch_dir" ]] || die "No exact OpenResty patch directory for NGINX $version"
    pending="$CI_DIR/patches-pending.txt"
    ordered="$CI_DIR/patches-order.txt"
    : > "$pending"
    while IFS= read -r key || [[ -n "$key" ]]; do
      [[ "$key" =~ ^[[:space:]]*(#|$) ]] && continue
      if [[ "$key" =~ ^([^#]*)[[:space:]]+# ]]; then key="${BASH_REMATCH[1]}"; fi
      key="${key#"${key%%[![:space:]]*}"}"
      key="${key%"${key##*[![:space:]]}"}"
      [[ "$key" =~ ^[A-Za-z0-9_.-]+$ ]] || die "Invalid patch key: $key"
      [[ ! -v "selected[$key]" ]] || die "Duplicate selected patch: $key"
      selected["$key"]=1
      path="$patch_dir/nginx-$version-$key.patch"
      prepared="$(prepare_patch "$path")"
      if git -C "$WORKDIR/nginx" apply --recount --reverse --check "$prepared" >/dev/null 2>&1; then
        apply_required_patch "$path"
      else
        printf '%s\n' "$key" >> "$pending"
      fi
    done < "$PATCHES_CONF_FILE"
    if ! python3 "$SCRIPT_DIR/order-nginx-patches.py" \
      --config "$pending" --recipe "$WORKDIR/deps-src/openresty/util/mirror-tarballs" \
      --version "$version" --extra-order "$PATCH_ORDER_FILE" > "$ordered"; then
      die "Selected patches have no verified order for this pinned OpenResty recipe"
    fi
    log "Verwende die Reihenfolge des gepinnten OpenResty-Rezepts mit geprüften Zusatzregeln"
    while IFS= read -r key; do
      path="$patch_dir/nginx-$version-$key.patch"
      apply_required_patch "$path"
    done < "$ordered"
  fi
  if [[ "$ENABLE_TLS_DYN_SIZE" == 1 ]]; then
    [[ -n "$TLS_DYN_PATCH" && "$TLS_DYN_PATCH" =~ ^[A-Za-z0-9_.+-]+\.patch$ ]] ||
      die "Specify the exact reviewed TLS_DYN_PATCH filename"
    apply_required_patch "$WORKDIR/ngx_http_tls_dyn_size/$TLS_DYN_PATCH"
  fi
  git -C "$WORKDIR/nginx" diff --binary > "$CI_DIR/nginx-source.patch"
}

step_configure() (
  cd "$WORKDIR/nginx"
  step_rust; build_environment
  local cc_flags="$LIB_CC_FLAGS -Wno-deprecated-declarations -I$OPENSSL_PREFIX/include"
  local ld_flags="$HARDEN_LD_FLAGS -L$OPENSSL_PREFIX/lib -Wl,-rpath,$OPENSSL_PREFIX/lib"
  local -a args=(
    "--prefix=$PREFIX" "--sbin-path=$NGINX_BIN" "--modules-path=$PREFIX/modules"
    "--conf-path=$PREFIX/conf/nginx.conf" "--pid-path=$PREFIX/run/nginx.pid"
    "--error-log-path=$PREFIX/logs/error.log" "--http-log-path=$PREFIX/logs/access.log"
    "--http-client-body-temp-path=$PREFIX/temp/client_body"
    "--http-proxy-temp-path=$PREFIX/temp/proxy" "--http-fastcgi-temp-path=$PREFIX/temp/fastcgi"
    "--http-uwsgi-temp-path=$PREFIX/temp/uwsgi" "--http-scgi-temp-path=$PREFIX/temp/scgi"
    "--user=$NGINX_USER" "--group=$NGINX_GROUP" "--with-cc=$CC"
    --with-compat --with-threads --with-file-aio
    --with-http_ssl_module --with-http_v2_module --with-http_realip_module
    --with-http_auth_request_module --with-http_stub_status_module --with-http_gzip_static_module
    --with-stream --with-stream_ssl_module --with-stream_ssl_preread_module --with-stream_realip_module
    --without-http_ssi_module --without-http_autoindex_module --without-http_memcached_module
    --with-pcre=objs/lib/pcre --with-pcre-jit "--with-pcre-opt=$LIB_CC_FLAGS"
    --with-zlib=objs/lib/zlib "--with-zlib-opt=$LIB_CC_FLAGS"
    --add-module=objs/lib/headers-more-nginx-module)
  [[ "$ENABLE_HTTP3" == 0 ]] || args+=(--with-http_v3_module)
  if [[ "$ENABLE_HTTP_LUA" == 1 ]]; then
    ld_flags+=" -L$LUAJIT_PREFIX/lib -Wl,-rpath,$LUAJIT_PREFIX/lib"
    args+=(--add-module=objs/lib/ngx_devel_kit --add-module=objs/lib/lua-nginx-module)
  fi
  if [[ "$ENABLE_MODSECURITY" == 1 ]]; then
    ld_flags+=" -L$MODSECURITY_PREFIX/lib -Wl,-rpath,$MODSECURITY_PREFIX/lib"
    args+=(--add-module=objs/lib/ModSecurity-nginx)
  fi
  [[ "$ENABLE_BROTLI" == 0 ]] || args+=(--add-module=objs/lib/ngx_brotli)
  [[ "$ENABLE_ZSTD" == 0 ]] || args+=(--add-module=objs/lib/zstd-nginx-module)
  [[ "$ENABLE_GEOIP2" == 0 ]] || args+=(--add-module=objs/lib/ngx_http_geoip2_module)
  [[ "$ENABLE_ACME" == 0 ]] || args+=(--add-module=objs/lib/nginx-acme)
  [[ "$ENABLE_VTS" == 0 ]] || args+=(--add-module=objs/lib/nginx-module-vts)
  if [[ "$ENABLE_STS" == 1 ]]; then
    args+=(--add-module=objs/lib/nginx-module-stream-sts --add-module=objs/lib/nginx-module-sts)
  fi
  # cpp_test unconditionally includes mail headers. Neither module belongs here.
  # PIE is executable-only; no global -z defs for host-loaded modules.
  args+=("--with-cc-opt=$cc_flags" "--with-ld-opt=$ld_flags")
  ./auto/configure "${args[@]}" 2>&1 | tee "$CI_DIR/nginx-configure.log"
  python3 - <<'PY'
from pathlib import Path
import re
p = Path("objs/Makefile")
text = p.read_text()
pattern = r"(?m)^(\t\$\(LINK\) )(?=[^\n]*\bobjs/nginx(?:\s|$))"
text, count = re.subn(pattern, r"\1-pie ", text)
if count != 1:
    raise SystemExit("Cannot identify NGINX executable link rule; refuse unverified PIE build")
p.write_text(text)
PY
  cp objs/Makefile "$CI_DIR/nginx-Makefile.txt"
)
step_build() (
  cd "$WORKDIR/nginx"
  step_rust; build_environment
  make -j"$JOBS" V=1 2>&1 | tee "$CI_DIR/nginx-build.log"
)
step_install() (
  cd "$WORKDIR/nginx"
  # install depends on the ACME Cargo target too. A separately invoked install
  # must retain the selected compiler instead of falling back to PATH/rustup.
  step_rust; build_environment
  local stage directory
  stage="$(new_stage nginx)"
  make DESTDIR="$stage" install 2>&1 | tee "$CI_DIR/nginx-install.log"
  install_stage "$stage"
  as_root install -d -m 0755 -o root -g root "$PREFIX/run" "$PREFIX/logs"
  for directory in client_body proxy fastcgi uwsgi scgi; do
    as_root install -d -m 0750 -o "$NGINX_USER" -g "$NGINX_GROUP" "$PREFIX/temp/$directory"
  done
)
step_lua() (
  [[ "$ENABLE_HTTP_LUA" == 1 ]] || exit 0
  local lib="$WORKDIR/nginx/objs/lib" stage
  stage="$(new_stage lua)"
  mkdir -p "$stage$PREFIX/lualib"
  cp -a "$lib/lua-resty-core/lib/." "$stage$PREFIX/lualib/"
  cp -a "$lib/lua-resty-lrucache/lib/." "$stage$PREFIX/lualib/"
  cp -a "$lib/lua-resty-string/lib/." "$stage$PREFIX/lualib/"
  cd "$lib/lua-cjson"
  make clean
  make -j"$JOBS" CC="$CC" CFLAGS="$LIB_CC_FLAGS" LDFLAGS="$HARDEN_LD_FLAGS" \
    LUA_INCLUDE_DIR="$LUAJIT_PREFIX/include/luajit-2.1" 2>&1 | tee "$CI_DIR/lua-cjson-build.log"
  make DESTDIR="$stage" LUA_CMODULE_DIR="$PREFIX/lualib" install
  install_stage "$stage"
)
step_manifest() {
  local path
  {
    printf 'Build UTC: '; date -u +%FT%TZ
    printf 'Repository revision: '; git -C "$REPO_ROOT" rev-parse HEAD
    "$CC" --version; "$CXX" --version
    [[ ! -x "$NGINX_BIN" ]] || "$NGINX_BIN" -V 2>&1
    printf '\nPinned metadata:\n'; sha256sum "$DEPS_LOCK_FILE"
    [[ ! -f "$CI_DIR/applied-patches.txt" ]] || cat "$CI_DIR/applied-patches.txt"
    printf '\nSources (HEAD and working-tree diff digest):\n'
    while IFS= read -r -d '' path; do
      path="${path%/.git}"
      printf '%s ' "$path"; git -C "$path" rev-parse HEAD
      git -C "$path" diff --binary | sha256sum
      git -C "$path" submodule status --recursive
    done < <(find "$WORKDIR" -type d -name .git -print0)
  } > "$CI_DIR/build-manifest.txt"
  dpkg-query -W -f='${Package}\t${Version}\n' > "$CI_DIR/installed-packages.txt"
  find "$PREFIX" -type f \( -name nginx -o -name '*.so*' -o -name openssl \) -exec sha256sum {} + > "$CI_DIR/artifact-sha256.txt"
}
step_verify() {
  env PREFIX="$PREFIX" NGINX_BIN="$NGINX_BIN" OPENSSL_PREFIX="$OPENSSL_PREFIX" \
    OPENSSL_LIBDIR="$OPENSSL_PREFIX/lib" LUAJIT_PREFIX="$LUAJIT_PREFIX" \
    MODSECURITY_PREFIX="$MODSECURITY_PREFIX" APPSEC_PREFIX="$APPSEC_PREFIX" \
    ENABLE_FIPS="$ENABLE_FIPS" ENABLE_HTTP_LUA="$ENABLE_HTTP_LUA" \
    ENABLE_MODSECURITY="$ENABLE_MODSECURITY" ENABLE_OPENAPPSEC="$ENABLE_OPENAPPSEC" CI_DIR="$CI_DIR" \
    bash "$SCRIPT_DIR/verify-nginx-build.sh"
}
usage() {
  cat <<'EOF'
Usage: build-nginx.sh [--config FILE] [--interactive] COMMAND
Commands: deps clone rust luajit openssl modsecurity patches configure build install
          lua openappsec verify manifest all
deps installs Ubuntu 26.04 build packages. all builds, stages, installs and verifies;
it never starts/reloads NGINX or configures external WAF agents.
Use an unprivileged build account with sudo for installation. Configuration files
contain literal KEY=value settings; examples/native-nginx.conf lists the defaults.
EOF
}
main() {
  local config="" interactive=0 command="" arg path
  while (( $# )); do
    arg="$1"; shift
    case "$arg" in
      --config) (( $# )) || die "--config needs a filename"; config="$1"; shift ;;
      --interactive) interactive=1 ;;
      --help|-h) usage; return ;;
      --*) die "Unknown option: $arg" ;;
      *) [[ -z "$command" ]] || die "Choose one command"; command="$arg" ;;
    esac
  done
  [[ -z "$config" ]] || load_native_config "$config" || die "Invalid configuration"
  setup_defaults
  if (( interactive )); then interactive_settings; setup_defaults; fi
  validate_settings
  trap 'build_error $? "$LINENO"' ERR
  command="${command:-all}"
  if [[ "$command" == deps ]]; then run_step Betriebssystempakete step_deps; return; fi
  (( EUID != 0 )) || die "Run upstream builds as an ordinary user, not with sudo"
  [[ "$(uname -m)" == x86_64 ]] || die "This compiler profile targets x86-64"
  mkdir -p "$WORKDIR" "$CI_DIR"
  for path in "$PREFIX" "$OPENSSL_PREFIX" "$LUAJIT_PREFIX" "$MODSECURITY_PREFIX" "$APPSEC_PREFIX"; do
    assert_root_owned_path "$path"
  done
  ensure_deps_lock
  log "Kommando=$command | Build=$WORKDIR | Installation=$PREFIX"
  log "FIPS=$ENABLE_FIPS HTTP3=$ENABLE_HTTP3 Lua=$ENABLE_HTTP_LUA ModSecurity=$ENABLE_MODSECURITY open-appsec=$ENABLE_OPENAPPSEC OpenResty-Patches=$ENABLE_OPENRESTY_PATCHES"
  case "$command" in
    clone|openresty-patches|modules-deps) run_step Quellen step_clone ;;
    patches) run_step Patchprüfung step_patches ;;
    rust) run_step Rust-Toolchain step_rust ;;
    manifest|write-repo-versions) run_step Buildmanifest step_manifest ;;
    *)
      setup_hardening_flags; check_build_profile; build_environment
      # shellcheck source=build-openappsec-native.sh
      source "$SCRIPT_DIR/build-openappsec-native.sh"
      case "$command" in
        luajit) run_step LuaJIT step_luajit ;;
        openssl) run_step OpenSSL-und-FIPS step_openssl ;;
        modsecurity) run_step ModSecurity step_modsecurity ;;
        configure) run_step NGINX-Konfiguration step_configure ;;
        build|build-nginx) run_step NGINX-Kompilierung step_build ;;
        install|install-nginx) run_step NGINX-Installation step_install ;;
        lua|install-lua-resty) run_step Lua-Module step_lua ;;
        openappsec) if [[ "$ENABLE_OPENAPPSEC" == 1 ]]; then run_step open-appsec step_openappsec; fi ;;
        verify) run_step Artefakt-und-FIPS-Prüfung step_verify ;;
        all)
          run_step Rust-Toolchain step_rust
          run_step Quellen step_clone
          run_step Patchprüfung step_patches
          run_step LuaJIT step_luajit
          run_step OpenSSL-und-FIPS step_openssl
          run_step ModSecurity step_modsecurity
          run_step NGINX-Konfiguration step_configure
          run_step NGINX-Kompilierung step_build
          run_step NGINX-Installation step_install
          run_step Lua-Module step_lua
          if [[ "$ENABLE_OPENAPPSEC" == 1 ]]; then run_step open-appsec step_openappsec; fi
          run_step Buildmanifest step_manifest
          run_step Artefakt-und-FIPS-Prüfung step_verify
          ;;
        *) usage; die "Unknown command: $command" ;;
      esac
      ;;
  esac
  log "Completed: $command"
}
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then main "$@"; fi
