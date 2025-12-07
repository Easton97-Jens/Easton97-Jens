#!/usr/bin/env bash
# -E: ERR-Trap gilt auch in Funktionen/Subshells
set -Eeuo pipefail

# === Basis-Konfiguration, kann per ENV überschrieben werden ===
WORKDIR="${WORKDIR:-/src}"                 # Build-Verzeichnis im Runner
PREFIX="${PREFIX:-/nginx_custom/nginx}"    # Installationspfad von nginx
EXTRA_ADD_MODULES="${EXTRA_ADD_MODULES:-}" # Zusätzliche --add-module=. Flags

echo "==> WORKDIR: $WORKDIR"
echo "==> PREFIX : $PREFIX"

sudo mkdir -p "$WORKDIR"
sudo chown "$(id -u)":"$(id -g)" "$WORKDIR"
cd "$WORKDIR"

# === CI-Ordner für alle Logs / Infos ===
CI_DIR="${CI_DIR:-$WORKDIR/ci}"
mkdir -p "$CI_DIR"
RUST_READY_FILE="$CI_DIR/.rust_ready"

# Wir benutzen den CI-Ordner auch als Build-Info-Verzeichnis
BUILD_INFO_DIR="$CI_DIR"
REPO_LOG="$BUILD_INFO_DIR/repos-versions.txt"

# === Fehler-Logging pro Step ===
CURRENT_STEP="startup"

log_error() {
  local exit_code=$?
  {
    echo "========================================"
    echo "FEHLER IM STEP: $CURRENT_STEP"
    echo "Exit Code: $exit_code"
    echo "Zeit (UTC): $(date -u)"
    echo "Arbeitsverzeichnis: $(pwd)"
    echo "Letzter Befehl: $BASH_COMMAND"
    echo "========================================"
  } >> "$CI_DIR/error-$CURRENT_STEP.log"
}

# Bei jedem Fehler log_error ausführen
trap log_error ERR

# === Tarball-Logger (z.B. pcre2/zlib Versionen) ===
# log_tarball NAME SOURCE VERSION
log_tarball() {
  local name="$1" src="$2" version="$3"
  echo -e "TARBALL\t${name}\t${src}\t${version}" >> "$REPO_LOG.tmp"
}

# === Repos + Tarballs in repos-versions.txt schreiben ===
write_repo_versions() {
  echo "==> Sammle Repo-Informationen"
  # Header
  echo -e "type\tname\turl_or_source\tref_or_version" > "$REPO_LOG"

  # Alle Git-Repos im WORKDIR einsammeln
  find "$WORKDIR" -type d -name ".git" | while read -r gitdir; do
    repo_dir="$(dirname "$gitdir")"
    name="$(basename "$repo_dir")"
    url="$(git -C "$repo_dir" remote get-url origin 2>/dev/null || echo unknown)"
    ref="$(git -C "$repo_dir" rev-parse HEAD 2>/dev/null || echo unknown)"
    echo -e "GIT\t${name}\t${url}\t${ref}" >> "$REPO_LOG"
  done

  # Tarball-Infos anhängen
  if [ -f "$REPO_LOG.tmp" ]; then
    cat "$REPO_LOG.tmp" >> "$REPO_LOG"
    rm -f "$REPO_LOG.tmp"
  fi

  echo "Build-Info-Datei: $REPO_LOG"
}


