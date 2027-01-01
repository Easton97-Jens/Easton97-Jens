#!/usr/bin/env bash
# Declarative KEY=value reader. Never source/eval user configuration.
native_config_error() { printf 'Configuration error: %s\n' "$*" >&2; return 1; }
native_config_key_allowed() {
  case "$1" in
    WORKDIR|PREFIX|CI_DIR|OPENSSL_PREFIX|LUAJIT_PREFIX|MODSECURITY_PREFIX|APPSEC_PREFIX|\
    DEPS_DIR|DEPS_LOCK_FILE|DEPS_LOCK_SHA256_FILE|PATCHES_CONF_FILE|PATCHES_CONF_SHA256_FILE|PATCH_ORDER_FILE|\
    CC|CXX|JOBS|CPU_LIMIT|NGINX_USER|NGINX_GROUP|ENABLE_FIPS|ENABLE_HTTP3|ENABLE_BROTLI|ENABLE_ZSTD|\
    ENABLE_GEOIP2|ENABLE_ACME|ENABLE_HTTP_LUA|ENABLE_MODSECURITY|ENABLE_OPENAPPSEC|\
    ENABLE_VTS|ENABLE_STS|ENABLE_CET|ENABLE_LTO|ENABLE_OPENRESTY_PATCHES|\
    ENABLE_TLS_DYN_SIZE|TLS_DYN_PATCH|RUST_TOOLCHAIN|INSTALL_CRS|INSTALL_CROWDSEC|\
    OTEL_ROLE|OTEL_GATEWAY_ENDPOINT|OTEL_LISTEN_ADDRESS|OTEL_SERVER_NAME|\
    OTEL_CA_FILE|OTEL_CERT_FILE|OTEL_KEY_FILE|OTEL_NGINX_ENDPOINT|\
    OTEL_PROMETHEUS_LISTEN|OTELCOL_BIN|OTEL_CONFIG_DIR|OTEL_STATE_DIR|OTEL_INSTANCE_ID)
      return 0 ;;
    *) return 1 ;;
  esac
}
load_native_config() {
  local file="$1" line key value number=0
  local -A seen=()
  [[ -f "$file" && -r "$file" ]] || { native_config_error "Cannot read $file"; return 1; }
  while IFS= read -r line || [[ -n "$line" ]]; do
    ((number+=1))
    line="${line%$'\r'}"
    [[ "$line" =~ ^[[:space:]]*(#|$) ]] && continue
    if [[ ! "$line" =~ ^([A-Z][A-Z0-9_]*)=(.*)$ ]]; then
      native_config_error "$file:$number: expected KEY=value (no shell syntax)"; return 1
    fi
    key="${BASH_REMATCH[1]}"; value="${BASH_REMATCH[2]}"
    native_config_key_allowed "$key" || {
      native_config_error "$file:$number: unknown setting $key"; return 1;
    }
    [[ ! -v "seen[$key]" ]] || {
      native_config_error "$file:$number: duplicate setting $key"; return 1;
    }
    if [[ "$value" == *'$'* || "$value" == *'`'* || "$value" == *';'* ||
          "$value" == *'&'* || "$value" == *'|'* || "$value" == *'<'* ||
          "$value" == *'>'* || "$value" == *\\* || "$value" == *'"'* ||
          "$value" == *"'"* || "$value" =~ [[:cntrl:]] ]]; then
      native_config_error "$file:$number: use literal, unquoted values"; return 1
    fi
    printf -v "$key" '%s' "$value"
    export "${key?}"
    seen["$key"]=1
  done < "$file"
}
native_ask() {
  local variable="$1" prompt="$2" answer
  printf '%s [%s]: ' "$prompt" "${!variable-}" >&2
  IFS= read -r answer || return 1
  if [[ -n "$answer" ]]; then printf -v "$variable" '%s' "$answer"; fi
  export "${variable?}"
}
native_ask_bool() {
  local variable="$1" prompt="$2" answer
  while true; do
    printf '%s (1=ja, 0=nein) [%s]: ' "$prompt" "${!variable}" >&2
    IFS= read -r answer || return 1
    [[ -n "$answer" ]] || answer="${!variable}"
    case "$answer" in
      0|1) printf -v "$variable" '%s' "$answer"; export "${variable?}"; return 0 ;;
      *) printf 'Bitte 0 oder 1 eingeben.\n' >&2 ;;
    esac
  done
}

# Re-prompt on invalid input instead of aborting the entire interactive build.
native_ask_integer() {
  local variable="$1" prompt="$2" pattern="$3" message="$4" answer
  while true; do
    printf '%s [%s]: ' "$prompt" "${!variable-}" >&2
    IFS= read -r answer || return 1
    answer="${answer#"${answer%%[![:blank:]]*}"}"
    answer="${answer%"${answer##*[![:blank:]]}"}"
    answer="${answer:-${!variable-}}"
    if [[ "$answer" =~ $pattern ]]; then
      printf -v "$variable" '%s' "$answer"
      export "${variable?}"
      return 0
    fi
    printf '%s\n' "$message" >&2
  done
}

native_ask_positive_integer() {
  local variable="$1" prompt="$2"
  native_ask_integer "$variable" "$prompt" '^[1-9][0-9]*$' 'Bitte eine positive ganze Zahl eingeben.'
}
