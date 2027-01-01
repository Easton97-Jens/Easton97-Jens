#!/usr/bin/env bash
# Local CI smoke test only: starts an isolated NGINX on loopback, then stops it.
# No production configuration or external WAF agent is changed.
set -Eeuo pipefail
PREFIX="${PREFIX:-/opt/nginx}"
NGINX_BIN="${NGINX_BIN:-$PREFIX/sbin/nginx}"
OPENSSL_PREFIX="${OPENSSL_PREFIX:-$PREFIX/openssl}"
CI_DIR="${CI_DIR:-${WORKDIR:-$PWD/.build/nginx}/ci}"
ENABLE_HTTP_LUA="${ENABLE_HTTP_LUA:-1}"
ENABLE_OPENAPPSEC="${ENABLE_OPENAPPSEC:-1}"
ENABLE_MODSECURITY="${ENABLE_MODSECURITY:-1}"
mkdir -p "$CI_DIR"
runtime="$(mktemp -d "$CI_DIR/runtime.XXXXXX")"
nginx_pid=""
cleanup() {
  if [[ -n "$nginx_pid" ]]; then
    kill -QUIT "$nginx_pid" 2>/dev/null || true
    wait "$nginx_pid" 2>/dev/null || true
  fi
  rm -f "$runtime/key.pem" "$runtime/untrusted-key.pem"
}
trap cleanup EXIT
[[ -z "${OPENSSL_CONF:-}" && -z "${OPENSSL_MODULES:-}" && -z "${LD_LIBRARY_PATH:-}" ]] ||
  { echo "Remove process-wide OpenSSL/library overrides before testing" >&2; exit 1; }
read -r http_port tls_port < <(python3 - <<'PY'
import socket
with socket.socket() as first, socket.socket() as second:
    first.bind(("127.0.0.1", 0))
    second.bind(("127.0.0.1", 0))
    print(first.getsockname()[1], second.getsockname()[1])
PY
)
"$OPENSSL_PREFIX/bin/openssl" req -new -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 \
  -sha256 -noenc -days 1 -subj /CN=localhost -addext subjectAltName=DNS:localhost \
  -keyout "$runtime/key.pem" -out "$runtime/cert.pem" > "$runtime/cert.log" 2>&1
