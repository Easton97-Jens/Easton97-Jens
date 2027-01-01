#!/usr/bin/env bash
# Native Ubuntu 26.04/x86-64. Upstream builds run unprivileged.
set -Eeuo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck source=lib/native-config.sh
source "$SCRIPT_DIR/lib/native-config.sh"
# shellcheck source=lib/build-flags.sh
source "$SCRIPT_DIR/lib/build-flags.sh"
# shellcheck source=lib/build-toolchains.sh
source "$SCRIPT_DIR/lib/build-toolchains.sh"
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
  CURL_PREFIX="$PREFIX/curl"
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
  CC="${CC:-clang}"; CXX="${CXX:-clang++}"; JOBS="${JOBS:-}"
  CPU_LIMIT="${CPU_LIMIT:-0}"
  NGINX_USER="${NGINX_USER:-www-data}"; NGINX_GROUP="${NGINX_GROUP:-www-data}"
  RUST_TOOLCHAIN="${RUST_TOOLCHAIN:-system}"
  INSTALL_CRS="${INSTALL_CRS:-0}"
  INSTALL_CROWDSEC="${INSTALL_CROWDSEC:-0}"
  local key
  for key in FIPS HTTP3 BROTLI ZSTD GEOIP2 ACME HTTP_LUA MODSECURITY OPENAPPSEC CET; do
    key="ENABLE_$key"; printf -v "$key" '%s' "${!key:-1}"
  done
  for key in VTS STS LTO OPENRESTY_PATCHES TLS_DYN_SIZE; do
    key="ENABLE_$key"; printf -v "$key" '%s' "${!key:-0}"
  done
  TLS_DYN_PATCH="${TLS_DYN_PATCH:-nginx__dynamic_tls_records_1.31.11+.patch}"
  NGINX_BIN="$PREFIX/sbin/nginx"
  export WORKDIR PREFIX CI_DIR CC CXX JOBS CPU_LIMIT OPENSSL_PREFIX CURL_PREFIX LUAJIT_PREFIX
  export MODSECURITY_PREFIX APPSEC_PREFIX NGINX_BIN ENABLE_FIPS
}


# All native-build feature decisions are derived from .deps/build-flags.conf.
apply_central_nginx_flags() {
  local feature mapping module
  for feature in "${NGINX_FEATURE_SWITCH_NAMES[@]}"; do
    if build_flags_selected NGINX_FEATURE_SWITCHES "$feature"; then
      printf -v "$feature" '%s' 1
    else
      printf -v "$feature" '%s' 0
    fi
  done
  if build_flags_selected NGINX_BASE_OPTIONS --with-http_v3_module; then
    ENABLE_HTTP3=1
  else
    ENABLE_HTTP3=0
  fi
  for mapping in ngx_brotli:BROTLI zstd-nginx-module:ZSTD \
    ngx_http_geoip2_module:GEOIP2 nginx-acme:ACME lua-nginx-module:HTTP_LUA \
    ModSecurity-nginx:MODSECURITY nginx-module-vts:VTS; do
    IFS=: read -r module feature <<< "$mapping"
    if build_flags_selected NGINX_MODULE_OPTIONS "--add-module=objs/lib/$module"; then
      printf -v "ENABLE_$feature" '%s' 1
    else
      printf -v "ENABLE_$feature" '%s' 0
    fi
  done
  ENABLE_STS=0
  if build_flags_selected NGINX_MODULE_OPTIONS --add-module=objs/lib/nginx-module-sts ||
     build_flags_selected NGINX_MODULE_OPTIONS --add-module=objs/lib/nginx-module-stream-sts; then
    ENABLE_STS=1
  fi
  # Only CI may force both pinned patch profiles for matrix coverage.
  case "${NGINX_BUILD_PROFILE:-}" in
    "") ;;
    native) ENABLE_OPENRESTY_PATCHES=0 ;;
    openresty) ENABLE_OPENRESTY_PATCHES=1 ;;
    *) die "NGINX_BUILD_PROFILE must be native or openresty" ;;
  esac
  export ENABLE_FIPS ENABLE_HTTP3 ENABLE_BROTLI ENABLE_ZSTD ENABLE_GEOIP2
  export ENABLE_ACME ENABLE_HTTP_LUA ENABLE_MODSECURITY ENABLE_OPENAPPSEC
  export ENABLE_CET ENABLE_LTO ENABLE_OPENRESTY_PATCHES ENABLE_TLS_DYN_SIZE
  export ENABLE_VTS ENABLE_STS
}

nginx_requested_module() {
  local module="$1"
  build_flags_selected NGINX_MODULE_OPTIONS "--add-module=objs/lib/$module"
}

# Replace only registered literal placeholders (never eval user settings).
render_nginx_option() {
  local option="$1" cc_flags="$2" ld_flags="$3"
  option="${option//@PREFIX@/$PREFIX}"
  option="${option//@NGINX_USER@/$NGINX_USER}"
  option="${option//@NGINX_GROUP@/$NGINX_GROUP}"
  option="${option//@CC@/$CC}"
  option="${option//@LIB_CC_FLAGS@/$LIB_CC_FLAGS}"
  option="${option//@NGINX_CC_FLAGS@/$cc_flags}"
  option="${option//@NGINX_LD_FLAGS@/$ld_flags}"
  [[ "$option" != *"@"* ]] || die "Unknown NGINX placeholder in $option"
  printf '%s\n' "$option"
}

