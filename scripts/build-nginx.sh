#!/usr/bin/env bash
set -Eeuo pipefail

CURRENT_STEP="startup"
readonly BUILD_LOG_SEPARATOR="=================================================="

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(git -C "$SCRIPT_DIR" rev-parse --show-toplevel 2>/dev/null || true)"
if [[ -z "$REPO_ROOT" ]]; then
  REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
fi
DEPS_DIR="${DEPS_DIR:-$REPO_ROOT/.deps}"
WORKDIR="${WORKDIR:-/src}"
PREFIX="${PREFIX:-/nginx_custom/nginx}"
EXTRA_ADD_MODULES="${EXTRA_ADD_MODULES:-}"
PATCH_DIR="${PATCH_DIR:-$WORKDIR/nginx-patches}"
ENABLE_OPENRESTY_PATCHES="${ENABLE_OPENRESTY_PATCHES:-0}"
ENABLE_TLS_DYN_SIZE="${ENABLE_TLS_DYN_SIZE:-1}"
ENABLE_PCRE_CONF_OPT="${ENABLE_PCRE_CONF_OPT:-0}"
ENABLE_DYNAMIC_MAIL="${ENABLE_DYNAMIC_MAIL:-0}"
ENABLE_PIE_BINARY="${ENABLE_PIE_BINARY:-0}"
ENABLE_MODSECURITY_HARDENING="${ENABLE_MODSECURITY_HARDENING:-1}"
ENABLE_HARDENING_PROFILE="${ENABLE_HARDENING_PROFILE:-balanced}"
ENABLE_CET="${ENABLE_CET:-0}"
ENABLE_LTO="${ENABLE_LTO:-0}"
ENABLE_LD_Z_DEFS="${ENABLE_LD_Z_DEFS:-1}"
export PATCH_DIR

detect_compiler_family() {
  local cc_bin="${CC:-clang}"
  if "$cc_bin" --version 2>/dev/null | head -n1 | grep -qi clang; then
    echo "clang"
  else
    echo "gcc"
  fi
}

supports_cc_flag() {
  local cc_bin="$1" flag="$2"
  local tdir
  tdir="$(mktemp -d)"
  printf 'int main(void){return 0;}\n' > "$tdir/t.c"
  "$cc_bin" "$flag" -Werror -c "$tdir/t.c" -o "$tdir/t.o" >/dev/null 2>&1
}

supports_link_flag() {
  local cc_bin="$1" flag="$2"
  local tdir
  tdir="$(mktemp -d)"
  printf 'int main(void){return 0;}\n' > "$tdir/t.c"
  "$cc_bin" "$tdir/t.c" "$flag" -o "$tdir/t.out" >/dev/null 2>&1
}

join_by_space() { local IFS=" "; echo "$*"; }

setup_hardening_flags() {
  local compiler_family cc_bin
  cc_bin="${CC:-clang}"
  compiler_family="$(detect_compiler_family)"
  echo "==> Hardening profile: $ENABLE_HARDENING_PROFILE (compiler: $compiler_family)"

  local -a cc_flags ld_flags
  case "$ENABLE_HARDENING_PROFILE" in
    max) cc_flags=(-O2 -fstack-protector-strong -fstack-clash-protection -D_FORTIFY_SOURCE=3 -Wformat -Wformat-security -Werror=format-security -Wno-sign-compare -Wno-deprecated-declarations -fno-plt) ;;
    perf) cc_flags=(-O3 -fstack-protector-strong -D_FORTIFY_SOURCE=2 -Wformat -Wformat-security -Werror=format-security -Wno-sign-compare -Wno-deprecated-declarations -fno-plt) ;;
    *) cc_flags=(-O2 -fstack-protector-strong -fstack-clash-protection -D_FORTIFY_SOURCE=3 -Wformat -Wformat-security -Werror=format-security -Wno-sign-compare -Wno-deprecated-declarations -fno-plt) ;;
  esac
  ld_flags=(-m64 -Wl,-O1 -Wl,--gc-sections -Wl,-z,relro -Wl,-z,now -Wl,-z,noexecstack -Wl,--as-needed)

  if supports_link_flag "$cc_bin" "-fuse-ld=lld"; then
    ld_flags+=(-fuse-ld=lld)
  else
    echo "==> lld nicht verfügbar, fallback auf Standard-Linker"
  fi

  if [[ "$ENABLE_LD_Z_DEFS" == "1" ]]; then
    ld_flags+=(-Wl,-z,defs)
  fi

  if [[ " ${ld_flags[*]} " == *" --gc-sections "* ]]; then
    supports_cc_flag "$cc_bin" "-ffunction-sections" && cc_flags+=(-ffunction-sections)
    supports_cc_flag "$cc_bin" "-fdata-sections" && cc_flags+=(-fdata-sections)
  fi

  if [[ "$compiler_family" == "gcc" ]] && supports_cc_flag "$cc_bin" "-fstack-reuse=none"; then
    cc_flags+=(-fstack-reuse=none)
  fi

  if [[ "$ENABLE_CET" == "1" ]] && supports_cc_flag "$cc_bin" "-fcf-protection=full"; then
    cc_flags+=(-fcf-protection=full)
  fi

  if [[ "$ENABLE_LTO" == "1" ]]; then
    if supports_cc_flag "$cc_bin" "-flto"; then
      cc_flags+=(-flto)
      ld_flags+=(-flto)
    else
      echo "==> ENABLE_LTO=1 aber -flto nicht unterstützt, skip"
    fi
  fi

  COMMON_CC_OPT="${COMMON_CC_OPT:-$(join_by_space "${cc_flags[@]}")}"
  PIC_CC_OPT="${PIC_CC_OPT:--fPIC}"
  PIE_CC_OPT="${PIE_CC_OPT:--fPIE}"
  COMMON_LD_OPT="${COMMON_LD_OPT:-$(join_by_space "${ld_flags[@]}")}"
  PIE_LD_OPT="${PIE_LD_OPT:--pie}"
  NGINX_LUAJIT_LD_OPT="${NGINX_LUAJIT_LD_OPT:--Wl,-rpath,/nginx_custom/luajit/lib -L/nginx_custom/luajit/lib}"
  NGINX_CC_OPT="${NGINX_CC_OPT:-$COMMON_CC_OPT $PIC_CC_OPT}"
  NGINX_LD_OPT="${NGINX_LD_OPT:-$COMMON_LD_OPT $NGINX_LUAJIT_LD_OPT}"
  MODSECURITY_CC_OPT="${MODSECURITY_CC_OPT:-$COMMON_CC_OPT $PIC_CC_OPT}"
  MODSECURITY_CXX_OPT="${MODSECURITY_CXX_OPT:-$COMMON_CC_OPT $PIC_CC_OPT}"
  MODSECURITY_LD_OPT="${MODSECURITY_LD_OPT:-$COMMON_LD_OPT}"

  echo "==> COMMON_CC_OPT=$COMMON_CC_OPT"
  echo "==> PIC_CC_OPT=$PIC_CC_OPT"
  echo "==> PIE_CC_OPT=$PIE_CC_OPT"
  echo "==> COMMON_LD_OPT=$COMMON_LD_OPT"
  echo "==> PIE_LD_OPT=$PIE_LD_OPT"
  echo "==> NGINX_LUAJIT_LD_OPT=$NGINX_LUAJIT_LD_OPT"
  echo "==> NGINX_CC_OPT=$NGINX_CC_OPT"
  echo "==> NGINX_LD_OPT=$NGINX_LD_OPT"
}

CI_DIR="${CI_DIR:-$WORKDIR/ci}"
BUILD_INFO_DIR="$CI_DIR"
REPO_LOG="$BUILD_INFO_DIR/repos-versions.txt"

DEPS_LOCK_FILE="${DEPS_LOCK_FILE:-$DEPS_DIR/deps.lock}"
PATCHES_CONF_FILE="${PATCHES_CONF_FILE:-$DEPS_DIR/nginx-patches.conf}"

DEPS_LOCK_URL="${DEPS_LOCK_URL:-https://raw.githubusercontent.com/Easton97-Jens/Easton97-Jens/main/.deps/deps.lock}"
DEPS_LOCK_SHA256_URL="${DEPS_LOCK_SHA256_URL:-${DEPS_LOCK_URL}.sha256}"
PATCHES_CONF_URL="${PATCHES_CONF_URL:-https://raw.githubusercontent.com/Easton97-Jens/Easton97-Jens/main/.deps/nginx-patches.conf}"

