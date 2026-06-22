# Nginx/OpenResty Patch Check Report

## NGINX dependency

- NGINX repo: `https://github.com/nginx/nginx.git`
- NGINX commit: `2fd01ed47a1fd2965754c83f53b33a789d0e07f1`
- NGINX ref/from: `tag:release-1.31.2`
- erkannte NGINX_VERSION: `1.31.2`
- Quelle: `.deps/deps.lock`
- Version source: `https://raw.githubusercontent.com/nginx/nginx/2fd01ed47a1fd2965754c83f53b33a789d0e07f1/src/core/nginx.h`

## Warnings

- deps/nginx-patches.conf is canonical; .deps/nginx-patches.conf is kept in sync for existing build workflows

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
| OK | `balancer_pool_max_retry` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `balancer_status_code` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `cache_manager_exit` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `daemon_destroy_pool` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `delayed_posted_events` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `hash_overflow` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `http2_subreq_error_wakeup` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `init_cycle_pool_release` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `initialize_quic_transport_id_variable` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `intercept_error_log` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `log_escape_non_ascii` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `pcre_conf_opt` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `proc_exit_handler` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `proxy_host_port_vars` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `proxy_ssl_verify_cb_yield` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `quic_ssl_lua_yield` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `resolver_conf_parsing` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `resolver_hosts` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `reuseport_close_unused_fds` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `safe_resolver_ipv6_option` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `single_process_graceful_exit` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `socket_cloexec` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `ssl_cert_cb_yield` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `ssl_client_hello_cb_yield` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `ssl_sess_cb_yield` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `stream_balancer_export` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `stream_proxy_get_next_upstream_tries` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `stream_proxy_protocol_v2` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `stream_proxy_timeout_fields` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `stream_ssl_preread_no_skip` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `upstream_pipelining` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `upstream_ssl_session_cleanup` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `upstream_timeout_fields` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| OK | `win32_max_err_str` | Security / CVE | CVE-2026-9256 | https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.2?ref=master | CVE-2026-9256 |
| Optional | `always_enable_cc_feature_tests` | Optional / Disabled | CVE-2026-9256 | disabled in config line 41 | Optional deaktivierte Patches: |
| Optional | `builtin_error_page_footer` | Optional / Disabled | CVE-2026-9256 | disabled in config line 42 | Optional deaktivierte Patches: |
| Optional | `larger_max_error_str` | Optional / Disabled | CVE-2026-9256 | disabled in config line 43 | Optional deaktivierte Patches: |
| Optional | `no_error_pages` | Optional / Disabled | CVE-2026-9256 | disabled in config line 44 | Optional deaktivierte Patches: |
| Optional | `no_pool` | Optional / Disabled | CVE-2026-9256 | disabled in config line 45 | Optional deaktivierte Patches: |
| Optional | `no_Werror` | Optional / Disabled | CVE-2026-9256 | disabled in config line 46 | Optional deaktivierte Patches: |
| Optional | `privileged_agent_process` | Optional / Disabled | CVE-2026-9256 | disabled in config line 47 | Optional deaktivierte Patches: |
| Optional | `privileged_agent_process_connections` | Optional / Disabled | CVE-2026-9256 | disabled in config line 48 | Optional deaktivierte Patches: |
| Optional | `privileged_agent_process_thread_pool` | Optional / Disabled | CVE-2026-9256 | disabled in config line 49 | Optional deaktivierte Patches: |
| Optional | `server_header` | Optional / Disabled | CVE-2026-9256 | disabled in config line 50 | Optional deaktivierte Patches: |
| Optional | `setting_args_invalidates_uri` | Optional / Disabled | CVE-2026-9256 | disabled in config line 51 | Optional deaktivierte Patches: |