# ==========================================================
# Step: Rust
# ==========================================================
step_rust() {
  CURRENT_STEP="Rust"
  echo "==> [Rust] Starte Rust-Initialisierung"

  # 1) rustup muss vorhanden sein
  if ! command -v rustup >/dev/null 2>&1; then
    echo "❌ [Rust] 'rustup' nicht gefunden."
    echo "   Bitte rustup installieren (z.B. über apt oder das offizielle Install-Script)."
    echo "   Beispiel:"
    echo "     curl https://sh.rustup.rs -sSf | sh -s -- -y"
    exit 1
  fi

  # 2) Toolchain für aktuellen Benutzer (runner)
  echo "==> [Rust] Installiere/aktualisiere Toolchain 'stable' für Benutzer: $(whoami)"
  rustup toolchain install stable
  echo "==> [Rust] Setze 'stable' als Default-Toolchain (User)"
  rustup default stable

  echo "==> [Rust] Aktive Toolchain (User):"
  rustup show active-toolchain || true

  echo "==> [Rust] Versionen (User):"
  rustc --version || true
  cargo --version || true

  # 3) Toolchain zusätzlich für root vorbereiten (für 'sudo make install')
  if command -v sudo >/dev/null 2>&1; then
    echo "==> [Rust] Initialisiere Rust-Toolchain auch für root (sudo)"

    # Toolchain für root installieren
    sudo rustup toolchain install stable
    echo "==> [Rust] Setze 'stable' als Default-Toolchain (root)"
    sudo rustup default stable

    echo "==> [Rust] Aktive Toolchain (root):"
    sudo rustup show active-toolchain || true

    echo "==> [Rust] Versionen (root):"
    sudo sh -lc 'rustc --version || true; cargo --version || true'
  else
    echo "⚠️ [Rust] 'sudo' nicht verfügbar – Rust wird nur für den aktuellen Benutzer konfiguriert."
    echo "   Wenn 'sudo make install' verwendet wird, kann es zu Problemen kommen."
  fi

  echo "✅ [Rust] Rust-Initialisierung abgeschlossen"
}

# ==========================================================
# Funktion: Rust-Umgebung prüfen
# ==========================================================

require_rust() {
  echo "=================================================="
  echo "==> [Rust-Check][DEBUG] Prüfe Rust-Umgebung (User + Root)"
  echo "=================================================="

  echo "==> [Rust-Check][DEBUG] Aktueller Benutzer:"
  whoami

  echo
  echo "==> [Rust-Check][DEBUG] PATH (User):"
  echo "$PATH"

  echo
  echo "==> [Rust-Check][DEBUG] which cargo (User):"
  which cargo || echo "!! cargo NICHT im PATH (User)"

  echo
  echo "==> [Rust-Check][DEBUG] which rustup (User):"
  which rustup || echo "!! rustup NICHT im PATH (User)"

  echo
  echo "==> [Rust-Check][DEBUG] Aktive Toolchain (User):"
  rustup show active-toolchain || echo "!! Kein aktiver Toolchain (User)"

  echo
  echo "==> [Rust-Check][DEBUG] cargo --version (User):"
  cargo --version || echo "!! cargo nicht lauffähig (User)"

  # =========================
  # Automatische Reparatur für User
  # =========================
  if ! command -v cargo >/dev/null 2>&1 || ! rustup show active-toolchain >/dev/null 2>&1; then
    echo
    echo "⚠️ [Rust-Check] Rust für User unvollständig – starte step_rust"
    step_rust
  fi

  echo
  echo "✅ [Rust-Check] Rust OK für User"

  # =========================
  # ROOT / SUDO DEBUG
  # =========================
  if command -v sudo >/dev/null 2>&1; then
    echo
    echo "--------------------------------------------------"
    echo "==> [Rust-Check][DEBUG] ROOT / SUDO UMGEBUNG"
    echo "--------------------------------------------------"

    echo "==> [Rust-Check][DEBUG] Aktiver Benutzer (sudo):"
    sudo whoami

    echo
    echo "==> [Rust-Check][DEBUG] PATH (root über sudo):"
    sudo sh -lc 'echo "$PATH"'

    echo
    echo "==> [Rust-Check][DEBUG] which cargo (root):"
    sudo sh -lc 'which cargo || echo "!! cargo NICHT im PATH (root)"'

    echo
    echo "==> [Rust-Check][DEBUG] which rustup (root):"
    sudo sh -lc 'which rustup || echo "!! rustup NICHT im PATH (root)"'

    echo
    echo "==> [Rust-Check][DEBUG] Aktive Toolchain (root):"
    sudo sh -lc 'rustup show active-toolchain || echo "!! Kein aktiver Toolchain (root)"'

    echo
    echo "==> [Rust-Check][DEBUG] cargo --version (root):"
    sudo sh -lc 'cargo --version || echo "!! cargo nicht lauffähig (root)"'

    # =========================
    # Automatische Reparatur für root
    # =========================
    if ! sudo sh -lc 'command -v cargo >/dev/null 2>&1' || \
       ! sudo sh -lc 'rustup show active-toolchain >/dev/null 2>&1'; then

      echo
      echo "⚠️ [Rust-Check] Rust für root unvollständig – starte step_rust"
      step_rust
    fi

    echo
    echo "✅ [Rust-Check] Rust OK für root"
  else
    echo
    echo "⚠️ [Rust-Check] 'sudo' nicht verfügbar – Root-Prüfung übersprungen"
  fi

  echo
  echo "=================================================="
  echo "✅ [Rust-Check] Gesamtstatus: Rust OK für User + Root"
  echo "=================================================="
}