DEPS_LOCK_SHA256_FILE="${DEPS_LOCK_SHA256_FILE:-$DEPS_DIR/deps.lock.sha256}"
PATCHES_CONF_SHA256_FILE="${PATCHES_CONF_SHA256_FILE:-$DEPS_DIR/nginx-patches.conf.sha256}"

RUST_TOOLCHAIN="${RUST_TOOLCHAIN:-stable}"

log_err_trap() {
  local exit_code=$?
  local line_no=${1:-$LINENO}
  local error_log="$CI_DIR/error-$CURRENT_STEP.log"

  {
    echo "========================================"
    echo "FEHLER IM STEP: $CURRENT_STEP"
    echo "Exit Code: $exit_code"
    echo "Zeit (UTC): $(date -u)"
    echo "Arbeitsverzeichnis: $(pwd)"
    echo "Zeile: $line_no"
    echo "Letzter Befehl: $BASH_COMMAND"
    echo "========================================"
  } >> "$error_log"

  exit "$exit_code"
}

trap 'log_err_trap "$LINENO"' ERR

echo "==> WORKDIR: $WORKDIR"
echo "==> PREFIX : $PREFIX"
echo "==> SCRIPT_DIR: $SCRIPT_DIR"
echo "==> REPO_ROOT: $REPO_ROOT"
echo "==> DEPS_DIR: $DEPS_DIR"
echo "==> DEPS_LOCK_FILE: $DEPS_LOCK_FILE"
echo "==> DEPS_LOCK_SHA256_FILE: $DEPS_LOCK_SHA256_FILE"
echo "==> PATCHES_CONF_FILE: $PATCHES_CONF_FILE"
echo "==> PATCHES_CONF_SHA256_FILE: $PATCHES_CONF_SHA256_FILE"

sudo mkdir -p "$WORKDIR"
sudo chown "$(id -u)":"$(id -g)" "$WORKDIR"
cd "$WORKDIR"

sudo mkdir -p "$(dirname "$PREFIX")"
sudo chown "$(id -u)":"$(id -g)" "$(dirname "$PREFIX")"

mkdir -p "$CI_DIR"
setup_hardening_flags

is_interactive() {
  [[ -t 0 && -t 1 && -z "${CI:-}" ]]
}

get_token() {
  if [[ -n "${DEPS_TOKEN:-}" ]]; then
    echo "$DEPS_TOKEN"
    return 0
  fi

  if [[ -n "${GITHUB_TOKEN:-}" ]]; then
    echo "$GITHUB_TOKEN"
    return 0
  fi

  if is_interactive; then
    local token
    read -r -s -p "GitHub Token für Remote-Download: " token
    echo
    echo "$token"
    return 0
  fi

  echo ""
}

ensure_token_if_needed() {
  local token
  token="$(get_token)"
  if [[ -z "$token" ]]; then
    if is_interactive; then
      echo "❌ Token-Abfrage fehlgeschlagen (leer)" >&2
    else
      echo "❌ Remote-Download benötigt Token, aber kein DEPS_TOKEN/GITHUB_TOKEN gesetzt und nicht-interaktiv." >&2
    fi
    exit 1
  fi
}

http_get() {
  local url="$1"
  local dest="$2"
  local token="${3:-}"
  local timeout="${HTTP_TIMEOUT:-30}"
  local retries="${HTTP_RETRIES:-5}"

  if command -v curl >/dev/null 2>&1; then
    local args=("-fsSL" "--retry" "$retries" "--retry-delay" "2" "--connect-timeout" "$timeout" "--max-time" "$((timeout * 10))" "-o" "$dest" "$url")
    if [[ -n "$token" ]]; then
      args+=("-H" "Authorization: Bearer $token")
    fi
    curl "${args[@]}" || return $?
    return 0
  fi

  if command -v wget >/dev/null 2>&1; then
    local args=("-q" "--tries=$retries" "--timeout=$timeout" "-O" "$dest" "$url")
    if [[ -n "$token" ]]; then
      args+=("--header=Authorization: Bearer $token")
    fi
    wget "${args[@]}" || return $?
    return 0
  fi

  echo "❌ Weder curl noch wget verfügbar" >&2
  return 1
}

http_get_optional() {
  local url="$1"
  local dest="$2"
  local token="${3:-}"
  local timeout="${HTTP_TIMEOUT:-30}"
  local retries="${HTTP_RETRIES:-3}"

  if command -v curl >/dev/null 2>&1; then
    local args=("-fsSL" "--retry" "$retries" "--retry-delay" "2" "--connect-timeout" "$timeout" "--max-time" "$((timeout * 5))" "-o" "$dest" "$url")
    if [[ -n "$token" ]]; then
      args+=("-H" "Authorization: Bearer $token")
    fi
    curl "${args[@]}" || return 1
    return 0
  fi

  if command -v wget >/dev/null 2>&1; then
    local args=("-q" "--tries=$retries" "--timeout=$timeout" "-O" "$dest" "$url")
    if [[ -n "$token" ]]; then
      args+=("--header=Authorization: Bearer $token")
    fi
    wget "${args[@]}" || return 1
    return 0
  fi

  return 1
}

apply_patch() {
  local patch_file="$1"
  local mode="$2"
  local dry_run="${3:-0}"
  local patch_args=("-p1")

  if [[ "$dry_run" == "1" ]]; then
    patch_args+=("--dry-run")
  fi

  if [[ ! -f "$patch_file" ]]; then
    if [[ "$mode" == "required" ]]; then
      echo "❌ Patch fehlt: $patch_file" >&2
      exit 1
    fi
    echo "⚠️ Patch fehlt (optional): $patch_file"
    return 0
  fi

  if [[ "$mode" == "optional" && "$dry_run" != "1" ]]; then
    if ! patch -p1 --dry-run <"$patch_file"; then
      echo "⚠️ Patch nicht anwendbar (optional, Quellen unverändert): $patch_file"
      return 1
    fi
  fi

  if ! patch "${patch_args[@]}" <"$patch_file"; then
    if [[ "$mode" == "required" ]]; then
      echo "❌ Patch fehlgeschlagen: $patch_file" >&2
      exit 1
    fi
    echo "⚠️ Patch fehlgeschlagen (optional): $patch_file"
    return 1
  fi
}

log_repo_head() {
  local label="$1"
  local repo_dir="$2"
  local source="$3"
  local url="${4:-}"
  local requested_sha="${5:-}"

  echo "==> Dependency $label"
  echo "==> Source: $source"
  [[ -n "$url" ]] && echo "==> URL: $url"
  [[ -n "$requested_sha" ]] && echo "==> Requested SHA: $requested_sha"

  if [[ -d "$repo_dir/.git" ]]; then
    local head
    head="$(git -C "$repo_dir" rev-parse HEAD 2>/dev/null || true)"
    if [[ -n "$head" ]]; then
      echo "==> Checked out HEAD: $head"
    else
      echo "==> Checked out HEAD: unknown"
    fi
  else
    echo "==> Checked out HEAD: repo not found ($repo_dir)"
  fi
}

log_patch_file() {
  local patch_file="$1"
  local target_repo="${2:-$WORKDIR/nginx}"
  local mode="${3:-optional}"

  echo "==> Patch mode: $mode"
  echo "==> Patch file: $patch_file"
  if [[ -f "$patch_file" ]]; then
    echo "==> Patch basename: $(basename "$patch_file")"
    echo "==> Patch sha256: $(sha256sum "$patch_file" | awk '{print $1}')"
  else
    echo "==> Patch file missing: $patch_file"
  fi

  if [[ -d "$target_repo/.git" ]]; then
    local pre_head
    pre_head="$(git -C "$target_repo" rev-parse HEAD 2>/dev/null || true)"
    echo "==> Target repo: $target_repo"
    echo "==> Git HEAD before patch: ${pre_head:-unknown}"
  else
    echo "==> Target repo: $target_repo (git repo not found)"
  fi
}

