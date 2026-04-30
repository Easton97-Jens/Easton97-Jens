# Review der `.patch`-Dateien für nginx 1.29.5

Bewertungsmaßstab: **niedrig / mittel / hoch**, Upstream-Chance in **% (Schätzung)**.

> Hinweis: Ob Punkte bereits in *aktuellem* nginx gelöst sind, ist ohne Upstream-Commit-Abgleich teils **unklar**; diese Einträge sind entsprechend markiert.

## Einzelanalyse

- **always_enable_cc_feature_tests**: Erzwingt Compiler-Feature-Tests auf allen Plattformen (`if [ 1 ]`). Löst Build-Detektion auf Sonderplattformen; kann Windows/Toolchain-Flow verfälschen. In mainline wahrscheinlich absichtlich nicht so global. Architektur-fit: gering. Risiko: Build mittel, Runtime niedrig, Security niedrig, Wartung mittel. Nutzen: Kompatibilität/Build-Debugging. Upstream 10%. **Empfehlung: nur lokal/fork**. Priorität: niedrig.
- **balancer_pool_max_retry**: Meldet gecachte Verbindungsfehler an Balancer-Notify. Verbessert Retry-Entscheidung. Ob in 1.29.5 bereits vorhanden: unklar. Fit: gut. Risiko: Runtime mittel (Retry-Logik), Security niedrig. Nutzen: Stabilität. Upstream 55%. **Empfehlung: erst überarbeiten (Tests/ABI-Makro prüfen)**. Priorität: mittel.
- **balancer_status_code**: Erlaubt Spezial-HTTP-Status aus Balancer früher zu finalisieren. Löst fehlende Fehlerdurchleitung. Fit: gut, aber Semantikänderung. Risiko: Runtime mittel. Nutzen: Kompatibilität/Fehlersteuerung. Upstream 45%. **Empfehlung: erst überarbeiten**. Priorität mittel.
- **builtin_error_page_footer**: Ersetzt Footer-Branding auf `openresty`. Projektspezifischer Branding-Hack. Risiko niedrig, Nutzen gering (Kosmetik). Upstream 0%. **Empfehlung: nur lokal/fork**. Priorität niedrig.
- **cache_manager_exit**: Lässt Cache-Manager via `ngx_worker_process_exit` statt `exit(0)` beenden. Bessere Cleanup-Pfade. Kann heute bereits integriert/anders gelöst sein: unklar. Risiko Runtime niedrig-mittel. Nutzen Stabilität/Leak-Vermeidung. Upstream 60%. **Empfehlung: übernehmen wenn nicht bereits obsolet**. Priorität mittel.
- **daemon_destroy_pool**: Destroy Pool im Elternzweig vor `exit`, ASAN/Valgrind-cleaner. Verhalten i.d.R. sicher, aber kann doppelte Freigabe bei späteren Änderungen riskieren. Upstream 35%. **Empfehlung: nur lokal/fork (Debug-Builds)**. Priorität niedrig.
- **delayed_posted_events**: Macht Event-Loop sofort pollbar, wenn delayed queue nicht leer; verarbeitet queue explizit. Löst Latenz bei delayed events. Risiko Runtime mittel (Event-Scheduling). Nutzen Performance/Latenz. Upstream 50%. **Empfehlung: erst überarbeiten + Benchmarken**. Priorität mittel.
- **hash_overflow**: Schutz gegen Overflow/Indexfehler bei Hash-Build (`size--`). Security-/Stabilitätsrelevant. Ob bereits gefixt: wahrscheinlich ja in späteren Versionen, **unklar ohne Commitabgleich**. Upstream 70%. **Empfehlung: bereits obsolet prüfen; sonst übernehmen**. Priorität hoch.
- **init_cycle_pool_release**: Speichert `init_cycle.pool` global und gibt später frei. Memory-Lifecycle-Anpassung, invasiv. Risiko Runtime mittel-hoch. Upstream 20%. **Empfehlung: nur lokal/fork oder verwerfen**. Priorität niedrig.
- **initialize_quic_transport_id_variable**: Initialisiert QUIC transport id Variable defensiv. Bugfix-Klasse, gute Fit. Upstream 75%. **Empfehlung: übernehmen falls noch nötig**. Priorität mittel-hoch.
- **intercept_error_log**: Erweiterung Logging-Subsystem (intercept). Hohe Eingriffstiefe, primär Observability-spezifisch. Upstream 25%. **Empfehlung: nur lokal/fork**. Priorität niedrig-mittel.
- **larger_max_error_str** / **win32_max_err_str**: erhöht Error-String-Limits. Nutzen Debuggability; geringes Risiko. Upstream 40%. **Empfehlung: erst überarbeiten (plattformübergreifend konsistent)**. Priorität niedrig.
- **log_escape_non_ascii**: Escaped non-ASCII in HTTP logs. Nutzen Sicherheit/Log-Robustheit. Risiko gering-mittel (Log-Kompatibilität). Upstream 65%. **Empfehlung: übernehmen**. Priorität mittel.
- **no_Werror**: Entfernt `-Werror`. Build-Pragmatik, kein Runtime-Nutzen. Upstream 5%. **Empfehlung: nur lokal/fork (CI-Hotfix)**. Priorität niedrig.
- **no_error_pages**: Deaktiviert/ändert Error-Page-Handling. Semantik-Projektpatch. Upstream 5%. **Empfehlung: nur lokal/fork**. Priorität niedrig.
- **no_pool**: Großflächige Entfernung/Bypass von Pools. Sehr invasiv, hohe Drift-Risiken. Upstream 0%. **Empfehlung: nicht übernehmen**. Priorität niedrig (nur Spezialfork).
- **pcre_conf_opt**: Fügt `--with-pcre-conf-opt` hinzu. Build-Feature, moderat sinnvoll. Upstream 35%. **Empfehlung: erst überarbeiten**. Priorität mittel.
- **privileged_agent_process*** (3 Patches + Basis): Führt privilegierten Agent-Prozess inkl. connections/thread-pool-Pfaden ein. Starker Architektur-Eingriff in Process-Model. Risiko Runtime/Security mittel-hoch. Upstream 15%. **Empfehlung: nur lokal/fork, intensiv härten**. Priorität mittel für fork, niedrig für upstream.
- **proc_exit_handler**: Exit-Handler Hook für Prozessende. Nützlich für Module/Embeddings, aber API-Oberfläche vergrößert. Upstream 30%. **Empfehlung: erst überarbeiten**. Priorität mittel.
- **proxy_host_port_vars**: Exponiert Proxy host/port als Variablen. Gute Kompatibilitäts-/Config-Hilfe. Risiko niedrig. Upstream 60%. **Empfehlung: übernehmen**. Priorität mittel.
- **proxy_ssl_verify_cb_yield**, **ssl_cert_cb_yield**, **ssl_client_hello_cb_yield**, **ssl_sess_cb_yield**, **quic_ssl_lua_yield**: Ermöglichen Yield/Async aus OpenSSL-Callbacks (Lua/OpenResty use case). Sehr spezifisch und komplex bezüglich TLS State Machine. Risiko Runtime/Security mittel-hoch. Upstream 10–20%. **Empfehlung: nur lokal/fork**. Priorität mittel im OpenResty-Fork, niedrig upstream.
- **resolver_conf_parsing**, **safe_resolver_ipv6_option**: Resolver-Parser robuster/sicherer. Gute Bugfix-Klasse; prüfen ob bereits in 1.29.5 enthalten. Upstream 70%. **Empfehlung: obsolet prüfen, sonst übernehmen**. Priorität hoch.
- **reuseport_close_unused_fds**: Schließt ungenutzte FDs bei reuseport. Stabilität/Sicherheit (FD-Leak) positiv. Risiko niedrig-mittel. Upstream 65%. **Empfehlung: übernehmen**. Priorität mittel-hoch.
- **server_header**: Ändert `Server` Header/Version-Ausgabe. Policy/Branding. Upstream 5%. **Empfehlung: nur lokal/fork**. Priorität niedrig.
- **setting_args_invalidates_uri**: `set $args` invalidiert `unparsed_uri`. Korrektheitsfix in Request-Variablenlogik. Upstream 75%. **Empfehlung: übernehmen (falls nicht obsolet)**. Priorität hoch.
- **single_process_graceful_exit**: Graceful Exit für single-process mode. Nischig, aber sauber. Upstream 45%. **Empfehlung: erst überarbeiten**. Priorität niedrig-mittel.
- **socket_cloexec**: Verbesserte CLOEXEC-Behandlung bei Sockets/Resolver. Security-/Leak-relevant, architektonisch passend. Upstream 80%. **Empfehlung: übernehmen sofern nicht schon enthalten**. Priorität hoch.
- **stream_balancer_export**: Exportiert Stream Round-Robin intern für Erweiterungen. API-Exposure für Module. Upstream 30%. **Empfehlung: nur lokal/fork**. Priorität niedrig.
- **stream_proxy_get_next_upstream_tries**, **stream_proxy_timeout_fields**: Erweitern Stream-Upstream-Steuerung (tries/timeouts Felder). Sinnvoll für Advanced Routing. Risiko mittel (Semantik). Upstream 50%. **Empfehlung: erst überarbeiten**. Priorität mittel.
- **stream_proxy_protocol_v2**: PROXYv2-Unterstützung in weiteren Pfaden. Wenn lückenhaft im Core, hoher Nutzen. Architektur-fit gut. Upstream 70%. **Empfehlung: übernehmen falls Lücke real**. Priorität hoch.
- **stream_ssl_preread_no_skip**: Verändert preread-skip-Verhalten. Kann Routing/TLS-Erkennung beeinflussen. Upstream 35%. **Empfehlung: erst überarbeiten + Regressionstests**. Priorität mittel.
- **upstream_pipelining**: HTTP Upstream Pipelining/Verhaltensänderung. Heikel bzgl. HOL-blocking/Kompatibilität. Upstream 20%. **Empfehlung: nur lokal/fork**. Priorität niedrig-mittel.
- **upstream_timeout_fields**: Zusätzliche Timeout-Felder im Upstream-State. Gut für Observability/Steuerung, moderate Eingriffe. Upstream 45%. **Empfehlung: erst überarbeiten**. Priorität mittel.

