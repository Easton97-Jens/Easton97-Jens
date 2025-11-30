#!/usr/bin/env bash
set -euo pipefail

# === Basis-Konfiguration, kann per ENV überschrieben werden ===
WORKDIR="${WORKDIR:-/src}"                 # Build-Verzeichnis im Runner
PREFIX="${PREFIX:-/nginx_custom/nginx}"    # Installationspfad von nginx
EXTRA_ADD_MODULES="${EXTRA_ADD_MODULES:-}" # Zusätzliche --add-module=... Flags

echo "==> WORKDIR: $WORKDIR"
echo "==> PREFIX : $PREFIX"

sudo mkdir -p "$WORKDIR"
sudo chown "$(id -u)":"$(id -g)" "$WORKDIR"
cd "$WORKDIR"

echo "==> Installiere Build-Dependencies"
sudo apt-get update
sudo apt-get install -y \
ca-certificates build-essential patch cmake git libtool autoconf automake perl bash libldap2-dev libsasl2-dev libzstd-dev \
libatomic-ops-dev zlib1g-dev libluajit-5.1-dev libpcre2-dev libyajl-dev libxml2-dev libxslt1-dev libcurl4-openssl-dev \
liblmdb-dev libfuzzy-dev lua5.1 lua5.3 liblua5.3-dev libgeoip-dev libmaxminddb-dev python3 libcjson-dev uthash-dev rustup libgd-dev  \
g++ apt-utils pkgconf doxygen wget libgd-dev valgrind libc-ares-dev libperl-dev flex bison libsodium23 libsodium-dev clang lld  

echo "==> Speichere installierte Pakete nach Dependency-Installation"

mkdir -p ci

{
  echo "==== Installierte APT-Pakete nach Build-Dependency-Installation ===="
  echo "Datum (UTC): $(date -u)"
  echo

  dpkg-query -W -f='${Package}\t${Version}\n' | sort
} > ci/installed-packages.txt


echo "==> Rust, LuaJIT und ModSecurity vorbereiten"

# Rust (auf GitHub Actions ist rustup meistens schon da, daher mit Check)
if command -v rustup >/dev/null 2>&1; then
  rustup update stable
  rustup default stable
  rustc --version || true
else
  echo "rustup nicht gefunden, überspringe rustup update"
fi

cd "$WORKDIR"

echo "==> LuaJIT2 bauen"
if [ ! -d luajit2 ]; then
  git clone https://github.com/openresty/luajit2.git
fi
cd luajit2
make PREFIX=/nginx_custom/luajit
sudo make install PREFIX=/nginx_custom/luajit
cd ..

# Pfade für nginx-Configure setzen
export LUAJIT_LIB=/nginx_custom/luajit/lib
export LUAJIT_INC=/nginx_custom/luajit/include/luajit-2.1

echo "==> ModSecurity (libmodsecurity) bauen"
if [ ! -d ModSecurity ]; then
  git clone https://github.com/owasp-modsecurity/ModSecurity.git
fi
cd ModSecurity
git submodule init
git submodule update

# Build-Script
sh build.sh

# Konfiguration MIT Prefix, damit nginx die Lib unter /usr/local/modsecurity findet
./configure  \
  --enable-debug-logs  \
  --with-pcre2  \
  --with-lmdb  \
  --with-libxml  \
  --with-lua  \
  --with-curl=/usr/bin/curl-config \
  --with-yajl  \
  --enable-doxygen-html  \
  --enable-doxygen-pdf \
  --prefix=/usr/local/modsecurity

make -j"$(nproc)"
sudo make install

cd ..

# Pfad für ngx_http_modsecurity_module
export LIB_MODSECURITY=/usr/local/modsecurity

# ==========================================================
# 1) OpenResty + Patches (aus deiner nging-1.29.x.mak)
# ==========================================================
echo "==> Clone OpenResty und kopiere Patches"
if [ ! -d openresty ]; then
  git clone https://github.com/openresty/openresty.git
fi

