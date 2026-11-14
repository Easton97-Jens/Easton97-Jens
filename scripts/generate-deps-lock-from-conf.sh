#!/usr/bin/env bash
set -Eeuo pipefail

# ------------------------------------------------------------
# generate-deps-lock-from-conf.sh
#
# deps.conf -> .deps/deps.lock (commit pinned) + .sha256
#
# deps.conf Format (Whitespace):
#   <name> <url> [ref]
#
# ref (optional):
#   commit:<sha> | tag:<tag> | branch:<branch>
#   leer => DEFAULT-BRANCH HEAD (immer, jedes Mal neu)
#
# Backup (PACK):
#   Wenn OUT existiert UND sich der Inhalt ändern würde, wird vor dem Überschreiben
#   ein tar.gz erzeugt:
#     .deps/backups/deps.lock.<UTC-TS>.tar.gz
#   Enthält: deps.lock (alt), deps.lock.sha256 (alt, falls vorhanden), deps.conf Snapshot
#   Retention: KEEP_DAYS (Default 365)
# ------------------------------------------------------------

CONF="${1:-deps.conf}"
OUT="${2:-.deps/deps.lock}"

BACKUP_DIR="${BACKUP_DIR:-.deps/backups}"
KEEP_DAYS="${KEEP_DAYS:-365}"
DEFAULT_REF_MODE="${DEFAULT_REF_MODE:-branch}"  # branch|latest
readonly AWK_FIRST_FIELD='{print $1}'

need() {
  local cmd="$1"
  command -v "$cmd" >/dev/null 2>&1 || { echo "ERROR: missing tool: $cmd" >&2; exit 1; }
}
need git
need sort
need sha256sum
need awk
need sed
need grep
need find
need curl
need jq
need tar
need cmp
need mkdir
need cp
need date
need tail

if [[ ! -f "$CONF" ]]; then
  echo "ERROR: deps.conf not found: $CONF" >&2
  exit 1
fi

mkdir -p "$(dirname "$OUT")"
mkdir -p "$BACKUP_DIR"

# ---------------- Normalize deps.conf (CRLF->LF + trailing newline) ----------------
sed -i 's/\r$//' "$CONF"
if [[ -n "$(tail -c1 "$CONF" 2>/dev/null || true)" ]]; then
  printf '\n' >> "$CONF"
fi

# ---------------- Retention ----------------
prune_old_backups() {
  find "$BACKUP_DIR" -type f -name "$(basename "$OUT").*.tar.gz" -mtime "+$KEEP_DAYS" -print -delete || true
}