## Kompakt-Tabelle

| Dateiname | Kurzbeschreibung | Kategorie | Nutzen | Risiko | Wartungsaufwand | Upstream-Chance | Empfehlung | Priorität |
|---|---|---|---|---|---|---:|---|---|
| nginx-1.29.5-always_enable_cc_feature_tests.patch | Feature-Tests immer aktiv | Build-Hack | mittel | mittel | mittel | 10% | nur lokal/fork | niedrig |
| nginx-1.29.5-balancer_pool_max_retry.patch | Notify bei cached conn error | Bugfix/Retry | mittel | mittel | mittel | 55% | erst überarbeiten | mittel |
| nginx-1.29.5-balancer_status_code.patch | Spezialstatus aus Balancer | Bugfix/API | mittel | mittel | mittel | 45% | erst überarbeiten | mittel |
| nginx-1.29.5-builtin_error_page_footer.patch | Footer Branding | Projektspezifisch | niedrig | niedrig | niedrig | 0% | nur lokal/fork | niedrig |
| nginx-1.29.5-cache_manager_exit.patch | graceful cache manager exit | Stabilitätsfix | mittel | niedrig | niedrig | 60% | übernehmen* | mittel |
| nginx-1.29.5-daemon_destroy_pool.patch | Pool destroy vor exit | Debug/Leak | niedrig-mittel | niedrig-mittel | mittel | 35% | nur lokal/fork | niedrig |
| nginx-1.29.5-delayed_posted_events.patch | delayed queue sofort verarbeiten | Performance/Latenz | mittel | mittel | mittel | 50% | erst überarbeiten | mittel |
| nginx-1.29.5-hash_overflow.patch | Hash Overflow Schutz | Security/Bugfix | hoch | niedrig | niedrig | 70% | obsolet? sonst übernehmen | hoch |
| nginx-1.29.5-init_cycle_pool_release.patch | init pool lifecycle ändern | Architekturhack | niedrig | hoch | hoch | 20% | nicht übernehmen/ lokal | niedrig |
| nginx-1.29.5-initialize_quic_transport_id_variable.patch | QUIC Variable init | Bugfix | mittel | niedrig | niedrig | 75% | übernehmen* | mittel-hoch |
| nginx-1.29.5-intercept_error_log.patch | Error-Log Interception | Observability | mittel | mittel | hoch | 25% | nur lokal/fork | niedrig-mittel |
| nginx-1.29.5-larger_max_error_str.patch | Größere Fehlertexte | Debugging | niedrig-mittel | niedrig | niedrig | 40% | erst überarbeiten | niedrig |
| nginx-1.29.5-log_escape_non_ascii.patch | non-ASCII log escaping | Security/Compat | mittel | niedrig-mittel | niedrig | 65% | übernehmen | mittel |
| nginx-1.29.5-no_Werror.patch | Werror entfernen | Build-Hack | niedrig | niedrig | niedrig | 5% | nur lokal/fork | niedrig |
| nginx-1.29.5-no_error_pages.patch | Error pages deaktivieren/anpassen | Projektspezifisch | niedrig-mittel | mittel | mittel | 5% | nur lokal/fork | niedrig |
| nginx-1.29.5-no_pool.patch | Pool-System umgehen | Architekturhack | projektspez. | hoch | sehr hoch | 0% | nicht übernehmen | niedrig |
| nginx-1.29.5-pcre_conf_opt.patch | pcre conf opt Buildflag | Build/Feature | mittel | niedrig | mittel | 35% | erst überarbeiten | mittel |
| nginx-1.29.5-privileged_agent_process.patch | privileged agent Prozess | Architektur/Process | mittel | hoch | hoch | 15% | nur lokal/fork | mittel |
| nginx-1.29.5-privileged_agent_process_connections.patch | agent + connections handling | Architektur/Process | mittel | hoch | hoch | 15% | nur lokal/fork | mittel |
| nginx-1.29.5-privileged_agent_process_thread_pool.patch | agent + thread pool | Architektur/Process | mittel | hoch | hoch | 15% | nur lokal/fork | mittel |
| nginx-1.29.5-proc_exit_handler.patch | Prozess-Exit Hook | Extensibility | mittel | mittel | mittel | 30% | erst überarbeiten | mittel |
| nginx-1.29.5-proxy_host_port_vars.patch | proxy host/port Variablen | Kompatibilität | mittel | niedrig | niedrig | 60% | übernehmen | mittel |
| nginx-1.29.5-proxy_ssl_verify_cb_yield.patch | Yield in verify callback | TLS/Lua Spezial | mittel | hoch | hoch | 15% | nur lokal/fork | mittel |
| nginx-1.29.5-quic_ssl_lua_yield.patch | Yield im QUIC/TLS Kontext | TLS/Lua Spezial | mittel | hoch | hoch | 10% | nur lokal/fork | mittel |
| nginx-1.29.5-resolver_conf_parsing.patch | Resolver parsing robuster | Bugfix/Safety | hoch | niedrig-mittel | niedrig | 70% | obsolet? sonst übernehmen | hoch |
| nginx-1.29.5-reuseport_close_unused_fds.patch | ungenutzte FDs schließen | Stabilität/Security | mittel-hoch | niedrig-mittel | niedrig | 65% | übernehmen | mittel-hoch |
| nginx-1.29.5-safe_resolver_ipv6_option.patch | sichere ipv6 resolver option | Bugfix/Safety | hoch | niedrig | niedrig | 70% | obsolet? sonst übernehmen | hoch |
| nginx-1.29.5-server_header.patch | Server Header ändern | Branding/Policy | niedrig | niedrig | niedrig | 5% | nur lokal/fork | niedrig |
| nginx-1.29.5-setting_args_invalidates_uri.patch | `$args` invalidiert URI korrekt | Bugfix | hoch | niedrig | niedrig | 75% | übernehmen* | hoch |
| nginx-1.29.5-single_process_graceful_exit.patch | graceful single-process exit | Stabilitätsfix | mittel | mittel | mittel | 45% | erst überarbeiten | niedrig-mittel |
| nginx-1.29.5-socket_cloexec.patch | CLOEXEC bei sockets | Security/Bugfix | hoch | niedrig | niedrig | 80% | übernehmen* | hoch |
| nginx-1.29.5-ssl_cert_cb_yield.patch | Yield cert callback | TLS/Lua Spezial | mittel | hoch | hoch | 20% | nur lokal/fork | mittel |
| nginx-1.29.5-ssl_client_hello_cb_yield.patch | Yield client hello callback | TLS/Lua Spezial | mittel | hoch | hoch | 20% | nur lokal/fork | mittel |
| nginx-1.29.5-ssl_sess_cb_yield.patch | Yield session callback | TLS/Lua Spezial | mittel | hoch | hoch | 20% | nur lokal/fork | mittel |
| nginx-1.29.5-stream_balancer_export.patch | Stream balancer internals export | Extensibility | niedrig-mittel | mittel | mittel-hoch | 30% | nur lokal/fork | niedrig |
| nginx-1.29.5-stream_proxy_get_next_upstream_tries.patch | tries in stream upstream | Feature/Bugfix | mittel | mittel | mittel | 50% | erst überarbeiten | mittel |
| nginx-1.29.5-stream_proxy_protocol_v2.patch | PROXY protocol v2 Ausbau | Feature/Compat | hoch | mittel | mittel | 70% | übernehmen* | hoch |
| nginx-1.29.5-stream_proxy_timeout_fields.patch | stream timeout fields | Observability/Feature | mittel | mittel | mittel | 50% | erst überarbeiten | mittel |
| nginx-1.29.5-stream_ssl_preread_no_skip.patch | ssl preread skip ändern | Routing/TLS | mittel | mittel | mittel | 35% | erst überarbeiten | mittel |
| nginx-1.29.5-upstream_pipelining.patch | upstream pipelining Verhalten | Performance/Feature | mittel | hoch | hoch | 20% | nur lokal/fork | niedrig-mittel |
| nginx-1.29.5-upstream_timeout_fields.patch | zusätzliche upstream timeouts | Observability/Feature | mittel | mittel | mittel | 45% | erst überarbeiten | mittel |
| nginx-1.29.5-win32_max_err_str.patch | Win32 Fehlertextgröße hoch | Debugging | niedrig-mittel | niedrig | niedrig | 40% | erst überarbeiten | niedrig |


