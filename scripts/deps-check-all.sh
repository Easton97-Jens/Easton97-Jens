#!/usr/bin/env bash
set -euo pipefail
readonly STATUS_UNKNOWN="nicht bestimmbar"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

REPORT="${REPORT:-deps-report.md}"
URLS="${URLS:-deps-updates-urls.txt}"
SEC_URLS="${SEC_URLS:-deps-security-updates-urls.txt}"
BUILD_SCRIPT="${BUILD_SCRIPT:-$SCRIPT_DIR/build-nginx.sh}"

CONF="${CONF:-$SCRIPT_DIR/../deps.conf}"
LOCK="${LOCK:-$SCRIPT_DIR/../.deps/deps.lock}"
DEPS_DIR="${DEPS_DIR:-$SCRIPT_DIR/../.deps/repos}"

SKIP_SUBMODULES="${SKIP_SUBMODULES:-0}"
SKIP_RELEASE="${SKIP_RELEASE:-0}"
SKIP_OSV="${SKIP_OSV:-0}"
CURL_CONNECT_TIMEOUT="${CURL_CONNECT_TIMEOUT:-3}"
CURL_MAX_TIME="${CURL_MAX_TIME:-8}"

GIT_FETCH_FILTER="${GIT_FETCH_FILTER:---filter=blob:none}"
GIT_FETCH_FILTER_ARGS=()
if [[ -n "$GIT_FETCH_FILTER" ]]; then
  read -r -a GIT_FETCH_FILTER_ARGS <<< "$GIT_FETCH_FILTER"
fi

ensure_cmd() {
  local cmd="$1"
  if command -v "$cmd" >/dev/null 2>&1; then return 0; fi

  echo "Kommando '$cmd' fehlt – installiere über apt-get ..." >&2
  export DEBIAN_FRONTEND=noninteractive
  sudo apt-get update -y
  sudo apt-get install -y "$cmd"

  command -v "$cmd" >/dev/null 2>&1 || { echo "Fehler: '$cmd' konnte nicht installiert werden." >&2; exit 1; }
}

ensure_cmd git
ensure_cmd curl
ensure_cmd jq

# ------------------------------------------------------------------------------
# Security-kritische Dependencies => ALLE
# ------------------------------------------------------------------------------
is_security() {
  local name="$1"
  [[ -n "$name" ]] && return 0
  return 1
}

# ------------------------------------------------------------------------------
# OSV.dev CVE-Abfrage für aktuellen Commit
# ------------------------------------------------------------------------------
osv_count=0
osv_ids=""
osv_raw=""
osv_note=""
osv_failures=0
repo_failures=0