mkdir -p "$runtime/tmp"
cat > "$runtime/nginx.conf" <<EOF
daemon off;
master_process off;
pid $runtime/nginx.pid;
error_log $runtime/error.log notice;
events { worker_connections 64; }
http {
  access_log $runtime/access.log;
  client_body_temp_path $runtime/tmp/client;
  proxy_temp_path $runtime/tmp/proxy;
  fastcgi_temp_path $runtime/tmp/fastcgi;
  scgi_temp_path $runtime/tmp/scgi;
  uwsgi_temp_path $runtime/tmp/uwsgi;
EOF
if [[ "$ENABLE_HTTP_LUA" == 1 ]]; then
  cat >> "$runtime/nginx.conf" <<EOF
  lua_package_path "$PREFIX/lualib/?.lua;$PREFIX/lualib/?/init.lua;;";
  lua_package_cpath "$PREFIX/lualib/?.so;;";
EOF
fi
cat >> "$runtime/nginx.conf" <<EOF
  server {
    listen 127.0.0.1:$http_port;
    listen 127.0.0.1:$tls_port ssl;
    server_name localhost;
    ssl_certificate $runtime/cert.pem;
    ssl_certificate_key $runtime/key.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-ECDSA-AES256-GCM-SHA384;
    ssl_conf_command Ciphersuites TLS_AES_128_GCM_SHA256:TLS_AES_256_GCM_SHA384;
    ssl_ecdh_curve prime256v1:secp384r1;
    location = / { return 200 "native-nginx-ok\n"; }
    location = /stub_status { stub_status; }
EOF
if [[ "$ENABLE_HTTP_LUA" == 1 ]]; then
  cat >> "$runtime/nginx.conf" <<'EOF'
    location = /lua {
      content_by_lua_block {
        local json = require "cjson"
        local cache = require "resty.lrucache"
        assert(cache.new(4))
        local version = require "resty.openssl.version"
        local digest = assert(require("resty.openssl.digest").new("sha256"))
        local hex = require("resty.string").to_hex
        assert(hex(assert(digest:final("abc"))) ==
               "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
        local key_file = assert(io.open(ngx.config.prefix() .. "key.pem", "rb"))
        local pem = key_file:read("*a")
        key_file:close()
        assert(require("resty.openssl.pkey").new(pem))
        ngx.say(json.encode({ok = true, openssl = version.version_text}))
      }
    }
EOF
fi
printf '  }\n}\n' >> "$runtime/nginx.conf"
# NGINX initializes logging before reading error_log from the configuration.
# Keep bootstrap diagnostics visible without opening the installation's log.
"$NGINX_BIN" -e stderr -t -p "$runtime/" -c "$runtime/nginx.conf"
if [[ "$ENABLE_OPENAPPSEC" == 1 ]]; then
  # Load/ABI check only. Agent behavior and WAF policy belong to separate setup.
  { printf 'load_module %s/modules/libngx_module.so;\n' "$PREFIX"; cat "$runtime/nginx.conf"; } > "$runtime/attachment.conf"
  "$NGINX_BIN" -e stderr -t -p "$runtime/" -c "$runtime/attachment.conf"
fi
"$NGINX_BIN" -e stderr -p "$runtime/" -c "$runtime/nginx.conf" > "$runtime/process.log" 2>&1 &
nginx_pid=$!
ready=0
for ((attempt = 0; attempt < 30; attempt++)); do
  if curl --silent --show-error --fail --max-time 1 "http://127.0.0.1:$http_port/" > "$runtime/http.txt" 2>/dev/null; then
    ready=1; break
  fi
  kill -0 "$nginx_pid"
  sleep 0.2
done
[[ "$ready" == 1 && "$(cat "$runtime/http.txt")" == native-nginx-ok ]]
curl --fail --silent --show-error --max-time 5 "http://127.0.0.1:$http_port/stub_status" > "$runtime/status.txt"
grep -q 'Active connections:' "$runtime/status.txt"
if [[ "$ENABLE_HTTP_LUA" == 1 ]]; then
  private_openssl_version="$("$OPENSSL_PREFIX/bin/openssl" version | awk '{print $1, $2}')"
  curl --fail --silent --show-error --max-time 5 "http://127.0.0.1:$http_port/lua" |
    python3 -c 'import json,sys; data=json.load(sys.stdin); assert data["ok"] is True; assert " ".join(data["openssl"].split()[:2]) == sys.argv[1]' "$private_openssl_version"
fi
for protocol in 1.2 1.3; do
  curl --fail --silent --show-error --max-time 10 --cacert "$runtime/cert.pem" \
    "--tlsv$protocol" --tls-max "$protocol" --resolve "localhost:$tls_port:127.0.0.1" \
    "https://localhost:$tls_port/" > "$runtime/tls-$protocol.txt"
  [[ "$(cat "$runtime/tls-$protocol.txt")" == native-nginx-ok ]]
done
if [[ "$ENABLE_MODSECURITY" == 1 ]]; then
  private_curl="$PREFIX/curl/bin/curl"
  [[ -x "$private_curl" ]] || { echo "Private ModSecurity curl is missing" >&2; exit 1; }
  for protocol in 1.2 1.3; do
    "$private_curl" --fail --silent --show-error --noproxy '*' --max-time 10 \
      --cacert "$runtime/cert.pem" "--tlsv$protocol" --tls-max "$protocol" \
      --resolve "localhost:$tls_port:127.0.0.1" "https://localhost:$tls_port/" \
      > "$runtime/private-curl-tls-$protocol.txt"
    [[ "$(cat "$runtime/private-curl-tls-$protocol.txt")" == native-nginx-ok ]]
  done
  "$OPENSSL_PREFIX/bin/openssl" req -new -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 \
    -sha256 -noenc -days 1 -subj /CN=untrusted-ca \
    -keyout "$runtime/untrusted-key.pem" -out "$runtime/untrusted-ca.pem" \
    > "$runtime/untrusted-ca.log" 2>&1
  curl_status=0
  "$private_curl" --fail --silent --show-error --noproxy '*' --max-time 10 \
    --cacert "$runtime/untrusted-ca.pem" --resolve "localhost:$tls_port:127.0.0.1" \
    "https://localhost:$tls_port/" > "$runtime/private-curl-untrusted.log" 2>&1 || curl_status=$?
  # curl exit 60 proves certificate verification failed; a connection error
  # or another unrelated failure must not satisfy this negative test.
  [[ "$curl_status" == 60 ]] || { echo "Private curl did not reject the untrusted CA correctly ($curl_status)" >&2; exit 1; }
  printf 'PASS: private curl TLS 1.2/TLS 1.3 and untrusted-CA rejection\n' |
    tee "$CI_DIR/private-curl-runtime-summary.txt"
fi
printf 'PASS: HTTP, stub_status, selected Lua/attachment checks, TLS 1.2 and TLS 1.3\n' |
  tee "$CI_DIR/runtime-summary.txt"
