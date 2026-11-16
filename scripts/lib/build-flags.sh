#!/usr/bin/env bash
# Safe, shared reader for repository-pinned compiler, linker and configure flags.
# Never eval/source the configuration file.
build_flags_error() { printf 'Build flags error: %s\n' "$*" >&2; return 1; }
load_build_flags() {
  local file="$1" line key value number=0
  local -A seen=()
  local -a keys=(BUILD_CC_OPT BUILD_LD_OPT NGINX_CC_EXTRA OPENSSL_TEST_ENABLE_OPTIONS
    OPENSSL_TEST_DISABLE_OPTIONS OPENSSL_UNBOUND_OPTIONS OPENSSL_NGINX_OPTIONS NGINX_BASE_OPTIONS)
  [[ -f "$file" && -r "$file" && ! -L "$file" ]] ||
    { build_flags_error "Missing or unsafe config: $file"; return 1; }
  while IFS= read -r line || [[ -n "$line" ]]; do
    ((number+=1))
    [[ "$line" =~ ^[[:space:]]*(#|$) ]] && continue
    if [[ ! "$line" =~ ^([A-Z][A-Z0-9_]*)=(.*)$ ]]; then
      build_flags_error "$file:$number: expected literal KEY=value"; return 1
    fi
    key="${BASH_REMATCH[1]}"; value="${BASH_REMATCH[2]}"
    case "$key" in
      BUILD_CC_OPT|BUILD_LD_OPT|NGINX_CC_EXTRA|OPENSSL_TEST_ENABLE_OPTIONS|\
      OPENSSL_TEST_DISABLE_OPTIONS|OPENSSL_UNBOUND_OPTIONS|OPENSSL_NGINX_OPTIONS|NGINX_BASE_OPTIONS) ;;
      *) build_flags_error "$file:$number: unknown flag group $key"; return 1 ;;
    esac
    [[ ! -v "seen[$key]" && -n "$value" ]] ||
      { build_flags_error "$file:$number: duplicate/empty group $key"; return 1; }
    # Restrict to plain compiler/configure words; no shell expansion, quoting or escapes.
    [[ "$value" =~ ^[A-Za-z0-9_+./=,:\ -]+$ ]] ||
      { build_flags_error "$file:$number: invalid characters in $key"; return 1; }
    printf -v "$key" '%s' "$value"
    export "$key"
    seen["$key"]=1
  done < "$file"
  local required
  for required in "${keys[@]}"; do
    [[ -v "seen[$required]" ]] ||
      { build_flags_error "missing flag group $required"; return 1; }
  done
}
# Append whitespace-separated literal words to the supplied array variable.
build_flags_words() {
  local key="$1" array="$2" word
  local -a words=()
  read -r -a words <<< "${!key}"
  for word in "${words[@]}"; do
    local -n target="$array"
    target+=("$word")
  done
}
