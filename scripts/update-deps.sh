# scripts/update-deps.sh
#!/usr/bin/env bash
set -Eeuo pipefail

# Updates deps.lock by resolving each entry to the "latest" according to policy:
#   1) If repo has GitHub releases: use latest release tag, resolve to commit.
#   2) Else if repo has tags: use latest version-like tag, resolve to commit.
#   3) Else: use default branch HEAD commit.
#
# Creates timestamped backups and keeps them up to 365 days.
#
# Usage:
#   scripts/update-deps.sh [deps.lock] [.deps-backups]
#
# Requirements: git curl jq

LOCK="${1:-deps.lock}"
BACKUP_DIR="${2:-.deps-backups}"
KEEP_DAYS="${KEEP_DAYS:-365}"

need() { command -v "$1" >/dev/null 2>&1 || { echo "Missing tool: $1" >&2; exit 1; }; }
need git; need curl; need jq; need date; need find

if [[ ! -f "$LOCK" ]]; then
  echo "ERROR: deps.lock not found: $LOCK" >&2
  exit 1
fi

mkdir -p "$BACKUP_DIR"

ts="$(date -u +%Y%m%dT%H%M%SZ)"
backup="$BACKUP_DIR/deps.lock.$ts.bak"
cp -a "$LOCK" "$backup"
echo "Backup created: $backup"

tmp="$(mktemp)"
work="$(mktemp -d)"
trap 'rm -rf "$work" "$tmp" >/dev/null 2>&1 || true' EXIT

github_repo_path() {
  local url="$1"
  [[ "$url" =~ ^https://github.com/ ]] || return 1
  echo "$url" | sed -E 's#https://github.com/([^/]+/[^/.]+).*#\1#'
}

gh_latest_release_tag() {
  local url="$1"
  local repo
  repo="$(github_repo_path "$url")" || return 0
  local api="https://api.github.com/repos/$repo/releases/latest"
  local args=(-s)
  if [[ -n "${GITHUB_TOKEN:-}" ]]; then
    args+=(-H "Authorization: Bearer $GITHUB_TOKEN")
  fi
  local r
  r="$(curl "${args[@]}" "$api" 2>/dev/null || true)"
  [[ -n "$r" ]] || return 0
  echo "$r" | jq -r '.tag_name // empty' 2>/dev/null || true
}

resolve_to_commit() {
  local url="$1"
  local ref="$2"
  local dir="$3"

  if [[ ! -d "$dir/.git" ]]; then
    git clone --filter=blob:none --no-checkout "$url" "$dir" >/dev/null 2>&1
  fi

  git -C "$dir" remote set-url origin "$url" >/dev/null 2>&1 || true
  git -C "$dir" fetch --tags origin --quiet || true

  if git -C "$dir" rev-parse -q --verify "${ref}^{commit}" >/dev/null 2>&1; then
    git -C "$dir" rev-parse "${ref}^{commit}"
    return 0
  fi

  git -C "$dir" fetch --quiet origin "$ref" || true
  if git -C "$dir" rev-parse -q --verify "${ref}^{commit}" >/dev/null 2>&1; then
    git -C "$dir" rev-parse "${ref}^{commit}"
    return 0
  fi

  echo ""
}

default_branch() {
  local dir="$1"
  git -C "$dir" remote show origin 2>/dev/null | awk '/HEAD branch/ {print $NF}' | head -n1
}

latest_version_tag() {
  local dir="$1"
  git -C "$dir" tag --sort=-v:refname | head -n1 || true
}

while IFS=$'\t' read -r typ name url ref_kind ref_value; do
  [[ -z "${typ:-}" || "$typ" =~ ^# ]] && continue
  if [[ "$typ" != "git" ]]; then
    printf "%s\t%s\t%s\t%s\t%s\n" "$typ" "$name" "$url" "$ref_kind" "$ref_value" >> "$tmp"
    continue
  fi

  dir="$work/$name"
  mkdir -p "$dir"

  if [[ ! -d "$dir/.git" ]]; then
    git clone --filter=blob:none --no-checkout "$url" "$dir" >/dev/null 2>&1
  fi
  git -C "$dir" fetch --tags origin --quiet || true

  chosen_ref=""
  chosen_commit=""

  rel="$(gh_latest_release_tag "$url")"
  if [[ -n "$rel" ]]; then
    c="$(resolve_to_commit "$url" "$rel" "$dir")"
    if [[ -n "$c" ]]; then
      chosen_ref="$rel"
      chosen_commit="$c"
    fi
  fi

  if [[ -z "$chosen_commit" ]]; then
    t="$(latest_version_tag "$dir")"
    if [[ -n "$t" ]]; then
      c="$(resolve_to_commit "$url" "$t" "$dir")"
      if [[ -n "$c" ]]; then
        chosen_ref="$t"
        chosen_commit="$c"
      fi
    fi
  fi

  if [[ -z "$chosen_commit" ]]; then
    b="$(default_branch "$dir")"
    [[ -n "$b" ]] || b="main"
    git -C "$dir" fetch --quiet origin "$b" || true
    chosen_ref="$b"
    chosen_commit="$(git -C "$dir" rev-parse "origin/$b" 2>/dev/null || true)"
    [[ -n "$chosen_commit" ]] || chosen_commit="$(git -C "$dir" rev-parse HEAD)"
  fi

  printf "git\t%s\t%s\tcommit\t%s # from:%s\n" "$name" "$url" "$chosen_commit" "$chosen_ref" >> "$tmp"
done < "$LOCK"

sed -E 's/[[:space:]]+$//' "$tmp" > "$LOCK"
echo "Updated: $LOCK"

find "$BACKUP_DIR" -type f -name 'deps.lock.*.bak' -mtime "+$KEEP_DAYS" -print -delete || true
echo "Backups kept for ${KEEP_DAYS} days in: $BACKUP_DIR"
