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

osv_query_commit() {
  local commit="$1"

  osv_count=0
  osv_ids=""
  osv_raw=""
  osv_note=""

  local payload
  payload=$(jq -n --arg commit "$commit" '{commit: $commit}')

  local response
  response=$(
    curl -s --connect-timeout "$CURL_CONNECT_TIMEOUT" --max-time "$CURL_MAX_TIME" \
      -X POST -H "Content-Type: application/json" \
      -d "$payload" https://api.osv.dev/v1/query || true
  )

  if [[ -z "$response" ]]; then
    osv_note="OSV-Abfrage fehlgeschlagen oder leere Antwort"
    return 0
  fi

  osv_count=$(echo "$response" | jq '.vulns | length // 0')

  if (( osv_count == 0 )); then
    osv_note="keine bekannten Vulnerabilities für diesen Commit (OSV.dev)"
    return 0
  fi

  osv_raw="$response"
  osv_ids=$(echo "$response" | jq -r '.vulns[].id' | paste -sd "," -)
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

  if "$@" 2>"$stderr_file"; then
    rm -f "$stderr_file"
    return 0
  fi

  local status=$?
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
      run_git_logged "$repo_name" "$repo_url" "checkout/fetch-commit"         git -C "$repo_dir" fetch "${GIT_FETCH_FILTER_ARGS[@]}" --quiet origin "$value"
      run_git_logged "$repo_name" "$repo_url" "checkout/commit"         git -C "$repo_dir" checkout -q "$value"
      ;;
    tag)
      strategy="tag:$value via refs/tags"
      echo "Checkout-Strategie: $strategy" >&2
      run_git_logged "$repo_name" "$repo_url" "checkout/fetch-tags"         git -C "$repo_dir" fetch --force --tags origin
      if ! git -C "$repo_dir" rev-parse -q --verify "refs/tags/$value" >/dev/null 2>&1; then
        echo "ERROR [checkout/tag-missing] repo=$repo_name url=$repo_url tag=$value" >&2
        return 1
      fi
      if ! run_git_logged "$repo_name" "$repo_url" "checkout/tag-tags-path"         git -C "$repo_dir" checkout -q "tags/$value"; then
        echo "Checkout-Fallback: tag literal '$value'" >&2
        run_git_logged "$repo_name" "$repo_url" "checkout/tag-literal"           git -C "$repo_dir" checkout -q "$value"
      fi
      ;;
    branch)
      strategy="branch:$value from origin/$value"
      echo "Checkout-Strategie: $strategy" >&2
      run_git_logged "$repo_name" "$repo_url" "checkout/fetch-branch"         git -C "$repo_dir" fetch "${GIT_FETCH_FILTER_ARGS[@]}" --quiet origin "$value"
      if ! run_git_logged "$repo_name" "$repo_url" "checkout/branch-origin"         git -C "$repo_dir" checkout -q -B "$value" "origin/$value"; then
        echo "Checkout-Fallback: lokale Branch-Referenz '$value'" >&2
        run_git_logged "$repo_name" "$repo_url" "checkout/branch-local"           git -C "$repo_dir" checkout -q "$value"
      fi
      ;;
    none)
      local default_branch
      default_branch=$(git -C "$repo_dir" remote show origin 2>/dev/null | awk '/HEAD branch/ {print $NF}')
      echo "Checkout-Strategie: default-branch" >&2
      if [[ -n "${default_branch:-}" ]]; then
        run_git_logged "$repo_name" "$repo_url" "checkout/fetch-default-branch"           git -C "$repo_dir" fetch "${GIT_FETCH_FILTER_ARGS[@]}" --quiet origin "$default_branch"
        run_git_logged "$repo_name" "$repo_url" "checkout/default-branch"           git -C "$repo_dir" checkout -q -B "$default_branch" "origin/$default_branch"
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
    run_git_logged "$repo_name" "$repo_url" "submodules/update"       git -C "$repo_dir" submodule update --init --recursive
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