# ==========================================================
# Step: LuaJIT2 bauen
# ==========================================================
step_luajit() {
  CURRENT_STEP="LuaJIT2"
  echo "==> LuaJIT2 bauen"
  cd "$WORKDIR"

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
}

# ==========================================================
# Step: ModSecurity (libmodsecurity) bauen
# ==========================================================
step_modsecurity() {
  CURRENT_STEP="ModSecurity"
  echo "==> ModSecurity (libmodsecurity) bauen"
  cd "$WORKDIR"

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

  cd "$WORKDIR"

  # Pfad für ngx_http_modsecurity_module
  export LIB_MODSECURITY=/usr/local/modsecurity
}

# ==========================================================
# 1) OpenResty + Patches
# ==========================================================
step_openresty_patches() {
  CURRENT_STEP="Patches"
  cd "$WORKDIR"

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
}

# ==========================================================
# 2) Module & Dependencies clonen
# ==========================================================
step_modules_deps() {
  CURRENT_STEP="Module"
  echo "==> Module & Dependencies clonen"
  cd "$WORKDIR/nginx"

  mkdir -p objs/lib
  cd objs/lib

  git clone --recurse-submodules https://github.com/nginxinc/nginx-otel.git
  git clone --recurse-submodules --branch openssl-3.5.4  https://github.com/openssl/openssl.git

  wget -q https://github.com/PCRE2Project/pcre2/releases/download/pcre2-10.47/pcre2-10.47.tar.gz 
  log_tarball "pcre2" "https://github.com/PCRE2Project/pcre2" "10.47"

  wget -q https://zlib.net/zlib-1.3.1.tar.gz
  log_tarball "zlib" "https://zlib.net" "1.3.1"

  git clone --recurse-submodules --branch master https://github.com/nginx/njs.git
  git clone --recurse-submodules --branch master https://github.com/Easton97-Jens/ngx_brotli.git
  git clone --recurse-submodules --branch master https://github.com/Zoey2936/ngx-fancyindex.git
  git clone --recurse-submodules --branch master https://github.com/openresty/headers-more-nginx-module.git
  git clone --recurse-submodules --branch master https://github.com/vision5/ngx_devel_kit.git
  git clone --recurse-submodules --branch v0.10.29 https://github.com/openresty/lua-nginx-module.git
  git clone --recurse-submodules --branch master https://github.com/SpiderLabs/ModSecurity-nginx.git
  git clone --recurse-submodules --branch v0.1.32 https://github.com/openresty/lua-resty-core.git
  git clone --recurse-submodules --branch master https://github.com/openresty/xss-nginx-module.git
  git clone --recurse-submodules --branch master https://github.com/openresty/lua-resty-lrucache.git
  git clone --recurse-submodules --branch master https://github.com/leev/ngx_http_geoip2_module.git
  git clone --recurse-submodules --branch master https://github.com/arut/nginx-rtmp-module.git
  git clone --recurse-submodules --branch master https://github.com/gabihodoroaga/nginx-ntlm-module.git
  git clone --recurse-submodules --branch master https://github.com/vozlt/nginx-module-vts.git
  git clone --recurse-submodules --branch master https://github.com/ogarrett/nginx-fips-check-module.git
  git clone --recurse-submodules --branch master https://github.com/openresty/stream-lua-nginx-module.git
  git clone --recurse-submodules --branch master https://github.com/vozlt/nginx-module-sts.git
  git clone --recurse-submodules --branch master https://github.com/vozlt/nginx-module-stream-sts.git
  git clone --recurse-submodules --branch current https://github.com/Easton97-Jens/ngx_waf.git
  git clone --recurse-submodules --branch master https://github.com/tokers/zstd-nginx-module.git
  git clone --recurse-submodules --branch main https://github.com/dvershinin/ngx_unbrotli.git
  git clone --recurse-submodules --branch master https://github.com/kvspb/nginx-auth-ldap.git
  git clone --recurse-submodules --branch v0.3.0 https://github.com/nginx/nginx-acme.git
  git clone --recurse-submodules --branch master https://github.com/openresty/lua-resty-websocket.git
  git clone --recurse-submodules --branch master https://github.com/openresty/lua-cjson.git
  git clone --recurse-submodules --branch master https://github.com/openresty/lua-resty-string.git
  git clone --recurse-submodules --branch master https://github.com/zmartzone/lua-resty-openidc.git

  echo "==> Entpacke pcre2 & zlib"
  mkdir -p pcre
  tar --strip-components=1 -xzf pcre2-10.47.tar.gz -C pcre
  mkdir -p zlib
  tar --strip-components=1 -xzf zlib-1.3.1.tar.gz -C zlib

  echo "==> Wende OpenSSL-Patch an (im OpenSSL-Verzeichnis)"
  cd openssl
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/openssl-3.5.4-sess_set_get_cb_yield.patch"

  cd "$WORKDIR/nginx"
}

