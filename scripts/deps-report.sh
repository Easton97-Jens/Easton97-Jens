#!/usr/bin/env bash
set -euo pipefail

OUT="deps-report.md"
: > "$OUT"

# ==== Hilfsfunktionen ====

print_header() {
  {
    echo "# Dependency Report"
    echo
    echo "_Automatisch erzeugt: $(date -u +"%Y-%m-%d %H:%M:%S UTC")_"
    echo
  } >> "$OUT"
}

check_git_repo() {
  local dir="$1"

  if [[ ! -d "$dir/.git" ]]; then
    echo "WARN: $dir ist kein Git-Repo, überspringe..." >&2
    return
  fi

  echo "Prüfe $dir ..." >&2

  git -C "$dir" fetch --tags origin --quiet || true

  local url local_head local_desc remote_branch remote_head latest_tag tag_commit

  url=$(git -C "$dir" config --get remote.origin.url || echo "-")
  local_head=$(git -C "$dir" rev-parse HEAD)
  local_desc=$(git -C "$dir" describe --tags --always 2>/dev/null || echo "$local_head")

  # Branch master/main
  if git -C "$dir" show-ref --verify --quiet refs/remotes/origin/master; then
    remote_branch="origin/master"
  elif git -C "$dir" show-ref --verify --quiet refs/remotes/origin/main; then
    remote_branch="origin/main"
  else
    remote_branch=""
  fi

  if [[ -n "$remote_branch" ]]; then
    remote_head=$(git -C "$dir" rev-parse "$remote_branch")
    if [[ "$local_head" != "$remote_head" ]]; then
      branch_status="UPDATE verfügbar"
    else
      branch_status="Up to date"
    fi
  else
    remote_branch="(kein master/main)"
    remote_head="-"
    branch_status="nicht beurteilbar"
  fi

  # Neuester Tag
  latest_tag=$(git -C "$dir" tag --sort=-v:refname | head -n 1 || true)
  if [[ -n "$latest_tag" ]]; then
    tag_commit=$(git -C "$dir" rev-list -n 1 "$latest_tag")
    if [[ "$local_head" != "$tag_commit" ]]; then
      tag_status="UPDATE verfügbar"
    else
      tag_status="Up to date"
    fi
  else
    latest_tag="(keine Tags)"
    tag_commit="-"
    tag_status="nicht beurteilbar"
  fi

  {
    echo "## Repo: \`$dir\`"
    echo
    echo "- URL: \`$url\`"
    echo "- Local HEAD: \`$local_head\`"
    echo "- Local describe: \`$local_desc\`"
    echo "- Remote branch: \`$remote_branch\`"
    echo "- Remote HEAD: \`$remote_head\`"
    echo "- Branch-Status (master/main): **$branch_status**"
    echo "- Neuester Tag: \`$latest_tag\` (Commit \`$tag_commit\`)"
    echo "- Tag-Status: **$tag_status**"
    echo
  } >> "$OUT"
}

check_tarball() {
  local name="$1"
  local local_version="$2"
  local latest_version="$3"

  local status
  if [[ "$local_version" == "$latest_version" ]]; then
    status="Up to date"
  else
    status="UPDATE verfügbar"
  fi

  {
    echo "## Tarball: \`$name\`"
    echo
    echo "- Lokale Version: \`$local_version\`"
    echo "- Bekannte letzte Version: \`$latest_version\`"
    echo "- Status: **$status**"
    echo
  } >> "$OUT"
}

# ==== Report aufbauen ====

print_header

echo "## Git-Repositories" >> "$OUT"
echo >> "$OUT"

# Hier alle deine Repos eintragen (Verzeichnisnamen!)
check_git_repo nginx-otel
check_git_repo ngx_http_tls_dyn_size
check_git_repo openresty
check_git_repo ModSecurity
check_git_repo luajit2
check_git_repo nginx
check_git_repo openssl
check_git_repo njs
check_git_repo ngx_brotli
check_git_repo ngx-fancyindex
check_git_repo headers-more-nginx-module
check_git_repo ngx_devel_kit
check_git_repo lua-nginx-module
check_git_repo ModSecurity-nginx
check_git_repo lua-resty-core
check_git_repo lua-resty-lrucache
check_git_repo ngx_http_geoip2_module
check_git_repo nginx-rtmp-module
check_git_repo nginx-ntlm-module
check_git_repo nginx-module-vts
check_git_repo nginx-fips-check-module
check_git_repo stream-lua-nginx-module
check_git_repo nginx-module-sts
check_git_repo nginx-module-stream-sts
check_git_repo ngx_waf
check_git_repo zstd-nginx-module
check_git_repo ngx_unbrotli
check_git_repo nginx-auth-ldap
check_git_repo nginx-acme
check_git_repo lua-resty-websocket
check_git_repo lua-cjson
check_git_repo lua-resty-string
check_git_repo xss-nginx-module
check_git_repo lua-resty-openidc

echo "## Tarballs" >> "$OUT"
echo >> "$OUT"

# HIER pflegst du deine lokalen und die aktuellsten bekannten Versionen:
# Du benutzt: pcre2-10.47.tar.gz
check_tarball "PCRE2" "10.47" "10.47"

# Du benutzt: zlib-1.3.1.tar.gz
check_tarball "zlib" "1.3.1" "1.3.1"

echo "Fertig. Report in $OUT"