# ---------------- Git Resolve Helpers ----------------
is_github_url() {
  local url="$1"
  [[ "$url" =~ ^https://github\.com/ ]]
}

github_repo_path() {
  local url="$1"
  echo "$url" | sed -E 's#https://github.com/([^/]+/[^/.]+).*#\1#'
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

  if echo "$r" | grep -q '"message":[[:space:]]*"Not Found"'; then
    echo ""
    return 0
  fi

  echo "$r" | jq -r '.tag_name // empty' 2>/dev/null || true
}

resolve_tag_to_commit() {
  local url="$1" tag="$2"
  local sha
  sha="$(git ls-remote --tags "$url" "refs/tags/${tag}^{}" | awk "$AWK_FIRST_FIELD" | head -n1 || true)"
  if [[ -z "$sha" ]]; then
    sha="$(git ls-remote --tags "$url" "refs/tags/${tag}" | awk "$AWK_FIRST_FIELD" | head -n1 || true)"
  fi
  echo "$sha"
}

resolve_branch_to_commit() {
  local url="$1" branch="$2"
  git ls-remote --heads "$url" "refs/heads/${branch}" | awk "$AWK_FIRST_FIELD" | head -n1 || true
}

default_branch_ref() {
  local url="$1"
  git ls-remote --symref "$url" HEAD 2>/dev/null | awk '/^ref:/ {print $2}' | head -n1 || true
}

resolve_default_branch_head() {
  local url="$1"
  local head_ref sha
  head_ref="$(default_branch_ref "$url")"
  if [[ -n "$head_ref" ]]; then
    sha="$(git ls-remote "$url" "$head_ref" | awk "$AWK_FIRST_FIELD" | head -n1 || true)"
    [[ -n "$sha" ]] && { echo "$sha"; return 0; }
  fi
  sha="$(git ls-remote --heads "$url" "refs/heads/main" | awk "$AWK_FIRST_FIELD" | head -n1 || true)"
  [[ -n "$sha" ]] && { echo "$sha"; return 0; }
  sha="$(git ls-remote --heads "$url" "refs/heads/master" | awk "$AWK_FIRST_FIELD" | head -n1 || true)"
  echo "$sha"
}

latest_version_tag() {
  local url="$1"
  git ls-remote --tags "$url" 2>/dev/null \
    | awk '{print $2}' \
    | sed -E 's#^refs/tags/##' \
    | grep -v '\^{}$' \
    | grep -E '^(v)?[0-9]+(\.[0-9]+){1,3}([A-Za-z0-9._-]+)?$' \
    | sort -V \
    | tail -n 1 \
    || true
}

pick_default_commit() {
  local name="$1" url="$2"

  if [[ "${DEFAULT_REF_MODE}" == "branch" ]]; then
    local sha
    sha="$(resolve_default_branch_head "$url")"
    if [[ -z "$sha" ]]; then
      echo "ERROR: could not resolve default-branch head for $name ($url)" >&2
      return 1
    fi
    printf "%s\t%s\n" "$sha" "default-branch"
    return 0
  fi

  local chosen_ref="" chosen_commit=""

  local rel
  rel="$(gh_latest_release_tag "$url")"
  if [[ -n "$rel" ]]; then
    local sha
    sha="$(resolve_tag_to_commit "$url" "$rel")"
    if [[ -n "$sha" ]]; then
      chosen_ref="release:${rel}"
      chosen_commit="$sha"
    fi
  fi

  if [[ -z "$chosen_commit" ]]; then
    local tag
    tag="$(latest_version_tag "$url")"
    if [[ -n "$tag" ]]; then
      local sha
      sha="$(resolve_tag_to_commit "$url" "$tag")"
      if [[ -n "$sha" ]]; then
        chosen_ref="tag:${tag}"
        chosen_commit="$sha"
      fi
    fi
  fi

  if [[ -z "$chosen_commit" ]]; then
    chosen_ref="default-branch"
    chosen_commit="$(resolve_default_branch_head "$url")"
  fi

  if [[ -z "$chosen_commit" ]]; then
    echo "ERROR: could not resolve default commit for $name ($url)" >&2
    return 1
  fi

  printf "%s\t%s\n" "$chosen_commit" "$chosen_ref"
}

# ---------------- Build new lock into temp ----------------
tmp="$(mktemp)"
newtmp="$(mktemp)"
trap 'rm -f "$tmp" "$newtmp"' EXIT

{
  echo "# AUTOGENERATED - do not edit by hand"
  echo "# source: $CONF"
  echo "# format: git<TAB>name<TAB>url<TAB>commit<TAB>sha<TAB># from:<ref>"
} > "$tmp"

while IFS= read -r line || [[ -n "$line" ]]; do
  line="${line%%#*}"
  line="$(echo "$line" | sed -E 's/^[[:space:]]+//; s/[[:space:]]+$//')"
  [[ -z "$line" ]] && continue

  name="$(echo "$line" | awk "$AWK_FIRST_FIELD")"
  url="$(echo "$line"  | awk '{print $2}')"
  ref="$(echo "$line"  | awk '{print $3}')"

  if [[ -z "$name" || -z "$url" ]]; then
    echo "ERROR: malformed deps.conf line (need at least name+url): $line" >&2
    exit 1
  fi

  sha=""
  from_note=""

  if [[ -n "$ref" ]]; then
    case "$ref" in
      commit:*)
        sha="${ref#commit:}"
        from_note="$ref"
        ;;
      tag:*)
        tag="${ref#tag:}"
        sha="$(resolve_tag_to_commit "$url" "$tag")"
        from_note="$ref"
        ;;
      branch:*)
        br="${ref#branch:}"
        sha="$(resolve_branch_to_commit "$url" "$br")"
        from_note="$ref"
        ;;
      *)
        echo "ERROR: unknown ref format for $name: '$ref' (use commit:/tag:/branch:)" >&2
        exit 1
        ;;
    esac

    if [[ -z "$sha" ]]; then
      echo "ERROR: could not resolve $ref for $name ($url)" >&2
      exit 1
    fi
  else
    read -r sha from_note < <(pick_default_commit "$name" "$url")
  fi

  printf "git\t%s\t%s\tcommit\t%s\t# from:%s\n" \
    "$name" "$url" "$sha" "${from_note:-default}" >> "$tmp"
done < "$CONF"

# Sort unique entries, keep header on top
{
  grep -E '^#' "$tmp"
  grep -vE '^#' "$tmp" | sort -u
} > "$newtmp"

# ---------------- Pack-backup ONLY if deps.lock will change ----------------
pack_backup_if_changed() {
  local out="$1"
  local candidate="$2"

  [[ -f "$out" ]] || return 0

  if cmp -s "$out" "$candidate"; then
    echo "==> deps.lock unchanged (no backup created)"
    return 0
  fi

  local ts pkg work
  ts="$(date -u +%Y%m%dT%H%M%SZ)"
  pkg="$BACKUP_DIR/$(basename "$out").$ts.tar.gz"
  work="$(mktemp -d)"
  trap 'rm -rf "$work"' RETURN

  cp -a "$out" "$work/deps.lock.old"
  if [[ -f "${out}.sha256" ]]; then
    cp -a "${out}.sha256" "$work/deps.lock.old.sha256"
  fi
  cp -a "$CONF" "$work/deps.conf.snapshot"

  tar -C "$work" -czf "$pkg" .
  echo "==> Backup pack: $pkg"
}

pack_backup_if_changed "$OUT" "$newtmp"
prune_old_backups

# ---------------- Write new lock + sha256 ----------------
mv -f "$newtmp" "$OUT"
sha256sum "$OUT" | awk "$AWK_FIRST_FIELD" > "${OUT}.sha256"

echo "Wrote $OUT"
echo "Wrote ${OUT}.sha256"
echo "Backups: $BACKUP_DIR (KEEP_DAYS=$KEEP_DAYS)"
echo "DEFAULT_REF_MODE=$DEFAULT_REF_MODE"
