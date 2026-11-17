#!/usr/bin/env bash
# Shared safe reader: KEY= plus indented single flags, or legacy KEY=flag1 flag2.
# The config is data. Never source/eval its contents.
build_flags_error() { printf 'Build flags error: %s\n' "$*" >&2; return 1; }

load_build_flags() {
  local file="$1" line key value token prefix state current="" number=0
  local -A seen=() scalar_seen=()
  BUILD_FLAGS_STATUSES=()
  local -a words=()
  local -a required=(BUILD_CC_OPT BUILD_LD_OPT NGINX_CC_EXTRA
    OPENSSL_TEST_ENABLE_OPTIONS OPENSSL_TEST_DISABLE_OPTIONS
    OPENSSL_UNBOUND_OPTIONS OPENSSL_NGINX_OPTIONS NGINX_BASE_OPTIONS
    NGINX_MODULE_OPTIONS NGINX_PATH_OPTIONS NGINX_FEATURE_SWITCHES)

  [[ -f "$file" && -r "$file" && ! -L "$file" ]] ||
    { build_flags_error "Missing or unsafe config: $file"; return 1; }

  while IFS= read -r line || [[ -n "$line" ]]; do
    ((number+=1))
    line="${line%$'\r'}"
    [[ "$line" =~ ^[[:space:]]*(#|$) ]] && continue
    # Inline comments are data only and are never handed to build commands.
    if [[ "$line" == *"#"* ]]; then
      prefix="${line%%#*}"
      [[ "$prefix" =~ [[:space:]]$ ]] || {
        build_flags_error "$file:$number: whitespace required before #"
        return 1
      }
      line="$prefix"
    fi

    if [[ "$line" =~ ^([A-Z][A-Z0-9_]*)=(.*)$ ]]; then
      key="${BASH_REMATCH[1]}"; value="${BASH_REMATCH[2]}"
      case "$key" in
        GO_MODE|GO_CUSTOM_BIN|GO_SOURCE_COMMIT|GO_BOOTSTRAP_ROOT|\
        PYTHON_MODE|PYTHON_CUSTOM_BIN|PYTHON_SOURCE_COMMIT) ;;
        BUILD_CC_OPT|BUILD_LD_OPT|NGINX_CC_EXTRA|OPENSSL_TEST_ENABLE_OPTIONS|\
        OPENSSL_TEST_DISABLE_OPTIONS|OPENSSL_UNBOUND_OPTIONS|\
        OPENSSL_NGINX_OPTIONS|NGINX_BASE_OPTIONS|NGINX_MODULE_OPTIONS|\
        NGINX_PATH_OPTIONS|NGINX_FEATURE_SWITCHES) ;;
        *) build_flags_error "$file:$number: unknown group $key"; return 1 ;;
      esac
      if [[ "$key" =~ ^(GO_MODE|GO_CUSTOM_BIN|GO_SOURCE_COMMIT|GO_BOOTSTRAP_ROOT|PYTHON_MODE|PYTHON_CUSTOM_BIN|PYTHON_SOURCE_COMMIT)$ ]]; then
        [[ ! -v "scalar_seen[$key]" && "$value" =~ ^[A-Za-z0-9_./-]+[[:space:]]*$ ]] ||
          { build_flags_error "$file:$number: bad or duplicate $key"; return 1; }
        value="${value%"${value##*[![:space:]]}"}"
        printf -v "$key" '%s' "$value"
        export "$key"
        scalar_seen["$key"]=1
        current=""
        continue
      fi
      [[ ! -v "seen[$key]" ]] ||
        { build_flags_error "$file:$number: duplicate group $key"; return 1; }
      seen["$key"]=1
      current="$key"
      printf -v "$key" '%s' ''
      # Legacy one-line format is accepted; every word is checked separately.
      if [[ -n "$value" ]]; then
        read -r -a words <<< "$value"
        for token in "${words[@]}"; do
          [[ "$token" =~ ^[A-Za-z0-9_+./=,:-]+$ ]] ||
            { build_flags_error "$file:$number: unsafe flag in $key"; return 1; }
          printf -v "$key" '%s' "${!key:+${!key} }$token"
        done
      fi
    elif [[ "$line" =~ ^[[:space:]]+([01])[[:space:]]+([-A-Za-z0-9_+./=,:@]+)[[:space:]]*$ ]]; then
      [[ -n "$current" ]] ||
        { build_flags_error "$file:$number: flag outside group"; return 1; }
      state="${BASH_REMATCH[1]}"; token="${BASH_REMATCH[2]}"
      BUILD_FLAGS_STATUSES+=("$current"
      [[ -n "$current" ]] ||
        { build_flags_error "$file:$number: flag without group"; return 1; }
      token="${BASH_REMATCH[1]}"
      printf -v "$current" '%s' "${!current:+${!current} }$token"
    else
      build_flags_error "$file:$number: expected GROUP= or one indented literal flag"
      return 1
    fi
  done < "$file"

  for key in "${required[@]}"; do
    [[ -v "seen[$key]" ]] ||
      { build_flags_error "$file: missing or empty group $key"; return 1; }
    export "$key"
  done
  for key in GO_MODE GO_CUSTOM_BIN GO_SOURCE_COMMIT GO_BOOTSTRAP_ROOT \
             PYTHON_MODE PYTHON_CUSTOM_BIN PYTHON_SOURCE_COMMIT; do
    [[ -v "scalar_seen[$key]" ]] ||
      { build_flags_error "$file: missing $key"; return 1; }
  done
  for key in GO_MODE PYTHON_MODE; do
    case "${!key}" in system|custom|source) ;; *)
      build_flags_error "$file: $key must be system, custom or source"; return 1 ;;
    esac
  done
}