overnehmen* = nur nach Abgleich mit nginx-mainline Changelog/Commits, damit keine Doppel-Fixes entstehen.

## Fehlende Informationen / was zusätzlich prüfen

1. **Commit-Abgleich gegen nginx hg/git mainline** (1.29.5 und HEAD):
   - ob einzelne Fixes bereits enthalten sind (besonders: `hash_overflow`, Resolver-, CLOEXEC-, QUIC-Init-, `$args`-Fix).
2. **Patch-Herkunft**:
   - viele Patches sehen nach OpenResty/Downstream aus; Ursprungsversion und Zielversion dokumentieren.
3. **Konfliktanalyse mit Drittmodulen**:
   - insbesondere Lua/SSL-Yield und privileged-agent Patches.
4. **Sicherheitsreview**:
   - TLS callback-yield Änderungen durch Threat-Model und fuzzing absichern.

## Notwendige Tests (pro Patchklasse)

- **Build/Toolchain**: GCC/Clang, Linux + (falls relevant) Win32 CI matrix.
- **HTTP/Stream Regression**: bestehende nginx test suite + negative tests für upstream failover.
- **TLS/QUIC**: handshake regression, resumption, OCSP, client_hello paths, QUIC interop tests.
- **Resolver**: malformed `/etc/resolv.conf`, ipv6=off/on edge cases.
- **FD/Process**: graceful reload, worker respawn, reuseport, leak checks (`asan`, `valgrind`, `lsof`).
- **Performance**: wrk/h2load benchmarks für event-loop/upstream pipelining Änderungen.