validate_settings() {
  local key value other
  for key in PREFIX OPENSSL_PREFIX CURL_PREFIX LUAJIT_PREFIX MODSECURITY_PREFIX APPSEC_PREFIX WORKDIR CI_DIR; do
    value="${!key}"
    [[ "$value" =~ ^/[a-zA-Z0-9_./+-]+$ && "$value" != / ]] ||
      die "$key must be an absolute path without spaces or shell metacharacters"
    [[ "$(realpath -m -- "$value")" == "$value" ]] ||
      die "$key must be canonical (no symlinks, '..' or trailing slash)"
  done
  for key in FIPS HTTP3 BROTLI ZSTD GEOIP2 ACME HTTP_LUA MODSECURITY OPENAPPSEC CET VTS STS LTO OPENRESTY_PATCHES TLS_DYN_SIZE; do
    key="ENABLE_$key"; [[ "${!key}" =~ ^[01]$ ]] || die "$key must be 0 or 1"
  done
  [[ "$INSTALL_CRS" =~ ^[01]$ ]] || die "INSTALL_CRS must be 0 or 1"
  if [[ "$INSTALL_CRS" == 1 ]]; then
    [[ "$ENABLE_MODSECURITY" == 1 ]] || die "CRS requires the ModSecurity connector"
    local target
    for target in "$PREFIX/crs" "$PREFIX/conf/modsecurity"; do
      for key in OPENSSL_PREFIX CURL_PREFIX LUAJIT_PREFIX MODSECURITY_PREFIX APPSEC_PREFIX; do
        value="${!key}"
        [[ "$target/" != "$value/"* && "$value/" != "$target/"* ]] ||
          die "CRS configuration overlaps component prefix: $key"
      done
    done
  fi
  [[ "$INSTALL_CROWDSEC" =~ ^[01]$ ]] || die "INSTALL_CROWDSEC must be 0 or 1"
  if [[ "$INSTALL_CROWDSEC" == 1 ]]; then
    [[ "$ENABLE_HTTP_LUA" == 1 ]] || die "CrowdSec requires the NGINX HTTP Lua module"
    local crowdsec_target
    for crowdsec_target in "$PREFIX/crowdsec" "$PREFIX/conf/crowdsec"; do
      for key in OPENSSL_PREFIX CURL_PREFIX LUAJIT_PREFIX MODSECURITY_PREFIX APPSEC_PREFIX; do
        value="${!key}"
        [[ "$crowdsec_target/" != "$value/"* && "$value/" != "$crowdsec_target/"* ]] ||
          die "CrowdSec configuration overlaps component prefix: $key"
      done
    done
  fi
  [[ "$JOBS" =~ ^[1-9][0-9]*$ ]] || die "JOBS must be a positive integer"
  [[ "$NGINX_USER" =~ ^[a-z_][a-z0-9_-]*$ && "$NGINX_GROUP" =~ ^[a-z_][a-z0-9_-]*$ ]] ||
    die "Invalid NGINX_USER/NGINX_GROUP"
  for key in PREFIX OPENSSL_PREFIX CURL_PREFIX LUAJIT_PREFIX MODSECURITY_PREFIX APPSEC_PREFIX; do
    value="${!key}"
    case "$value" in
      /usr|/usr/local|/opt|/etc|/bin|/lib|/lib64|/sbin|/var|/home|/root)
        die "Use a dedicated $key, not $value" ;;
      *) : ;; # Other canonical dedicated prefixes continue through the checks below.
    esac
    [[ "$WORKDIR/" != "$value/"* && "$value/" != "$WORKDIR/"* ]] ||
      die "WORKDIR and installed code must be separate"
  done
  for key in OPENSSL_PREFIX CURL_PREFIX LUAJIT_PREFIX MODSECURITY_PREFIX APPSEC_PREFIX; do
    value="${!key}"
    [[ "$PREFIX/" != "$value/"* ]] || die "$key must not contain the NGINX prefix"
    for other in OPENSSL_PREFIX CURL_PREFIX LUAJIT_PREFIX MODSECURITY_PREFIX APPSEC_PREFIX; do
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
  local cpus_from_cli="$1" old_prefix="$PREFIX" old_workdir="$WORKDIR"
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
  native_ask CC "C-Compiler"; native_ask CXX "C++-Compiler"
  if [[ -z "$cpus_from_cli" ]]; then
    native_ask_integer CPU_LIMIT "Maximale logische CPUs (0 = alle verfügbaren)" \
      '^(0|[1-9][0-9]*)$' 'Bitte 0 oder eine positive ganze Zahl eingeben.' ||
      die "Cannot read the CPU limit"
  fi
}

apply_cpu_limit() {
  [[ "$CPU_LIMIT" =~ ^(0|[1-9][0-9]*)$ ]] || die "CPU_LIMIT must be 0 or a positive integer"
  [[ "$CPU_LIMIT" != 0 ]] || return 0
  command -v python3 >/dev/null || die "CPU_LIMIT requires Python 3"
  python3 -I -S - "$BASHPID" "$CPU_LIMIT" <<'PY' || die "Could not apply CPU_LIMIT=$CPU_LIMIT"
import os
import sys

try:
    pid, limit = map(int, sys.argv[1:])
    available = sorted(os.sched_getaffinity(pid))
    if limit > len(available):
        raise SystemExit(f"CPU_LIMIT={limit} exceeds the {len(available)} available logical CPUs")
    os.sched_setaffinity(pid, available[:limit])
    if len(os.sched_getaffinity(pid)) != limit:
        raise SystemExit("Available CPUs changed while applying the build CPU limit")
except (AttributeError, OSError, ValueError) as error:
    raise SystemExit(f"Cannot set build CPU affinity: {error}") from None
PY
}

