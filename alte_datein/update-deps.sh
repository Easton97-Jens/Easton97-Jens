#!/usr/bin/env bash
set -Eeuo pipefail

# -------------------------------------------------------------------
# update-deps.sh
#
# Aktualisiert .deps/deps.lock (commit-pinned) + schreibt .sha256
# Erstellt Backups (1 Jahr Retention).
#
# deps.lock Format (TSV):
#   git <TAB> <name> <TAB> <url> <TAB> commit <TAB> <sha> <TAB> # from:<ref>
#
# Update-Policy pro Repo:
#   1) (nur GitHub) latest GitHub Release tag_name -> resolve zu Commit
#   2) sonst: neuester "version-like" Git Tag (sort -V) -> resolve zu Commit
#   3) sonst: Default-Branch HEAD -> Commit
#
# Usage:
#   scripts/update-deps.sh [path/to/.deps/deps.lock] [path/to/.deps/backups]
#
# Requirements: git, curl, jq, sort, sha256sum, find
# -------------------------------------------------------------------

LOCK="${1:-.deps/deps.lock}"
BACKUP_DIR="${2:-.deps/backups}"
KEEP_DAYS="${KEEP_DAYS:-365}"

need() { command -v "$1" >/dev/null 2>&1 || { echo "ERROR: missing tool: $1" >&2; exit 1; }; }
need git
need curl
need jq
need sort
need sha256sum
need find
need awk
need sed

mkdir -p "$(dirname "$LOCK")"
mkdir -p "$BACKUP_DIR"

if [[ ! -f "$LOCK" ]]; then
  echo "ERROR: lock file not found: $LOCK" >&2
  exit 1
fi

ts="$(date -u +%Y%m%dT%H%M%SZ)"
backup="$BACKUP_DIR/deps.lock.$ts.bak"
cp -a "$LOCK" "$backup"
echo "==> Backup: $backup"

# Retention: delete backups older than KEEP_DAYS
find "$BACKUP_DIR" -type f -name 'deps.lock.*.bak' -mtime "+$KEEP_DAYS" -print -delete || true

tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT

