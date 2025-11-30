#!/usr/bin/env bash
set -euo pipefail

CONF="deps.conf"
REPORT="deps-report.md"
URLS="deps-updates-urls.txt"
SEC_URLS="deps-security-updates-urls.txt"

: > "$REPORT"
: > "$URLS"
: > "$SEC_URLS"

# Liste der "Security-relevanten" Dependencies nach Name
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
    if [[ "$name" == "$s" ]]; then
      return 0
    fi
  done
  return 1
}

echo "# Dependency Report" >> "$REPORT"
echo >> "$REPORT"
echo "_Automatisch erzeugt: $(date -u +"%Y-%m-%d %H:%M:%S UTC")_" >> "$REPORT"
echo >> "$REPORT"
echo "## Git-Repositories" >> "$REPORT"
echo >> "$REPORT"

while read -r name url; do
  [[ -z "${name:-}" ]] && continue
  [[ "$name" =~ ^# ]] && continue

  echo "==> Bearbeite $name ($url)" >&2

  # Klonen, falls noch nicht vorhanden
  if [[ ! -d "$name/.git" ]]; then
    git clone --recurse-submodules "$url" "$name"
  fi

  git -C "$name" fetch --tags origin --quiet || true

  local_head=$(git -C "$name" rev-parse HEAD)
  local_desc=$(git -C "$name" describe --tags --always 2>/dev/null || echo "$local_head")

  # Default-Branch über origin-Info ermitteln
  default_branch=$(git -C "$name" remote show origin | awk '/HEAD branch/ {print $NF}')

  update_branch=0
  update_tag=0
  remote_head="-"

  if [[ -n "$default_branch" ]]; then
    remote_ref="origin/$default_branch"
    remote_head=$(git -C "$name" rev-parse "$remote_ref")
    if [[ "$local_head" != "$remote_head" ]]; then
      branch_status="UPDATE verfügbar"
      update_branch=1
    else
      branch_status="Up to date"
    fi
  else
    default_branch="unbekannt"
    branch_status="nicht bestimmbar"
  fi

  latest_tag=$(git -C "$name" tag --sort=-v:refname | head -n 1 || true)
  if [[ -n "$latest_tag" ]]; then
    tag_commit=$(git -C "$name" rev-list -n 1 "$latest_tag")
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

  {
    echo "### \`$name\`"
    echo
    echo "- URL: \`$url\`"
    echo "- Local HEAD: \`$local_head\`"
    echo "- Local describe: \`$local_desc\`"
    echo "- Default branch: \`$default_branch\`"
    echo "- Remote HEAD: \`$remote_head\`"
    echo "- Branch-Status: **$branch_status**"
    echo "- Neuester Tag: \`$latest_tag\` (Commit \`$tag_commit\`)"
    echo "- Tag-Status: **$tag_status**"
    echo
  } >> "$REPORT"

  if [[ "$update_branch" -eq 1 || "$update_tag" -eq 1 ]]; then
    echo "$url" >> "$URLS"
    if is_security "$name"; then
      echo "$url" >> "$SEC_URLS"
    fi
  fi

done < "$CONF"

sort -u "$URLS" -o "$URLS"
sort -u "$SEC_URLS" -o "$SEC_URLS"

echo "Fertig:"
echo "  Report: $REPORT"
echo "  URLs (alle Updates): $URLS"
echo "  URLs (Security-Updates): $SEC_URLS"