build_flags_selected() {
  local group="$1" flag="$2"
  [[ " ${!group-} " == *" $flag "* ]]
}

build_flags_print_status() {
  printf 'Gruppe\tAktiv\tOption\n'
  printf '%s\n' "${BUILD_FLAGS_STATUSES[@]}"
}

build_flags_words() {
  local key="$1" array="$2"
  local -a words=()
  read -r -a words <<< "${!key}"
  local -n target="$array"
  target+=("${words[@]}")
}
\t'"$state"
      [[ -n "$current" ]] ||
        { build_flags_error "$file:$number: flag without group"; return 1; }
      token="${BASH_REMATCH[1]}"
      printf -v "$current" '%s' "${!current:+${!current} }$token"
    else
      build_flags_error "$file:$number: expected GROUP= or one indented literal flag"
      return 1
    fi
  done < "$file"

  for key in "${required[@]}"; do
    [[ -v "seen[$key]" && -n "${!key}" ]] ||
      { build_flags_error "$file: missing or empty group $key"; return 1; }
    export "$key"
  done
}

build_flags_words() {
  local key="$1" array="$2"
  local -a words=()
  read -r -a words <<< "${!key}"
  local -n target="$array"
  target+=("${words[@]}")
}
\t'"$token")
      if [[ "$state" == 1 ]]; then
        printf -v "$current" '%s' "${!current:+${!current} }$token"
      fi
    elif [[ "$line" =~ ^[[:space:]]+([-A-Za-z0-9_+./=,:@]+)[[:space:]]*$ ]]; then
      [[ -n "$current" ]] ||
        { build_flags_error "$file:$number: flag without group"; return 1; }
      token="${BASH_REMATCH[1]}"
      printf -v "$current" '%s' "${!current:+${!current} }$token"
    else
      build_flags_error "$file:$number: expected GROUP= or one indented literal flag"
      return 1
    fi
  done < "$file"

  for key in "${required[@]}"; do
    [[ -v "seen[$key]" && -n "${!key}" ]] ||
      { build_flags_error "$file: missing or empty group $key"; return 1; }
    export "$key"
  done
}

build_flags_words() {
  local key="$1" array="$2"
  local -a words=()
  read -r -a words <<< "${!key}"
  local -n target="$array"
  target+=("${words[@]}")
}
