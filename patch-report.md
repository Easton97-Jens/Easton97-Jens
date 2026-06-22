# Nginx/OpenResty Patch Check Report

## NGINX dependency

- NGINX repo: `https://github.com/nginx/nginx.git`
- NGINX commit: `release-1.31.2`
- NGINX ref/from: `release-1.31.2`
- erkannte NGINX_VERSION: `1.31.2`
- Quelle: `deps.conf`
- Version source: `https://raw.githubusercontent.com/nginx/nginx/release-1.31.2/src/core/nginx.h`

## Summary

- active patches: `34`
- optional/disabled patches: `11`
- CVE patches: `45`
- missing patches: `0`
- unknown categories: `0`
- duplicate entries: `0`

## Patch overview

| Status | Patchname | Kategorie | CVE-ID | Quelle / Fundort | Kommentar |
| --- | --- | --- | --- | --- | --- |
| OK | `balancer_pool_max_retry` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `balancer_status_code` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `cache_manager_exit` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `daemon_destroy_pool` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `delayed_posted_events` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `hash_overflow` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `http2_subreq_error_wakeup` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `init_cycle_pool_release` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `initialize_quic_transport_id_variable` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `intercept_error_log` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `log_escape_non_ascii` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `pcre_conf_opt` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `proc_exit_handler` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `proxy_host_port_vars` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `proxy_ssl_verify_cb_yield` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `quic_ssl_lua_yield` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `resolver_conf_parsing` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `resolver_hosts` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `reuseport_close_unused_fds` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `safe_resolver_ipv6_option` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `single_process_graceful_exit` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `socket_cloexec` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `ssl_cert_cb_yield` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `ssl_client_hello_cb_yield` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `ssl_sess_cb_yield` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `stream_balancer_export` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `stream_proxy_get_next_upstream_tries` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `stream_proxy_protocol_v2` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `stream_proxy_timeout_fields` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `stream_ssl_preread_no_skip` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `upstream_pipelining` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `upstream_ssl_session_cleanup` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `upstream_timeout_fields` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| OK | `win32_max_err_str` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| Disabled | `always_enable_cc_feature_tests` | Optional / Disabled | CVE-2026-9256 | deps/nginx-patches.conf:5 | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| Disabled | `builtin_error_page_footer` | Optional / Disabled | CVE-2026-9256 | deps/nginx-patches.conf:8 | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| Disabled | `larger_max_error_str` | Optional / Disabled | CVE-2026-9256 | deps/nginx-patches.conf:17 | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| Disabled | `no_Werror` | Optional / Disabled | CVE-2026-9256 | deps/nginx-patches.conf:40 | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| Disabled | `no_error_pages` | Optional / Disabled | CVE-2026-9256 | deps/nginx-patches.conf:41 | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| Optional | `no_pool` | Optional / Disabled | CVE-2026-9256 | deps/nginx-patches.conf:51 | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256; Optional deaktivierte Patches: |
| Disabled | `privileged_agent_process` | Optional / Disabled | CVE-2026-9256 | deps/nginx-patches.conf:42 | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| Disabled | `privileged_agent_process_connections` | Optional / Disabled | CVE-2026-9256 | deps/nginx-patches.conf:43 | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| Disabled | `privileged_agent_process_thread_pool` | Optional / Disabled | CVE-2026-9256 | deps/nginx-patches.conf:20 | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256 |
| Optional | `server_header` | Optional / Disabled | CVE-2026-9256 | deps/nginx-patches.conf:50 | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256; Optional deaktivierte Patches: |
| Optional | `setting_args_invalidates_uri` | Optional / Disabled | CVE-2026-9256 | deps/nginx-patches.conf:49 | patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+; CVE-2026-9256; Optional deaktivierte Patches: |
