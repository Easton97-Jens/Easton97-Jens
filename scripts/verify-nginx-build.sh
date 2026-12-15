#!/usr/bin/env bash
# Inspect installed artifacts and exercise the private OpenSSL configuration.
# This does not certify a FIPS module, all dependencies, ACME, or QUIC operations.
set -Eeuo pipefail
export LC_ALL=C

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PREFIX="${PREFIX:-/opt/nginx}"
NGINX_BIN="${NGINX_BIN:-$PREFIX/sbin/nginx}"
OPENSSL_PREFIX="${OPENSSL_PREFIX:-$PREFIX/openssl}"
OPENSSL_LIBDIR="${OPENSSL_LIBDIR:-$OPENSSL_PREFIX/lib}"
CURL_PREFIX="${CURL_PREFIX:-$PREFIX/curl}"
FIPS_MODULE_CONFIG="${FIPS_MODULE_CONFIG:-$OPENSSL_PREFIX/ssl/fipsmodule.cnf}"
LUAJIT_PREFIX="${LUAJIT_PREFIX:-$PREFIX/luajit}"
MODSECURITY_PREFIX="${MODSECURITY_PREFIX:-$PREFIX/modsecurity}"
OPENAPPSEC_PREFIX="${OPENAPPSEC_PREFIX:-${APPSEC_PREFIX:-$PREFIX/openappsec}}"
ENABLE_FIPS="${ENABLE_FIPS:-1}"
ENABLE_HTTP_LUA="${ENABLE_HTTP_LUA:-1}"
ENABLE_MODSECURITY="${ENABLE_MODSECURITY:-1}"
ENABLE_OPENAPPSEC="${ENABLE_OPENAPPSEC:-1}"
VERIFY_REPORT_DIR="${VERIFY_REPORT_DIR:-${CI_DIR:-$PWD/ci}/verification}"

usage() {
    cat <<'USAGE'
Usage: verify-nginx-build.sh [--fips-only | --elf-only EXECUTABLE [SHARED_LIBRARY ...]
                             | --dependencies-only ARTIFACT ...]

With no arguments, check NGINX, the private openssl executable, and the selected
components' shared libraries; then check operational FIPS and a
temporary NGINX TLS configuration. No downloads, installation, or listening
sockets are involved. --elf-only is useful for a focused artifact check.
--dependencies-only checks resolved transitive dependencies against private
OpenSSL, without running FIPS or NGINX configuration tests.

Paths can be supplied through PREFIX, NGINX_BIN, OPENSSL_PREFIX,
OPENSSL_LIBDIR, FIPS_MODULE_CONFIG, CURL_PREFIX, LUAJIT_PREFIX, MODSECURITY_PREFIX,
OPENAPPSEC_PREFIX (or APPSEC_PREFIX), and VERIFY_REPORT_DIR.
ENABLE_FIPS=0 explicitly skips FIPS checks. CC selects the verifier compiler.
ENABLE_HTTP_LUA, ENABLE_MODSECURITY and ENABLE_OPENAPPSEC default to 1;
set each to 0 when that component was not selected for this build.
USAGE
}

