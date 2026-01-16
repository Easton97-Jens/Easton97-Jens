#!/usr/bin/env bash
set -euo pipefail

# ------------------------------------------------------------------------------
# Basisverzeichnis des Scripts (z.B. .../repo/scripts)
# ------------------------------------------------------------------------------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# ------------------------------------------------------------------------------
# Konfiguration (optional per ENV überschreibbar)
# ------------------------------------------------------------------------------
REPORT="${REPORT:-deps-report.md}"
URLS="${URLS:-deps-updates-urls.txt}"
SEC_URLS="${SEC_URLS:-deps-security-updates-urls.txt}"
BUILD_SCRIPT="${BUILD_SCRIPT:-$SCRIPT_DIR/build-nginx.sh}"

# ✅ deps.conf liegt typischerweise im Repo-Root
CONF="${CONF:-$SCRIPT_DIR/../deps.conf}"

# (Optional) deps.lock weiterhin als Fallback
LOCK="${LOCK:-$SCRIPT_DIR/../.deps/deps.lock}"

# ✅ Klon-Cache unter Repo-Root/.deps/repos/<name>
DEPS_DIR="${DEPS_DIR:-$SCRIPT_DIR/../.deps/repos}"

# Speed/Optionen (Defaults: Ergebnis soll gleich bleiben)
SKIP_SUBMODULES="${SKIP_SUBMODULES:-0}"   # 1 = skip submodule update
SKIP_RELEASE="${SKIP_RELEASE:-0}"         # 1 = skip GitHub release API
SKIP_OSV="${SKIP_OSV:-0}"                 # 1 = skip OSV API
CURL_CONNECT_TIMEOUT="${CURL_CONNECT_TIMEOUT:-3}"
CURL_MAX_TIME="${CURL_MAX_TIME:-8}"

# Git fetch optimieren: blobs nicht laden (schneller, Ergebnis für Versionchecks gleich)
GIT_FETCH_FILTER="${GIT_FETCH_FILTER:---filter=blob:none}"

# ------------------------------------------------------------------------------
# Sicherstellen, dass benötigte Tools auf ubuntu-latest existieren
# ------------------------------------------------------------------------------
ensure_cmd() {
  local cmd="$1"

  if command -v "$cmd" >/dev/null 2>&1; then
    return 0
  fi

  echo "Kommando '$cmd' fehlt – installiere über apt-get ..." >&2
  export DEBIAN_FRONTEND=noninteractive

  sudo apt-get update -y
  sudo apt-get install -y "$cmd"

  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "Fehler: '$cmd' konnte nicht installiert werden." >&2
    exit 1
  fi
}

ensure_cmd git
ensure_cmd curl
ensure_cmd jq

# ------------------------------------------------------------------------------
# Security-kritische Dependencies
# => ALLE Dependencies werden als security-kritisch behandelt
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
#   Map: URL -> Clone-Optionen (z.B. "--recurse-submodules --branch xyz")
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
# Format:
#   name <ws> url <ws> [tag:v1.2.3 | branch:main | commit:<sha>]
# ------------------------------------------------------------------------------
parse_deps_conf_line() {
  local line="$1"

  # Kommentare entfernen
  line="${line%%#*}"
  # Whitespace trim (grob)
  line="${line#"${line%%[![:space:]]*}"}"
  line="${line%"${line##*[![:space:]]}"}"

  if [[ -z "${line//[[:space:]]/}" ]]; then
    return 1
  fi

  # Split by whitespace in 3 Felder (Rest ignorieren)
  # shellcheck disable=SC2162
  read -r dep_name dep_url dep_refspec _rest <<<"$line"

  if [[ -z "${dep_name:-}" || -z "${dep_url:-}" ]]; then
    return 1
  fi

  local kind="none"
  local value=""

  if [[ -n "${dep_refspec:-}" ]]; then
    case "$dep_refspec" in
      tag:*)    kind="tag";    value="${dep_refspec#tag:}" ;;
      branch:*) kind="branch"; value="${dep_refspec#branch:}" ;;
      commit:*) kind="commit"; value="${dep_refspec#commit:}" ;;
      *)        kind="none";   value="" ;;
    esac
  fi

  # Ausgabe als globale Variablen
  DEP_NAME="$dep_name"
  DEP_URL="$dep_url"
  DEP_REF_KIND="$kind"
  DEP_REF_VALUE="$value"
  return 0
}