# ==========================================================
# 3) Brotli & nginx-otel bauen
# ==========================================================
step_brotli_otel() {
  CURRENT_STEP="brotli-otel"
  echo "==> Baue Brotli (für ngx_brotli)"

  cd "$WORKDIR/nginx/objs/lib/ngx_brotli/deps/brotli"
  mkdir -p out && cd out

  cmake -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF \
    -DCMAKE_C_FLAGS="-Ofast -m64 -march=native -mtune=native -flto -funroll-loops -ffunction-sections -fdata-sections -Wl,--gc-sections" \
    -DCMAKE_CXX_FLAGS="-Ofast -m64 -march=native -mtune=native -flto -funroll-loops -ffunction-sections -fdata-sections -Wl,--gc-sections" \
    -DCMAKE_INSTALL_PREFIX=./installed ..

  cmake --build . --config Release --target brotlienc

  # ==========================================================
  # VERIFIKATION: Ist das Symbol wirklich im Static-Lib?
  # ==========================================================
  echo "=================================================="
  echo "==> Verifiziere Brotli Symbol:"
  echo "==> BrotliEncoderCreateInstance"
  echo "==> Datei:"
  echo "    $WORKDIR/nginx/objs/lib/ngx_brotli/deps/brotli/out/libbrotlienc.a"
  echo "--------------------------------------------------"

  if [ -f "$WORKDIR/nginx/objs/lib/ngx_brotli/deps/brotli/out/libbrotlienc.a" ]; then
    nm "$WORKDIR/nginx/objs/lib/ngx_brotli/deps/brotli/out/libbrotlienc.a" | grep BrotliEncoderCreateInstance || \
      echo "!! SYMBOL NICHT GEFUNDEN (-> Library leer/falsch gebaut)"
  else
    echo "!! libbrotlienc.a existiert NICHT"
  fi

  echo "=================================================="

  # --------------------------------------------------
  # Optional: nginx-otel (falls du es aktivieren willst)
  # --------------------------------------------------
  # echo "==> Baue nginx-otel"
  # cd "$WORKDIR/nginx/objs/lib/nginx-otel"
  # mkdir -p build
  # cd build
  # cmake -DNGX_OTEL_NGINX_BUILD_DIR=/src/nginx/objs/lib ..
  # cmake --build .

  # Zurück ins nginx-Root
  cd "$WORKDIR/nginx"
}

