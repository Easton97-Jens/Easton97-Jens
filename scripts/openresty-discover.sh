#!/usr/bin/env bash
set -euo pipefail
upstream=https://github.com/openresty/openresty
old=$(python3 scripts/openresty-pin.py)
repo="${RUNNER_TEMP:?}/openresty-history"
git clone -q --bare "$upstream.git" "$repo"
new=$(git -C "$repo" rev-parse refs/heads/master)
tag=$(gh api repos/openresty/openresty/releases/latest --jq 'select(.draft == false and .prerelease == false) | .tag_name')
[[ "$tag" =~ ^v[0-9]+(\.[0-9]+){3}$ ]]
release=$(git -C "$repo" rev-parse --verify "refs/tags/$tag^{commit}")
git -C "$repo" cat-file -e "$old^{commit}"
if git -C "$repo" merge-base --is-ancestor "$release" "$old"; then
  relation="im Pin enthalten"
else
  rc=$?; [[ "$rc" == 1 ]] || exit "$rc"
  relation="im Pin noch nicht enthalten"
fi
printf 'Stabiles Release [%s](%s/releases/tag/%s), %s.\n' "$tag" "$upstream" "$tag" "$relation" >> "$GITHUB_STEP_SUMMARY"
if [[ "$new" == "$old" ]]; then
  echo "master unverändert bei $old." >> "$GITHUB_STEP_SUMMARY"
  exit 0
fi
echo "[master: $old → $new]($upstream/compare/$old...$new)" >> "$GITHUB_STEP_SUMMARY"
git -C "$repo" merge-base --is-ancestor "$old" "$new" || { echo 'Kein nachgewiesener Vorwärtsstand.' >> "$GITHUB_STEP_SUMMARY"; exit 1; }
printf 'candidate=%s\ntag=%s\nrelation=%s\n' "$new" "$tag" "$relation" >> "$GITHUB_OUTPUT"