# Liefert je Vulnerability "ID|LABEL|SCORE|SUMMARY". OSV gibt in severity[].score
# einen CVSS-Vektor an, keinen Zahlenwert. Der Basis-Score wird daher für CVSS 3.x
# berechnet; sonst gilt die Einstufung aus database_specific.severity.
osv_severity_rows() {
  jq -r '
    def roundup: (. * 100000 | round) as $i
      | if $i % 10000 == 0 then $i / 100000 else (($i / 10000 | floor) + 1) / 10 end;
    def cvss3_score:
      (split("/") | map(split(":") | {key: .[0], value: .[1]}) | from_entries) as $m
      | {N: 0.85, A: 0.62, L: 0.55, P: 0.2}[$m.AV // ""] as $av
      | {L: 0.77, H: 0.44}[$m.AC // ""] as $ac
      | (if $m.S == "C" then {N: 0.85, L: 0.68, H: 0.5} else {N: 0.85, L: 0.62, H: 0.27} end)[$m.PR // ""] as $pr
      | {N: 0.85, R: 0.62}[$m.UI // ""] as $ui
      | {H: 0.56, L: 0.22, N: 0} as $w
      | [$av, $ac, $pr, $ui, $w[$m.C // ""], $w[$m.I // ""], $w[$m.A // ""]] as $all
      | if ($all | any(. == null)) or ($m.S != "U" and $m.S != "C") then null
        else
          (1 - (1 - $all[4]) * (1 - $all[5]) * (1 - $all[6])) as $iss
          | (if $m.S == "C" then 7.52 * ($iss - 0.029) - 3.25 * pow($iss - 0.02; 15) else 6.42 * $iss end) as $impact
          | (8.22 * $av * $ac * $pr * $ui) as $exploit
          | if $impact <= 0 then 0
            elif $m.S == "C" then ([1.08 * ($impact + $exploit), 10] | min | roundup)
            else ([$impact + $exploit, 10] | min | roundup)
            end
        end;
    def score_of:
      if type == "number" then .
      elif type != "string" then null
      elif startswith("CVSS:3.") then cvss3_score
      else (tonumber? // null)
      end;
    def label_of($s):
      if $s >= 9 then "CRITICAL" elif $s >= 7 then "HIGH"
      elif $s >= 4 then "MEDIUM" elif $s > 0 then "LOW" else "NONE" end;
    def db_label:
      ([.database_specific.severity?, (.affected[]? | .database_specific.severity?)]
       | map(select(type == "string") | ascii_upcase | if . == "MODERATE" then "MEDIUM" else . end)
       | map(select(IN("CRITICAL", "HIGH", "MEDIUM", "LOW"))) | first) // "UNKNOWN";
    .vulns[]
    | ([.severity[]?, (.affected[]? | .severity[]?) | .score | score_of | select(. != null)] | max) as $s
    | "\(.id)|" + (if $s == null then db_label else label_of($s) end) + "|"
      + (if $s == null then "unbekannt" else ($s | tostring) end) + "|"
      + ((.summary // "Kein Summary") | gsub("[\r\n]+"; " "))
  '
}

osv_query_commit() {
  local commit="$1"

  osv_count=0
  osv_ids=""
  osv_raw=""
  osv_note=""

  local payload response http_status page_token="" vulns="[]" page=0
  while :; do
    payload=$(jq -n --arg commit "$commit" --arg token "$page_token" \
      '{commit: $commit} + (if $token == "" then {} else {page_token: $token} end)')

    if ! http_status=$(
      curl -sS --retry 2 --connect-timeout "$CURL_CONNECT_TIMEOUT" --max-time "$CURL_MAX_TIME" \
        -X POST -H "Content-Type: application/json" -w '%{http_code}' -o "$OSV_RESPONSE" \
        -d "$payload" https://api.osv.dev/v1/query
    ); then
      osv_query_failed "keine Verbindung"
      return 0
    fi
    response=$(<"$OSV_RESPONSE")

    if [[ "$http_status" != "200" ]]; then
      osv_query_failed "HTTP $http_status"
      return 0
    fi
    # Nur ein Objekt ohne Fehlercode zählt als Antwort; {} bedeutet "keine Treffer".
    if ! jq -se 'length == 1 and (.[0] | type == "object" and (has("code") | not)
          and ((.vulns // []) | type == "array"))' <<< "$response" >/dev/null 2>&1; then
      osv_query_failed "unerwartete Antwort"
      return 0
    fi

    if ! vulns=$(jq -c --slurpfile seen <(printf '%s' "$vulns") '$seen[0] + (.vulns // [])' <<< "$response"); then
      osv_query_failed "Antwort nicht auswertbar"
      return 0
    fi
    page_token=$(jq -r '.next_page_token // ""' <<< "$response")
    [[ -n "$page_token" ]] || break
    page=$((page + 1))
    if (( page >= 20 )); then
      osv_query_failed "zu viele Ergebnisseiten"
      return 0
    fi
  done

  osv_count=$(jq 'length' <<< "$vulns")

  if (( osv_count == 0 )); then
    osv_note="keine bekannten Vulnerabilities für diesen Commit (OSV.dev)"
    return 0
  fi

  osv_raw=$(jq -c '{vulns: .}' <<< "$vulns")
  osv_ids=$(jq -r 'map(.id) | join(",")' <<< "$vulns")
}

osv_query_failed() {
  osv_failures=$((osv_failures + 1))
  osv_note="⚠️ OSV-Abfrage fehlgeschlagen ($1) – Sicherheitsstatus unbekannt"
  echo "WARN [osv] $osv_note" >&2
}

# ------------------------------------------------------------------------------
# GitHub-Release-Abfrage
# ------------------------------------------------------------------------------
gh_tag=""
gh_date=""
gh_html_url=""
have_release=0

github_latest_release() {
  local repo_url="$1"

  gh_tag="(keine Releases oder API-Fehler)"
  gh_date="-"
  gh_html_url="-"
  have_release=0

  [[ "$repo_url" != https://github.com/* ]] && return 0

  local repo_path
  repo_path=$(echo "$repo_url" | sed -E 's#https://github.com/([^/]+/[^/.]+).*#\1#')

  local api_url="https://api.github.com/repos/$repo_path/releases/latest"
  local curl_args=(-s --connect-timeout "$CURL_CONNECT_TIMEOUT" --max-time "$CURL_MAX_TIME")

  if [[ -n "${GITHUB_TOKEN:-}" ]]; then
    curl_args+=(-H "Authorization: Bearer $GITHUB_TOKEN")
  fi

  local api_response
  api_response=$(curl "${curl_args[@]}" "$api_url" 2>/dev/null || true)

  if [[ -z "$api_response" ]]; then
    gh_tag="(keine Releases oder API-Antwort leer)"
    return 0
  fi

  if [[ "$api_response" == *"Not Found"* ]]; then
    gh_tag="(keine Releases definiert – GitHub 404)"
    return 0
  fi

  if echo "$api_response" | jq -e '.tag_name? // empty' >/dev/null 2>&1; then
    gh_tag=$(echo "$api_response" | jq -r '.tag_name')
    gh_date=$(echo "$api_response" | jq -r '.published_at // "-"')
    gh_html_url=$(echo "$api_response" | jq -r '.html_url // "-"')
    have_release=1
  else
    gh_tag="(keine Releases definiert)"
  fi
}

# ------------------------------------------------------------------------------
# Clone-Optionen aus build-nginx.sh parsen (optional)
# ------------------------------------------------------------------------------
declare -A BUILD_CLONE_OPTS

parse_build_script_clones() {
  [[ ! -f "$BUILD_SCRIPT" ]] && return 0

  while IFS= read -r line; do
    line="${line%%#*}"
    [[ "$line" =~ git[[:space:]]+clone ]] || continue

    read -ra tokens <<< "$line"

    local url_idx=-1
    local i
    for i in "${!tokens[@]}"; do
      if [[ "${tokens[$i]}" == https://github.com/* ]]; then
        url_idx=$i
        break
      fi
    done
    (( url_idx < 0 )) && continue

    local url="${tokens[$url_idx]}"

    local clone_opts=""
    if (( url_idx > 2 )); then
      clone_opts="${tokens[*]:2:url_idx-2}"
    fi

    BUILD_CLONE_OPTS["$url"]="$clone_opts"
  done < "$BUILD_SCRIPT"
}

# ------------------------------------------------------------------------------
# Temporäre Dateien: Body & Security-Summary
# ------------------------------------------------------------------------------
REPORT_BODY=$(mktemp)
SEC_SUMMARY=$(mktemp)
OSV_RESPONSE=$(mktemp)
trap 'rm -f "$REPORT_BODY" "$SEC_SUMMARY" "$OSV_RESPONSE"' EXIT

echo "_Noch keine Security-relevanten Repositories ausgewertet._" > "$SEC_SUMMARY"

report_header() {
  cat <<EOF
# 📦 Dependency Report

_Automatisch erzeugt: $(date -u +"%Y-%m-%d %H:%M:%S UTC")_

## 🔐 Security-Zusammenfassung

$(cat "$SEC_SUMMARY")

## 📁 Git-Repositories

$(cat "$REPORT_BODY")
EOF
}

# ------------------------------------------------------------------------------
# deps.conf Parser
# ------------------------------------------------------------------------------
parse_deps_conf_line() {
  local line="$1"

  line="${line%%#*}"
  line="${line#"${line%%[![:space:]]*}"}"
  line="${line%"${line##*[![:space:]]}"}"

  [[ -z "${line//[[:space:]]/}" ]] && return 1

  local dep_name dep_url dep_refspec
  read -r dep_name dep_url dep_refspec _rest <<<"$line"

  [[ -z "${dep_name:-}" || -z "${dep_url:-}" ]] && return 1

  local kind="none"
  local value=""

  case "${dep_refspec:-}" in
    tag:*)
      kind="tag"
      value="${dep_refspec#tag:}"
      ;;
    branch:*)
      kind="branch"
      value="${dep_refspec#branch:}"
      ;;
    commit:*)
      kind="commit"
      value="${dep_refspec#commit:}"
      ;;
    *)
      kind="none"
      value=""
      ;;
  esac

  DEP_NAME="$dep_name"
  DEP_URL="$dep_url"
  DEP_REF_KIND="$kind"
  DEP_REF_VALUE="$value"
  return 0
}

run_git_logged() {
  local repo_name="$1"
  local repo_url="$2"
  local stage="$3"
  shift 3

  local stderr_file
  stderr_file=$(mktemp)

  # Status direkt sichern: nach einem if-Block ohne else wäre $? immer 0.
  local status=0
  "$@" 2>"$stderr_file" || status=$?
  if (( status == 0 )); then
    rm -f "$stderr_file"
    return 0
  fi

  local stderr_output=""
  if [[ -s "$stderr_file" ]]; then
    stderr_output=$(<"$stderr_file")
  fi
  rm -f "$stderr_file"

  echo "ERROR [$stage] repo=$repo_name url=$repo_url cmd: $*" >&2
  if [[ -n "$stderr_output" ]]; then
    echo "$stderr_output" >&2
  fi
  return "$status"
}

# Der Aufruf "process_repo ... || record_repo_failure" schaltet errexit in allen
# aufgerufenen Funktionen ab. Fehler müssen dort ausdrücklich zurückgegeben werden.
remote_default_branch() {
  local repo_dir="$1" repo_name="$2" repo_url="$3" output
  output=$(run_git_logged "$repo_name" "$repo_url" "remote-show" git -C "$repo_dir" remote show origin) || return 1
  awk '/HEAD branch/ {print $NF}' <<< "$output"
}

# ------------------------------------------------------------------------------
# Checkout exakt auf deps.conf Referenz
# ------------------------------------------------------------------------------
checkout_to_ref() {
  local repo_dir="$1"
  local repo_name="$2"
  local repo_url="$3"
  local kind="$4"
  local value="$5"
  local strategy="default-branch"

  echo "Checkout-Kontext: name=$repo_name url=$repo_url ref_kind=$kind ref_value=${value:-<none>}" >&2

  case "$kind" in
    commit)
      strategy="commit:$value"
      echo "Checkout-Strategie: $strategy" >&2
      run_git_logged "$repo_name" "$repo_url" "checkout/fetch-commit" git -C "$repo_dir" fetch "${GIT_FETCH_FILTER_ARGS[@]}" --quiet origin "$value" || return 1
      run_git_logged "$repo_name" "$repo_url" "checkout/commit" git -C "$repo_dir" checkout -q "$value" || return 1
      ;;
    tag)
      strategy="tag:$value via refs/tags"
      echo "Checkout-Strategie: $strategy" >&2
      run_git_logged "$repo_name" "$repo_url" "checkout/fetch-tags" git -C "$repo_dir" fetch --force --tags origin || return 1
      if ! git -C "$repo_dir" rev-parse -q --verify "refs/tags/$value" >/dev/null 2>&1; then
        echo "ERROR [checkout/tag-missing] repo=$repo_name url=$repo_url tag=$value" >&2
        return 1
      fi
      if ! run_git_logged "$repo_name" "$repo_url" "checkout/tag-tags-path" git -C "$repo_dir" checkout -q "tags/$value"; then
        echo "Checkout-Fallback: tag literal '$value'" >&2
        run_git_logged "$repo_name" "$repo_url" "checkout/tag-literal" git -C "$repo_dir" checkout -q "$value" || return 1
      fi
      ;;
    branch)
      strategy="branch:$value from origin/$value"
      echo "Checkout-Strategie: $strategy" >&2
      run_git_logged "$repo_name" "$repo_url" "checkout/fetch-branch" git -C "$repo_dir" fetch "${GIT_FETCH_FILTER_ARGS[@]}" --quiet origin "$value" || return 1
      if ! run_git_logged "$repo_name" "$repo_url" "checkout/branch-origin" git -C "$repo_dir" checkout -q -B "$value" "origin/$value"; then
        echo "Checkout-Fallback: lokale Branch-Referenz '$value'" >&2
        run_git_logged "$repo_name" "$repo_url" "checkout/branch-local" git -C "$repo_dir" checkout -q "$value" || return 1
      fi
      ;;
    none)
      local default_branch
      default_branch=$(remote_default_branch "$repo_dir" "$repo_name" "$repo_url") || return 1
      echo "Checkout-Strategie: default-branch" >&2
      if [[ -n "${default_branch:-}" ]]; then
        run_git_logged "$repo_name" "$repo_url" "checkout/fetch-default-branch" git -C "$repo_dir" fetch "${GIT_FETCH_FILTER_ARGS[@]}" --quiet origin "$default_branch" || return 1
        run_git_logged "$repo_name" "$repo_url" "checkout/default-branch" git -C "$repo_dir" checkout -q -B "$default_branch" "origin/$default_branch" || return 1
      else
        echo "WARN [checkout/default-branch] repo=$repo_name url=$repo_url HEAD branch nicht bestimmbar" >&2
      fi
      ;;
    *)
      echo "ERROR [checkout/unknown-ref-kind] repo=$repo_name url=$repo_url ref_kind=$kind ref_value=${value:-<none>}" >&2
      return 1
      ;;
  esac

  if [[ "$SKIP_SUBMODULES" != "1" && -f "$repo_dir/.gitmodules" ]]; then
    echo "Submodule-Strategie: update --init --recursive" >&2
    run_git_logged "$repo_name" "$repo_url" "submodules/update" git -C "$repo_dir" submodule update --init --recursive ||
      echo "WARN [submodules] repo=$repo_name: Submodule unvollständig; geprüft wird nur das Haupt-Repository" >&2
  fi
}

# ------------------------------------------------------------------------------
# Hauptverarbeitung
# ------------------------------------------------------------------------------
parse_build_script_clones

: > "$URLS"
: > "$SEC_URLS"

mkdir -p "$DEPS_DIR"

INPUT_MODE=""
if [[ -f "$CONF" ]]; then
  INPUT_MODE="conf"
elif [[ -f "$LOCK" ]]; then
  INPUT_MODE="lock"
else
  echo "ERROR: Weder deps.conf gefunden ($CONF) noch deps.lock ($LOCK)" >&2
  exit 1
fi

# Normalize deps.conf before reading (extra safety)
if [[ "$INPUT_MODE" == "conf" ]]; then
  sed -i 's/\r$//' "$CONF"
  if [[ -n "$(tail -c1 "$CONF" 2>/dev/null || true)" ]]; then
    printf '\n' >> "$CONF"
  fi
fi

# Neuester Versions-Tag im Schema des Referenz-Tags (z. B. "curl-8_24_0" -> "curl-*").
# Fremde Tags wie "rsaref" oder "tiny-curl-8_4_0" zählen nicht. Vorabversionen zählen
# nur, wenn der Referenz-Tag selbst eine Vorabversion ist.
latest_release_tag() {
  local repo_dir="$1" reference="$2"
  local version='[0-9]+([._][0-9]+)*[a-z]?'
  local pre='[._-]?(alpha|beta|rc|pre|dev)[._-]?[0-9]*'
  local prefix="" allow_pre="" core pattern

  # Vorab-Suffix zuerst entfernen, sonst gälte "v1.2rc" als Präfix von "v1.2rc3".
  core=$(sed -E "s/${pre}\$//" <<< "$reference")
  [[ "$core" == "$reference" ]] || allow_pre="(${pre})?"
  if [[ "$core" =~ ^(.*[^0-9._])?${version}$ ]]; then
    prefix="${BASH_REMATCH[1]}"
    prefix=$(sed 's/[][\.*^$+?(){}|/]/\\&/g' <<< "$prefix")
  else
    prefix='(v|version-|release-)?'
    allow_pre=""
  fi
  pattern="^${prefix}${version}${allow_pre}\$"

  git -C "$repo_dir" \
    -c versionsort.suffix=-alpha -c versionsort.suffix=alpha \
    -c versionsort.suffix=-beta -c versionsort.suffix=beta \
    -c versionsort.suffix=-pre -c versionsort.suffix=pre \
    -c versionsort.suffix=-dev -c versionsort.suffix=dev \
    -c versionsort.suffix=-rc -c versionsort.suffix=rc \
    tag --sort=-v:refname | PATTERN="$pattern" awk '$0 ~ ENVIRON["PATTERN"] && !found { print; found = 1 }'
}

process_repo() {
  local name="$1"
  local url="$2"
  local ref_kind="$3"
  local ref_value="$4"

  echo "==> Bearbeite $name ($url)" >&2

  local repo_dir="$DEPS_DIR/$name"

  if [[ ! -d "$repo_dir/.git" ]]; then
    run_git_logged "$name" "$url" "clone" git clone "$url" "$repo_dir" || return 1
  else
    run_git_logged "$name" "$url" "remote-set-url" git -C "$repo_dir" remote set-url origin "$url" || return 1
  fi

  checkout_to_ref "$repo_dir" "$name" "$url" "$ref_kind" "$ref_value" || return 1

  local local_head local_desc default_branch
  local update_branch update_tag update_release remote_head
  local branch_status tag_status release_status
  local remote_ref latest_tag tag_commit
  local build_clone_opts default_clone_opts clone_diff

  local_head=$(git -C "$repo_dir" rev-parse HEAD) || return 1
  local_desc=$(git -C "$repo_dir" describe --tags --always 2>/dev/null || echo "$local_head")

  default_branch=$(remote_default_branch "$repo_dir" "$name" "$url") || return 1

  update_branch=0
  update_tag=0
  update_release=0
  remote_head="-"

  if [[ -n "${default_branch:-}" ]]; then
    remote_ref="origin/$default_branch"
    git -C "$repo_dir" fetch --quiet "${GIT_FETCH_FILTER_ARGS[@]}" origin "$default_branch" || true
    if remote_head=$(git -C "$repo_dir" rev-parse "$remote_ref" 2>/dev/null); then
      if [[ "$local_head" != "$remote_head" ]]; then
        branch_status="UPDATE verfügbar"
        update_branch=1
      else
        branch_status="Up to date"
      fi
    else
      branch_status="$STATUS_UNKNOWN"
    fi
  else
    default_branch="unbekannt"
    branch_status="$STATUS_UNKNOWN"
  fi

  local reference_tag=""
  if [[ "$ref_kind" == "tag" ]]; then
    reference_tag="$ref_value"
  else
    reference_tag=$(git -C "$repo_dir" describe --tags --abbrev=0 2>/dev/null || true)
  fi
  latest_tag=$(latest_release_tag "$repo_dir" "$reference_tag") || return 1
  if [[ -n "$latest_tag" ]]; then
    tag_commit=$(git -C "$repo_dir" rev-list -n 1 "$latest_tag") || return 1
    if git -C "$repo_dir" merge-base --is-ancestor "$tag_commit" "$local_head"; then
      tag_status="Up to date"
    else
      tag_status="UPDATE verfügbar"
      update_tag=1
    fi
  else
    latest_tag="(keine Versions-Tags)"
    tag_commit="-"
    tag_status="$STATUS_UNKNOWN"
  fi

  if [[ "$SKIP_RELEASE" == "1" ]]; then
    have_release=0
    gh_tag="(Release-Check deaktiviert)"
    gh_date="-"
    gh_html_url="-"
    release_status="$STATUS_UNKNOWN"
  else
    github_latest_release "$url"

    release_status="$STATUS_UNKNOWN"
    if (( have_release )); then
      if git -C "$repo_dir" rev-parse -q --verify "refs/tags/$gh_tag" >/dev/null 2>&1; then
        if git -C "$repo_dir" merge-base --is-ancestor "$gh_tag" "$local_head"; then
          release_status="Up to date"
        else
          release_status="UPDATE verfügbar"
          update_release=1
        fi
      else
        release_status="UPDATE verfügbar (Release-Tag nicht lokal)"
        update_release=1
      fi
    fi
  fi

  local security_block=""
  if is_security "$name"; then
    if [[ "$SKIP_OSV" == "1" ]]; then
      if grep -q "_Noch keine Security-relevanten Repositories ausgewertet._" "$SEC_SUMMARY"; then
        : > "$SEC_SUMMARY"
      fi
      echo "- \`$name\`: OSV-Check deaktiviert" >> "$SEC_SUMMARY"
      security_block=$'\n'"- 🔐 Security (OSV.dev, aktueller Commit):"$'\n'"  - OSV-Check deaktiviert"
    else
      osv_query_commit "$local_head"

      if grep -q "_Noch keine Security-relevanten Repositories ausgewertet._" "$SEC_SUMMARY"; then
        : > "$SEC_SUMMARY"
      fi

      if (( osv_count > 0 )) && [[ -n "$osv_raw" ]]; then
        local crit=0 high=0 med=0 low=0 none=0 unk=0
        while IFS='|' read -r vid vlabel vscore vsummary; do
          case "$vlabel" in
            CRITICAL) ((crit+=1)) ;;
            HIGH)     ((high+=1)) ;;
            MEDIUM)   ((med+=1)) ;;
            LOW)      ((low+=1)) ;;
            NONE)     ((none+=1)) ;;
            *)        ((unk+=1)) ;;
          esac
        done < <(
          osv_severity_rows <<< "$osv_raw"
        )

        local parts=()
        ((crit > 0)) && parts+=("🔴 ${crit}×CRITICAL")
        ((high > 0)) && parts+=("🟠 ${high}×HIGH")
        ((med  > 0)) && parts+=("🟡 ${med}×MEDIUM")
        ((low  > 0)) && parts+=("🟢 ${low}×LOW")
        ((none > 0)) && parts+=("⚪ ${none}×NONE")
        ((unk  > 0)) && parts+=("⚪ ${unk}×UNKNOWN")

        local overview=""
        if ((${#parts[@]} > 0)); then
          overview=$(IFS=", "; echo "${parts[*]}")
        else
          overview="Severity-Angaben fehlen"
        fi

        echo "- \`$name\`: ${osv_count} Vulnerabilities – ${overview} – IDs: ${osv_ids}" >> "$SEC_SUMMARY"

        security_block=$'\n''- 🔐 Security (OSV.dev, aktueller Commit):'
        while IFS='|' read -r vid vlabel vscore vsummary; do
          local emoji="⚪"
          case "$vlabel" in
            CRITICAL) emoji="🔴" ;;
            HIGH)     emoji="🟠" ;;
            MEDIUM)   emoji="🟡" ;;
            LOW)      emoji="🟢" ;;
            *)        ;; # Keep the unknown-severity marker.
          esac
          security_block+=$'\n'"  - ${emoji} ${vlabel} (Score ${vscore}) – \`${vid}\`: ${vsummary}"
        done < <(
          osv_severity_rows <<< "$osv_raw"
        )
      else
        echo "- \`$name\`: $osv_note" >> "$SEC_SUMMARY"
        security_block=$'\n'"- 🔐 Security (OSV.dev, aktueller Commit):"$'\n'"  - $osv_note"
      fi
    fi
  fi

  build_clone_opts="${BUILD_CLONE_OPTS[$url]:-}"
  default_clone_opts="--recurse-submodules"
  clone_diff="nein"

  if [[ -n "$build_clone_opts" && "$build_clone_opts" != "$default_clone_opts" ]]; then
    clone_diff="JA"
  fi

  {
    echo "### \`$name\`"
    echo
    echo "- 🌐 URL: \`$url\`"
    echo "- 📁 Repo dir: \`$repo_dir\`"
    echo "- 🔢 Local HEAD: \`$local_head\`"
    echo "- 🏷️ Local describe: \`$local_desc\`"
    echo "- 🌿 Default branch: \`$default_branch\`"
    echo "- ☁️ Remote HEAD: \`$remote_head\`"
    echo "- 🔄 Branch-Status: **$branch_status**"
    echo "- 🏷️ Neuester Tag (Git): \`$latest_tag\` (Commit \`$tag_commit\`)"
    echo "- 📌 Tag-Status: **$tag_status**"
    if (( have_release )); then
      echo "- 🚀 Neuester Release (GitHub): \`$gh_tag\` ($gh_date)"
      echo "- 🔗 Release-URL: <$gh_html_url>"
      echo "- 📦 Release-Status: **$release_status**"
    else
      echo "- 🚀 Neuester Release (GitHub): $gh_tag"
      echo "- 📦 Release-Status: **$release_status**"
    fi

    if [[ "$ref_kind" != "none" && -n "${ref_value:-}" ]]; then
      echo "- 📌 Gewünschter Pin: \`${ref_kind}:${ref_value}\`"
    else
      echo "- 📌 Gewünschter Pin: _(keiner – Default-Branch)_"
    fi

    if [[ -n "$build_clone_opts" ]]; then
      echo "- 🧩 Build-Script Clone: \`git clone $build_clone_opts $url\`"
      echo "- ⚠️ Clone-Config-Abweichung: **$clone_diff** (Standard: \`git clone --recurse-submodules $url \$name\`)"
    else
      echo "- 🧩 Build-Script Clone: _(kein Eintrag in \`$BUILD_SCRIPT\` gefunden)_"
    fi

    printf "%s\n" "$security_block"
    echo
  } >> "$REPORT_BODY"

  if [[ "$update_branch" -eq 1 || "$update_tag" -eq 1 || "$update_release" -eq 1 ]]; then
    echo "$url" >> "$URLS"
    echo "$url" >> "$SEC_URLS"
  fi
}

