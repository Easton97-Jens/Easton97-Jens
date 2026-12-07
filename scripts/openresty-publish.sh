#!/usr/bin/env bash
set -euo pipefail
branch=bot/openresty-pin
[[ "$CANDIDATE" =~ ^[0-9a-f]{40}$ && "$TAG" =~ ^v[0-9]+(\.[0-9]+){3}$ ]]
[[ "$RELATION" == 'im Pin enthalten' || "$RELATION" == 'im Pin noch nicht enthalten' ]]
base=$(git ls-remote origin refs/heads/main | cut -f1)
[[ "$base" == "$GITHUB_SHA" ]] || { echo "main changed; rerun the check"; exit 1; }
old=$(python3 scripts/openresty-pin.py "$CANDIDATE")
git add -- deps.conf .deps/deps.lock .deps/deps.lock.sha256 deps/nginx-patch-overrides.json
tree=$(git write-tree)
previous=$(git ls-remote origin "refs/heads/$branch" | cut -f1)
push=yes
if [[ -n "$previous" ]]; then
  git fetch --quiet origin "refs/heads/$branch"
  [[ "$(git rev-parse FETCH_HEAD)" == "$previous" ]]
  previous_pin=$(git show FETCH_HEAD:.deps/deps.lock | awk -F '\t' '$1=="git" && $2=="openresty"{print $5}')
  [[ "$previous_pin" =~ ^[0-9a-f]{40}$ ]]
  progress=$(gh api "repos/openresty/openresty/compare/$previous_pin...$CANDIDATE" --jq .status)
  [[ "$progress" == ahead || "$progress" == identical ]]
  if [[ "$(git rev-parse 'FETCH_HEAD^{tree}')" == "$tree" && "$(git rev-parse FETCH_HEAD^)" == "$base" ]]; then push=no; fi
fi
existing=$(gh api --method GET "repos/$GITHUB_REPOSITORY/pulls" -f state=open -f base=main -f "head=${GITHUB_REPOSITORY_OWNER}:$branch")
number=$(jq -er 'if length<=1 then (.[0].number // 0) else error("multiple PRs") end' <<< "$existing")
if [[ "$number" == 0 ]]; then
  closed=$(gh api --paginate --slurp --method GET "repos/$GITHUB_REPOSITORY/pulls" -f state=closed -f base=main -f "head=${GITHUB_REPOSITORY_OWNER}:$branch" -F per_page=100)
  if python3 scripts/openresty-closed-pin.py "$CANDIDATE" <<< "$closed"; then
    echo "Dieser Stand hatte bereits einen abgeschlossenen PR."
    exit 0
  else
    status=$?
    [[ "$status" == 1 ]] || exit "$status"
  fi
fi
if [[ "$push" == yes ]]; then
  git -c user.name='github-actions[bot]' -c user.email='41898282+github-actions[bot]@users.noreply.github.com' commit -m "Update OpenResty pin to $CANDIDATE"
  git push --force-with-lease="refs/heads/$branch:$previous" origin "HEAD:refs/heads/$branch"
fi
url=https://github.com/openresty/openresty
title="OpenResty-Pin auf ${CANDIDATE:0:12} aktualisieren"
body=$(printf 'OpenResty master: [%s → %s](%s/compare/%s...%s)\n\nStabiles Release [%s](%s/releases/tag/%s), %s (bezogen auf main).\n\nPatchpfad und Kernbuild bestanden. Beide vollständigen Profile in der PR-CI prüfen.' "$old" "$CANDIDATE" "$url" "$old" "$CANDIDATE" "$TAG" "$url" "$TAG" "$RELATION")
if [[ "$number" == 0 ]]; then
  gh pr create --head "$branch" --base main --title "$title" --body "$body"
elif ! jq -e --arg title "$title" --arg body "$body" '.[0].title==$title and .[0].body==$body' <<< "$existing" >/dev/null; then
  gh api --method PATCH "repos/$GITHUB_REPOSITORY/pulls/$number" -f title="$title" -f body="$body" >/dev/null
fi