mkdir -p nginx-1.27.2-patches
cp openresty/patches/nginx/1.29.2/* nginx-1.27.2-patches
cp openresty/patches/openssl-3.5.4-sess_set_get_cb_yield.patch nginx-1.27.2-patches

echo "==> Clone ngx_http_tls_dyn_size"
if [ ! -d ngx_http_tls_dyn_size ]; then
  git clone https://github.com/nginx-modules/ngx_http_tls_dyn_size.git
fi

echo "==> Clone nginx 1.29.x"
if [ ! -d nginx ]; then
  git clone --branch release-1.29.3 https://github.com/nginx/nginx.git ./nginx
fi

cd nginx
mkdir -p objs/lib
cd objs/lib

# ==========================================================
# 2) Module & Dependencies clonen (aus deiner Datei)
#    -> hier habe ich deine Repos direkt übernommen
# ==========================================================
git clone --recurse-submodules https://github.com/nginxinc/nginx-otel.git
git clone --recurse-submodules --branch openssl-3.5.4  https://github.com/openssl/openssl.git
wget -q https://github.com/PCRE2Project/pcre2/releases/download/pcre2-10.47/pcre2-10.47.tar.gz 
wget -q https://zlib.net/zlib-1.3.1.tar.gz

git clone --recurse-submodules --branch master https://github.com/nginx/njs
git clone --recurse-submodules --branch master https://github.com/Easton97-Jens/ngx_brotli.git
git clone --recurse-submodules --branch master https://github.com/Zoey2936/ngx-fancyindex
git clone --recurse-submodules --branch master https://github.com/openresty/headers-more-nginx-module 
git clone --recurse-submodules --branch master https://github.com/vision5/ngx_devel_kit 
git clone --recurse-submodules --branch v0.10.29 https://github.com/openresty/lua-nginx-module 
git clone --recurse-submodules --branch master https://github.com/SpiderLabs/ModSecurity-nginx 
git clone --recurse-submodules --branch v0.1.32 https://github.com/openresty/lua-resty-core 
git clone --recurse-submodules --branch master https://github.com/openresty/xss-nginx-module.git
git clone --recurse-submodules --branch master https://github.com/openresty/lua-resty-lrucache 
git clone --recurse-submodules --branch master https://github.com/leev/ngx_http_geoip2_module 
git clone --recurse-submodules --branch master https://github.com/arut/nginx-rtmp-module.git
git clone --recurse-submodules --branch master https://github.com/gabihodoroaga/nginx-ntlm-module.git
git clone --recurse-submodules --branch master https://github.com/vozlt/nginx-module-vts
git clone --recurse-submodules --branch master https://github.com/ogarrett/nginx-fips-check-module
git clone --recurse-submodules --branch master https://github.com/openresty/stream-lua-nginx-module.git
git clone --recurse-submodules --branch master https://github.com/vozlt/nginx-module-sts.git
git clone --recurse-submodules --branch master https://github.com/vozlt/nginx-module-stream-sts.git
git clone --recurse-submodules --branch current https://github.com/Easton97-Jens/ngx_waf.git
git clone --recurse-submodules --branch master https://github.com/tokers/zstd-nginx-module.git
git clone --recurse-submodules --branch main https://github.com/dvershinin/ngx_unbrotli
git clone --recurse-submodules --branch master https://github.com/kvspb/nginx-auth-ldap

# Falls du noch mehr Module im .mak hast, hier ergänzen

echo "==> Entpacke pcre2 & zlib"
mkdir -p pcre
tar --strip-components=1 -xzf pcre2-10.47.tar.gz -C pcre
mkdir -p zlib
tar --strip-components=1 -xzf zlib-1.3.1.tar.gz -C zlib

echo "==> Wende OpenSSL-Patch an (im OpenSSL-Verzeichnis)"
cd openssl
patch -p1 </src/nginx-1.27.2-patches/openssl-3.5.4-sess_set_get_cb_yield.patch
cd ..

# ==========================================================
# 3) Brotli & nginx-otel bauen (aus deiner Datei)
# ==========================================================
echo "==> Baue Brotli (für ngx_brotli)"
cd ngx_brotli/deps/brotli
mkdir out && cd out
cmake -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF -DCMAKE_C_FLAGS="-Ofast -m64 -march=native -mtune=native -flto -funroll-loops -ffunction-sections -fdata-sections -Wl,--gc-sections" -DCMAKE_CXX_FLAGS="-Ofast -m64 -march=native -mtune=native -flto -funroll-loops -ffunction-sections -fdata-sections -Wl,--gc-sections" -DCMAKE_INSTALL_PREFIX=./installed ..
cmake --build . --config Release --target brotlienc
cd ../../../..

#echo "==> Baue nginx-otel"
#cd nginx-otel
#mkdir -p build
#cd build
#cmake -DNGX_OTEL_NGINX_BUILD_DIR=/src/nginx/objs/lib ..
#cmake --build .
#cd ../../..

# zurück in /src/nginx
cd ../..

# ==========================================================
# 4) Patches anwenden (hier kannst du deine komplette Liste einfügen)
# ==========================================================
# --- HIER: alle deine patch -p1 <... Zeilen aus nging-1.29.x.mak einfügen ---
patch -p1 <../ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-always_enable_cc_feature_tests.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-balancer_pool_max_retry.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-balancer_status_code.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-builtin_error_page_footer.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-cache_manager_exit.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-daemon_destroy_pool.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-delayed_posted_events.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-hash_overflow.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-init_cycle_pool_release.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-initialize_quic_transport_id_variable.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-intercept_error_log.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-larger_max_error_str.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-log_escape_non_ascii.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-pcre_conf_opt.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-privileged_agent_process_thread_pool.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-proc_exit_handler.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-proxy_host_port_vars.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-quic_ssl_lua_yield.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-resolver_conf_parsing.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-reuseport_close_unused_fds.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-safe_resolver_ipv6_option.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-single_process_graceful_exit.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-socket_cloexec.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-ssl_cert_cb_yield.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-ssl_sess_cb_yield.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-stream_balancer_export.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-stream_proxy_get_next_upstream_tries.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-stream_proxy_timeout_fields.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-stream_ssl_preread_no_skip.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-upstream_pipelining.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-upstream_timeout_fields.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-no_Werror.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-no_error_pages.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-privileged_agent_process.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-privileged_agent_process_connections.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-stream_proxy_protocol_v2.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-ssl_client_hello_cb_yield.patch && \
patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-proxy_ssl_verify_cb_yield.patch

#patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-setting_args_invalidates_uri.patch
#patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-server_header.patch 
#patch -p1 <../nginx-1.27.2-patches/nginx-1.29.2-no_pool.patch

# ...
# ---------------------------------------------------------------------------

# ==========================================================
# 5) Environment & ./auto/configure (deine Konfiguration)
# ==========================================================
echo "==> Konfiguriere Nginx"

./auto/configure \
  --with-cc=clang \
  --with-debug \
  --sbin-path=/nginx_custom/nginx \
  --prefix=/nginx_custom/nginx \
  --modules-path=modules \
  --conf-path=conf/nginx.conf \
  --pid-path=logs/nginx.pid \
  --http-log-path=logs/access.log \
  --error-log-path=logs/error.log \
  --http-client-body-temp-path=temp/client_body_temp \
  --http-proxy-temp-path=temp/proxy_temp \
  --http-fastcgi-temp-path=temp/fastcgi_temp \
  --http-scgi-temp-path=temp/scgi_temp \
  --http-uwsgi-temp-path=temp/uwsgi_temp \
  --with-pcre=objs/lib/pcre \
  --with-cc-opt=" -O2 -fstack-protector-strong -fstack-clash-protection -fPIE -D_FORTIFY_SOURCE=3 -Wformat -Wformat-security -Werror=format-security -Wno-sign-compare -fno-plt" \
  --with-ld-opt=" -fuse-ld=lld -pie -m64 -Wl,-O1 -Wl,--gc-sections -Wl,-z,relro -Wl,-z,now -Wl,-z,noexecstack -Wl,--as-needed -Wl,--no-copy-dt-needed-entries -Wl,-z,nodlopen -Wl,-z,pack-relative-relocs -Wl,--sort-common -Wl,-z,defs -Wl,-s" \
  --with-compat \
  --with-file-aio \
  --with-zlib=objs/lib/zlib \
  --with-openssl=objs/lib/openssl \
  --with-pcre-jit \
  --with-stream \
  --with-stream_ssl_module \
  --with-stream_ssl_preread_module \
  --with-http_v2_module \
  --with-http_v3_module \
  --with-stream_realip_module \
  --with-http_ssl_module \
  --with-http_realip_module \
  --with-http_gunzip_module \
  --with-http_addition_module \
  --with-http_gzip_static_module \
  --with-http_auth_request_module \
  --with-http_sub_module \
  --with-http_stub_status_module \
  --with-libatomic \
  --with-http_degradation_module \
  --with-stream_geoip_module \
  --with-http_geoip_module  \
  --with-http_dav_module \
  --with-http_flv_module \
  --with-http_mp4_module \
  --with-http_random_index_module \
  --with-http_slice_module \
  --with-select_module \
  --with-poll_module \
  --with-http_xslt_module \
  --with-http_image_filter_module \
  --with-cpp_test_module  \
  --with-mail \
  --with-mail_ssl_module \
  --with-pcre-conf-opt=" --enable-pcre2-16 --enable-pcre2-32 --enable-valgrind --enable-jit-sealloc" \
  --add-module=objs/lib/ModSecurity-nginx \
  --add-module=objs/lib/ngx_http_geoip2_module \
  --add-module=objs/lib/ngx_brotli \
  --add-module=objs/lib/ngx-fancyindex \
  --add-module=objs/lib/nginx-rtmp-module  \
  --add-module=objs/lib/njs/nginx  \
  --add-module=objs/lib/headers-more-nginx-module \
  --add-module=objs/lib/ngx_devel_kit \
  --add-module=objs/lib/nginx-module-vts \
  --add-module=objs/lib/nginx-module-sts \
  --add-module=objs/lib/nginx-module-stream-sts \
  --add-module=objs/lib/nginx-fips-check-module \
  --add-module=objs/lib/lua-nginx-module \
  --add-module=objs/lib/zstd-nginx-module \
  --add-module=objs/lib/ngx_unbrotli \
  --add-module=objs/lib/nginx-auth-ldap \
  --add-module=objs/lib/xss-nginx-module \
  --add-module=objs/lib/nginx-ntlm-module \
  --add-module=objs/lib/stream-lua-nginx-module 
  
 # ${EXTRA_ADD_MODULES} 
  #--add-module=objs/lib/nginx-acme \
 # --add-dynamic-module=objs/lib/nginx-otel \
 # --with-http_perl_module

echo "==> Baue & installiere Nginx"
make -j"$(nproc)"
sudo make install

echo "==> Installiere lua-resty-*"
cd objs/lib/lua-resty-core
sudo make install LUA_LIB_DIR=/nginx_custom/nginx/lualib
cd ../lua-resty-lrucache
sudo make install LUA_LIB_DIR=/nginx_custom/nginx/lualib

echo "==> Build fertig"