is_github_url() {
  [[ "$1" =~ ^https://github\.com/ ]]
}

github_repo_path() {
  # https://github.com/OWNER/REPO(.git)? -> OWNER/REPO
  echo "$1" | sed -E 's#https://github.com/([^/]+/[^/.]+).*#\1#'
}

gh_latest_release_tag() {
  local url="$1"
  is_github_url "$url" || { echo ""; return 0; }

  local repo api
  repo="$(github_repo_path "$url")"
  api="https://api.github.com/repos/$repo/releases/latest"

  local args=(-fsSL)
  if [[ -n "${GITHUB_TOKEN:-}" ]]; then
    args+=(-H "Authorization: Bearer $GITHUB_TOKEN")
  fi

  local r
  r="$(curl "${args[@]}" "$api" 2>/dev/null || true)"
  [[ -n "$r" ]] || { echo ""; return 0; }

  # If repo has no releases, GitHub returns 404 JSON or "Not Found"
  if echo "$r" | grep -q '"message":[[:space:]]*"Not Found"'; then
    echo ""
    return 0
  fi

  echo "$r" | jq -r '.tag_name // empty' 2>/dev/null || true
}

resolve_tag_to_commit() {
  local url="$1" tag="$2"
  # Prefer annotated tag deref
  local sha
  sha="$(git ls-remote --tags "$url" "refs/tags/${tag}^{}" | awk '{print $1}' | head -n1 || true)"
  if [[ -z "$sha" ]]; then
    sha="$(git ls-remote --tags "$url" "refs/tags/${tag}" | awk '{print $1}' | head -n1 || true)"
  fi
  echo "$sha"
}

default_branch_ref() {
  local url="$1"
  # returns refs/heads/<branch> from symbolic HEAD
  git ls-remote --symref "$url" HEAD 2>/dev/null | awk '/^ref:/ {print $2}' | head -n1 || true
}

resolve_default_branch_head() {
  local url="$1"
  local head_ref sha
  head_ref="$(default_branch_ref "$url")"
  if [[ -n "$head_ref" ]]; then
    sha="$(git ls-remote "$url" "$head_ref" | awk '{print $1}' | head -n1 || true)"
    [[ -n "$sha" ]] && { echo "$sha"; return 0; }
  fi
  # fallback main/master
  sha="$(git ls-remote --heads "$url" "refs/heads/main" | awk '{print $1}' | head -n1 || true)"
  [[ -n "$sha" ]] && { echo "$sha"; return 0; }
  sha="$(git ls-remote --heads "$url" "refs/heads/master" | awk '{print $1}' | head -n1 || true)"
  echo "$sha"
}

latest_version_tag() {
  local url="$1"
  # List tags, strip refs/tags/, remove deref lines, pick version-like tags, sort -V desc
  git ls-remote --tags "$url" 2>/dev/null \
    | awk '{print $2}' \
    | sed -E 's#^refs/tags/##' \
    | grep -v '\^{}$' \
    | grep -E '^(v)?[0-9]+(\.[0-9]+){1,3}([A-Za-z0-9._-]+)?$' \
    | sort -V \
    | tail -n 1 \
    || true
}

pick_new_commit() {
  local name="$1" url="$2"
  local chosen_ref="" chosen_commit=""

  # 1) GitHub latest release
  local rel
  rel="$(gh_latest_release_tag "$url")"
  if [[ -n "$rel" ]]; then
    local sha
    sha="$(resolve_tag_to_commit "$url" "$rel")"
    if [[ -n "$sha" ]]; then
      chosen_ref="$rel"
      chosen_commit="$sha"
    fi
  fi

  # 2) latest version tag
  if [[ -z "$chosen_commit" ]]; then
    local tag
    tag="$(latest_version_tag "$url")"
    if [[ -n "$tag" ]]; then
      local sha
      sha="$(resolve_tag_to_commit "$url" "$tag")"
      if [[ -n "$sha" ]]; then
        chosen_ref="$tag"
        chosen_commit="$sha"
      fi
    fi
  fi

  # 3) default branch head
  if [[ -z "$chosen_commit" ]]; then
    chosen_ref="default-branch"
    chosen_commit="$(resolve_default_branch_head "$url")"
  fi

  if [[ -z "$chosen_commit" ]]; then
    echo "ERROR: could not resolve any commit for $name ($url)" >&2
    return 1
  fi

  printf "%s\t%s\n" "$chosen_commit" "$chosen_ref"
}

echo "==> Updating $LOCK"
while IFS=$'\t' read -r type name url ref_kind ref_value rest; do
  # keep comments/empty lines as-is
  if [[ -z "${type// /}" || "${type:0:1}" == "#" ]]; then
    echo "$type" >> "$tmp"
    continue
  fi

  if [[ "$type" != "git" ]]; then
    # passthrough for future entries
    echo -e "${type}\t${name}\t${url}\t${ref_kind}\t${ref_value}\t${rest:-}" >> "$tmp"
    continue
  fi

  if [[ -z "${name:-}" || -z "${url:-}" ]]; then
    echo "ERROR: malformed line in lock (missing name/url): $type $name $url" >&2
    exit 1
  fi

  old_commit="${ref_value:-}"
  read -r new_commit new_ref < <(pick_new_commit "$name" "$url")

  if [[ -n "$old_commit" && "$old_commit" != "$new_commit" ]]; then
    echo "==> $name: $old_commit -> $new_commit (from:$new_ref)"
  else
    echo "==> $name: unchanged ($new_commit) (from:$new_ref)"
  fi

  printf "git\t%s\t%s\tcommit\t%s\t# from:%s\n" "$name" "$url" "$new_commit" "$new_ref" >> "$tmp"
done < "$LOCK"

mv -f "$tmp" "$LOCK"

# Write SHA256 alongside lock
sha256sum "$LOCK" | awk '{print $1}' > "${LOCK}.sha256"
echo "==> Wrote ${LOCK}.sha256"

echo "==> Done."