mode=all
elf_arguments=()
case "${1:-}" in
    "") ;;
    --fips-only) mode=fips; shift ;;
    --elf-only|--dependencies-only)
        if [[ "$1" == --elf-only ]]; then mode=elf; else mode=dependencies; fi
        shift
        (($# > 0)) || { usage >&2; exit 2; }
        elf_arguments=("$@")
        set --
        ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; exit 2 ;;
esac
(($# == 0)) || { usage >&2; exit 2; }
for setting in ENABLE_FIPS ENABLE_HTTP_LUA ENABLE_MODSECURITY ENABLE_OPENAPPSEC; do
    [[ "${!setting}" == 0 || "${!setting}" == 1 ]] || {
        echo "$setting must be 0 or 1" >&2
        exit 2
    }
done

failures=0
warnings=0
elf_count=0
pass() { printf 'PASS: %s\n' "$*"; }
warn() { printf 'WARN: %s\n' "$*" >&2; warnings=$((warnings + 1)); }
fail() { printf 'FAIL: %s\n' "$*" >&2; failures=$((failures + 1)); }
need() {
    local command_name="$1"
    command -v "$command_name" >/dev/null 2>&1 || {
        echo "Required command not found: $command_name" >&2
        exit 2
    }
}

need readelf
need realpath
need mktemp
mkdir -p -- "$VERIFY_REPORT_DIR"
VERIFY_REPORT_DIR="$(realpath -- "$VERIFY_REPORT_DIR")"
scratch="$(mktemp -d "$VERIFY_REPORT_DIR/work.XXXXXXXX")"
trap 'rm -rf -- "$scratch"' EXIT

# Inspect the installed configuration and RUNPATHs, not caller overrides.
# These removals affect only the child command, never system configuration.
clean_crypto_env() {
    env -u OPENSSL_CONF -u OPENSSL_CONF_INCLUDE -u OPENSSL_MODULES \
        -u OPENSSL_ENGINES -u LD_LIBRARY_PATH -u LD_PRELOAD "$@"
}

printf 'path\tkind\tPIE\tRELRO\tNOW\tNX_stack\tcanary_symbol\tfortify_symbol\n' \
    > "$VERIFY_REPORT_DIR/elf.tsv"
: > "$VERIFY_REPORT_DIR/dependencies.log"
declare -A seen_elf=()
declare -A seen_dependencies=()

verify_elf() {
    local input="$1" kind="$2" path header segments dynamic symbols
    local pie=not-applicable relro=no now=no nx=no canary=no fortify=no
    if [[ ! -f "$input" ]]; then
        fail "ELF artifact missing: $input"
        return
    fi
    path="$(realpath -- "$input")"
    [[ -z "${seen_elf[$path]+present}" ]] || return 0
    seen_elf["$path"]=1
    if ! header="$(readelf -hW -- "$path" 2>&1)"; then
        fail "Not a readable ELF artifact: $path"
        return
    fi
    segments="$(readelf -lW -- "$path")"
    dynamic="$(readelf -dW -- "$path")"
    symbols="$(readelf -sW -- "$path")"
    elf_count=$((elf_count + 1))

    if [[ "$kind" == executable ]]; then
        pie=no
        if [[ "$header" =~ Type:[[:space:]]+DYN ]] \
            && [[ "$dynamic" =~ FLAGS_1.*PIE ]]; then
            pie=yes
        else
            fail "PIE executable required: $path"
        fi
    elif [[ ! "$header" =~ Type:[[:space:]]+DYN ]]; then
        fail "Shared library is not ELF type DYN: $path"
    fi
    if [[ "$segments" == *GNU_RELRO* ]]; then
        relro=yes
    else
        fail "RELRO segment missing: $path"
    fi
    if [[ "$dynamic" == *BIND_NOW* || "$dynamic" =~ FLAGS.*NOW ]]; then
        now=yes
    else
        fail "NOW binding missing (full RELRO requires it): $path"
    fi
    local stack_flags
    stack_flags="$(awk '$1 == "GNU_STACK" {print $7}' <<< "$segments")"
    if [[ -n "$stack_flags" && "$stack_flags" != *E* ]]; then
        nx=yes
    else
        fail "NX stack not established (GNU_STACK missing or executable): $path"
    fi
    [[ "$symbols" == *__stack_chk_fail* ]] && canary=yes
    [[ "$symbols" =~ __[[:alnum:]_]+_chk ]] && fortify=yes
    printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
        "$path" "$kind" "$pie" "$relro" "$now" "$nx" "$canary" "$fortify" \
        >> "$VERIFY_REPORT_DIR/elf.tsv"
    if [[ "$relro:$now:$nx" == yes:yes:yes \
        && ( "$kind" != executable || "$pie" == yes ) ]]; then
        pass "ELF $kind: $path"
    fi
}

report_dependencies() {
    local artifact="$1" output canonical
    local library arrow resolved _ expected expected_soname
    [[ -f "$artifact" ]] || return 0
    canonical="$(realpath -- "$artifact")"
    [[ -z "${seen_dependencies[$canonical]+present}" ]] || return 0
    seen_dependencies["$canonical"]=1
    if ! command -v ldd >/dev/null 2>&1; then
        fail "ldd is required for the installed dependency check"
        return
    fi
    if ! output="$(clean_crypto_env ldd -- "$artifact" 2>&1)"; then
        fail "Cannot resolve installed dependencies: $artifact"
    fi
    {
        printf '\nArtifact: %s\n' "$artifact"
        printf '%s\n' "$output"
    } >> "$VERIFY_REPORT_DIR/dependencies.log"
    if [[ "$output" == *"not found"* ]]; then
        fail "Unresolved runtime library for $artifact (see dependencies.log)"
    fi
    # Check every transitive OpenSSL dependency, including a DSO which loads
    # only distro crypto. A mixed-major warning misses that case entirely.
    while read -r library arrow resolved _; do
        if [[ "$library" == /* && "$arrow" != '=>' ]]; then
            resolved="$library"
        fi
        library="${library##*/}"
        case "$library" in
            libssl.so|libssl.so.*|libcrypto.so|libcrypto.so.*) ;;
            *) continue ;;
        esac
        expected="$OPENSSL_LIBDIR/${library%%.so*}.so"
        if [[ ! -f "$expected" ]]; then
            fail "Private OpenSSL library missing for $artifact: $expected"
            continue
        fi
        expected="$(realpath -- "$expected")"
        expected_soname="$(readelf -dW -- "$expected" | awk '/\(SONAME\)/ {sub(/^.*\[/, ""); sub(/\].*$/, ""); print}')"
        if [[ -z "$expected_soname" || "$library" != "$expected_soname" \
            || ! -f "$resolved" ]]; then
            fail "$artifact loads foreign OpenSSL dependency $library => $resolved"
        elif [[ "$(realpath -- "$resolved")" != "$expected" ]]; then
            fail "$artifact loads foreign OpenSSL dependency $library => $resolved"
        else
            pass "$artifact uses private transitive dependency $library"
        fi
    done <<< "$output"
    # ldd -r is intentionally not used: NGINX DSOs resolve ngx_* in the host.
}

verify_private_curl_linkage() {
    local artifact="$MODSECURITY_PREFIX/lib/libmodsecurity.so"
    local expected="$CURL_PREFIX/lib/libcurl.so" output soname line resolved dynamic
    [[ -f "$artifact" && -f "$expected" ]] || return 0
    expected="$(realpath -- "$expected")"
    soname="$(readelf -dW -- "$expected" | awk '/\(SONAME\)/ {sub(/^.*\[/, ""); sub(/\].*$/, ""); print}')"
    dynamic="$(readelf -dW -- "$artifact")"
    if ! output="$(clean_crypto_env ldd -- "$artifact" 2>&1)"; then
        fail "Cannot verify ModSecurity's private libcurl linkage"
        return
    fi
    line="$(awk -v name="$soname" '$1 == name {print; exit}' <<< "$output")"
    resolved="${line#*=> }"
    resolved="${resolved% (*}"
    if [[ -z "$soname" || "$dynamic" != *"[$soname]"* || ! -f "$resolved" ]]; then
        fail "ModSecurity must link directly to private libcurl"
    elif [[ "$(realpath -- "$resolved")" != "$expected" ]]; then
        fail "ModSecurity resolves libcurl outside the private prefix: $resolved"
    else
        pass "ModSecurity resolves $soname to $expected"
    fi
}

verify_private_openssl_linkage() {
    local artifact="$1" output dynamic library expected soname line resolved
    [[ -f "$artifact" ]] || return 0
    if ! output="$(clean_crypto_env ldd -- "$artifact" 2>&1)"; then
        fail "Cannot verify private OpenSSL linkage: $artifact"
        return
    fi
    dynamic="$(readelf -dW -- "$artifact")"
    for library in libssl libcrypto; do
        if [[ ! -f "$OPENSSL_LIBDIR/$library.so" ]]; then
            fail "Private shared library missing: $OPENSSL_LIBDIR/$library.so"
            continue
        fi
        expected="$(realpath -- "$OPENSSL_LIBDIR/$library.so")"
        soname="$(readelf -dW -- "$expected" | awk '/\(SONAME\)/ {sub(/^.*\[/, ""); sub(/\].*$/, ""); print}')"
        if [[ -z "$soname" || "$dynamic" != *"[$soname]"* ]]; then
            fail "$artifact is not directly linked to private $library ($soname)"
            continue
        fi
        line="$(awk -v name="$soname" '$1 == name {print; exit}' <<< "$output")"
        resolved="${line#*=> }"
        resolved="${resolved% (*}"
        if [[ ! -f "$resolved" ]] || [[ "$(realpath -- "$resolved")" != "$expected" ]]; then
            fail "$artifact resolves $soname outside the private prefix: $resolved"
        else
            pass "$artifact resolves $soname to $expected"
        fi
    done
}

verify_fips() {
    local openssl_bin="$OPENSSL_PREFIX/bin/openssl"
    local module="$OPENSSL_LIBDIR/ossl-modules/fips.so"
    local cc_bin="${CC:-cc}" config_dir
    if [[ ! -x "$openssl_bin" || ! -f "$module" || ! -f "$FIPS_MODULE_CONFIG" \
        || ! -f "$OPENSSL_PREFIX/ssl/openssl.cnf" ]]; then
        fail "Private OpenSSL binary, FIPS module, or installed configuration is missing"
        return
    fi
    need "$cc_bin"
    if ! config_dir="$(clean_crypto_env "$openssl_bin" version -d 2>&1)"; then
        fail "Private OpenSSL does not start with its installed configuration"
        return
    fi
    if [[ "$config_dir" != "OPENSSLDIR: \"$OPENSSL_PREFIX/ssl\"" ]]; then
        fail "Unexpected compiled OpenSSL configuration directory: $config_dir"
        return
    fi
    # Verify integrity with an isolated bootstrap configuration. Loading FIPS
    # before fipsinstall can hide its self-test callback diagnostics.
    if clean_crypto_env OPENSSL_CONF=/dev/null "$openssl_bin" fipsinstall \
        -module "$module" -in "$FIPS_MODULE_CONFIG" -verify \
        > "$VERIFY_REPORT_DIR/fips-integrity.log" 2>&1; then
        pass "Installed FIPS module integrity/configuration verified"
    else
        fail "FIPS integrity/configuration verification failed (fips-integrity.log)"
    fi
    if ! clean_crypto_env "$openssl_bin" list -providers -verbose \
        > "$VERIFY_REPORT_DIR/providers.log" 2>&1; then
        fail "Installed OpenSSL provider listing failed (providers.log)"
    fi
    if "$cc_bin" -O2 -Wall -Wextra -Werror \
        -I"$OPENSSL_PREFIX/include" "$SCRIPT_DIR/verify-nginx-fips.c" \
        -L"$OPENSSL_LIBDIR" -Wl,-rpath,"$OPENSSL_LIBDIR" -lcrypto \
        -o "$scratch/fips-provider-check" \
        > "$VERIFY_REPORT_DIR/fips-helper-build.log" 2>&1; then
        if clean_crypto_env "$scratch/fips-provider-check" \
            > "$VERIFY_REPORT_DIR/fips-operation.log" 2>&1; then
            cat "$VERIFY_REPORT_DIR/fips-operation.log"
        else
            fail "Default-provider/known-answer/MD5 negative checks failed (fips-operation.log)"
        fi
    else
        fail "Cannot compile verifier against private OpenSSL (fips-helper-build.log)"
    fi
}

verify_nginx_tls_config() {
    local openssl_bin="$OPENSSL_PREFIX/bin/openssl"
    local lua_config="" appsec_config="" dyn_tls_config=""
    [[ -x "$NGINX_BIN" && -x "$openssl_bin" ]] || {
        fail "NGINX or private OpenSSL missing for TLS configuration test"
        return
    }
    mkdir -p "$scratch/nginx"
    if ! clean_crypto_env "$openssl_bin" genpkey -algorithm EC \
        -pkeyopt ec_paramgen_curve:P-256 -out "$scratch/key.pem" \
        > "$VERIFY_REPORT_DIR/tls-certificate.log" 2>&1 \
        || ! clean_crypto_env "$openssl_bin" req -new -x509 -sha256 \
        -key "$scratch/key.pem" -out "$scratch/cert.pem" -days 1 \
        -subj /CN=localhost -addext subjectAltName=DNS:localhost \
        >> "$VERIFY_REPORT_DIR/tls-certificate.log" 2>&1; then
        fail "Temporary TLS key/certificate creation failed (tls-certificate.log)"
        return
    fi
    if [[ "$ENABLE_HTTP_LUA" == 1 ]]; then
        lua_config="    lua_package_path \"$PREFIX/lualib/?.lua;$PREFIX/lualib/?/init.lua;;\";
    lua_package_cpath \"$PREFIX/lualib/?.so;;\";"
    fi
    if [[ "$ENABLE_OPENAPPSEC" == 1 ]]; then
        appsec_config="load_module \"$PREFIX/modules/libngx_module.so\";"
    fi
    if [[ "${ENABLE_TLS_DYN_SIZE:-0}" == 1 ]]; then
        dyn_tls_config="        ssl_dyn_rec_enable on;"
    fi
    # -t checks syntax and certificates; it never starts listening sockets.
    cat > "$scratch/nginx.conf" <<NGINX
$appsec_config
pid "$scratch/nginx.pid";
error_log stderr notice;
events { worker_connections 16; }
http {
    access_log off;
    client_body_temp_path "$scratch/client_body";
    proxy_temp_path "$scratch/proxy";
    fastcgi_temp_path "$scratch/fastcgi";
    uwsgi_temp_path "$scratch/uwsgi";
    scgi_temp_path "$scratch/scgi";
$lua_config
    server {
        listen 127.0.0.1:18443 ssl;
        ssl_certificate "$scratch/cert.pem";
        ssl_certificate_key "$scratch/key.pem";
        ssl_protocols TLSv1.2 TLSv1.3;
$dyn_tls_config
        ssl_ciphers ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-ECDSA-AES256-GCM-SHA384;
        ssl_conf_command Ciphersuites TLS_AES_128_GCM_SHA256:TLS_AES_256_GCM_SHA384;
        ssl_ecdh_curve prime256v1:secp384r1;
        location / { return 200 "verification\n"; }
    }
}
NGINX
    # Select bootstrap logging before NGINX reads this temporary configuration.
    if clean_crypto_env "$NGINX_BIN" -e stderr -t -p "$scratch/nginx/" -c "$scratch/nginx.conf" \
        > "$VERIFY_REPORT_DIR/nginx-tls-config.log" 2>&1; then
        pass "NGINX accepts a temporary TLS configuration using private OpenSSL defaults"
    else
        fail "NGINX TLS configuration test failed (nginx-tls-config.log)"
    fi
    if [[ "$ENABLE_FIPS" == 1 ]]; then
        cat > "$scratch/broken-openssl.cnf" <<BROKEN
config_diagnostics = 1
openssl_conf = openssl_init
[openssl_init]
providers = provider_sect
[provider_sect]
fips = fips_sect
[fips_sect]
activate = 1
module = $scratch/provider-must-not-exist.so
BROKEN
        if clean_crypto_env OPENSSL_CONF="$scratch/broken-openssl.cnf" \
            "$NGINX_BIN" -e stderr -t -p "$scratch/nginx/" -c "$scratch/nginx.conf" \
            > "$VERIFY_REPORT_DIR/nginx-broken-provider.log" 2>&1; then
            fail "NGINX accepted intentionally broken OpenSSL provider configuration"
        else
            pass "NGINX rejects intentionally broken provider configuration"
        fi
    fi
}

if [[ "$mode" == dependencies ]]; then
    for artifact in "${elf_arguments[@]}"; do
        if [[ -f "$artifact" ]]; then
            report_dependencies "$artifact"
        else
            fail "Dependency artifact missing: $artifact"
        fi
    done
elif [[ "$mode" == elf ]]; then
    verify_elf "${elf_arguments[0]}" executable
    for artifact in "${elf_arguments[@]:1}"; do
        verify_elf "$artifact" shared
    done
elif [[ "$mode" == all ]]; then
    verify_elf "$NGINX_BIN" executable
    verify_elf "$OPENSSL_PREFIX/bin/openssl" executable
    required_prefixes=("$OPENSSL_PREFIX")
    shared_directories=("$OPENSSL_LIBDIR")
    required_shared=("$OPENSSL_LIBDIR/libssl.so" "$OPENSSL_LIBDIR/libcrypto.so")
    if [[ "$ENABLE_FIPS" == 1 ]]; then
        required_shared+=("$OPENSSL_LIBDIR/ossl-modules/fips.so")
    fi
    if [[ "$ENABLE_HTTP_LUA" == 1 ]]; then
        required_prefixes+=("$LUAJIT_PREFIX" "$PREFIX/lualib")
        shared_directories+=("$LUAJIT_PREFIX/lib" "$PREFIX/lualib")
        required_shared+=("$LUAJIT_PREFIX/lib/libluajit-5.1.so" "$PREFIX/lualib/cjson.so")
        verify_elf "$LUAJIT_PREFIX/bin/luajit" executable
        report_dependencies "$LUAJIT_PREFIX/bin/luajit"
        for lua_file in resty/core.lua resty/lrucache.lua resty/string.lua; do
            [[ -f "$PREFIX/lualib/$lua_file" ]] || fail "Required Lua helper missing: $PREFIX/lualib/$lua_file"
        done
    fi
    if [[ "$ENABLE_MODSECURITY" == 1 ]]; then
        required_prefixes+=("$MODSECURITY_PREFIX" "$CURL_PREFIX")
        shared_directories+=("$MODSECURITY_PREFIX/lib" "$CURL_PREFIX/lib")
        required_shared+=("$MODSECURITY_PREFIX/lib/libmodsecurity.so" "$CURL_PREFIX/lib/libcurl.so")
        verify_elf "$CURL_PREFIX/bin/curl" executable
        report_dependencies "$CURL_PREFIX/bin/curl"
        verify_private_openssl_linkage "$CURL_PREFIX/lib/libcurl.so"
        verify_private_curl_linkage
    fi
    if [[ "$ENABLE_OPENAPPSEC" == 1 ]]; then
        required_prefixes+=("$OPENAPPSEC_PREFIX")
        shared_directories+=("$OPENAPPSEC_PREFIX/lib")
        required_shared+=(
            "$PREFIX/modules/libngx_module.so"
            "$OPENAPPSEC_PREFIX/lib/libshmem_ipc_2.so"
            "$OPENAPPSEC_PREFIX/lib/libosrc_compression_utils.so"
            "$OPENAPPSEC_PREFIX/lib/libosrc_nginx_attachment_util.so"
        )
    fi
    for prefix in "${required_prefixes[@]}"; do
        if [[ ! -d "$prefix" ]]; then
            fail "Expected installed component prefix missing: $prefix"
        fi
    done
    for artifact in "${required_shared[@]}"; do
        verify_elf "$artifact" shared
        report_dependencies "$artifact"
    done
    # Inspect only selected component directories. Disabled components left
    # from an older installation are not part of this build's artifact set.
    for directory in "${shared_directories[@]}"; do
        [[ -d "$directory" ]] || continue
        while IFS= read -r -d '' artifact; do
            verify_elf "$artifact" shared
            report_dependencies "$artifact"
        done < <(find "$directory" -maxdepth 1 -type f \( -name '*.so' -o -name '*.so.*' \) -print0)
    done
    report_dependencies "$NGINX_BIN"
    report_dependencies "$OPENSSL_PREFIX/bin/openssl"
    verify_private_openssl_linkage "$NGINX_BIN"
    verify_private_openssl_linkage "$OPENSSL_PREFIX/bin/openssl"
fi

if [[ "$mode" == all || "$mode" == fips ]]; then
    if [[ "$ENABLE_FIPS" == 1 ]]; then
        verify_fips
    else
        warn "FIPS checks explicitly disabled with ENABLE_FIPS=0"
    fi
    if [[ "$mode" == all ]]; then
        verify_nginx_tls_config
    fi
fi

printf '\nChecked %s ELF artifacts; failures=%s; warnings=%s\n' "$elf_count" "$failures" "$warnings"
printf 'Evidence: %s\n' "$VERIFY_REPORT_DIR"
printf '%s\n' \
    'Canary/Fortify symbols are observations, not proof for every object or function.' \
    'LuaJIT JIT code and its upstream Fortify policy require separate review.' \
    'No FIPS certification or blanket approval of ACME, QUIC, or distro-library crypto is asserted.'
((failures == 0))