# Ein nicht prüfbares Repository darf weder fehlen noch als unauffällig erscheinen.
record_repo_failure() {
  local name="$1" url="$2"
  repo_failures=$((repo_failures + 1))
  if grep -q "_Noch keine Security-relevanten Repositories ausgewertet._" "$SEC_SUMMARY"; then
    : > "$SEC_SUMMARY"
  fi
  echo "- \`$name\`: ⚠️ Prüfung fehlgeschlagen – Sicherheitsstatus unbekannt" >> "$SEC_SUMMARY"
  {
    echo "### \`$name\`"
    echo
    echo "- 🌐 URL: \`$url\`"
    echo "- ⚠️ Checkout oder Auswertung fehlgeschlagen; siehe Protokoll"
    echo
  } >> "$REPORT_BODY"
}

if [[ "$INPUT_MODE" == "conf" ]]; then
  while IFS= read -r line || [[ -n "$line" ]]; do
    if ! parse_deps_conf_line "$line"; then
      continue
    fi
    process_repo "$DEP_NAME" "$DEP_URL" "$DEP_REF_KIND" "$DEP_REF_VALUE" ||
      record_repo_failure "$DEP_NAME" "$DEP_URL"
  done < "$CONF"
else
  while IFS=$'\t' read -r type name url ref_kind ref_value rest; do
    [[ -z "${type:-}" || "$type" =~ ^# ]] && continue
    [[ "$type" != "git" ]] && continue
    [[ -z "${name:-}" || -z "${url:-}" || -z "${ref_kind:-}" || -z "${ref_value:-}" ]] && continue
    process_repo "$name" "$url" "$ref_kind" "$ref_value" ||
      record_repo_failure "$name" "$url"
  done < "$LOCK"
fi

sort -u "$URLS" -o "$URLS"
sort -u "$SEC_URLS" -o "$SEC_URLS"

report_header > "$REPORT"

echo "Fertig:"
echo "  Report: $REPORT"
echo "  URLs (alle Updates): $URLS"
echo "  URLs (Security-Updates): $SEC_URLS"

if (( repo_failures > 0 || osv_failures > 0 )); then
  echo "ERROR: Report unvollständig: $repo_failures Repositories nicht prüfbar, $osv_failures OSV-Abfragen fehlgeschlagen" >&2
  exit 1
fi