patch_has_x509_openssl_risk() {
  local patch_file="$1"
  local risk_pattern='X509_get_subject_name|X509_NAME_get_entry|X509_NAME_ENTRY_get_data|X509_NAME[[:space:]]+\*|X509_NAME_ENTRY[[:space:]]+\*|ASN1_STRING[[:space:]]+\*|ngx_proxy_protocol\.c'

  if [[ ! -f "$patch_file" ]]; then
    return 1
  fi

  if grep -nE "$risk_pattern" "$patch_file"; then
    echo "⚠️ Patch contains OpenSSL/X509 risk markers and will be skipped: $patch_file"
    echo "⚠️ Risk markers: X509_get_subject_name, X509_NAME_get_entry, X509_NAME_ENTRY_get_data, X509_NAME *, X509_NAME_ENTRY *, ASN1_STRING *, ngx_proxy_protocol.c"
    return 0
  fi

  return 1
}

extract_nginx_source_version() {
  local nginx_repo="$1"
  local nginx_h="$nginx_repo/src/core/nginx.h"
  local ver_str=""

  if [[ ! -f "$nginx_h" ]]; then
    echo "❌ nginx header nicht gefunden: $nginx_h" >&2
    return 1
  fi

  ver_str="$(awk '/^[[:space:]]*#define[[:space:]]+NGINX_VERSION[[:space:]]+"/ {gsub(/"/,"",$3); print $3; exit}' "$nginx_h")"

  if [[ -n "$ver_str" ]]; then
    echo "$ver_str"
    return 0
  fi

  echo "❌ Konnte NGINX_VERSION nicht aus $nginx_h lesen" >&2
  return 1
}

select_openresty_nginx_patch_dir() {
  local patch_base="$1"
  local nginx_version="$2"
  local nginx_major="${nginx_version%%.*}"
  local nginx_minor=""
  local candidate=""
  local -a available=()
  local -a matches=()

  if [[ ! "$nginx_version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo "❌ Unerwartetes NGINX_VERSION Format: $nginx_version" >&2
    return 1
  fi

  nginx_minor="$(awk -F. '{print $1"."$2}' <<<"$nginx_version")"

  mapfile -t available < <(
    find "$patch_base" -mindepth 1 -maxdepth 1 -type d -printf '%f\n' 2>/dev/null | sort -V
  )

  if [[ -d "$patch_base/$nginx_version" ]]; then
    or_patch_dir="$patch_base/$nginx_version"
    or_patch_version="$nginx_version"
    or_patch_match_mode="exact"
    return 0
  fi

  mapfile -t matches < <(
    printf '%s\n' "${available[@]}" | awk -v mm="$nginx_minor" -F. '$1"."$2 == mm && $1 ~ /^[0-9]+$/ && $2 ~ /^[0-9]+$/ && $3 ~ /^[0-9]+$/ {print}' | sort -V
  )
  if ((${#matches[@]} > 0)); then
    candidate="${matches[-1]}"
    or_patch_dir="$patch_base/$candidate"
    or_patch_version="$candidate"
    or_patch_match_mode="major.minor"
    return 0
  fi

  mapfile -t matches < <(
    printf '%s\n' "${available[@]}" | awk -v major="$nginx_major" -F. '$1 == major && $1 ~ /^[0-9]+$/ && $2 ~ /^[0-9]+$/ && $3 ~ /^[0-9]+$/ {print}' | sort -V
  )
  if ((${#matches[@]} > 0)); then
    candidate="${matches[-1]}"
    or_patch_dir="$patch_base/$candidate"
    or_patch_version="$candidate"
    or_patch_match_mode="major"
    return 0
  fi

  echo "ERROR: no OpenResty nginx patch directory matches Nginx source version $nginx_version" >&2
  echo "ERROR: searched exact '$nginx_version', major+minor '$nginx_minor.x', major '$nginx_major.x.x' under: $patch_base" >&2
  echo "Available OpenResty nginx patch versions:" >&2
  if ((${#available[@]} > 0)); then
    printf '  - %s\n' "${available[@]}" >&2
  else
    echo "  (none found)" >&2
  fi
  return 1
}

log_tarball() {
  local name="$1" src="$2" version="$3"
  echo -e "TARBALL\t${name}\t${src}\t${version}" >> "$REPO_LOG.tmp"
}

write_repo_versions() {
  echo "==> Sammle Repo-Informationen"
  echo -e "type\tname\turl_or_source\tref_or_version" > "$REPO_LOG"

  find "$WORKDIR" -type d -name ".git" | while read -r gitdir; do
    repo_dir="$(dirname "$gitdir")"
    name="$(basename "$repo_dir")"
    url="$(git -C "$repo_dir" remote get-url origin 2>/dev/null || echo unknown)"
    ref="$(git -C "$repo_dir" rev-parse HEAD 2>/dev/null || echo unknown)"
    echo -e "GIT\t${name}\t${url}\t${ref}" >> "$REPO_LOG"
  done

  if [[ -f "$REPO_LOG.tmp" ]]; then
    cat "$REPO_LOG.tmp" >> "$REPO_LOG"
    rm -f "$REPO_LOG.tmp"
  fi

  echo "Build-Info-Datei: $REPO_LOG"
}

verify_checksum() {
  local label="$1"
  local target_file="$2"
  local sha_file="$3"
  local workdir="$4"

  if [[ ! -f "$sha_file" ]]; then
    echo "::warning::SHA256-Datei fehlt, Skip: $sha_file"
    return 0
  fi

  local first_line
  first_line="$(grep -m 1 -E '\S' "$sha_file" || true)"

  if [[ -z "$first_line" ]]; then
    echo "::warning::SHA256-Datei leer, Skip: $sha_file"
    return 0
  fi

  echo "==> Prüfe SHA256 von $label"
  if [[ "$first_line" =~ ^[0-9a-fA-F]{64}[[:space:]]+ ]]; then
    pushd "$workdir" >/dev/null
    if ! sha256sum -c "$sha_file"; then
      popd >/dev/null
      echo "::error::SHA256 mismatch für $label" >&2
      exit 1
    fi
    popd >/dev/null
    echo "==> SHA256 OK"
    return 0
  fi

  if [[ "$first_line" =~ ^[0-9a-fA-F]{64}$ ]]; then
    local expected actual
    expected="$first_line"
    actual="$(sha256sum "$target_file" | awk '{print $1}')"
    if [[ "$expected" != "$actual" ]]; then
      echo "::error::SHA256 mismatch für $label" >&2
      exit 1
    fi
    echo "==> SHA256 OK"
    return 0
  fi

  echo "::error::SHA256-Datei hat unbekanntes Format: $sha_file" >&2
  exit 1
}

verify_patches_conf_sha() {
  local file="$1"

  verify_checksum "nginx-patches.conf" "$file" "$PATCHES_CONF_SHA256_FILE" "$REPO_ROOT"
}

resolve_deps_file() {
  local local_file="$1"
  local remote_url="$2"
  local work_name="$3"
  local out_var="$4"
  local token=""

  if [[ -f "$local_file" && "${REMOTE_DEPS:-0}" != "1" ]]; then
    printf -v "$out_var" "%s" "$local_file"
    return 0
  fi

  if [[ "${REMOTE_DEPS:-0}" == "1" || ! -f "$local_file" ]]; then
    ensure_token_if_needed
    token="$(get_token)"

    local target_dir="$WORKDIR/.deps"
    local target_file="$target_dir/$work_name"
    mkdir -p "$target_dir"

    echo "==> Lade $work_name von URL: $remote_url"
    http_get "$remote_url" "$target_file" "$token"

    printf -v "$out_var" "%s" "$target_file"
    return 0
  fi
}

ensure_deps_lock() {
  local use_remote="false"
  local deps_lock_source="local"
  local deps_lock_sha_file="$DEPS_LOCK_SHA256_FILE"

  if [[ "${REMOTE_DEPS:-0}" == "1" || ! -f "$DEPS_LOCK_FILE" ]]; then
    use_remote="true"
    deps_lock_source="remote"
  fi

  echo "==> deps.lock Quelle: $deps_lock_source"

  if [[ "$use_remote" == "true" ]]; then
    ensure_token_if_needed
    local token
    token="$(get_token)"

    local target_dir="$WORKDIR/.deps"
    local target_file="$target_dir/deps.lock"
    local target_sha="$target_dir/deps.lock.sha256"
    mkdir -p "$target_dir"

    echo "==> deps.lock URL: $DEPS_LOCK_URL"
    http_get "$DEPS_LOCK_URL" "$target_file" "$token"

    echo "==> Versuche deps.lock.sha256 zu laden: $DEPS_LOCK_SHA256_URL"
    if http_get_optional "$DEPS_LOCK_SHA256_URL" "$target_sha" "$token"; then
      deps_lock_sha_file="$target_sha"
      echo "==> Verwende remote SHA256-Datei: $deps_lock_sha_file"
    else
      echo "::warning::Remote SHA256 nicht verfügbar, Skip verification (${DEPS_LOCK_SHA256_URL})"
      deps_lock_sha_file="$target_sha"
    fi

    DEPS_LOCK="$target_file"
  else
    echo "==> deps.lock Pfad: $DEPS_LOCK_FILE"
    DEPS_LOCK="$DEPS_LOCK_FILE"
  fi

  if [[ ! -f "$DEPS_LOCK" ]]; then
    echo "❌ deps.lock nicht gefunden: $DEPS_LOCK" >&2
    exit 1
  fi

  echo "==> deps.lock SHA256-Datei: $deps_lock_sha_file"
  verify_checksum "deps.lock" "$DEPS_LOCK" "$deps_lock_sha_file" "$REPO_ROOT"
}

ensure_patches_conf() {
  resolve_deps_file "$PATCHES_CONF_FILE" "$PATCHES_CONF_URL" "nginx-patches.conf" PATCHES_CONF

  if [[ ! -f "$PATCHES_CONF" ]]; then
    echo "⚠️ nginx-patches.conf nicht gefunden: $PATCHES_CONF" >&2
    return 0
  fi

  verify_patches_conf_sha "$PATCHES_CONF"
}

deps_get() {
  local name="$1" field="$2"

  if [[ ! -f "${DEPS_LOCK:-}" ]]; then
    echo ""
    return 0
  fi

  if [[ "$field" == "url" ]]; then
    awk -F'\t' -v n="$name" '$1=="git" && $2==n {print $3; exit}' "$DEPS_LOCK"
  else
    awk -F'\t' -v n="$name" '$1=="git" && $2==n {print $5; exit}' "$DEPS_LOCK"
  fi
}

load_patch_keys_from_config() {
  ensure_patches_conf

  local cfg="$PATCHES_CONF"
  PATCH_KEYS=""

  echo "==> Lade Patch-Keys aus Config: $cfg"

  if [[ ! -f "$cfg" ]]; then
    echo "⚠️ Patch-Config nicht gefunden: $cfg – es werden keine Nginx-Patches aus Config angewendet"
    return 0
  fi

  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line#"${line%%[![:space:]]*}"}"
    line="${line%"${line##*[![:space:]]}"}"

    [[ -z "$line" ]] && continue
    [[ "${line:0:1}" == "#" ]] && continue

    if [[ -z "$PATCH_KEYS" ]]; then
      PATCH_KEYS="$line"
    else
      PATCH_KEYS+=" $line"
    fi
  done < "$cfg"

  echo "==> Patch-Keys aus Config: ${PATCH_KEYS:-<keine>}"
}

step_rust() {
  CURRENT_STEP="Rust"
  echo "==> [Rust] Starte Rust-Initialisierung (User: $(whoami))"

  export PATH="$HOME/.cargo/bin:$PATH"

  if command -v rustup >/dev/null 2>&1 && command -v cargo >/dev/null 2>&1; then
    echo "==> [Rust] rustup & cargo bereits vorhanden"
  else
    echo "==> [Rust] rustup/cargo fehlen – versuche Installation per apt"

    if command -v apt-get >/dev/null 2>&1; then
      sudo apt-get update -y
      sudo apt-get install -y rustc cargo || true
      sudo apt-get install -y rustup || true
    fi

    export PATH="$HOME/.cargo/bin:$PATH"

    if ! command -v rustup >/dev/null 2>&1; then
      echo "==> [Rust] rustup nicht via apt verfügbar – nutze rustup-init"
      local rustup_init
      rustup_init="$WORKDIR/rustup-init"

      if command -v curl >/dev/null 2>&1; then
        curl --proto '=https' --proto-redir '=https' -fsSL -o "$rustup_init" "https://static.rust-lang.org/rustup/dist/$(uname -m)-unknown-linux-gnu/rustup-init"
      elif command -v wget >/dev/null 2>&1; then
        wget --max-redirect=0 -q -O "$rustup_init" "https://static.rust-lang.org/rustup/dist/$(uname -m)-unknown-linux-gnu/rustup-init"
      else
        echo "❌ Weder curl noch wget verfügbar (rustup-init Download unmöglich)" >&2
        exit 1
      fi

      chmod +x "$rustup_init"
      "$rustup_init" -y --default-toolchain "$RUST_TOOLCHAIN"
      export PATH="$HOME/.cargo/bin:$PATH"
    fi

    if command -v rustup >/dev/null 2>&1 && ! command -v cargo >/dev/null 2>&1; then
      echo "==> [Rust] cargo fehlt trotz rustup – installiere Toolchain"
      rustup toolchain install "$RUST_TOOLCHAIN"
      rustup default "$RUST_TOOLCHAIN"
      export PATH="$HOME/.cargo/bin:$PATH"
    fi
  fi

  if command -v rustup >/dev/null 2>&1; then
    echo "==> [Rust] Stelle Toolchain '$RUST_TOOLCHAIN' sicher"
    rustup toolchain install "$RUST_TOOLCHAIN" || true
    rustup default "$RUST_TOOLCHAIN" || true
  fi

  echo "==> [Rust] Versionen:"
  rustc --version || true
  cargo --version || true
  rustup --version || true

  echo "✅ [Rust] Rust Setup abgeschlossen"
}

require_rust() {
  echo "$BUILD_LOG_SEPARATOR"
  echo "==> [Rust-Check][DEBUG] Prüfe Rust-Umgebung (User)"
  echo "$BUILD_LOG_SEPARATOR"

  export PATH="$HOME/.cargo/bin:$PATH"

  echo "==> [Rust-Check][DEBUG] Benutzer:"
  whoami

  echo
  echo "==> [Rust-Check][DEBUG] PATH (User):"
  echo "$PATH"

  echo
  echo "==> [Rust-Check][DEBUG] which cargo (User):"
  which cargo || echo "!! cargo NICHT im PATH (User)"

  echo
  echo "==> [Rust-Check][DEBUG] which rustup (User):"
  which rustup || echo "!! rustup NICHT im PATH (User)"

  echo
  echo "==> [Rust-Check][DEBUG] Aktive Toolchain (User):"
  rustup show active-toolchain || echo "!! Kein aktiver Toolchain (User)"

  echo
  echo "==> [Rust-Check][DEBUG] cargo --version (User):"
  cargo --version || echo "!! cargo nicht lauffähig (User)"

  if ! command -v cargo >/dev/null 2>&1 || ! rustup show active-toolchain >/dev/null 2>&1; then
    echo
    echo "⚠️ [Rust-Check] Rust unvollständig – starte step_rust"
    step_rust
    export PATH="$HOME/.cargo/bin:$PATH"
  fi

  echo
  echo "✅ [Rust-Check] Rust OK für User"
  echo "$BUILD_LOG_SEPARATOR"
}

step_luajit() {
  CURRENT_STEP="LuaJIT2"
  echo "==> LuaJIT2 bauen (deps.lock, außerhalb nginx)"

  local name="luajit2"
  local src_base="${DEPS_SRC_DIR:-$WORKDIR/deps-src}"
  local src_dir="$src_base/$name"

  if [[ ! -f "${DEPS_LOCK:-}" ]]; then
    echo "❌ deps.lock nicht gefunden: ${DEPS_LOCK:-<leer>}" >&2
    exit 1
  fi

  local url sha
  url="$(deps_get "$name" url)"
  sha="$(deps_get "$name" sha)"

  if [[ -z "$url" || -z "$sha" ]]; then
    echo "❌ Kein deps.lock Eintrag für '$name' gefunden." >&2
    echo "   Bitte in .deps/deps.lock hinzufügen (name muss genau '$name' sein)." >&2
    exit 1
  fi

  mkdir -p "$src_base"
  rm -rf "$src_dir"

  echo "==> Clone $name ($url) nach $src_dir"
  git clone --recurse-submodules "$url" "$src_dir"

  echo "==> Pin $name auf Commit $sha"
  git -C "$src_dir" fetch --quiet origin "$sha" || true
  git -C "$src_dir" checkout -q "$sha"
  git -C "$src_dir" submodule update --init --recursive

  cd "$src_dir"
  make PREFIX=/nginx_custom/luajit
  make install PREFIX=/nginx_custom/luajit

  export LUAJIT_LIB=/nginx_custom/luajit/lib
  export LUAJIT_INC=/nginx_custom/luajit/include/luajit-2.1

  echo "==> LuaJIT2 installiert: LUAJIT_LIB=$LUAJIT_LIB, LUAJIT_INC=$LUAJIT_INC"
}

step_modsecurity() {
  CURRENT_STEP="ModSecurity"
  echo "==> ModSecurity (libmodsecurity) bauen (deps.lock, außerhalb nginx)"

  local name="ModSecurity"
  local src_base="${DEPS_SRC_DIR:-$WORKDIR/deps-src}"
  local src_dir="$src_base/$name"
  local prefix_modsec="/usr/local/modsecurity"

  if [[ ! -f "${DEPS_LOCK:-}" ]]; then
    echo "❌ deps.lock nicht gefunden: ${DEPS_LOCK:-<leer>}" >&2
    exit 1
  fi

  local url sha
  url="$(deps_get "$name" url)"
  sha="$(deps_get "$name" sha)"

  if [[ -z "$url" || -z "$sha" ]]; then
    echo "❌ Kein deps.lock Eintrag für '$name' gefunden." >&2
    echo "   Bitte in .deps/deps.lock hinzufügen (name muss genau '$name' sein)." >&2
    exit 1
  fi

  mkdir -p "$src_base"
  rm -rf "$src_dir"

  echo "==> Clone $name ($url) nach $src_dir"
  git clone --recurse-submodules "$url" "$src_dir"

  echo "==> Pin $name auf Commit $sha"
  git -C "$src_dir" fetch --quiet origin "$sha" || true
  git -C "$src_dir" checkout -q "$sha"
  git -C "$src_dir" submodule update --init --recursive

  cd "$src_dir"

  echo "==> Build vorbereiten (build.sh)"
  sh build.sh

  if [[ "${ENABLE_MODSECURITY_HARDENING}" == "1" ]]; then
    export CC="${CC:-clang}"
    export CXX="${CXX:-clang++}"
    export CFLAGS="$MODSECURITY_CC_OPT"
    export CXXFLAGS="$MODSECURITY_CXX_OPT"
    export LDFLAGS="$MODSECURITY_LD_OPT"
    echo "==> [ModSecurity] CC=$CC"
    echo "==> [ModSecurity] CXX=$CXX"
    echo "==> [ModSecurity] CFLAGS=$CFLAGS"
    echo "==> [ModSecurity] CXXFLAGS=$CXXFLAGS"
    echo "==> [ModSecurity] LDFLAGS=$LDFLAGS"
  else
    echo "==> [ModSecurity] hardening disabled"
  fi

  echo "==> Konfigurieren (Prefix: $prefix_modsec)"
  ./configure \
    --enable-debug-logs \
    --with-pcre2 \
    --with-lmdb \
    --with-libxml \
    --with-lua \
    --with-curl=/usr/bin/curl-config \
    --with-yajl \
    --prefix="$prefix_modsec"

  make -j"$(nproc)"
  sudo make install

  export LIB_MODSECURITY="$prefix_modsec"
  export LD_LIBRARY_PATH="$LIB_MODSECURITY/lib:${LD_LIBRARY_PATH:-}"

  echo "==> ModSecurity installiert: LIB_MODSECURITY=$LIB_MODSECURITY"
}

step_openresty_patches() {
  CURRENT_STEP="Patches"
  cd "$WORKDIR"

  local src_base="${DEPS_SRC_DIR:-$WORKDIR/deps-src}"
  mkdir -p "$src_base"

  echo "==> Verwende PATCH_DIR: $PATCH_DIR"
  mkdir -p "$PATCH_DIR"

  clone_pinned_or_fallback() {
    local name="$1" url_fallback="$2" dest="$3"
    local url sha
    url="$(deps_get "$name" url)"
    sha="$(deps_get "$name" sha)"

    rm -rf "$dest"

    if [[ -n "$url" && -n "$sha" ]]; then
      echo "==> Clone $name (pinned aus deps.lock) -> $dest"
      git clone --recurse-submodules "$url" "$dest"
      git -C "$dest" fetch --quiet origin "$sha" || true
      git -C "$dest" checkout -q "$sha"
      git -C "$dest" submodule update --init --recursive
      log_repo_head "$name" "$dest" "deps.lock" "$url" "$sha"
    else
      echo "==> Clone $name (fallback URL) -> $dest"
      git clone --recurse-submodules "$url_fallback" "$dest"
      log_repo_head "$name" "$dest" "fallback URL" "$url_fallback"
    fi
  }

  if [[ "$ENABLE_OPENRESTY_PATCHES" == "1" ]]; then
    echo "==> OpenResty patches enabled"
    echo "==> Clone OpenResty und ermittle Patch-Verzeichnis"
    clone_pinned_or_fallback "openresty" "https://github.com/openresty/openresty.git" "$src_base/openresty"

    local or_patch_base="$src_base/openresty/patches/nginx"
    local or_patch_dir=""
    local or_patch_version=""
    local or_patch_match_mode=""
  else
    echo "==> OpenResty patches disabled"
  fi

  if [[ "$ENABLE_TLS_DYN_SIZE" == "1" ]]; then
    echo "==> TLS dynamic records enabled"
    echo "==> Clone ngx_http_tls_dyn_size (Ziel bleibt $WORKDIR/ngx_http_tls_dyn_size)"
    clone_pinned_or_fallback "ngx_http_tls_dyn_size" "https://github.com/nginx-modules/ngx_http_tls_dyn_size.git" "$WORKDIR/ngx_http_tls_dyn_size"
  else
    echo "==> TLS dynamic records disabled"
  fi

  echo "==> Clone nginx (Ziel bleibt $WORKDIR/nginx)"
  clone_pinned_or_fallback "nginx" "https://github.com/nginx/nginx.git" "$WORKDIR/nginx"

  if [[ "$ENABLE_OPENRESTY_PATCHES" == "1" ]]; then
    local nginx_source_version=""
    nginx_source_version="$(extract_nginx_source_version "$WORKDIR/nginx")"

    if ! select_openresty_nginx_patch_dir "$or_patch_base" "$nginx_source_version"; then
      exit 1
    fi

    echo "==> Nginx source version: $nginx_source_version"
    echo "==> OpenResty nginx patch version: $or_patch_version"
    echo "==> Patch version match mode: $or_patch_match_mode"
    echo "==> OpenResty nginx patch dir: $or_patch_dir"

    if [[ "$or_patch_match_mode" == "major.minor" ]]; then
      echo "==> OpenResty nginx patch fallback: using highest $or_patch_version patch from same major+minor series for Nginx $nginx_source_version"
    elif [[ "$or_patch_match_mode" == "major" ]]; then
      echo "⚠️ OpenResty nginx patch fallback: using highest $or_patch_version patch from same major series for Nginx $nginx_source_version; this may not exactly match the Nginx source version"
    fi

    echo "==> Kopiere OpenResty nginx patches: $or_patch_dir -> $PATCH_DIR"
    cp -a "$or_patch_dir"/. "$PATCH_DIR/"
  fi
}

step_modules_deps() {
  CURRENT_STEP="Module"
  echo "==> Module & Dependencies clonen (deps.lock)"
  cd "$WORKDIR/nginx"

  mkdir -p objs/lib
  cd objs/lib

  clone_pinned() {
    local name="$1"
    local dest="${2:-$name}"

    local url sha
    url="$(deps_get "$name" url)"
    sha="$(deps_get "$name" sha)"

    if [[ -z "$url" || -z "$sha" ]]; then
      echo "❌ Kein deps.lock Eintrag für '$name' gefunden." >&2
      exit 1
    fi

    rm -rf "$dest"
    echo "==> Clone $name ($url) -> $dest"
    git clone --recurse-submodules "$url" "$dest"
    echo "==> Pin $name auf Commit $sha"
    git -C "$dest" fetch --quiet origin "$sha" || true
    git -C "$dest" checkout -q "$sha"
    git -C "$dest" submodule update --init --recursive
  }

  clone_pinned "nginx-otel"                      "nginx-otel"
  clone_pinned "openssl"                         "openssl"
  clone_pinned "njs"                             "njs"
  clone_pinned "ngx_brotli"                      "ngx_brotli"
  clone_pinned "ngx-fancyindex"                  "ngx-fancyindex"
  clone_pinned "headers-more-nginx-module"       "headers-more-nginx-module"
  clone_pinned "ngx_devel_kit"                   "ngx_devel_kit"
  clone_pinned "lua-nginx-module"                "lua-nginx-module"
  clone_pinned "ModSecurity-nginx"               "ModSecurity-nginx"
  clone_pinned "lua-resty-core"                  "lua-resty-core"
  clone_pinned "xss-nginx-module"                "xss-nginx-module"
  clone_pinned "lua-resty-lrucache"              "lua-resty-lrucache"
  clone_pinned "ngx_http_geoip2_module"          "ngx_http_geoip2_module"
  clone_pinned "nginx-rtmp-module"               "nginx-rtmp-module"
  clone_pinned "nginx-ntlm-module"               "nginx-ntlm-module"
  clone_pinned "nginx-module-vts"                "nginx-module-vts"
  clone_pinned "nginx-fips-check-module"         "nginx-fips-check-module"
  clone_pinned "stream-lua-nginx-module"         "stream-lua-nginx-module"
  clone_pinned "nginx-module-sts"                "nginx-module-sts"
  clone_pinned "nginx-module-stream-sts"         "nginx-module-stream-sts"
  clone_pinned "ngx_waf"                         "ngx_waf"
  clone_pinned "zstd-nginx-module"               "zstd-nginx-module"
  clone_pinned "ngx_unbrotli"                    "ngx_unbrotli"
  clone_pinned "nginx-auth-ldap"                 "nginx-auth-ldap"
  clone_pinned "nginx-acme"                      "nginx-acme"
  clone_pinned "lua-resty-websocket"             "lua-resty-websocket"
  clone_pinned "lua-cjson"                       "lua-cjson"
  clone_pinned "lua-resty-string"                "lua-resty-string"
  clone_pinned "lua-resty-openidc"               "lua-resty-openidc"
  clone_pinned "ngx_http_unzstd_filter_module"    "ngx_http_unzstd_filter_module"
     
  clone_pinned "pcre2" "pcre2-src"
  echo "==> Stelle PCRE2 unter ./pcre bereit (Source-Layout wie bisher)"
  rm -rf pcre
  mkdir -p pcre
  cp -a pcre2-src/. pcre/

  echo "==> Hole zlib Tarball"
  rm -f zlib-1.3.2.tar.gz

  ZLIB_URL="https://github.com/madler/zlib/releases/download/v1.3.2/zlib-1.3.2.tar.gz"
  local zlib_sha256="${ZLIB_SHA256:-bb329a0a2cd0274d05519d61c667c062e06990d72e125ee2dfa8de64f0119d16}"

  http_get "$ZLIB_URL" zlib-1.3.2.tar.gz || {
    echo "❌ zlib Download fehlgeschlagen" >&2
    exit 1
  }

  echo "==> Prüfe ZLIB_SHA256"
  printf '%s  %s\n' "$zlib_sha256" zlib-1.3.2.tar.gz | sha256sum -c -

  log_tarball "zlib" "https://zlib.net" "1.3.2"
  echo "==> Entpacke zlib"

  if [[ ! -f zlib-1.3.2.tar.gz ]]; then
    echo "❌ zlib-1.3.2.tar.gz nicht gefunden – Abbruch" >&2
    exit 1
  fi

  if ! tar -tzf zlib-1.3.2.tar.gz >/dev/null; then
    echo "❌ zlib-1.3.2.tar.gz ist beschädigt oder kein gültiges gzip-Archiv" >&2
    exit 1
  fi

  rm -rf zlib
  mkdir -p zlib
  tar --strip-components=1 -xzf zlib-1.3.2.tar.gz -C zlib

  if [[ ! -f zlib/configure ]]; then
    echo "❌ zlib Entpacken fehlgeschlagen (configure nicht gefunden)" >&2
    exit 1
  fi

  echo "✅ zlib erfolgreich entpackt nach: $(pwd)/zlib"

  cd "$WORKDIR/nginx"
}

step_apply_patches() {
  CURRENT_STEP="Patches_nginx"
  cd "$WORKDIR/nginx"

  echo "==> Wende Nginx-Patches an (Config-gesteuert, best effort)"
  echo "   PATCH_DIR    : $PATCH_DIR"
  echo "   PATCHES_CONF : ${PATCHES_CONF:-}" 

  if [[ "$ENABLE_TLS_DYN_SIZE" == "1" ]]; then
    echo "==> TLS dynamic records enabled"
    local tls_patch=""
    tls_patch="$(find "$WORKDIR/ngx_http_tls_dyn_size" -type f -name 'nginx__dynamic_tls_records_*.patch' | sort -V | tail -n 1 || true)"

    if [[ -n "$tls_patch" && -f "$tls_patch" ]]; then
      echo "==> Verwende TLS Patch: $(basename "$tls_patch")"
      log_patch_file "$tls_patch" "$WORKDIR/nginx" "optional"
      if patch_has_x509_openssl_risk "$tls_patch"; then
        echo "⚠️ Optionaler TLS Patch übersprungen (OpenSSL/X509 risk markers): $(basename "$tls_patch")"
      elif apply_patch "$tls_patch" optional; then
        git -C "$WORKDIR/nginx" status --short || true
        git -C "$WORKDIR/nginx" diff --stat || true
      else
        echo "⚠️ Optionaler Patch fehlgeschlagen, Build läuft weiter: $(basename "$tls_patch")"
      fi
    else
      echo "==> No TLS dynamic records patch found"
    fi
  else
    echo "==> TLS dynamic records disabled"
  fi

  if [[ "$ENABLE_OPENRESTY_PATCHES" != "1" ]]; then
    echo "==> OpenResty patch keys disabled"
    return 0
  fi
  echo "==> OpenResty patches enabled"

  if [[ ! -d "$PATCH_DIR" ]]; then
    echo "⚠️ Patch-Verzeichnis existiert nicht: $PATCH_DIR – keine weiteren Patches"
    return 0
  fi

  if [[ -z "${PATCH_KEYS:-}" ]]; then
    load_patch_keys_from_config
  else
    echo "==> PATCH_KEYS ist bereits per ENV gesetzt: $PATCH_KEYS"
  fi

  if [[ -z "${PATCH_KEYS:-}" ]]; then
    echo "⚠️ Keine Patch-Keys definiert – es werden keine Nginx-Patches aus Config angewendet"
    return 0
  fi

  local failed=()

  for key in $PATCH_KEYS; do
    echo "==> Suche Patch für Key: $key"

    mapfile -t candidates < <(
      find "$PATCH_DIR" -maxdepth 1 -type f -name "nginx-*-${key}.patch" 2>/dev/null | sort -V
    )

    if ((${#candidates[@]} == 0)); then
      echo "⚠️ Kein Patch für Key '$key' gefunden (Pattern: nginx-*-${key}.patch)"
      failed+=("$key (not found)")
      continue
    fi

    local chosen="${candidates[-1]}"
    echo "==> Wähle Patch: $(basename "$chosen")"
    log_patch_file "$chosen" "$WORKDIR/nginx" "optional"

    if patch_has_x509_openssl_risk "$chosen"; then
      echo "⚠️ Optionaler Patch übersprungen (OpenSSL/X509 risk markers): $(basename "$chosen")"
      failed+=("$key (skipped x509/openssl risk)")
      continue
    fi

    if ! apply_patch "$chosen" optional; then
      echo "⚠️ Optionaler Patch fehlgeschlagen, Build läuft weiter: $(basename "$chosen")"
      failed+=("$key (apply failed)")
      continue
    fi

    git -C "$WORKDIR/nginx" status --short || true
    git -C "$WORKDIR/nginx" diff --stat || true
  done

  if ((${#failed[@]} > 0)); then
    echo "⚠️ Einige Patches konnten nicht angewendet werden:"
    printf '   - %s\n' "${failed[@]}"
  else
    echo "✅ Alle aus Config gewünschten Patches wurden erfolgreich angewendet"
  fi
}

step_configure_nginx() {
  CURRENT_STEP="configure_nginx"
  cd "$WORKDIR/nginx"

  require_rust

  echo "==> Setze LuaJIT-Umgebung für ./auto/configure"

  LUAJIT_PREFIX="${LUAJIT_PREFIX:-/nginx_custom/luajit}"
  export LUAJIT_LIB="$LUAJIT_PREFIX/lib"
  export LUAJIT_INC="$LUAJIT_PREFIX/include/luajit-2.1"
  export LIB_MODSECURITY=/usr/local/modsecurity

  echo "  LUAJIT_LIB = $LUAJIT_LIB"
  echo "  LUAJIT_INC = $LUAJIT_INC"
  echo "  LIB_MODSECURITY = $LIB_MODSECURITY"
  ls -R "$LUAJIT_PREFIX" || echo "WARNUNG: LuaJIT-Prefix-Verzeichnis nicht gefunden"

  echo "==> Konfiguriere Nginx"

  local nginx_cc_opt="$NGINX_CC_OPT"
  local nginx_ld_opt="$NGINX_LD_OPT"
  if [[ "${ENABLE_PIE_BINARY}" == "1" ]]; then
    nginx_cc_opt="$COMMON_CC_OPT $PIC_CC_OPT $PIE_CC_OPT"
    nginx_ld_opt="$COMMON_LD_OPT $NGINX_LUAJIT_LD_OPT $PIE_LD_OPT"
  fi

  local configure_args=(
    --with-cc=clang
    --with-debug
    --sbin-path=/nginx_custom/nginx
    --prefix=/nginx_custom/nginx
    --modules-path=modules
    --conf-path=conf/nginx.conf
    --pid-path=logs/nginx.pid
    --http-log-path=logs/access.log
    --error-log-path=logs/error.log
    --http-client-body-temp-path=temp/client_body_temp
    --http-proxy-temp-path=temp/proxy_temp
    --http-fastcgi-temp-path=temp/fastcgi_temp
    --http-scgi-temp-path=temp/scgi_temp
    --http-uwsgi-temp-path=temp/uwsgi_temp
    --with-pcre=objs/lib/pcre
    --with-cc-opt="$nginx_cc_opt"
    --with-ld-opt="$nginx_ld_opt"
    --with-compat
    --without-select_module
    --without-poll_module
    --without-http_ssi_module
    --without-http_memcached_module
    --with-file-aio
    --with-zlib=objs/lib/zlib
    --with-openssl=objs/lib/openssl
    --with-openssl-opt="no-shared enable-tls1_2 enable-tls1_3 enable-cmp enable-cms enable-ts enable-rfc3779 enable-sm2 enable-sm3 enable-sm4 enable-srtp enable-srp enable-psk enable-fips enable-ktls enable-ec_nistp_64_gcc_128 enable-quic enable-fips-securitychecks enable-fips-post enable-tfo enable-zlib"
    --with-pcre-jit
    --with-stream
    --with-stream_ssl_module
    --with-stream_ssl_preread_module
    --with-http_v2_module
    --with-http_v3_module
    --with-stream_realip_module
    --with-http_ssl_module
    --with-http_realip_module
    --with-http_gunzip_module
    --with-http_addition_module
    --with-http_gzip_static_module
    --with-http_auth_request_module
    --with-http_sub_module
    --with-http_stub_status_module
    --with-libatomic
    --with-http_degradation_module
    --with-http_dav_module
    --with-http_mp4_module
    --with-http_random_index_module
    --with-http_slice_module
    --with-http_xslt_module
    --with-http_image_filter_module
    --with-cpp_test_module
    --add-module=objs/lib/ModSecurity-nginx
    --add-module=objs/lib/ngx_http_geoip2_module
    --add-module=objs/lib/ngx_brotli
    --add-module=objs/lib/ngx-fancyindex
    --add-module=objs/lib/nginx-rtmp-module 
    --add-module=objs/lib/njs/nginx 
    --add-module=objs/lib/headers-more-nginx-module
    --add-module=objs/lib/ngx_devel_kit
    --add-module=objs/lib/nginx-module-vts
    --add-module=objs/lib/nginx-module-sts
    --add-module=objs/lib/nginx-module-stream-sts
    --add-module=objs/lib/lua-nginx-module
    --add-module=objs/lib/zstd-nginx-module
    --add-module=objs/lib/ngx_unbrotli
    --add-module=objs/lib/nginx-auth-ldap
    --add-module=objs/lib/xss-nginx-module
    --add-module=objs/lib/nginx-ntlm-module
    --add-module=objs/lib/nginx-acme
    --add-module=objs/lib/ngx_http_unzstd_filter_module
  )

  if [[ "${ENABLE_DYNAMIC_MAIL}" == "1" ]]; then
    configure_args+=(--with-mail=dynamic)
    echo "==> ENABLE_DYNAMIC_MAIL=1, building mail as dynamic module with -fPIC"
  else
    configure_args+=(--with-mail)
    echo "==> ENABLE_DYNAMIC_MAIL=0, using static mail module"
  fi

  if [[ "${ENABLE_PCRE_CONF_OPT}" == "1" ]]; then
    configure_args+=(--with-pcre-conf-opt=" --enable-pcre2-16 --enable-pcre2-32 --enable-valgrind --enable-jit-sealloc")
  else
    echo "==> ENABLE_PCRE_CONF_OPT=0, skip --with-pcre-conf-opt"
  fi

  ./auto/configure "${configure_args[@]}" 2>&1 | tee "$BUILD_INFO_DIR/nginx-configure.log"

  echo "==> Configure-Validierung: ./objs/nginx -V"
  ./objs/nginx -V 2>&1 | tee "$BUILD_INFO_DIR/nginx-version.log" || true

  echo "$BUILD_LOG_SEPARATOR"
  echo "==> LINKER-DIAGNOSE NACH ./auto/configure"
  echo "==> (Aus objs/Makefile extrahiert)"
  echo "--------------------------------------------------"

  if [[ -f objs/Makefile ]]; then
    echo "==> CC:"
    grep -E '^CC\s*=' objs/Makefile || echo "CC nicht gefunden"

    echo
    echo "==> LD:"
    grep -E '^LD\s*=' objs/Makefile || echo "LD nicht gefunden"

    echo
    echo "==> CORE LIBS:"
    grep -E '^CORE_LIBS\s*=' objs/Makefile || echo "CORE_LIBS nicht gefunden"

    echo
    echo "==> ALL LIBS:"
    grep -E '^-l| -l' objs/Makefile | head -n 20
  else
    echo "!! objs/Makefile NICHT gefunden – keine Linker-Diagnose möglich"
  fi

  echo "$BUILD_LOG_SEPARATOR"
}

step_build_nginx() {
  CURRENT_STEP="bauen_nginx"
  cd "$WORKDIR/nginx"

  require_rust

  echo "==> Setze LuaJIT-Umgebung für ./auto/configure"

  LUAJIT_PREFIX="${LUAJIT_PREFIX:-/nginx_custom/luajit}"
  export LUAJIT_LIB="$LUAJIT_PREFIX/lib"
  export LUAJIT_INC="$LUAJIT_PREFIX/include/luajit-2.1"
  export LIB_MODSECURITY=/usr/local/modsecurity

  echo "  LUAJIT_LIB = $LUAJIT_LIB"
  echo "  LUAJIT_INC = $LUAJIT_INC"
  echo "  LIB_MODSECURITY = $LIB_MODSECURITY"
  ls -R "$LUAJIT_PREFIX" || echo "WARNUNG: LuaJIT-Prefix-Verzeichnis nicht gefunden"

  echo "==> Baue Nginx (verbose, damit Linker-Zeile sichtbar ist)"
  echo "==> Befehl: make -j$(nproc) V=1"

  make  V=1 2>&1 | tee "$BUILD_INFO_DIR/nginx-make-V1.log"

  echo "==> Build-Log (mit Linker-Zeile) gespeichert in: $BUILD_INFO_DIR/nginx-make-V1.log"
  echo "==> Build-Validierung: file objs/nginx"
  file objs/nginx | tee "$BUILD_INFO_DIR/nginx-file.log"
  echo "==> Build-Validierung: ldd objs/nginx"
  ldd objs/nginx | tee "$BUILD_INFO_DIR/nginx-ldd.log" || true
}

step_install_nginx() {
  CURRENT_STEP="installieren_nginx"

  require_rust

  cd "$WORKDIR/nginx"
  echo "==> Installiere Nginx"
  make install
}

step_install_lua_resty() {
  CURRENT_STEP="installieren_lua-resty"
  echo "==> Installiere lua-resty-*"
  cd "$WORKDIR/nginx/objs/lib/lua-resty-core"
  make install LUA_LIB_DIR=/nginx_custom/nginx/lualib
  cd ../lua-resty-lrucache
  make install LUA_LIB_DIR=/nginx_custom/nginx/lualib
}

step_openappsec_attachment_all() {
  CURRENT_STEP="openappsec-attachment"
  echo "==> Installiere openappsec Attachment (clone + build + install)"

  local name="openappsec-attachment"
  local url sha

  url="$(deps_get "$name" url)"
  sha="$(deps_get "$name" sha)"

  if [[ -z "$url" || -z "$sha" ]]; then
    echo "❌ Kein deps.lock-Eintrag für '$name' gefunden!" >&2
    echo "   (Beispiel – TABs, keine Spaces):" >&2
    printf "   git\topenappsec-attachment\thttps://github.com/openappsec/attachment.git\tcommit\t<commit-sha>\n" >&2
    exit 1
  fi

  cd "$WORKDIR"
  rm -rf openappsec-attachment
  echo "==> Klone $name ($url)"
  git clone --recurse-submodules "$url" openappsec-attachment
  git -C openappsec-attachment fetch --quiet origin "$sha" || true
  git -C openappsec-attachment checkout -q "$sha"
  git -C openappsec-attachment submodule update --init --recursive

  local attach_dir="$WORKDIR/openappsec-attachment"
  echo "📂 Repo bereit: $attach_dir"

  local nginx_src_path="$WORKDIR/nginx"

  if [[ ! -d "$nginx_src_path" ]]; then
    echo "❌ Fehler – NGINX-Source wurde nicht gefunden: $nginx_src_path" >&2
    exit 1
  fi

  if [[ "$nginx_src_path" == "/src/nginx" ]]; then
    echo "==> NGINX-Source liegt bereits unter /src/nginx – kein Symlink nötig"
  else
    echo "==> Linke eigenen NGINX-Source → /src/nginx"
    sudo mkdir -p /src
    sudo rm -rf /src/nginx
    sudo ln -s "$nginx_src_path" /src/nginx
  fi

  local root_cmake="$attach_dir/CMakeLists.txt"
  if [[ -f "$root_cmake" ]]; then
    echo "==> Passe CMakeLists.txt (Top-Level) an"
    sed -i '/add_subdirectory(docker)/d'          "$root_cmake"
    sed -i '/add_subdirectory(nodes)/d'           "$root_cmake"
    sed -i '/add_subdirectory(shmem_ipc_2)/d'     "$root_cmake"
    sed -i '/add_subdirectory(nano_attachment)/d' "$root_cmake"

    if ! grep -q 'add_subdirectory(core)' "$root_cmake"; then
      echo 'add_subdirectory(core)' >> "$root_cmake"
    fi
    if ! grep -q 'add_subdirectory(attachments)' "$root_cmake"; then
      echo 'add_subdirectory(attachments)' >> "$root_cmake"
    fi
  else
    echo "⚠️ $root_cmake nicht gefunden – überspringe Top-Level-Anpassung"
  fi

  local ngx_cmake="$attach_dir/attachments/nginx/ngx_module/CMakeLists.txt"
  if [[ -f "$ngx_cmake" ]]; then
    echo "==> Passe attachments/nginx/ngx_module/CMakeLists.txt an"

    sed -i 's#CREATE_INCLUDE_LIST(NGX_INCLUDES)#set(NGX_INCLUDES "/src/nginx" "/src/nginx/src" "/src/nginx/src/core" "/src/nginx/src/event" "/src/nginx/src/event/quic" "/src/nginx/src/http" "/src/nginx/src/http/v2" "/src/nginx/src/http/v3" "/src/nginx/src/http/modules" "/src/nginx/src/mail" "/src/nginx/src/stream" "/src/nginx/src/os/unix" "/src/nginx/objs")#g' "$ngx_cmake"
    sed -i 's#READ_COMPILE_FLAGS(CC_FLAG_LIST)#set(CC_FLAG_LIST "")#g' "$ngx_cmake"
  else
    echo "⚠️ $ngx_cmake nicht gefunden – nginx-Modul-CMake wird nicht angepasst"
  fi

  local nginx_bin="$PREFIX/nginx"
  local nginx_modules_dir="$PREFIX/modules"

  echo "==> Verwende nginx_bin: $nginx_bin"

  if [[ ! -x "$nginx_bin" ]]; then
    echo "❌ NGINX Binary nicht gefunden/ausführbar: $nginx_bin" >&2
    exit 1
  fi

  cd "$attach_dir"

  echo "==> CMake konfigurieren"
  cmake -DCMAKE_POLICY_VERSION_MINIMUM=3.5 -DCMAKE_INSTALL_PREFIX=build_out .

  echo "==> make install"
  local jobs
  jobs="$(nproc 2>/dev/null || echo 2)"
  make install -j"$jobs"

  echo "==> Kopiere runtime-Libraries nach /usr/lib"

  sudo cp build_out/lib/libosrc_shmem_ipc*.so            /usr/lib/ 2>/dev/null || true
  sudo cp build_out/lib/libshmem_ipc_2*.so               /usr/lib/ 2>/dev/null || true
  sudo cp build_out/lib/libosrc_compression_utils*.so    /usr/lib/ 2>/dev/null || true
  sudo cp build_out/lib/libosrc_nginx_attachment_util*.so /usr/lib/ 2>/dev/null || true
  sudo cp build_out/lib/libnano_attachment*.so           /usr/lib/ 2>/dev/null || true
  sudo cp build_out/lib/libnano_attachment_util*.so      /usr/lib/ 2>/dev/null || true

  echo "==> Kopiere Modul nach $nginx_modules_dir"
  sudo mkdir -p "$nginx_modules_dir"
  sudo cp build_out/lib/libngx_module.so "$nginx_modules_dir/"

  echo ""
  echo "🎉 openappsec Attachment erfolgreich gebaut & installiert!"
  echo "📌 nginx.conf Hinweis:"
  echo "    load_module $nginx_modules_dir/libngx_module.so;"
  echo ""
}

cmd="${1:-all}"

case "$cmd" in
  rust) ;;
  *) ensure_deps_lock ;;
esac

case "$cmd" in
  rust)
    step_rust
    ;;
  luajit)
    step_luajit
    ;;
  modsecurity)
    step_modsecurity
    ;;
  openresty-patches)
    step_openresty_patches
    ;;
  modules-deps)
    step_modules_deps
    ;;
  brotli-otel)
    step_brotli_otel
    ;;
  patches)
    step_apply_patches
    ;;
  configure)
    step_configure_nginx
    ;;
  build-nginx)
    step_build_nginx
    ;;
  install-nginx)
    step_install_nginx
    ;;
  install-lua-resty)
    step_install_lua_resty
    ;;
  write-repo-versions)
    write_repo_versions
    ;;
  openappsec)
    step_openappsec_attachment_all
    ;;
  all)
    step_rust
    step_luajit
    step_modsecurity
    step_openresty_patches
    step_modules_deps
    step_apply_patches
    step_configure_nginx
    step_build_nginx
    step_install_nginx
    step_install_lua_resty
    write_repo_versions
    step_openappsec_attachment_all
    ;;
  *)
    echo "Unbekannter Befehl: $cmd"
    echo "Benutzung: $0 [all|rust|luajit|modsecurity|openresty-patches|modules-deps|brotli-otel|patches|configure|build-nginx|install-nginx|install-lua-resty|write-repo-versions]"
    exit 1
    ;;
esac

echo "==> Build fertig (Command: $cmd)"