setup_build_temp() {
  local private_tmp="$WORKDIR/tmp"
  if [[ -z "${TMPDIR:-}" ]]; then
    [[ ! -L "$private_tmp" ]] || die "Build temp directory must not be a symlink: $private_tmp"
    if [[ -e "$private_tmp" ]]; then
      [[ -d "$private_tmp" && -O "$private_tmp" ]] ||
        die "Build temp directory must belong to the build user: $private_tmp"
    fi
    install -d -m 0700 -- "$private_tmp"
    TMPDIR="$private_tmp"
  fi
  GOTMPDIR="${GOTMPDIR:-$TMPDIR}"
  export TMPDIR GOTMPDIR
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
    if ! git -C "$dest" diff --quiet || ! git -C "$dest" diff --cached --quiet; then
      die "$name contains source changes; use its individual build step or a fresh WORKDIR"
    fi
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
      if [[ "$uid" != 0 ]] || (( (8#$mode & 8#022) != 0 )); then
        die "Installed code needs root-owned, non-writable ancestors: $path"
      fi
    fi
    path="$(dirname "$path")"
  done
}
install_stage() {
  local stage="$1" prefix source_path relative target mode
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
        if [[ -L "$source_path/$relative" ]]; then
          as_root cp --remove-destination -P --no-preserve=ownership -- "$source_path/$relative" "$target"
        else
          [[ -f "$source_path/$relative" ]] || die "Unexpected staged file type: $relative"
          # Preserve intentional read/execute bits, not special bits or group/other writes.
          # GNU install applies the explicit mode even under a restrictive sudo umask.
          mode="$(stat -c %a -- "$source_path/$relative")"
          printf -v mode '%04o' "$((8#$mode & 0755))"
          as_root install -T -m "$mode" -o root -g root -- "$source_path/$relative" "$target"
        fi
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
  if ! command -v "$CC" >/dev/null || ! command -v "$CXX" >/dev/null; then
    die "Install the selected compiler first (deps command)"
  fi
  local flag
  HARDEN_CC_FLAGS="$BUILD_CC_OPT $NGINX_CC_EXTRA"
  for flag in -fstack-protector-strong -fstack-clash-protection -D_FORTIFY_SOURCE=3; do
    if ! probe_flag c "$flag" || ! probe_flag c++ "$flag"; then
      die "Compiler rejects required flag $flag"
    fi
  done
  # Validate every selected compiler flag against the actual C/C++ compiler.
  local -a selected_cc=()
  read -r -a selected_cc <<< "$HARDEN_CC_FLAGS"
  for flag in "${selected_cc[@]}"; do
    if ! probe_flag c "$flag" || ! probe_flag c++ "$flag"; then
      die "Unsupported selected compiler flag: $flag"
    fi
  done
  if [[ "$ENABLE_CET" == 1 ]]; then
    if ! probe_flag c -fcf-protection=full || ! probe_flag c++ -fcf-protection=full; then
      die "Compiler rejects requested CET flag"
    fi
    HARDEN_CC_FLAGS+=" -fcf-protection=full"
  fi
  HARDEN_LD_FLAGS="$BUILD_LD_OPT"
  local -a selected_ld=()
  read -r -a selected_ld <<< "$HARDEN_LD_FLAGS"
  for flag in "${selected_ld[@]}"; do
    if ! probe_flag c "$flag" || ! probe_flag c++ "$flag"; then
      die "Unsupported selected linker flag: $flag"
    fi
  done
  if [[ "$ENABLE_LTO" == 1 ]]; then
    if ! probe_flag c -flto || ! probe_flag c++ -flto; then
      die "Requested LTO compiler/linker probe failed"
    fi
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
    for key in PREFIX OPENSSL_PREFIX CURL_PREFIX LUAJIT_PREFIX MODSECURITY_PREFIX APPSEC_PREFIX \
      CC CXX HARDEN_CC_FLAGS HARDEN_LD_FLAGS RUST_TOOLCHAIN NGINX_USER NGINX_GROUP \
      ENABLE_FIPS ENABLE_HTTP3 ENABLE_BROTLI ENABLE_ZSTD ENABLE_GEOIP2 ENABLE_ACME \
      ENABLE_HTTP_LUA ENABLE_MODSECURITY ENABLE_OPENAPPSEC ENABLE_VTS ENABLE_STS \
      ENABLE_OPENRESTY_PATCHES ENABLE_TLS_DYN_SIZE TLS_DYN_PATCH; do
      printf '%s=%s\n' "$key" "${!key}"
    done
    "$CC" --version
    "$CXX" --version
    sha256sum "$DEPS_LOCK_FILE" "$SCRIPT_DIR/build-nginx.sh" \
      "$SCRIPT_DIR/lib/native-config.sh" "$SCRIPT_DIR/lib/build-flags.sh" \
      "$SCRIPT_DIR/lib/build-toolchains.sh" \
      "$SCRIPT_DIR/build-go-official.sh" "$SCRIPT_DIR/build-python-official.sh" \
      "$SCRIPT_DIR/audit-build-flags.py" "$SCRIPT_DIR/record-openssl-build-evidence.py" \
      "$REPO_ROOT/.deps/build-flags.conf" "$SCRIPT_DIR/build-openappsec-native.sh"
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
  export PKG_CONFIG_PATH="$OPENSSL_PREFIX/lib/pkgconfig:$CURL_PREFIX/lib/pkgconfig:$LUAJIT_PREFIX/lib/pkgconfig:$MODSECURITY_PREFIX/lib/pkgconfig"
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
  local -a toolchain_deps=()
  if [[ "$GO_MODE" == source && ( "$GO_BOOTSTRAP_ROOT" == none || "$GO_BOOTSTRAP_ROOT" == auto ) ]] &&
     ! command -v go >/dev/null; then
    toolchain_deps+=(golang-go)
  fi
  if [[ "$PYTHON_MODE" == source ]]; then
    toolchain_deps+=(libbz2-dev libffi-dev libgdbm-dev libgdbm-compat-dev liblzma-dev
      libmpdec-dev libsqlite3-dev libssl-dev)
  fi
  as_root apt-get update
  as_root apt-get install -y --no-install-recommends \
    build-essential clang lld libclang-dev cmake ninja-build git ca-certificates \
    curl jq python3 perl pkgconf autoconf automake libtool libtool-bin patch \
    binutils file rustc cargo zlib1g-dev libpcre2-dev libbrotli-dev libzstd-dev \
    libmaxminddb-dev libyajl-dev libxml2-dev liblmdb-dev libpsl-dev libidn2-dev libnghttp2-dev \
    libgd-dev libxslt1-dev libldap2-dev libsasl2-dev libatomic-ops-dev "${toolchain_deps[@]}"
}
step_rust() {
  [[ "$ENABLE_ACME" == 1 ]] || return 0
  if [[ "$RUST_TOOLCHAIN" != system ]]; then
    [[ "$RUST_TOOLCHAIN" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] ||
      die "RUST_TOOLCHAIN must be system or an installed exact version"
    command -v rustup >/dev/null || die "Install the selected Rust toolchain separately"
    rustup run "$RUST_TOOLCHAIN" rustc --version >/dev/null || die "Requested Rust toolchain is not installed"
    export RUSTUP_TOOLCHAIN="$RUST_TOOLCHAIN"
    NGX_CARGO="$(rustup which --toolchain "$RUST_TOOLCHAIN" cargo)"
    RUSTC="$(rustup which --toolchain "$RUST_TOOLCHAIN" rustc)"
    export NGX_CARGO RUSTC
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
  clone_pinned zlib "$lib/zlib"
  if nginx_requested_module headers-more-nginx-module; then
    clone_pinned headers-more-nginx-module "$lib/headers-more-nginx-module"
  fi
  if [[ "$ENABLE_HTTP_LUA" == 1 ]]; then
    clone_pinned luajit2 "$WORKDIR/deps-src/luajit2"
    for module in lua-nginx-module lua-resty-core lua-resty-lrucache lua-cjson lua-resty-string lua-resty-openssl; do
      clone_pinned "$module" "$lib/$module"
    done
  fi
  if nginx_requested_module ngx_devel_kit; then
    clone_pinned ngx_devel_kit "$lib/ngx_devel_kit"
  fi
  if [[ "$ENABLE_MODSECURITY" == 1 ]]; then
    clone_pinned curl "$WORKDIR/deps-src/curl"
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
  for module in ngx-fancyindex nginx-rtmp-module ngx_unbrotli nginx-auth-ldap \
      xss-nginx-module nginx-ntlm-module ngx_http_unzstd_filter_module; do
    if nginx_requested_module "$module"; then
      clone_pinned "$module" "$lib/$module"
    fi
  done
  if nginx_requested_module njs/nginx; then clone_pinned njs "$lib/njs"; fi
  [[ "$ENABLE_OPENAPPSEC" == 0 ]] || clone_pinned openappsec-attachment "$WORKDIR/openappsec-attachment"
  [[ "$ENABLE_OPENRESTY_PATCHES" == 0 ]] || clone_pinned openresty "$WORKDIR/deps-src/openresty"
  [[ "$ENABLE_TLS_DYN_SIZE" == 0 ]] || clone_pinned ngx_http_tls_dyn_size "$WORKDIR/ngx_http_tls_dyn_size"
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
  local -a options=(linux-x86_64)
  build_flags_words OPENSSL_NGINX_OPTIONS options
  options+=("--prefix=$OPENSSL_PREFIX" "--openssldir=$OPENSSL_PREFIX/ssl" --libdir=lib)
  [[ "$ENABLE_FIPS" == 0 ]] || options+=(enable-fips)
  printf '%s\n' "${options[@]}" > "$CI_DIR/openssl-configure-options.txt"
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
  python3 "$SCRIPT_DIR/record-openssl-build-evidence.py" \
    --config "$REPO_ROOT/.deps/build-flags.conf" --lock "$DEPS_LOCK_FILE" \
    --options "$CI_DIR/openssl-configure-options.txt" \
    --version "$CI_DIR/openssl-version.txt" --tests-log "$CI_DIR/openssl-tests.log" \
    --output "$CI_DIR/openssl-build-evidence.json" ||
    die "OpenSSL build evidence recording failed"
)
step_curl() (
  [[ "$ENABLE_MODSECURITY" == 1 ]] || exit 0
  local stage build="$WORKDIR/curl-build"
  stage="$(new_stage curl)"
  # ModSecurity's HTTPS client must share NGINX's private OpenSSL. Distro
  # LDAP/SSH/Kerberos backends can transitively pull in a different crypto ABI.
  cmake -S "$WORKDIR/deps-src/curl" -B "$build" -G Ninja \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$CURL_PREFIX" \
    -DCMAKE_INSTALL_LIBDIR=lib -DCMAKE_C_COMPILER="$CC" \
    -DCMAKE_C_FLAGS="$LIB_CC_FLAGS" \
    -DCMAKE_EXE_LINKER_FLAGS="$HARDEN_LD_FLAGS -pie" \
    -DCMAKE_SHARED_LINKER_FLAGS="$HARDEN_LD_FLAGS" \
    -DCMAKE_INSTALL_RPATH="$CURL_PREFIX/lib;$OPENSSL_PREFIX/lib" \
    -DBUILD_SHARED_LIBS=ON -DBUILD_STATIC_LIBS=OFF -DBUILD_STATIC_CURL=OFF \
    -DBUILD_CURL_EXE=ON -DBUILD_TESTING=OFF \
    -DBUILD_LIBCURL_DOCS=OFF -DBUILD_MISC_DOCS=OFF \
    -DCURL_USE_OPENSSL=ON -DOPENSSL_ROOT_DIR="$OPENSSL_PREFIX" \
    -DOPENSSL_INCLUDE_DIR="$OPENSSL_PREFIX/include" \
    -DOPENSSL_SSL_LIBRARY="$OPENSSL_PREFIX/lib/libssl.so" \
    -DOPENSSL_CRYPTO_LIBRARY="$OPENSSL_PREFIX/lib/libcrypto.so" \
    -DCURL_USE_GNUTLS=OFF -DCURL_USE_MBEDTLS=OFF -DCURL_USE_WOLFSSL=OFF \
    -DCURL_USE_RUSTLS=OFF -DCURL_DISABLE_LDAP=ON -DCURL_DISABLE_LDAPS=ON \
    -DCURL_USE_LIBSSH=OFF -DCURL_USE_LIBSSH2=OFF \
    -DCURL_USE_GSSAPI=OFF -DCURL_USE_GSASL=OFF \
    -DCURL_USE_LIBPSL=ON -DUSE_LIBIDN2=ON -DUSE_NGHTTP2=ON \
    -DUSE_NGTCP2=OFF -DUSE_QUICHE=OFF \
    -DCURL_ZLIB=ON -DCURL_BROTLI=ON -DCURL_ZSTD=ON \
    -DCURL_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt \
    -DCURL_CA_PATH=/etc/ssl/certs \
    2>&1 | tee "$CI_DIR/curl-configure.log"
  cp "$build/CMakeCache.txt" "$CI_DIR/curl-CMakeCache.txt"
  cmake --build "$build" --parallel "$JOBS" \
    2>&1 | tee "$CI_DIR/curl-build.log"
  DESTDIR="$stage" cmake --install "$build"
  install_stage "$stage"
  "$CURL_PREFIX/bin/curl" --version | tee "$CI_DIR/curl-version.txt"
  env OPENSSL_PREFIX="$OPENSSL_PREFIX" OPENSSL_LIBDIR="$OPENSSL_PREFIX/lib" \
    VERIFY_REPORT_DIR="$CI_DIR/curl-dependencies" \
    bash "$SCRIPT_DIR/verify-nginx-build.sh" --dependencies-only "$CURL_PREFIX/lib/libcurl.so"
)
step_modsecurity() (
  [[ "$ENABLE_MODSECURITY" == 1 ]] || exit 0
  cd "$WORKDIR/deps-src/ModSecurity"
  local stage
  stage="$(new_stage modsecurity)"
  [[ -f "$CURL_PREFIX/lib/pkgconfig/libcurl.pc" ]] ||
    die "Build the private curl dependency first (curl command)"
  [[ "$(pkg-config --variable=prefix libcurl)" == "$CURL_PREFIX" ]] ||
    die "ModSecurity must use private libcurl metadata"
  [[ ! -f Makefile ]] || make distclean
  sh build.sh
  # ModSecurity Lua rules are independent of NGINX Lua/CrowdSec.
  # Auxiliary upstream targets do not all propagate CURL_LDFLAGS from pkg-config.
  # Keep the private search path in the global flags as well as the RUNPATH.
  # This runtime build does not generate optional Doxygen API documentation.
  env CC="$CC" CXX="$CXX" CFLAGS="$LIB_CC_FLAGS" CXXFLAGS="$LIB_CC_FLAGS" \
    LDFLAGS="$HARDEN_LD_FLAGS -L$CURL_PREFIX/lib -Wl,-rpath,$MODSECURITY_PREFIX/lib -Wl,-rpath,$CURL_PREFIX/lib" \
    ./configure "--prefix=$MODSECURITY_PREFIX" --disable-static --disable-debug-logs --disable-doxygen-doc \
      --with-pcre2 --with-lmdb --with-libxml --without-lua "--with-curl=$CURL_PREFIX" --with-yajl \
      2>&1 | tee "$CI_DIR/modsecurity-configure.log"
  make -j"$JOBS" 2>&1 | tee "$CI_DIR/modsecurity-build.log"
  make DESTDIR="$stage" install
  install_stage "$stage"
)
# Optional rules and standard configuration; never change nginx.conf or activate CRS.
step_crs() (
  [[ "$ENABLE_MODSECURITY" == 1 ]] || die "CRS requires the ModSecurity connector"
  local stage crs_pin modsec_pin crs_source modsec_source staged_crs conf incoming
  crs_pin="$(deps_get coreruleset sha)"
  modsec_pin="$(deps_get ModSecurity sha)"
  [[ "$crs_pin" =~ ^[a-fA-F0-9]{40}$ && "$modsec_pin" =~ ^[a-fA-F0-9]{40}$ ]] ||
    die "Missing pinned CRS or ModSecurity dependency"
  assert_root_owned_path "$PREFIX/crs"
  assert_root_owned_path "$PREFIX/conf/modsecurity"
  assert_root_owned_path "$PREFIX/conf/modsec_includes.conf"
  stage="$(new_stage crs)"
  conf="$stage$PREFIX/conf"
  mkdir -p "$conf/modsecurity"
  modsec_source="$WORKDIR/crs-sources/modsecurity-$modsec_pin"
  clone_pinned ModSecurity "$modsec_source"
  git -C "$modsec_source" show "$modsec_pin:modsecurity.conf-recommended" |
    sed "s|^SecUnicodeMapFile unicode.mapping |SecUnicodeMapFile $PREFIX/conf/modsecurity/unicode.mapping |" \
    > "$conf/modsecurity/modsecurity.conf"
  git -C "$modsec_source" show "$modsec_pin:unicode.mapping" > "$conf/modsecurity/unicode.mapping"
  grep -qx 'SecRuleEngine DetectionOnly' "$conf/modsecurity/modsecurity.conf" ||
    die "Review upstream ModSecurity default rule-engine mode"
  grep -Fq "SecUnicodeMapFile $PREFIX/conf/modsecurity/unicode.mapping " "$conf/modsecurity/modsecurity.conf" ||
    die "Missing ModSecurity Unicode mapping directive"
  cat > "$conf/modsec_includes.conf" <<EOF
Include $PREFIX/conf/modsecurity/modsecurity.conf
Include $PREFIX/crs/crs-setup.conf
Include $PREFIX/crs/plugins/*-config.conf
Include $PREFIX/crs/plugins/*-before.conf
Include $PREFIX/crs/rules/*.conf
Include $PREFIX/crs/plugins/*-after.conf
EOF
  if [[ -e "$PREFIX/crs" ]]; then
    [[ -d "$PREFIX/crs/rules" && -d "$PREFIX/crs/plugins" &&
      -f "$PREFIX/crs/crs-setup.conf" ]] ||
      die "Existing CRS directory is incomplete; review it manually"
    log "Existing CRS installation preserved; no version change"
  else
    crs_source="$WORKDIR/crs-sources/coreruleset-$crs_pin"
    clone_pinned coreruleset "$crs_source"
    staged_crs="$stage/crs-tree"
    mkdir -p "$staged_crs"
    git -C "$crs_source" archive "$crs_pin" LICENSE crs-setup.conf.example rules plugins |
      tar -xf - -C "$staged_crs"
    [[ -z "$(find "$staged_crs" ! -type d ! -type f -print -quit)" ]] ||
      die "Unexpected non-regular file in CRS archive"
    [[ -f "$staged_crs/rules/REQUEST-901-INITIALIZATION.conf" &&
      -f "$staged_crs/plugins/empty-config.conf" &&
      -f "$staged_crs/plugins/empty-before.conf" &&
      -f "$staged_crs/plugins/empty-after.conf" ]] || die "Incomplete CRS archive"
    cp -- "$staged_crs/crs-setup.conf.example" "$staged_crs/crs-setup.conf"
    printf '%s\n' "$crs_pin" > "$staged_crs/.source-commit"
  fi
  # The existing staging installer preserves every existing conf/* file.
  install_stage "$stage"
  if [[ -n "${staged_crs:-}" ]]; then
    # Publish a complete new tree, never overlay an existing rule set.
    incoming="$(as_root mktemp -d "$PREFIX/.crs-stage.XXXXXX")"
    as_root cp -R --no-preserve=ownership -- "$staged_crs/." "$incoming/"
    as_root chmod -R u=rwX,go=rX -- "$incoming"
    as_root mv -T --no-clobber -- "$incoming" "$PREFIX/crs"
    [[ ! -e "$incoming" ]] || die "CRS directory appeared during installation; existing rules preserved"
    log "Installed CRS pinned commit $crs_pin under $PREFIX/crs"
  fi
  log "Review $PREFIX/conf/modsec_includes.conf and enable explicitly in nginx.conf; no service started"
)
# Use the upstream Lua bouncer without distro nginx modules, package installers or credentials.
step_crowdsec() (
  [[ "$ENABLE_HTTP_LUA" == 1 ]] || die "CrowdSec requires the NGINX HTTP Lua module"
  local stage bouncer_pin lua_pin version lua_version bouncer_source lua_source payload vendor conf incoming dep
  bouncer_pin="$(deps_get cs-nginx-bouncer sha)"
  lua_pin="$(deps_get lua-cs-bouncer sha)"
  version="$(awk -F '\t' '$2=="cs-nginx-bouncer" {sub(/^# from:tag:/,"",$6); print $6}' "$DEPS_LOCK_FILE")"
  lua_version="$(awk -F '\t' '$2=="lua-cs-bouncer" {sub(/^# from:tag:/,"",$6); print $6}' "$DEPS_LOCK_FILE")"
  [[ "$bouncer_pin" =~ ^[a-fA-F0-9]{40}$ && "$lua_pin" =~ ^[a-fA-F0-9]{40}$ &&
      "$version" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ &&
      "$lua_version" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "Missing exact CrowdSec release pins"
  assert_root_owned_path "$PREFIX/crowdsec"
  assert_root_owned_path "$PREFIX/conf/crowdsec"
  if [[ -e "$PREFIX/crowdsec" ]]; then
    [[ -f "$PREFIX/crowdsec/lua/crowdsec.lua" && -f "$PREFIX/crowdsec/lua/resty/http.lua" &&
      -f "$PREFIX/conf/crowdsec/crowdsec-nginx.conf" && -f "$PREFIX/conf/crowdsec/bouncer.conf.example" ]] ||
      die "Existing CrowdSec installation is incomplete; review it manually"
    log "Existing CrowdSec installation preserved; no version change"
    return 0
  fi
  stage="$(new_stage crowdsec)"
  conf="$stage$PREFIX/conf/crowdsec"
  payload="$stage/crowdsec-tree"
  vendor="$stage/crowdsec-vendor"
  mkdir -p "$conf" "$payload" "$vendor"
  bouncer_source="$WORKDIR/crowdsec-sources/nginx-$bouncer_pin"
  lua_source="$WORKDIR/crowdsec-sources/lua-$lua_pin"
  clone_pinned cs-nginx-bouncer "$bouncer_source"
  clone_pinned lua-cs-bouncer "$lua_source"
  # Ensure the Lua library is the release selected by the official NGINX bouncer.
  git -C "$bouncer_source" show "$bouncer_pin:Makefile" |
    grep -Fx "LUA_BOUNCER_BRANCH?=$lua_version" >/dev/null ||
    die "CrowdSec upstream Lua version changed; review the paired pin"
  git -C "$lua_source" archive "$lua_pin" LICENSE lib templates config_example.conf |
    tar -xf - -C "$payload"
  git -C "$bouncer_source" archive "$bouncer_pin" LICENSE vendor nginx/crowdsec_nginx.conf |
    tar -xf - -C "$vendor"
  [[ -z "$(find "$payload" "$vendor" ! -type d ! -type f -print -quit)" ]] ||
    die "Unexpected non-regular file in CrowdSec sources"
  mv -- "$payload/lib" "$payload/lua"
  for dep in lua-resty-http lua-resty-string; do
    [[ -d "$vendor/vendor/$dep/lib" ]] || die "Missing pinned vendor library: $dep"
    cp -r -- "$vendor/vendor/$dep/lib/." "$payload/lua/"
  done
  [[ -f "$payload/lua/crowdsec.lua" && -f "$payload/lua/resty/http.lua" &&
    -f "$payload/lua/resty/string.lua" && -f "$payload/templates/ban.html" ]] ||
    die "Incomplete CrowdSec payload"
  cp -- "$vendor/LICENSE" "$payload/LICENSE-nginx-bouncer"
  cp -- "$vendor/vendor/vendor.conf" "$payload/vendor.conf"
  mv -- "$vendor/vendor" "$payload/vendor"
  printf 'cs-nginx-bouncer=%s\nlua-cs-bouncer=%s\n' "$bouncer_pin" "$lua_pin" > "$payload/source-commits"
  sed -e 's/^ENABLED=true$/ENABLED=false/' \
    -e 's|^API_URL=.*|API_URL=http://127.0.0.1:8080/|' \
    -e 's|^API_KEY=.*|API_KEY=REPLACE_WITH_LOCAL_API_KEY|' \
    -e 's/^BOUNCING_ON_TYPE=all$/BOUNCING_ON_TYPE=ban/' \
    -e "s|/var/lib/crowdsec/lua/templates/|$PREFIX/crowdsec/templates/|g" \
    "$payload/config_example.conf" > "$conf/bouncer.conf.example"
  sed -e "s|/usr/local/lua/crowdsec/?.lua;;|$PREFIX/crowdsec/lua/?.lua;$PREFIX/crowdsec/lua/?/init.lua;$PREFIX/lualib/?.lua;$PREFIX/lualib/?/init.lua;;|" \
    -e "/^lua_package_path/a lua_package_cpath '$PREFIX/lualib/?.so;;';" \
    -e "s|/etc/crowdsec/bouncers/crowdsec-nginx-bouncer.conf|$PREFIX/conf/crowdsec/bouncer.conf|g" \
    -e "s|crowdsec-nginx-bouncer/dev|crowdsec-nginx-bouncer/$version|g" \
    "$vendor/nginx/crowdsec_nginx.conf" > "$conf/crowdsec-nginx.conf"
  grep -Fq "cs.init(\"$PREFIX/conf/crowdsec/bouncer.conf\"" "$conf/crowdsec-nginx.conf" ||
    die "CrowdSec config template changed; review its integration"
  if ! grep -qx 'ENABLED=false' "$conf/bouncer.conf.example" ||
     ! grep -qx 'API_KEY=REPLACE_WITH_LOCAL_API_KEY' "$conf/bouncer.conf.example" ||
     ! grep -qx 'BOUNCING_ON_TYPE=ban' "$conf/bouncer.conf.example"; then
    die "CrowdSec bouncer starter template changed; review it"
  fi
  install_stage "$stage"
  incoming="$(as_root mktemp -d "$PREFIX/.crowdsec-stage.XXXXXX")"
  as_root cp -R --no-preserve=ownership -- "$payload/." "$incoming/"
  as_root chmod -R u=rwX,go=rX -- "$incoming"
  as_root mv -T --no-clobber -- "$incoming" "$PREFIX/crowdsec"
  [[ ! -e "$incoming" ]] || die "CrowdSec directory appeared during installation; existing files preserved"
  log "Installed CrowdSec $version without activation; configure the local API and explicitly include $PREFIX/conf/crowdsec/crowdsec-nginx.conf"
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
  local version patch_version patch_dir key path pending ordered prepared
  local -A selected=()
  version="$(awk '/^#define NGINX_VERSION/ {gsub(/"/,"",$3);print $3}' "$WORKDIR/nginx/src/core/nginx.h")"
  [[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "Cannot determine NGINX version"
  patch_version="$version"
  if [[ "$version" == "1.31.9" && "$(deps_get nginx sha)" == "c2c44702c2fbc572e4cfb0a52331061d7fcaca16" &&
        "$(deps_get openresty sha)" == "1779c93a7eb5ab5b3c0fc45b9224107db9f3829e" ]]; then
    # Reviewed OpenResty backport source: 1.31.8. Each patch must still
    # pass git apply --check on NGINX 1.31.9, or the build fails closed.
    patch_version="1.31.8"
    log "NGINX 1.31.9 uses checked OpenResty 1.31.8 patch candidates"
  fi
  : > "$CI_DIR/applied-patches.txt"
  if [[ "$ENABLE_OPENRESTY_PATCHES" == 1 ]]; then
    verify_checksum nginx-patches.conf "$PATCHES_CONF_FILE" "$PATCHES_CONF_SHA256_FILE"
    patch_dir="$WORKDIR/deps-src/openresty/patches/nginx/$patch_version"
    [[ -d "$patch_dir" ]] || die "No pinned OpenResty patch directory for NGINX $patch_version"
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
      path="$patch_dir/nginx-$patch_version-$key.patch"
      prepared="$(prepare_patch "$path")"
      if [[ "$version" == "1.31.9" && "$patch_version" == "1.31.8" &&
            "$key" == "CVE-2026-9256" ]]; then
        # CVE-2026-9256 is fixed in official NGINX since 1.31.1.
        # The obsolete OpenResty backport must not be applied to 1.31.9.
        log "NGINX 1.31.9 already fixes CVE-2026-9256; skipping old backport"
        printf 'included-in-official-1.31.9\t' >> "$CI_DIR/applied-patches.txt"
        sha256sum "$path" >> "$CI_DIR/applied-patches.txt"
        continue
      fi
      if git -C "$WORKDIR/nginx" apply --recount --reverse --check "$prepared" >/dev/null 2>&1; then
        apply_required_patch "$path"
      else
        printf '%s\n' "$key" >> "$pending"
      fi
    done < "$PATCHES_CONF_FILE"
    if ! python3 "$SCRIPT_DIR/order-nginx-patches.py" \
      --config "$pending" --recipe "$WORKDIR/deps-src/openresty/util/mirror-tarballs" \
      --version "$patch_version" --extra-order "$PATCH_ORDER_FILE" > "$ordered"; then
      die "Selected patches have no verified order for this pinned OpenResty recipe"
    fi
    log "Verwende die Reihenfolge des gepinnten OpenResty-Rezepts mit geprüften Zusatzregeln"
    while IFS= read -r key; do
      path="$patch_dir/nginx-$patch_version-$key.patch"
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
  local -a args=() path_options=()
  if [[ "$ENABLE_HTTP_LUA" == 1 ]]; then
    ld_flags+=" -L$LUAJIT_PREFIX/lib -Wl,-rpath,$LUAJIT_PREFIX/lib"
  fi
  if [[ "$ENABLE_MODSECURITY" == 1 ]]; then
    ld_flags+=" -L$MODSECURITY_PREFIX/lib -Wl,-rpath,$MODSECURITY_PREFIX/lib"
  fi
  # Validate every NGINX flag and enabled module against the pinned upstream.
  python3 "$SCRIPT_DIR/verify-official-build-flags.py" \
    --config "$REPO_ROOT/.deps/build-flags.conf" \
    --nginx-source "$WORKDIR/nginx" --lock "$DEPS_LOCK_FILE" \
    > "$CI_DIR/official-flags.tsv" ||
    die "NGINX option/module not validated by pinned official sources"

  build_flags_words NGINX_BASE_OPTIONS args
  build_flags_words NGINX_MODULE_OPTIONS args
  build_flags_words NGINX_PATH_OPTIONS path_options
  local option
  for option in "${path_options[@]}"; do
    args+=("$(render_nginx_option "$option" "$cc_flags" "$ld_flags")")
  done
  build_flags_print_status > "$CI_DIR/build-flags-selection.tsv"
  python3 "$SCRIPT_DIR/audit-build-flags.py" \
    --config "$REPO_ROOT/.deps/build-flags.conf" --lock "$DEPS_LOCK_FILE" \
    --nginx-source "$WORKDIR/nginx" --openssl-source "$WORKDIR/deps-src/openssl" \
    --openssl-evidence "$CI_DIR/openssl-build-evidence.json" \
    --cc "$CC" --cxx "$CXX" --probe-compiler \
    --output "$CI_DIR/build-flags-audit.json" ||
    die "Official per-flag source/compatibility audit failed"
  printf '%s\n' "${args[@]}" > "$CI_DIR/nginx-configure-options.txt"
  ./auto/configure "${args[@]}" 2>&1 | tee "$CI_DIR/nginx-configure.log"
  python3 - <<'PY'
from pathlib import Path
import re
p = Path("objs/Makefile")
text = p.read_text()
pattern = r"(?m)^(\t\$\((?:LINK)\) )(?=[^\n]*\bobjs/nginx(?:\s|$))"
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
  cp -a "$lib/lua-resty-openssl/lib/." "$stage$PREFIX/lualib/"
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
  # Runtime scratch is not part of the installed artifact inventory.
  find "$PREFIX" -path "$PREFIX/temp" -prune -o -type f \( -name nginx -o -name '*.so*' -o -name openssl \) -exec sha256sum {} + > "$CI_DIR/artifact-sha256.txt"
}
step_verify() {
  env PREFIX="$PREFIX" NGINX_BIN="$NGINX_BIN" OPENSSL_PREFIX="$OPENSSL_PREFIX" \
    OPENSSL_LIBDIR="$OPENSSL_PREFIX/lib" LUAJIT_PREFIX="$LUAJIT_PREFIX" \
    MODSECURITY_PREFIX="$MODSECURITY_PREFIX" APPSEC_PREFIX="$APPSEC_PREFIX" \
    ENABLE_FIPS="$ENABLE_FIPS" ENABLE_HTTP_LUA="$ENABLE_HTTP_LUA" \
    ENABLE_MODSECURITY="$ENABLE_MODSECURITY" ENABLE_OPENAPPSEC="$ENABLE_OPENAPPSEC" \
    ENABLE_TLS_DYN_SIZE="$ENABLE_TLS_DYN_SIZE" CI_DIR="$CI_DIR" \
    bash "$SCRIPT_DIR/verify-nginx-build.sh"
  python3 "$SCRIPT_DIR/verify-nginx-configure-args.py" \
    --config "$REPO_ROOT/.deps/build-flags.conf" \
    --nginx "$NGINX_BIN" --lock "$DEPS_LOCK_FILE" \
    --expected-args "$CI_DIR/nginx-configure-options.txt" \
    --evidence-output "$CI_DIR/nginx-binary-evidence.json" \
    > "$CI_DIR/nginx-feature-status.tsv" ||
    die "Actual NGINX build differs from requested .deps feature selection"
  python3 "$SCRIPT_DIR/audit-build-flags.py" \
    --config "$REPO_ROOT/.deps/build-flags.conf" --lock "$DEPS_LOCK_FILE" \
    --nginx-source "$WORKDIR/nginx" --openssl-source "$WORKDIR/deps-src/openssl" \
    --openssl-evidence "$CI_DIR/openssl-build-evidence.json" \
    --nginx-status "$CI_DIR/nginx-feature-status.tsv" \
    --nginx-binary-evidence "$CI_DIR/nginx-binary-evidence.json" \
    --nginx-binary "$NGINX_BIN" \
    --toolchain-evidence "$(dirname "$WORKDIR")/toolchain-sources" \
    --cc "$CC" --cxx "$CXX" --probe-compiler \
    --output "$CI_DIR/build-flags-audit.json" ||
    die "Build evidence report incomplete"
}
usage() {
  cat <<'EOF'
Usage: build-nginx.sh [--config FILE] [--interactive] [--cpus N] [--jobs N] [--install-crs] [--install-crowdsec] COMMAND
Commands: deps clone rust luajit openssl curl modsecurity patches configure build install
          lua openappsec crs crowdsec verify manifest all
deps installs Ubuntu 26.04 build packages. all builds, stages, installs and verifies;
it never starts/reloads NGINX or configures external WAF agents.
Use an unprivileged build account with sudo for installation. Configuration files
contain literal KEY=value settings; examples/native-nginx.conf lists the defaults.
--cpus N overrides CPU_LIMIT and skips the CPU prompt. 0 keeps the available CPUs.
--jobs N overrides JOBS and skips the jobs prompt. Default: nproc after the CPU limit.
--install-crs adds CRS/configuration to all or install; crs runs it alone.
--install-crowdsec adds the Lua bouncer to all or install; crowdsec runs it alone.
EOF
}
main() (
  local config="" interactive=0 jobs_cli="" cpus_cli="" crs_cli=0 crowdsec_cli=0 command="" arg path
  while (( $# )); do
    arg="$1"; shift
    case "$arg" in
      --config) (( $# )) || die "--config needs a filename"; config="$1"; shift ;;
      --interactive) interactive=1 ;;
      --install-crs) crs_cli=1 ;;
      --install-crowdsec) crowdsec_cli=1 ;;
      --jobs|--jobs=*)
        [[ -z "$jobs_cli" ]] || die "Specify --jobs only once"
        if [[ "$arg" == --jobs ]]; then
          (( $# )) || die "--jobs needs a positive integer"
          jobs_cli="$1"; shift
        else
          jobs_cli="${arg#*=}"
        fi
        [[ "$jobs_cli" =~ ^[1-9][0-9]*$ ]] || die "--jobs needs a positive integer" ;;
      --cpus|--cpus=*)
        [[ -z "$cpus_cli" ]] || die "Specify --cpus only once"
        if [[ "$arg" == --cpus ]]; then
          (( $# )) || die "--cpus needs 0 or a positive integer"
          cpus_cli="$1"; shift
        else
          cpus_cli="${arg#*=}"
        fi
        [[ "$cpus_cli" =~ ^(0|[1-9][0-9]*)$ ]] || die "--cpus needs 0 or a positive integer" ;;
      --help|-h) usage; return ;;
      --*) die "Unknown option: $arg" ;;
      *) [[ -z "$command" ]] || die "Choose one command"; command="$arg" ;;
    esac
  done
  command="${command:-all}"
  case "$command" in
    deps|clone|openresty-patches|modules-deps|patches|rust|manifest|write-repo-versions|\
    luajit|openssl|curl|modsecurity|configure|build|build-nginx|install|install-nginx|\
    lua|install-lua-resty|openappsec|crs|crowdsec|verify|all) ;;
    *) usage; die "Unknown command: $command" ;;
  esac
  if [[ "$command" != deps ]]; then
    (( EUID != 0 )) || die "Run upstream builds as an ordinary user, not as root or with sudo"
  fi
  [[ -z "$config" ]] || load_native_config "$config" || die "Invalid configuration"
  [[ -z "$jobs_cli" ]] || JOBS="$jobs_cli"
  [[ -z "$cpus_cli" ]] || CPU_LIMIT="$cpus_cli"
  setup_defaults
  if (( crs_cli )); then
    [[ "$command" == all || "$command" == install || "$command" == install-nginx || "$command" == crs ]] ||
      die "--install-crs requires all, install or crs"
    INSTALL_CRS=1
  fi
  if [[ "$command" == crs ]]; then INSTALL_CRS=1; fi
  if (( crowdsec_cli )); then
    [[ "$command" == all || "$command" == install || "$command" == install-nginx || "$command" == crowdsec ]] ||
      die "--install-crowdsec requires all, install or crowdsec"
    INSTALL_CROWDSEC=1
  fi
  if [[ "$command" == crowdsec ]]; then INSTALL_CROWDSEC=1; fi
  if (( interactive )); then
    interactive_settings "$cpus_cli"; setup_defaults
    if [[ "$crs_cli" == 0 && ( "$command" == all || "$command" == install || "$command" == install-nginx ) ]]; then
      native_ask_bool INSTALL_CRS "OWASP CRS und ModSecurity-Grundkonfiguration installieren" ||
        die "Cannot read CRS installation selection"
    fi
    if [[ "$crowdsec_cli" == 0 && ( "$command" == all || "$command" == install || "$command" == install-nginx ) ]]; then
      native_ask_bool INSTALL_CROWDSEC "CrowdSec NGINX Lua-Bouncer installieren" ||
        die "Cannot read CrowdSec installation selection"
    fi
  fi
  apply_cpu_limit
  JOBS="${JOBS:-$(nproc)}"
  if (( interactive )); then
    if [[ -z "$jobs_cli" ]]; then
      native_ask_positive_integer JOBS "Parallele Build-Prozesse" ||
        die "Cannot read the number of parallel build jobs"
    fi
    printf 'FIPS aktiviert Provider-Prüfungen; ein eigener OpenSSL-4.1-Build ist damit nicht zertifiziert.\n' >&2
    printf '%s\n' 'Build-Flags und Module werden in .deps/build-flags.conf ausgewählt.' >&2
  fi
  load_build_flags "$REPO_ROOT/.deps/build-flags.conf" || die "Invalid shared build flags"
  apply_central_nginx_flags
  validate_settings
  trap 'build_error $? "$LINENO"' ERR
  if [[ "$command" == deps ]]; then run_step Betriebssystempakete step_deps; return; fi
  [[ "$(uname -m)" == x86_64 ]] || die "This compiler profile targets x86-64"
  mkdir -p "$WORKDIR" "$CI_DIR"
  for path in "$PREFIX" "$OPENSSL_PREFIX" "$CURL_PREFIX" "$LUAJIT_PREFIX" "$MODSECURITY_PREFIX" "$APPSEC_PREFIX"; do
    assert_root_owned_path "$path"
  done
  ensure_deps_lock
  setup_build_temp
  # Scope a predictable file-creation mask to this build, not the login shell.
  umask 022
  if [[ "$command" == crs ]]; then
    run_step CRS-und-ModSecurity-Konfiguration step_crs
    log "Completed: $command"
    return
  fi
  if [[ "$command" == crowdsec ]]; then
    run_step CrowdSec-Lua-Bouncer step_crowdsec
    log "Completed: $command"
    return
  fi
  toolchain_prepare "$WORKDIR" || die "Selected Go/Python toolchain unavailable"
  log "Kommando=$command | Build=$WORKDIR | Installation=$PREFIX | Jobs=$JOBS | CPU-Limit=$CPU_LIMIT"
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
        curl) run_step Privates-curl step_curl ;;
        modsecurity) run_step ModSecurity step_modsecurity ;;
        configure) run_step NGINX-Konfiguration step_configure ;;
        build|build-nginx) run_step NGINX-Kompilierung step_build ;;
        install|install-nginx)
          run_step NGINX-Installation step_install
          if [[ "$INSTALL_CRS" == 1 ]]; then run_step CRS-und-ModSecurity-Konfiguration step_crs; fi
          if [[ "$INSTALL_CROWDSEC" == 1 ]]; then run_step CrowdSec-Lua-Bouncer step_crowdsec; fi
          ;;
        lua|install-lua-resty) run_step Lua-Module step_lua ;;
        openappsec) if [[ "$ENABLE_OPENAPPSEC" == 1 ]]; then run_step open-appsec step_openappsec; fi ;;
        verify) run_step Artefakt-und-FIPS-Prüfung step_verify ;;
        all)
          run_step Rust-Toolchain step_rust
          run_step Quellen step_clone
          run_step Patchprüfung step_patches
          run_step LuaJIT step_luajit
          run_step OpenSSL-und-FIPS step_openssl
          run_step Privates-curl step_curl
          run_step ModSecurity step_modsecurity
          run_step NGINX-Konfiguration step_configure
          run_step NGINX-Kompilierung step_build
          run_step NGINX-Installation step_install
          run_step Lua-Module step_lua
          if [[ "$ENABLE_OPENAPPSEC" == 1 ]]; then run_step open-appsec step_openappsec; fi
          if [[ "$INSTALL_CRS" == 1 ]]; then run_step CRS-und-ModSecurity-Konfiguration step_crs; fi
          if [[ "$INSTALL_CROWDSEC" == 1 ]]; then run_step CrowdSec-Lua-Bouncer step_crowdsec; fi
          run_step Buildmanifest step_manifest
          run_step Artefakt-und-FIPS-Prüfung step_verify
          ;;
        *) usage; die "Unknown command: $command" ;;
      esac
      ;;
  esac
  log "Completed: $command"
)
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then main "$@"; fi