# ------------------------------------------------------------------------------
# Checkout exakt auf deps.conf Referenz
# (beschleunigt: blobless fetch + submodules nur wenn vorhanden/gewünscht)
# ------------------------------------------------------------------------------
checkout_to_ref() {
  local repo_dir="$1"
  local kind="$2"
  local value="$3"

  # Tags/Refs holen (blobless = schneller, Ergebnis für Versionschecks identisch)
  git -C "$repo_dir" fetch --prune --tags $GIT_FETCH_FILTER origin --quiet || true

  case "$kind" in
    commit)
      git -C "$repo_dir" fetch $GIT_FETCH_FILTER --quiet origin "$value" || true
      git -C "$repo_dir" checkout -q "$value"
      ;;
    tag)
      # Tag kann annotated / lightweight sein
      git -C "$repo_dir" fetch --prune --tags $GIT_FETCH_FILTER origin --quiet || true
      git -C "$repo_dir" checkout -q "tags/$value" 2>/dev/null \
        || git -C "$repo_dir" checkout -q "$value"
      ;;
    branch)
      git -C "$repo_dir" fetch $GIT_FETCH_FILTER --quiet origin "$value" || true
      git -C "$repo_dir" checkout -q -B "$value" "origin/$value" 2>/dev/null \
        || git -C "$repo_dir" checkout -q "$value"
      ;;
    none)
      local default_branch
      default_branch=$(git -C "$repo_dir" remote show origin 2>/dev/null | awk '/HEAD branch/ {print $NF}')
      if [[ -n "${default_branch:-}" ]]; then
        git -C "$repo_dir" fetch $GIT_FETCH_FILTER --quiet origin "$default_branch" || true
        git -C "$repo_dir" checkout -q -B "$default_branch" "origin/$default_branch" 2>/dev/null || true
      fi
      ;;
  esac

  # Submodules: nur wenn vorhanden und nicht deaktiviert
  if [[ "$SKIP_SUBMODULES" != "1" && -f "$repo_dir/.gitmodules" ]]; then
    git -C "$repo_dir" submodule update --init --recursive || true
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

process_repo() {
  local name="$1"
  local url="$2"
  local ref_kind="$3"
  local ref_value="$4"

  echo "==> Bearbeite $name ($url)" >&2

  local repo_dir="$DEPS_DIR/$name"

  if [[ ! -d "$repo_dir/.git" ]]; then
    git clone --recurse-submodules "$url" "$repo_dir"
  else
    git -C "$repo_dir" remote set-url origin "$url" || true
  fi

  checkout_to_ref "$repo_dir" "$ref_kind" "$ref_value"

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

  # ---------------- Branch-Status ----------------
  if [[ -n "${default_branch:-}" ]]; then
    remote_ref="origin/$default_branch"
    git -C "$repo_dir" fetch --quiet $GIT_FETCH_FILTER origin "$default_branch" || true
    if remote_head=$(git -C "$repo_dir" rev-parse "$remote_ref" 2>/dev/null); then
      if [[ "$local_head" != "$remote_head" ]]; then
        branch_status="UPDATE verfügbar"
        update_branch=1
      else
        branch_status="Up to date"
      fi
    else
      branch_status="nicht bestimmbar"
    fi
  else
    default_branch="unbekannt"
    branch_status="nicht bestimmbar"
  fi

  # ---------------- Tag-Status -------------------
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
    tag_status="nicht bestimmbar"
  fi

  # ---------------- Release-Status ---------------
  if [[ "$SKIP_RELEASE" == "1" ]]; then
    have_release=0
    gh_tag="(Release-Check deaktiviert)"
    gh_date="-"
    gh_html_url="-"
    release_status="nicht bestimmbar"
  else
    github_latest_release "$url"

    release_status="nicht bestimmbar"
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

  # ---------------- Security / OSV (für ALLE Repos) ---------------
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
            CRITICAL) ((crit++)) ;;
            HIGH)     ((high++)) ;;
            MEDIUM)   ((med++)) ;;
            LOW)      ((low++)) ;;
            *)        ((unk++)) ;;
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

  # ---------------- Clone-Optionen vergleichen ---------------
  build_clone_opts="${BUILD_CLONE_OPTS[$url]:-}"
  default_clone_opts="--recurse-submodules"
  clone_diff="nein"

  if [[ -n "$build_clone_opts" && "$build_clone_opts" != "$default_clone_opts" ]]; then
    clone_diff="JA"
  fi

  # ---------------- Repo-Abschnitt ins BODY schreiben ---------------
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

    # Security-Block jetzt immer (für alle)
    printf "%s\n" "$security_block"
    echo
  } >> "$REPORT_BODY"

  # ---------------- Update-Listen ----------------
  if [[ "$update_branch" -eq 1 || "$update_tag" -eq 1 || "$update_release" -eq 1 ]]; then
    echo "$url" >> "$URLS"
    # jetzt immer auch in SEC_URLS (weil alle security sind)
    echo "$url" >> "$SEC_URLS"
  fi
}

if [[ -f "$CONF" ]]; then
  while IFS= read -r line; do
    if ! parse_deps_conf_line "$line"; then
      continue
    fi
    process_repo "$DEP_NAME" "$DEP_URL" "$DEP_REF_KIND" "$DEP_REF_VALUE"
  done < "$CONF"
else
  # deps.lock Format:
  # git <TAB> name <TAB> url <TAB> commit <TAB> <sha> [# from:...]
  while IFS=$'\t' read -r type name url ref_kind ref_value rest; do
    [[ -z "${type:-}" || "$type" =~ ^# ]] && continue
    [[ "$type" != "git" ]] && continue
    [[ -z "${name:-}" || -z "${url:-}" || -z "${ref_kind:-}" || -z "${ref_value:-}" ]] && continue
    process_repo "$name" "$url" "$ref_kind" "$ref_value"
  done < "$LOCK"
fi

sort -u "$URLS" -o "$URLS"
sort -u "$SEC_URLS" -o "$SEC_URLS"

# ------------------------------------------------------------------------------
# Finalen Report zusammenbauen
# ------------------------------------------------------------------------------
report_header > "$REPORT"

echo "Fertig:"
echo "  Report: $REPORT"
echo "  URLs (alle Updates): $URLS"
echo "  URLs (Security-Updates): $SEC_URLS"