process_repo() {
  local name="$1"
  local url="$2"
  local ref_kind="$3"
  local ref_value="$4"

  echo "==> Bearbeite $name ($url)" >&2

  local repo_dir="$DEPS_DIR/$name"

  if [[ ! -d "$repo_dir/.git" ]]; then
    run_git_logged "$name" "$url" "clone"       git clone --recurse-submodules "$url" "$repo_dir"
  else
    run_git_logged "$name" "$url" "remote-set-url"       git -C "$repo_dir" remote set-url origin "$url"
  fi

  checkout_to_ref "$repo_dir" "$name" "$url" "$ref_kind" "$ref_value"

  local local_head local_desc default_branch
  local update_branch update_tag update_release remote_head
  local branch_status tag_status release_status
  local remote_ref latest_tag tag_commit
  local build_clone_opts default_clone_opts clone_diff

  local_head=$(git -C "$repo_dir" rev-parse HEAD)
  local_desc=$(git -C "$repo_dir" describe --tags --always 2>/dev/null || echo "$local_head")

  default_branch=$(git -C "$repo_dir" remote show origin 2>/dev/null | awk '/HEAD branch/ {print $NF}')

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

  latest_tag=$(git -C "$repo_dir" tag --sort=-v:refname | head -n 1 || true)
  if [[ -n "$latest_tag" ]]; then
    tag_commit=$(git -C "$repo_dir" rev-list -n 1 "$latest_tag")
    if [[ "$local_head" != "$tag_commit" ]]; then
      tag_status="UPDATE verfügbar"
      update_tag=1
    else
      tag_status="Up to date"
    fi
  else
    latest_tag="(keine Tags)"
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
        local crit=0 high=0 med=0 low=0 unk=0
        while IFS='|' read -r vid vlabel vscore vsummary; do
          case "$vlabel" in
            CRITICAL) ((crit+=1)) ;;
            HIGH)     ((high+=1)) ;;
            MEDIUM)   ((med+=1)) ;;
            LOW)      ((low+=1)) ;;
            *)        ((unk+=1)) ;;
          esac
        done < <(
          echo "$osv_raw" | jq -r '
            def sev_label:
              ( .severity[0].score // 0 ) as $s
              | if $s >= 9 then "CRITICAL"
                elif $s >= 7 then "HIGH"
                elif $s >= 4 then "MEDIUM"
                elif $s > 0 then "LOW"
                else "UNKNOWN"
                end;
            .vulns[] | "\(.id)|" + (sev_label) + "|" +
              ((.severity[0].score // 0 | tostring) // "0") + "|" +
              (.summary // "Kein Summary")
          '
        )

        local parts=()
        ((crit > 0)) && parts+=("🔴 ${crit}×CRITICAL")
        ((high > 0)) && parts+=("🟠 ${high}×HIGH")
        ((med  > 0)) && parts+=("🟡 ${med}×MEDIUM")
        ((low  > 0)) && parts+=("🟢 ${low}×LOW")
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
          echo "$osv_raw" | jq -r '
            def sev_label:
              ( .severity[0].score // 0 ) as $s
              | if $s >= 9 then "CRITICAL"
                elif $s >= 7 then "HIGH"
                elif $s >= 4 then "MEDIUM"
                elif $s > 0 then "LOW"
                else "UNKNOWN"
                end;
            .vulns[] | "\(.id)|" + (sev_label) + "|" +
              ((.severity[0].score // 0 | tostring) // "0") + "|" +
              (.summary // "Kein Summary")
          '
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

if [[ "$INPUT_MODE" == "conf" ]]; then
  while IFS= read -r line || [[ -n "$line" ]]; do
    if ! parse_deps_conf_line "$line"; then
      continue
    fi
    process_repo "$DEP_NAME" "$DEP_URL" "$DEP_REF_KIND" "$DEP_REF_VALUE"
  done < "$CONF"
else
  while IFS=$'\t' read -r type name url ref_kind ref_value rest; do
    [[ -z "${type:-}" || "$type" =~ ^# ]] && continue
    [[ "$type" != "git" ]] && continue
    [[ -z "${name:-}" || -z "${url:-}" || -z "${ref_kind:-}" || -z "${ref_value:-}" ]] && continue
    process_repo "$name" "$url" "$ref_kind" "$ref_value"
  done < "$LOCK"
fi

sort -u "$URLS" -o "$URLS"
sort -u "$SEC_URLS" -o "$SEC_URLS"

report_header > "$REPORT"

echo "Fertig:"
echo "  Report: $REPORT"
echo "  URLs (alle Updates): $URLS"
echo "  URLs (Security-Updates): $SEC_URLS"
