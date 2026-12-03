#!/usr/bin/env bash
set -euo pipefail
# Discovery and compilation run in separate jobs from PR publication.
source scripts/build-nginx.sh
export WORKDIR="${RUNNER_TEMP:?}/openresty-compat"
export CI_DIR="$WORKDIR/ci"
setup_defaults
ensure_deps_lock
mkdir -p "$CI_DIR"
clone_pinned nginx "$WORKDIR/nginx"
mkdir -p "$WORKDIR/deps-src"
clone_pinned openresty "$WORKDIR/deps-src/openresty"
load_build_flags "$REPO_ROOT/.deps/build-flags.conf"
NGINX_BUILD_PROFILE=openresty
apply_central_nginx_flags
if [[ "$ENABLE_TLS_DYN_SIZE" == 1 ]]; then
  clone_pinned ngx_http_tls_dyn_size "$WORKDIR/ngx_http_tls_dyn_size"
fi
step_patches
cd "$WORKDIR/nginx"
auto/configure --with-cc=cc --prefix="$WORKDIR/stage" --with-http_ssl_module --with-http_v2_module --with-http_v3_module --with-stream
make -j2
version=$(awk '$2=="NGINX_VERSION" {gsub(/"/,"",$3); print $3}' src/core/nginx.h)
branding_patch="$WORKDIR/deps-src/openresty/patches/nginx/$version/nginx-$version-server_header.patch"
branding_digest=$(sha256sum "$branding_patch")
grep -Fqx -- $'applied\t'"$branding_digest" "$CI_DIR/applied-patches.txt"
grep -Fq 'ngx_http_server_string[] = "Server: openresty" CRLF;' src/http/ngx_http_header_filter_module.c
[[ "$(objs/nginx -v 2>&1)" == "nginx version: openresty/$version.unknown" ]]
objs/nginx -V
mkdir -p "$WORKDIR/stage/logs"
printf 'events {}\nhttp {}\nstream {}\n' > "$WORKDIR/smoke.conf"
objs/nginx -t -c "$WORKDIR/smoke.conf"
