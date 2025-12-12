#!/usr/bin/env bash
set -Eeuo pipefail

# -------------------------------------------------------------------
# generate-deps-lock.sh
#
# Erzeugt .deps/deps.lock aus scripts/build-nginx.sh, aber als COMMIT-PINNED Lock.
#
# Output-Format (TSV):
#   git <TAB> <name> <TAB> <url> <TAB> commit <TAB> <sha> <TAB> # from:<branch|tag|none>
#
# Usage:
#   scripts/generate-deps-lock.sh [path/to/build-nginx.sh] [path/to/.deps/deps.lock]
#
# Requirements: git
# -------------------------------------------------------------------

BUILD_SCRIPT="${1:-scripts/build-nginx.sh}"
OUT="${2:-.deps/deps.lock}"

if [[ ! -f "$BUILD_SCRIPT" ]]; then
  echo "ERROR: build script not found: $BUILD_SCRIPT" >&2
  exit 1
fi

command -v git >/dev/null 2>&1 || { echo "ERROR: git not found" >&2; exit 1; }

mkdir -p "$(dirname "$OUT")"

tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT

# Resolve "latest commit" for:
#   - branch:<name>
#   - tag:<name>
#   - none (default branch HEAD)
resolve_commit() {
  local url="$1"
  local kind="$2"   # branch|tag|none
  local ref="$3"    # name|-
  local sha=""

  case "$kind" in
    branch)
      sha="$(git ls-remote --heads "$url" "refs/heads/$ref" | awk '{print $1}' | head -n1 || true)"
      ;;
    tag)
      # Prefer annotated tag deref (^{}) if present, else lightweight tag
      sha="$(git ls-remote --tags "$url" "refs/tags/$ref^{}" | awk '{print $1}' | head -n1 || true)"
      if [[ -z "$sha" ]]; then
        sha="$(git ls-remote --tags "$url" "refs/tags/$ref" | awk '{print $1}' | head -n1 || true)"
      fi
      ;;
    none)
      # Determine default branch via ls-remote HEAD -> refs/heads/<branch>
      local head_ref
      head_ref="$(git ls-remote --symref "$url" HEAD 2>/dev/null | awk '/^ref:/ {print $2}' | head -n1 || true)"
      if [[ -n "$head_ref" ]]; then
        sha="$(git ls-remote "$url" "$head_ref" | awk '{print $1}' | head -n1 || true)"
      fi
      # Fallback: try main then master
      if [[ -z "$sha" ]]; then
        sha="$(git ls-remote --heads "$url" "refs/heads/main" | awk '{print $1}' | head -n1 || true)"
      fi
      if [[ -z "$sha" ]]; then
        sha="$(git ls-remote --heads "$url" "refs/heads/master" | awk '{print $1}' | head -n1 || true)"
      fi
      ;;
    *)
      echo "ERROR: resolve_commit: unknown kind '$kind'" >&2
      return 1
      ;;
  esac

  echo "$sha"
}

# Parse build script for git clone lines
while IFS= read -r line; do
  # remove trailing comments
  line="${line%%#*}"
  [[ "$line" =~ git[[:space:]]+clone ]] || continue

  # pick first github URL token
  url="$(echo "$line" | awk '{for(i=1;i<=NF;i++) if($i ~ /^https:\/\/github.com\//){print $i; exit}}')"
  [[ -n "$url" ]] || continue

  # name: if last token is dest dir (and not url), use it; otherwise infer from url
  last="$(echo "$line" | awk '{print $NF}')"
  name=""
  if [[ "$last" != "$url" && "$last" != .* && "$last" != -* ]]; then
    name="$(basename "$last")"
  fi
  if [[ -z "$name" ]]; then
    name="$(basename "${url%.git}")"
  fi

  # detect --branch <ref>
  ref="$(echo "$line" | sed -nE 's/.*--branch[[:space:]]+([^[:space:]]+).*/\1/p' | head -n1)"

  kind="none"
  from="none"
  if [[ -n "$ref" ]]; then
    # Heuristik: vX.Y.Z / openssl-* / release-* -> tag, sonst branch
    if [[ "$ref" =~ ^v?[0-9]+(\.[0-9]+){1,3}([A-Za-z0-9._-]+)?$ || "$ref" =~ ^openssl- || "$ref" =~ ^release- ]]; then
      kind="tag"
    else
      kind="branch"
    fi
    from="$ref"
  fi

  sha="$(resolve_commit "$url" "$kind" "${ref:--}")"
  if [[ -z "$sha" ]]; then
    echo "ERROR: could not resolve commit for $name ($url) from:$from" >&2
    exit 1
  fi

  printf "git\t%s\t%s\tcommit\t%s\t# from:%s\n" "$name" "$url" "$sha" "$from" >> "$tmp"
done < "$BUILD_SCRIPT"

# Sort unique (by whole line) and write
sort -u "$tmp" > "$OUT"
echo "Wrote $OUT"

# Optional: also write sha256 for build-time verification
sha256sum "$OUT" | awk '{print $1}' > "${OUT}.sha256"
echo "Wrote ${OUT}.sha256"
