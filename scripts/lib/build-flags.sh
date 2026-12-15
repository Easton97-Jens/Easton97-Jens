#!/usr/bin/env bash
# Literal-only central build configuration. Never source/eval the .conf data.
build_flags_error() { printf 'Build flags error: %s\n' "$*" >&2; return 1; }

NGINX_FEATURE_SWITCH_NAMES=(
  ENABLE_FIPS ENABLE_CET ENABLE_LTO ENABLE_OPENAPPSEC
  ENABLE_OPENRESTY_PATCHES ENABLE_TLS_DYN_SIZE
)

build_flags_validate_option() {
  local group="$1" token="$2" location="$3" known
  [[ "$group" == NGINX_FEATURE_SWITCHES ]] || return 0
  for known in "${NGINX_FEATURE_SWITCH_NAMES[@]}"; do
    [[ "$token" == "$known" ]] && return 0
  done
  build_flags_error "$location: unknown NGINX feature switch $token"
}

load_build_flags() {
  local file="$1" line key value token before state current="" number=0 pair
  local -A seen_group=() seen_scalar=() seen_flag=()
  local -a words=() required=(
    BUILD_CC_OPT BUILD_LD_OPT NGINX_CC_EXTRA
    OPENSSL_TEST_ENABLE_OPTIONS OPENSSL_TEST_DISABLE_OPTIONS
    OPENSSL_UNBOUND_OPTIONS OPENSSL_NGINX_OPTIONS
    NGINX_BASE_OPTIONS NGINX_MODULE_OPTIONS NGINX_PATH_OPTIONS
    NGINX_FEATURE_SWITCHES
  )
  BUILD_FLAGS_STATUSES=()
  [[ -f "$file" && -r "$file" && ! -L "$file" ]] ||
    { build_flags_error "Missing or unsafe config: $file"; return 1; }

  while IFS= read -r line || [[ -n "$line" ]]; do
    ((number+=1))
    line="${line%$'\r'}"
    [[ "$line" =~ ^[[:space:]]*(#|$) ]] && continue
    if [[ "$line" == *"#"* ]]; then
      before="${line%%#*}"
      [[ "$before" =~ [[:space:]]$ ]] ||
        { build_flags_error "$file:$number: whitespace required before #"; return 1; }
      line="$before"
    fi
    [[ "$line" =~ ^[[:space:]]*$ ]] && continue

    if [[ "$line" =~ ^([A-Z][A-Z0-9_]*)=(.*)$ ]]; then
      key="${BASH_REMATCH[1]}"; value="${BASH_REMATCH[2]}"
      case "$key" in
        GO_MODE|GO_CUSTOM_BIN|GO_SOURCE_COMMIT|GO_BOOTSTRAP_ROOT|\
        PYTHON_MODE|PYTHON_CUSTOM_BIN|PYTHON_SOURCE_COMMIT)
          [[ ! -v "seen_scalar[$key]" ]] ||
            { build_flags_error "$file:$number: duplicate $key"; return 1; }
          value="${value%"${value##*[![:space:]]}"}"
          [[ "$value" =~ ^[A-Za-z0-9_./-]+$ ]] ||
            { build_flags_error "$file:$number: unsafe scalar $key"; return 1; }
          printf -v "$key" '%s' "$value"
          export "${key?}"
          seen_scalar["$key"]=1
          current=""
          ;;
        BUILD_CC_OPT|BUILD_LD_OPT|NGINX_CC_EXTRA|\
        OPENSSL_TEST_ENABLE_OPTIONS|OPENSSL_TEST_DISABLE_OPTIONS|\
        OPENSSL_UNBOUND_OPTIONS|OPENSSL_NGINX_OPTIONS|NGINX_BASE_OPTIONS|\
        NGINX_MODULE_OPTIONS|NGINX_PATH_OPTIONS|NGINX_FEATURE_SWITCHES)
          [[ ! -v "seen_group[$key]" ]] ||
            { build_flags_error "$file:$number: duplicate $key"; return 1; }
          seen_group["$key"]=1
          current="$key"
          printf -v "$key" '%s' ''
          value="${value#"${value%%[![:space:]]*}"}"
          if [[ -n "$value" ]]; then
            read -r -a words <<< "$value"
            for token in "${words[@]}"; do
              [[ "$token" =~ ^[-A-Za-z0-9_+./=,:@]+$ ]] ||
                { build_flags_error "$file:$number: unsafe $key option"; return 1; }
              build_flags_validate_option "$key" "$token" "$file:$number" || return 1
              pair="$key:$token"
              [[ ! -v "seen_flag[$pair]" ]] ||
                { build_flags_error "$file:$number: duplicate option $token"; return 1; }
              seen_flag["$pair"]=1
              printf -v "$key" '%s' "${!key:+${!key} }$token"
              BUILD_FLAGS_STATUSES+=("$key"$'\t'"1"$'\t'"$token")
            done
          fi
          ;;
        *) build_flags_error "$file:$number: unknown setting $key"; return 1 ;;
      esac
    elif [[ "$line" =~ ^[[:space:]]+([01])[[:space:]]+([-A-Za-z0-9_+./=,:@]+)[[:space:]]*$ ]]; then
      [[ -n "$current" ]] ||
        { build_flags_error "$file:$number: option without group"; return 1; }
      state="${BASH_REMATCH[1]}"; token="${BASH_REMATCH[2]}"
      build_flags_validate_option "$current" "$token" "$file:$number" || return 1
      pair="$current:$token"
      [[ ! -v "seen_flag[$pair]" ]] ||
        { build_flags_error "$file:$number: duplicate option $token"; return 1; }
      seen_flag["$pair"]=1
      BUILD_FLAGS_STATUSES+=("$current"$'\t'"$state"$'\t'"$token")
      if [[ "$state" == 1 ]]; then
        printf -v "$current" '%s' "${!current:+${!current} }$token"
      fi
    elif [[ "$line" =~ ^[[:space:]]+([-A-Za-z0-9_+./=,:@]+)[[:space:]]*$ ]]; then
      [[ -n "$current" ]] ||
        { build_flags_error "$file:$number: option without group"; return 1; }
      token="${BASH_REMATCH[1]}"
      [[ ! "$token" =~ ^[0-9]+$ ]] ||
        { build_flags_error "$file:$number: expected 0/1 plus one literal option"; return 1; }
      build_flags_validate_option "$current" "$token" "$file:$number" || return 1
      pair="$current:$token"
      [[ ! -v "seen_flag[$pair]" ]] ||
        { build_flags_error "$file:$number: duplicate option $token"; return 1; }
      seen_flag["$pair"]=1
      BUILD_FLAGS_STATUSES+=("$current"$'\t'"1"$'\t'"$token")
      printf -v "$current" '%s' "${!current:+${!current} }$token"
    else
      build_flags_error "$file:$number: expected GROUP= or 0/1 plus one literal option"
      return 1
    fi
  done < "$file"

  for key in "${required[@]}"; do
    [[ -v "seen_group[$key]" ]] ||
      { build_flags_error "$file: missing group $key"; return 1; }
    export "${key?}"
  done
  for key in GO_MODE GO_CUSTOM_BIN GO_SOURCE_COMMIT GO_BOOTSTRAP_ROOT \
             PYTHON_MODE PYTHON_CUSTOM_BIN PYTHON_SOURCE_COMMIT; do
    [[ -v "seen_scalar[$key]" ]] ||
      { build_flags_error "$file: missing setting $key"; return 1; }
  done
  for key in GO_MODE PYTHON_MODE; do
    case "${!key}" in
      system|custom|source) ;;
      *) build_flags_error "$file: $key must be system/custom/source"; return 1 ;;
    esac
  done
}

build_flags_words() {
  local key="$1" array="$2"
  local -a words=()
  if [[ -n "${!key-}" ]]; then
    read -r -a words <<< "${!key}"
  fi
  local -n flag_words_target="$array"
  flag_words_target+=("${words[@]}")
}

build_flags_selected() {
  local group="$1" flag="$2"
  case " ${!group-} " in
    *" $flag "*) return 0 ;;
    *) return 1 ;;
  esac
}

build_flags_print_status() {
  local record
  printf 'Gruppe\tAktiv\tOption\n'
  for record in "${BUILD_FLAGS_STATUSES[@]}"; do
    printf '%s\n' "$record"
  done
}
