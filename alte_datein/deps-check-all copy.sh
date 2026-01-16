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

# ✅ deps.lock liegt bei dir unter .deps/deps.lock (Repo-Root/.deps/deps.lock)
LOCK="${LOCK:-$SCRIPT_DIR/../.deps/deps.lock}"

# ✅ Klon-Cache unter Repo-Root/.deps/repos/<name>
DEPS_DIR="${DEPS_DIR:-$SCRIPT_DIR/../.deps/repos}"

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
# ------------------------------------------------------------------------------
security_names=(
  "nginx"
  "openssl"
  "ModSecurity"
  "ModSecurity-nginx"
  "ngx_waf"
  "nginx-otel"
  "lua-resty-openidc"
)

is_security() {
  local name="$1"
  for s in "${security_names[@]}"; do
    [[ "$name" == "$s" ]] && return 0
  done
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
  response=$(curl -s -X POST -H "Content-Type: application/json" \
    -d "$payload" https://api.osv.dev/v1/query || true)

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
  local curl_args=(-s)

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
# Hauptverarbeitung
# ------------------------------------------------------------------------------
parse_build_script_clones

: > "$URLS"
: > "$SEC_URLS"

mkdir -p "$DEPS_DIR"

if [[ ! -f "$LOCK" ]]; then
  echo "ERROR: deps.lock nicht gefunden: $LOCK" >&2
  exit 1
fi

# deps.lock Format (aus deinem Update-Script):
# git <TAB> name <TAB> url <TAB> commit <TAB> <sha> [# from:...]
while IFS=$'\t' read -r type name url ref_kind ref_value rest; do
  [[ -z "${type:-}" || "$type" =~ ^# ]] && continue
  [[ "$type" != "git" ]] && continue

  [[ -z "${name:-}" || -z "${url:-}" || -z "${ref_kind:-}" || -z "${ref_value:-}" ]] && continue

  echo "==> Bearbeite $name ($url)" >&2

  repo_dir="$DEPS_DIR/$name"

  if [[ ! -d "$repo_dir/.git" ]]; then
    git clone --recurse-submodules "$url" "$repo_dir"
  else
    git -C "$repo_dir" remote set-url origin "$url" || true
  fi

  git -C "$repo_dir" fetch --tags origin --quiet || true

  # ✅ Commit pin aus deps.lock anwenden
  if [[ "$ref_kind" == "commit" ]]; then
    git -C "$repo_dir" fetch --quiet origin "$ref_value" || true
    git -C "$repo_dir" checkout -q "$ref_value"
    git -C "$repo_dir" submodule update --init --recursive
  fi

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
    git -C "$repo_dir" fetch --quiet origin "$default_branch" || true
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

  # ---------------- Security / OSV ---------------
  security_block=""
  if is_security "$name"; then
    osv_query_commit "$local_head"

    if grep -q "_Noch keine Security-relevanten Repositories ausgewertet._" "$SEC_SUMMARY"; then
      : > "$SEC_SUMMARY"
    fi

    if (( osv_count > 0 )) && [[ -n "$osv_raw" ]]; then
      crit=0; high=0; med=0; low=0; unk=0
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

      parts=()
      ((crit > 0)) && parts+=("🔴 ${crit}×CRITICAL")
      ((high > 0)) && parts+=("🟠 ${high}×HIGH")
      ((med  > 0)) && parts+=("🟡 ${med}×MEDIUM")
      ((low  > 0)) && parts+=("🟢 ${low}×LOW")
      ((unk  > 0)) && parts+=("⚪ ${unk}×UNKNOWN")

      if ((${#parts[@]} > 0)); then
        overview=$(IFS=", "; echo "${parts[*]}")
      else
        overview="Severity-Angaben fehlen"
      fi

      echo "- \`$name\`: ${osv_count} Vulnerabilities – ${overview} – IDs: ${osv_ids}" >> "$SEC_SUMMARY"

      security_block=$'\n''- 🔐 Security (OSV.dev, aktueller Commit):'
      while IFS='|' read -r vid vlabel vscore vsummary; do
        emoji="⚪"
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

    if [[ -n "$build_clone_opts" ]]; then
      echo "- 🧩 Build-Script Clone: \`git clone $build_clone_opts $url\`"
      echo "- ⚠️ Clone-Config-Abweichung: **$clone_diff** (Standard: \`git clone --recurse-submodules $url \$name\`)"
    else
      echo "- 🧩 Build-Script Clone: _(kein Eintrag in \`$BUILD_SCRIPT\` gefunden)_"
    fi

    if is_security "$name"; then
      printf "%s\n" "$security_block"
    fi
    echo
  } >> "$REPORT_BODY"

  # ---------------- Update-Listen ----------------
  if [[ "$update_branch" -eq 1 || "$update_tag" -eq 1 || "$update_release" -eq 1 ]]; then
    echo "$url" >> "$URLS"
    is_security "$name" && echo "$url" >> "$SEC_URLS"
  fi

done < "$LOCK"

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