# ==========================================================
# 4) Patches anwenden
# ==========================================================
step_apply_patches() {
  CURRENT_STEP="Patches_nginx"
  cd "$WORKDIR/nginx"

  echo "==> Wende Nginx-Patches an"

  patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-always_enable_cc_feature_tests.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-balancer_pool_max_retry.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-balancer_status_code.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-builtin_error_page_footer.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-cache_manager_exit.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-daemon_destroy_pool.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-delayed_posted_events.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-hash_overflow.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-init_cycle_pool_release.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-initialize_quic_transport_id_variable.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-intercept_error_log.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-larger_max_error_str.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-log_escape_non_ascii.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-pcre_conf_opt.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-privileged_agent_process_thread_pool.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-proc_exit_handler.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-proxy_host_port_vars.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-quic_ssl_lua_yield.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-resolver_conf_parsing.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-reuseport_close_unused_fds.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-safe_resolver_ipv6_option.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-single_process_graceful_exit.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-socket_cloexec.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-ssl_cert_cb_yield.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-ssl_sess_cb_yield.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-stream_balancer_export.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-stream_proxy_get_next_upstream_tries.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-stream_proxy_timeout_fields.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-stream_ssl_preread_no_skip.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-upstream_pipelining.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-upstream_timeout_fields.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-no_Werror.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-no_error_pages.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-privileged_agent_process.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-privileged_agent_process_connections.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-stream_proxy_protocol_v2.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-ssl_client_hello_cb_yield.patch" && \
  patch -p1 <"$WORKDIR/nginx-1.27.2-patches/nginx-1.29.2-proxy_ssl_verify_cb_yield.patch"

  # Optional deaktivierte Patches:
  # patch -p1 <./nginx-1.27.2-patches/nginx-1.29.2-setting_args_invalidates_uri.patch
  # patch -p1 <./nginx-1.27.2-patches/nginx-1.29.2-server_header.patch 
  # patch -p1 <./nginx-1.27.2-patches/nginx-1.29.2-no_pool.patch
}

# ==========================================================
# 5) Environment & ./auto/configure
# ==========================================================
step_configure_nginx() {
  CURRENT_STEP="configure_nginx"
  cd "$WORKDIR/nginx"

  require_rust

  echo "==> Setze LuaJIT-Umgebung für ./auto/configure"

  LUAJIT_PREFIX="${LUAJIT_PREFIX:-/nginx_custom/luajit}"
  export LUAJIT_LIB="$LUAJIT_PREFIX/lib"
  export LUAJIT_INC="$LUAJIT_PREFIX/include/luajit-2.1"
  export LIB_MODSECURITY=/usr/local/modsecurity

  echo "  LUAJIT_LIB = $LUAJIT_LIB"
  echo "  LUAJIT_INC = $LUAJIT_INC"
  echo "  LIB_MODSECURITY = $LIB_MODSECURITY"
  ls -R "$LUAJIT_PREFIX" || echo "WARNUNG: LuaJIT-Prefix-Verzeichnis nicht gefunden"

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
    --with-ld-opt=" -fuse-ld=lld -pie -m64 -Wl,-O1 -Wl,--gc-sections -Wl,-z,relro -Wl,-z,now -Wl,-z,noexecstack -Wl,--as-needed -Wl,--no-copy-dt-needed-entries  -Wl,-z,nodlopen -Wl,-z,pack-relative-relocs -Wl,--sort-common -Wl,-z,defs -Wl,-s" \
    --with-compat \
    --with-file-aio \
    --with-zlib=objs/lib/zlib \
    --with-openssl=objs/lib/openssl \
    --with-openssl-opt="no-shared enable-tls1_2 enable-tls1_3 enable-cmp enable-cms enable-ts enable-rfc3779 enable-sm2 enable-sm3 enable-sm4 enable-srtp enable-srp enable-psk enable-fips enable-ktls enable-ec_nistp_64_gcc_128 enable-quic enable-fips-securitychecks enable-fips-post enable-tfo enable-zlib" \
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
    --add-module=objs/lib/nginx-acme \
    --add-module=objs/lib/stream-lua-nginx-module

  # Hier könnte EXTRA_ADD_MODULES ergänzt werden, wenn gewünscht.
    #  --add-module=objs/lib/ngx_waf \
    # --add-dynamic-module=objs/lib/nginx-otel \
    # --with-http_perl_module \

  # ==========================================================
  # 🔍 LINKER-DIAGNOSE (nur Logging, kein Abbruch)
  # ==========================================================
  echo "=================================================="
  echo "==> LINKER-DIAGNOSE NACH ./auto/configure"
  echo "==> (Aus objs/Makefile extrahiert)"
  echo "--------------------------------------------------"

  if [ -f objs/Makefile ]; then
    echo "==> CC:"
    grep -E '^CC\s*=' objs/Makefile || echo "CC nicht gefunden"

    echo
    echo "==> LD:"
    grep -E '^LD\s*=' objs/Makefile || echo "LD nicht gefunden"

    echo
    echo "==> CORE LIBS:"
    grep -E '^CORE_LIBS\s*=' objs/Makefile || echo "CORE_LIBS nicht gefunden"

    echo
    echo "==> ALL LIBS:"
    grep -E '^-l| -l' objs/Makefile | head -n 20
  else
    echo "!! objs/Makefile NICHT gefunden – keine Linker-Diagnose möglich"
  fi

  echo "=================================================="
}

