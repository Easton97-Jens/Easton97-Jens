# scripts/generate-deps-lock.sh
#!/usr/bin/env bash
set -Eeuo pipefail

# Generates deps.lock from scripts/build-nginx.sh (or given path)
# Format (TSV):
#   git <TAB> name <TAB> url <TAB> ref_kind <TAB> ref_value
#
# ref_kind: commit | branch | tag | none

BUILD_SCRIPT="${1:-scripts/build-nginx.sh}"
OUT="${2:-deps.lock}"

if [[ ! -f "$BUILD_SCRIPT" ]]; then
  echo "ERROR: build script not found: $BUILD_SCRIPT" >&2
  exit 1
fi

tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT

while IFS= read -r line; do
  line="${line%%#*}"
  [[ "$line" =~ git[[:space:]]+clone ]] || continue

  url="$(echo "$line" | awk '{for(i=1;i<=NF;i++) if($i ~ /^https:\/\/github.com\//){print $i; exit}}')"
  [[ -n "$url" ]] || continue

  last="$(echo "$line" | awk '{print $NF}')"
  name=""
  if [[ "$last" != "$url" && "$last" != .* && "$last" != -* ]]; then
    name="$(basename "$last")"
  fi
  if [[ -z "$name" ]]; then
    name="$(basename "${url%.git}")"
  fi

  ref="$(echo "$line" | sed -nE 's/.*--branch[[:space:]]+([^[:space:]]+).*/\1/p' | head -n1)"
  ref_kind="none"
  ref_value="-"
  if [[ -n "$ref" ]]; then
    if [[ "$ref" =~ ^v?[0-9]+(\.[0-9]+){1,3}([A-Za-z0-9._-]+)?$ || "$ref" =~ ^openssl- || "$ref" =~ ^release- ]]; then
      ref_kind="tag"
    else
      ref_kind="branch"
    fi
    ref_value="$ref"
  fi

  printf "git\t%s\t%s\t%s\t%s\n" "$name" "$url" "$ref_kind" "$ref_value" >> "$tmp"
done < "$BUILD_SCRIPT"

sort -u "$tmp" > "$OUT"
echo "Wrote $OUT"
