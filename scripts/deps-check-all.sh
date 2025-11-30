#!/usr/bin/env bash
set -euo pipefail

CONF="deps.conf"
REPORT="deps-report.md"
URLS="deps-updates-urls.txt"

: > "$REPORT"
: > "$URLS"

echo "# Dependency Report" >> "$REPORT"
echo >> "$REPORT"
echo "_Automatisch erzeugt: $(date -u +"%Y-%m-%d %H:%M:%S UTC")_" >> "$REPORT"
echo >> "$REPORT"
echo "## Git-Repositories" >> "$REPORT"
echo >> "$REPORT"

while read -r name url; do
  [[ -z "${name:-}" ]] && continue
  [[ "$name" =~ ^# ]] && continue

  echo "==> Bearbeite $name" >&2

  # Falls noch nicht vorhanden → klonen (ohne Branch-Angabe!)
  if [[ ! -d "$name/.git" ]]; then
    git clone --recurse-submodules "$url" "$name"
  fi

  git -C "$name" fetch --tags origin --quiet || true

  local_head=$(git -C "$name" rev-parse HEAD)
  local_desc=$(git -C "$name" describe --tags --always 2>/dev/null || echo "$local_head")

  # -------------------------------
  # Default-Branch automatisch finden
  # -------------------------------
  default_branch=$(git -C "$name" remote show origin | awk '/HEAD branch/ {print $NF}')

  if [[ -n "$default_branch" ]]; then
    remote_branch="origin/$default_branch"
    remote_head=$(git -C "$name" rev-parse "$remote_branch")
    if [[ "$local_head" != "$remote_head" ]]; then
      branch_status="UPDATE verfügbar"
      update_branch=1
    else
      branch_status="Up to date"
      update_branch=0
    fi
  else
    remote_branch="unbekannt"
    remote_head="-"
    branch_status="nicht bestimmbar"
    update_branch=0
  fi

  # -------------------------------
  # Neuesten Tag automatisch finden
  # -------------------------------
  latest_tag=$(git -C "$name" tag --sort=-v:refname | head -n 1 || true)

  if [[ -n "$latest_tag" ]]; then
    tag_commit=$(git -C "$name" rev-list -n 1 "$latest_tag")
    if [[ "$local_head" != "$tag_commit" ]]; then
      tag_status="UPDATE verfügbar"
      update_tag=1
    else
      tag_status="Up to date"
      update_tag=0
    fi
  else
    latest_tag="(keine Tags)"
    tag_commit="-"
    tag_status="nicht bestimmbar"
    update_tag=0
  fi

  # -------------------------------
  # In Report schreiben
  # -------------------------------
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

  # -------------------------------
  # Nur bei Updates → URL speichern
  # -------------------------------
  if [[ "$update_branch" -eq 1 || "$update_tag" -eq 1 ]]; then
    echo "$url" >> "$URLS"
  fi

done < "$CONF"

# Doppelte entfernen
sort -u "$URLS" -o "$URLS"

echo "Fertig:"
echo "  Report: $REPORT"
echo "  URLs:   $URLS"