# ==========================================================
# Step: Nginx bauen
# ==========================================================
step_build_nginx() {
  CURRENT_STEP="bauen_nginx"
  cd "$WORKDIR/nginx"

  require_rust

  echo "==> Setze LuaJIT-Umgebung für ./auto/configure"

  LUAJIT_PREFIX="${LUAJIT_PREFIX:-/nginx_custom/luajit}"
  export LUAJIT_LIB="$LUAJIT_PREFIX/lib"
  export LUAJIT_INC="$LUAJIT_PREFIX/include/luajit-2.1"
  export LIB_MODSECURITY=/usr/local/modsecurity

  echo "  LUAJIT_LIB = $LUAJIT_LIB"
  echo "  LUAJIT_INC = $LUAJIT_INC"
  echo "  LIB_MODSECURITY = $LIB_MODSECURITY"
  ls -R "$LUAJIT_PREFIX" || echo "WARNUNG: LuaJIT-Prefix-Verzeichnis nicht gefunden"
  
  echo "==> Baue Nginx (verbose, damit Linker-Zeile sichtbar ist)"
  echo "==> Befehl: make -j$(nproc) V=1"

  # V=1 -> alle Compile- und Link-Kommandos werden ausgegeben
  # Wir loggen zusätzlich in eine Datei für spätere Analyse
  make -j"$(nproc)" V=1 2>&1 | tee "$BUILD_INFO_DIR/nginx-make-V1.log"

  echo "==> Build-Log (mit Linker-Zeile) gespeichert in: $BUILD_INFO_DIR/nginx-make-V1.log"
}


# ==========================================================
# Step: Nginx installieren
# ==========================================================
step_install_nginx() {
  CURRENT_STEP="installieren_nginx"

  require_rust

  cd "$WORKDIR/nginx"
  echo "==> Installiere Nginx"
  sudo make install
}

# ==========================================================
# Step: lua-resty-* installieren
# ==========================================================
step_install_lua_resty() {
  CURRENT_STEP="installieren_lua-resty"
  echo "==> Installiere lua-resty-*"
  cd "$WORKDIR/nginx/objs/lib/lua-resty-core"
  sudo make install LUA_LIB_DIR=/nginx_custom/nginx/lualib
  cd ../lua-resty-lrucache
  sudo make install LUA_LIB_DIR=/nginx_custom/nginx/lualib
}

# ==========================================================
# Command-Dispatcher
# ==========================================================
cmd="${1:-all}"

case "$cmd" in
  rust)
    step_rust
    ;;
  luajit)
    step_luajit
    ;;
  modsecurity)
    step_modsecurity
    ;;
  openresty-patches)
    step_openresty_patches
    ;;
  modules-deps)
    step_modules_deps
    ;;
  brotli-otel)
    step_brotli_otel
    ;;
  patches)
    step_apply_patches
    ;;
  configure)
    step_configure_nginx
    ;;
  build-nginx)
    step_build_nginx
    ;;
  install-nginx)
    step_install_nginx
    ;;
  install-lua-resty)
    step_install_lua_resty
    ;;
  write-repo-versions)
    write_repo_versions
    ;;
  all)
    step_rust
    step_luajit
    step_modsecurity
    step_openresty_patches
    step_modules_deps
    step_brotli_otel
    step_apply_patches
    step_configure_nginx
    step_build_nginx
    step_install_nginx
    step_install_lua_resty
    write_repo_versions
    ;;
  *)
    echo "Unbekannter Befehl: $cmd"
    echo "Benutzung: $0 [all|rust|luajit|modsecurity|openresty-patches|modules-deps|brotli-otel|patches|configure|build-nginx|install-nginx|install-lua-resty|write-repo-versions]"
    exit 1
    ;;
esac

echo "==> Build fertig (Command: $cmd)"
