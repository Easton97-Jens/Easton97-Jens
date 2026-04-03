# Rekursive Analyse aller `.patch`-Dateien (nginx/OpenResty)

## A) Gesamtübersicht

- **Anzahl `.patch`-Dateien:** **42** (alle unter `nginx-patch/`).

### Die 10 wichtigsten Patches (Praxis-Priorität)
1. `nginx-1.29.5-no_pool.patch`
2. `nginx-1.29.5-socket_cloexec.patch`
3. `nginx-1.29.5-stream_proxy_protocol_v2.patch`
4. `nginx-1.29.5-upstream_pipelining.patch`
5. `nginx-1.29.5-hash_overflow.patch`
6. `nginx-1.29.5-delayed_posted_events.patch`
7. `nginx-1.29.5-proxy_ssl_verify_cb_yield.patch`
8. `nginx-1.29.5-ssl_cert_cb_yield.patch`
9. `nginx-1.29.5-ssl_client_hello_cb_yield.patch`
10. `nginx-1.29.5-ssl_sess_cb_yield.patch`

### Die 10 riskantesten Patches (Regressions-/Upgrade-Risiko)
1. `nginx-1.29.5-no_pool.patch`
2. `nginx-1.29.5-stream_proxy_protocol_v2.patch`
3. `nginx-1.29.5-privileged_agent_process.patch`
4. `nginx-1.29.5-delayed_posted_events.patch`
5. `nginx-1.29.5-proxy_ssl_verify_cb_yield.patch`
6. `nginx-1.29.5-quic_ssl_lua_yield.patch`
7. `nginx-1.29.5-ssl_cert_cb_yield.patch`
8. `nginx-1.29.5-ssl_client_hello_cb_yield.patch`
9. `nginx-1.29.5-ssl_sess_cb_yield.patch`
10. `nginx-1.29.5-socket_cloexec.patch`

### Eher allgemeine nginx-Bugfixes
- `hash_overflow`, `upstream_pipelining`, `setting_args_invalidates_uri`, `single_process_graceful_exit`, `safe_resolver_ipv6_option`, `reuseport_close_unused_fds`, `cache_manager_exit`, `initialize_quic_transport_id_variable`.

### Eher OpenResty-/Lua-/Spezialpatches
- TLS/async callback/yield: `ssl_*_yield`, `proxy_ssl_verify_cb_yield`, `quic_ssl_lua_yield`.
- Erweiterbarkeit/API: `stream_balancer_export`, `stream_proxy_get_next_upstream_tries`, `intercept_error_log`, `proc_exit_handler`.
- Spezialarchitektur: `privileged_agent_process*`, `no_pool`, `stream_proxy_protocol_v2`.

### Wahrscheinlich besonders versionskritisch (Upgrade-Risiko)
- `no_pool`, `delayed_posted_events`, `stream_proxy_protocol_v2`, `privileged_agent_process*`, `socket_cloexec`, `upstream_timeout_fields`, `stream_proxy_timeout_fields`, SSL/QUIC-yield-Familie.

---

## B) Übersichtstabelle

| Dateiname | Typ | Praktische Bedeutung | Risiko | Eignung für höhere Versionen | Kurzfazit |
|---|---|---|---|---|---|
| nginx-1.29.5-always_enable_cc_feature_tests.patch | Build | EHER OPTIONAL | niedrig | wahrscheinlich problemlos portierbar | Build-Detektion erzwingen |
| nginx-1.29.5-balancer_pool_max_retry.patch | Bugfix/Verhalten | STARK EMPFOHLEN | mittel | mit Anpassungen portierbar | sauberere Retry-Signale |
| nginx-1.29.5-balancer_status_code.patch | Feature/Verhalten | NUR BEI BESTIMMTEN SETUPS WICHTIG | mittel | mit Anpassungen portierbar | Balancer darf finalen Status setzen |
| nginx-1.29.5-builtin_error_page_footer.patch | Branding | EHER OPTIONAL | niedrig | wahrscheinlich problemlos portierbar | nur Footer-Text |
| nginx-1.29.5-cache_manager_exit.patch | Bugfix | STARK EMPFOHLEN | niedrig | wahrscheinlich bereits upstream gelöst | sauberer Exit |
| nginx-1.29.5-daemon_destroy_pool.patch | Stabilität | EHER OPTIONAL | niedrig | unsicher / manuell prüfen | Cleanup-/Leak-Fokus |
| nginx-1.29.5-delayed_posted_events.patch | Sonderpatch/Event-Loop | RISIKOREICHER SONDERPATCH | hoch | unsicher / manuell prüfen | Event-Reihenfolge wird verändert |
| nginx-1.29.5-hash_overflow.patch | Sicherheitsfix | UNVERZICHTBAR | niedrig-mittel | wahrscheinlich bereits upstream gelöst | Overflow-Schutz |
| nginx-1.29.5-init_cycle_pool_release.patch | Stabilität/Speicher | STARK EMPFOHLEN | mittel | mit Anpassungen portierbar | Lifecycle-Fix für init pool |
| nginx-1.29.5-initialize_quic_transport_id_variable.patch | Bugfix | STARK EMPFOHLEN | niedrig | wahrscheinlich bereits upstream gelöst | uninitialisierte Variable vermeiden |
| nginx-1.29.5-intercept_error_log.patch | Feature/API | NUR BEI BESTIMMTEN SETUPS WICHTIG | mittel | mit Anpassungen portierbar | Log-Intercept-Hook |
| nginx-1.29.5-larger_max_error_str.patch | Logging | EHER OPTIONAL | niedrig | wahrscheinlich problemlos portierbar | längere Fehlerzeilen |
| nginx-1.29.5-log_escape_non_ascii.patch | Logging/Verhalten | STARK EMPFOHLEN | mittel | mit Anpassungen portierbar | robustere Log-Ausgabe |
| nginx-1.29.5-no_Werror.patch | Build | EHER OPTIONAL | niedrig | wahrscheinlich problemlos portierbar | toleranter Build |
| nginx-1.29.5-no_error_pages.patch | Feature/Verhalten | NUR BEI BESTIMMTEN SETUPS WICHTIG | mittel | mit Anpassungen portierbar | explizit keine error_page |
| nginx-1.29.5-no_pool.patch | Sonderpatch/Speicher | RISIKOREICHER SONDERPATCH | hoch | wahrscheinlich inkompatibel mit neueren Versionen | tiefer Eingriff in Allocator |
| nginx-1.29.5-pcre_conf_opt.patch | Build | EHER OPTIONAL | niedrig | wahrscheinlich problemlos portierbar | zusätzliche configure-Option |
| nginx-1.29.5-privileged_agent_process.patch | Feature/Prozess | RISIKOREICHER SONDERPATCH | hoch | unsicher / manuell prüfen | neuer privilegierter Prozess |
| nginx-1.29.5-privileged_agent_process_connections.patch | Feature/Prozess | NUR BEI BESTIMMTEN SETUPS WICHTIG | mittel | mit Anpassungen portierbar | ergänzt privileged-agent |
| nginx-1.29.5-privileged_agent_process_thread_pool.patch | Bugfix/Prozess | NUR BEI BESTIMMTEN SETUPS WICHTIG | mittel | mit Anpassungen portierbar | ergänzt privileged-agent |
| nginx-1.29.5-proc_exit_handler.patch | API/Erweiterbarkeit | NUR BEI BESTIMMTEN SETUPS WICHTIG | mittel | mit Anpassungen portierbar | Exit-Hook für Module |
| nginx-1.29.5-proxy_host_port_vars.patch | Verhalten | STARK EMPFOHLEN | mittel | mit Anpassungen portierbar | Proxy-Variablen dynamischer |
| nginx-1.29.5-proxy_ssl_verify_cb_yield.patch | TLS/SSL | NUR BEI BESTIMMTEN SETUPS WICHTIG | hoch | unsicher / manuell prüfen | async verify callback |
| nginx-1.29.5-quic_ssl_lua_yield.patch | QUIC/TLS | NUR BEI BESTIMMTEN SETUPS WICHTIG | hoch | unsicher / manuell prüfen | async QUIC handshake paths |
| nginx-1.29.5-resolver_conf_parsing.patch | DNS/Resolver | STARK EMPFOHLEN | mittel | mit Anpassungen portierbar | resolver local= parsing |
| nginx-1.29.5-reuseport_close_unused_fds.patch | Stabilität/Netzwerk | STARK EMPFOHLEN | mittel | wahrscheinlich bereits upstream gelöst | ungenutzte FDs schließen |
| nginx-1.29.5-safe_resolver_ipv6_option.patch | DNS/Bugfix | STARK EMPFOHLEN | niedrig | wahrscheinlich bereits upstream gelöst | `ipv6=off` robust |
| nginx-1.29.5-server_header.patch | Branding | EHER OPTIONAL | niedrig | wahrscheinlich problemlos portierbar | Server-Header openresty |
| nginx-1.29.5-setting_args_invalidates_uri.patch | Bugfix | UNVERZICHTBAR | niedrig-mittel | wahrscheinlich bereits upstream gelöst | Konsistenz bei `$args` |
| nginx-1.29.5-single_process_graceful_exit.patch | Bugfix/Prozess | STARK EMPFOHLEN | mittel | wahrscheinlich bereits upstream gelöst | graceful in single mode |
| nginx-1.29.5-socket_cloexec.patch | Sicherheitsfix/Stabilität | UNVERZICHTBAR | hoch | mit Anpassungen portierbar | FD-Leak-Schutz über exec |
| nginx-1.29.5-ssl_cert_cb_yield.patch | TLS/SSL | NUR BEI BESTIMMTEN SETUPS WICHTIG | hoch | unsicher / manuell prüfen | async cert callback |
| nginx-1.29.5-ssl_client_hello_cb_yield.patch | TLS/SSL | NUR BEI BESTIMMTEN SETUPS WICHTIG | hoch | unsicher / manuell prüfen | async client-hello callback |
| nginx-1.29.5-ssl_sess_cb_yield.patch | TLS/SSL | NUR BEI BESTIMMTEN SETUPS WICHTIG | hoch | unsicher / manuell prüfen | async session callback |
| nginx-1.29.5-stream_balancer_export.patch | API/Erweiterbarkeit | NUR BEI BESTIMMTEN SETUPS WICHTIG | mittel | mit Anpassungen portierbar | Funktionen exportiert |
| nginx-1.29.5-stream_proxy_get_next_upstream_tries.patch | API/Erweiterbarkeit | EHER OPTIONAL | niedrig | wahrscheinlich problemlos portierbar | Getter für tries |
| nginx-1.29.5-stream_proxy_protocol_v2.patch | Feature/Netzwerk | RISIKOREICHER SONDERPATCH | hoch | unsicher / manuell prüfen | großer PROXYv2-Block |
| nginx-1.29.5-stream_proxy_timeout_fields.patch | Verhalten/Timeout | STARK EMPFOHLEN | mittel | mit Anpassungen portierbar | Timeout-Werte im Kontext |
| nginx-1.29.5-stream_ssl_preread_no_skip.patch | Bugfix/Stream | STARK EMPFOHLEN | mittel | wahrscheinlich bereits upstream gelöst | korrektes preread-Verhalten |
| nginx-1.29.5-upstream_pipelining.patch | Bugfix | UNVERZICHTBAR | mittel | wahrscheinlich bereits upstream gelöst | verhindert zu frühes Sende-Ende |
| nginx-1.29.5-upstream_timeout_fields.patch | Verhalten/Timeout | STARK EMPFOHLEN | mittel | mit Anpassungen portierbar | request-lokale Timeouts |
| nginx-1.29.5-win32_max_err_str.patch | Logging/Windows | EHER OPTIONAL | niedrig | wahrscheinlich problemlos portierbar | längere Win-Error-Zeilen |

---

## C) Detailanalyse pro Datei

### nginx-1.29.5-always_enable_cc_feature_tests.patch
- Betroffene Dateien/Funktionen: `auto/cc/conf`; Build-Codepfad für Feature-Tests.
- Technische Änderung: Bedingung wird auf immer wahr gesetzt (`if [ 1 ]; then`), Feature-Tests laufen immer.
- Praktischer Effekt: robustere/konstantere Toolchain-Erkennung, besonders bei ungewöhnlichen Build-Umgebungen.
- Wenn der Patch fehlt: Feature-Erkennung kann je nach Bedingung übersprungen werden, was zu falschen Compile-Flags führen kann.
- Praktische Bedeutung: **EHER OPTIONAL**. Für Standard-Linux-Builds oft entbehrlich; in CI/portablen Builds aber hilfreich. Risiko bei Übernahme ist klein.
- Für welche Setups relevant: Multi-Toolchain, Cross-Compile, reproduzierbare Builds.
- Risiko: **niedrig** (Build-only, kaum Laufzeitimpact).
- Eignung für höhere nginx-Versionen: **wahrscheinlich problemlos portierbar** (lokale Buildlogik).
- Portierungsaufwand: gering.
- Einschätzung, ob vermutlich upstream schon gelöst: eher **lokaler Build-Workaround**.
- Kurzfazit in 2 Sätzen: Kleiner Build-Patch mit geringem Risiko. In produktiven Laufzeitfragen selten kritisch, aber praktisch für konsistente Build-Pipelines.

### nginx-1.29.5-balancer_pool_max_retry.patch
- Betroffene Dateien/Funktionen: `src/http/ngx_http_upstream.c`, `src/http/ngx_http_upstream.h`; `ngx_http_upstream_next`.
- Technische Änderung: Bei Fehler auf gecachter Upstream-Verbindung wird `peer.notify` mit neuem Flag `NGX_HTTP_UPSTREAM_NOTIFY_CACHED_CONNECTION_ERROR` aufgerufen.
- Praktischer Effekt: Load-Balancer/Peer-Logik kann Fehler auf Keepalive-Verbindungen gezielter behandeln.
- Wenn der Patch fehlt: weniger Kontext für Balancer-Module; Retries können unpräziser sein.
- Praktische Bedeutung: **STARK EMPFOHLEN**. In Umgebungen mit aggressivem Connection-Reuse verbessert es Robustheit und Fehlerreaktion. Für sehr einfache Setups kann es entbehrlich sein.
- Für welche Setups relevant: Upstream keepalive, dynamische Balancer, OpenResty-Balancer-Logik.
- Risiko: **mittel** (Verhaltensänderung im Failover-Pfad).
- Eignung für höhere nginx-Versionen: **mit Anpassungen portierbar**.
- Portierungsaufwand: gering bis mittel.
- Einschätzung, ob vermutlich upstream schon gelöst: eher **OpenResty-nahe Erweiterung**, nicht klar upstream.
- Kurzfazit in 2 Sätzen: Verbessert Retry-Entscheidungen mit mehr Fehlersignal. Sinnvoll in produktiven Proxy-Setups mit Reuse, moderates Regressionsrisiko.

### nginx-1.29.5-balancer_status_code.patch
- Betroffene Dateien/Funktionen: `src/http/ngx_http_upstream.c/.h`, `src/stream/ngx_stream.h`, `src/stream/ngx_stream_proxy_module.c`, `src/stream/ngx_stream_upstream.h`; `ngx_http_upstream_connect`, `ngx_stream_proxy_connect`.
- Technische Änderung: Wenn Balancer-Rückgabe „special response“ erreicht, wird direkt finalisiert (HTTP/Stream). Feature-Makro wird exportiert.
- Praktischer Effekt: Balancer kann bewusst Endstatus liefern statt nur Peer-Wechsel.
- Wenn der Patch fehlt: Balancer-Module haben weniger direkte Kontrolle über finalen Fehler-/Antwortpfad.
- Praktische Bedeutung: **NUR BEI BESTIMMTEN SETUPS WICHTIG**. Besonders relevant für eigene Balancer-Module/Lua-Balancer; Standard-RR braucht es oft nicht. Weglassen kostet Flexibilität, nicht zwingend Stabilität.
- Für welche Setups relevant: custom balancer_by_lua*, eigene Upstream-Strategien.
- Risiko: **mittel** (frühzeitige Finalisierung möglich).
- Eignung für höhere nginx-Versionen: **mit Anpassungen portierbar**.
- Portierungsaufwand: mittel.
- Einschätzung, ob vermutlich upstream schon gelöst: eher **OpenResty-Sonderverhalten**.
- Kurzfazit in 2 Sätzen: Funktional stark für modulare Balancer-Steuerung. Ohne konkreten Balancer-Einsatz meist verzichtbar.

### nginx-1.29.5-builtin_error_page_footer.patch
- Betroffene Dateien/Funktionen: `src/http/ngx_http_special_response.c`; built-in Error-Page-String.
- Technische Änderung: Footer-Text von „nginx“ auf „openresty“.
- Praktischer Effekt: nur sichtbare Kennung.
- Wenn der Patch fehlt: Standardtext bleibt „nginx“.
- Praktische Bedeutung: **EHER OPTIONAL**. Kein technischer Mehrwert in Betrieb/Sicherheit. Nur Branding.
- Für welche Setups relevant: Distribution/Fork-Branding.
- Risiko: **niedrig**.
- Eignung für höhere nginx-Versionen: **wahrscheinlich problemlos portierbar**.
- Portierungsaufwand: minimal.
- Einschätzung, ob vermutlich upstream schon gelöst: **Fork-/Branding-Anpassung**.
- Kurzfazit in 2 Sätzen: Reiner Kosmetikpatch. Für Technikbewertung irrelevant.

### nginx-1.29.5-cache_manager_exit.patch
- Betroffene Dateien/Funktionen: `src/os/unix/ngx_process_cycle.c`; Cache-Manager-Exitpfad.
- Technische Änderung: `exit(0)` wird durch `ngx_worker_process_exit(cycle)` ersetzt.
- Praktischer Effekt: geordneteres Beenden inkl. Cleanup-/Hook-Pfaden.
- Wenn der Patch fehlt: Prozess endet abrupt(er), potenziell weniger sauberer Cleanup.
- Praktische Bedeutung: **STARK EMPFOHLEN**. Für saubere Prozessbeendigung im Dauerbetrieb sinnvoll. Weglassen kann seltene Cleanup-Probleme lassen.
- Für welche Setups relevant: Cache-intensive NGINX/OpenResty-Installationen.
- Risiko: **niedrig**.
- Eignung für höhere nginx-Versionen: **wahrscheinlich bereits upstream gelöst** oder leicht portierbar.
- Portierungsaufwand: gering.
- Einschätzung, ob vermutlich upstream schon gelöst: eher **generischer Bugfix**.
- Kurzfazit in 2 Sätzen: Kleiner Stabilitätsgewinn mit geringem Risiko. Empfehlenswert praktisch überall mit Cache-Manager.

### nginx-1.29.5-daemon_destroy_pool.patch
- Betroffene Dateien/Funktionen: `src/os/unix/ngx_daemon.c`; `ngx_daemon`.
- Technische Änderung: zusätzlicher `ngx_destroy_pool(ngx_cycle->pool)`-Aufruf (ASAN/Valgrind-clean).
- Praktischer Effekt: weniger gemeldete Leaks beim Daemonisieren.
- Wenn der Patch fehlt: evtl. Test-Tools melden Restallokationen.
- Praktische Bedeutung: **EHER OPTIONAL**. Für normale Produktion oft kaum spürbar; für Leak-Analysen nützlich. Falsche Lifecycle-Annahme könnte theoretisch Nebenwirkungen haben.
- Für welche Setups relevant: Sanitizer/Valgrind, Debug-Builds.
- Risiko: **niedrig**.
- Eignung für höhere nginx-Versionen: **unsicher / manuell prüfen**.
- Portierungsaufwand: gering.
- Einschätzung, ob vermutlich upstream schon gelöst: eher **lokaler Cleanup-Patch**.
- Kurzfazit in 2 Sätzen: Primär Debug-/Tooling-Nutzen. In Standardbetrieb kein Muss.

### nginx-1.29.5-delayed_posted_events.patch
- Betroffene Dateien/Funktionen: `src/event/ngx_event.c`, `src/event/ngx_event_posted.c/.h`; `ngx_process_events_and_timers`, posted-event-Queues.
- Technische Änderung: neue Queue `ngx_posted_delayed_events`, neue Abarbeitungslogik inkl. zusätzlicher Schleifen/Delays.
- Praktischer Effekt: geänderte Event-Reihenfolge und Timing für delayed events.
- Wenn der Patch fehlt: bisheriges Scheduling bleibt; ggf. inkompatibel zu erwarteter OpenResty-Eventsemantik.
- Praktische Bedeutung: **RISIKOREICHER SONDERPATCH**. Kann in bestimmten Event-intensiven Lua-Workloads nötig sein, ist aber ein tiefer Eingriff in Kernlaufzeit. Ohne umfangreiche Tests sollte man ihn nicht blind übernehmen.
- Für welche Setups relevant: hohe Eventlast, timer/posted-event-sensitive Module.
- Risiko: **hoch** (Laufzeit-/Regressionsrisiko im Event-Loop).
- Eignung für höhere nginx-Versionen: **unsicher / manuell prüfen**.
- Portierungsaufwand: hoch.
- Einschätzung, ob vermutlich upstream schon gelöst: eher **OpenResty-spezifischer Verhaltenspatch**.
- Kurzfazit in 2 Sätzen: Hoher Nutzen nur in speziellen Event-Szenarien. Gleichzeitig einer der Upgrade-gefährlichsten Patches.

### nginx-1.29.5-hash_overflow.patch
- Betroffene Dateien/Funktionen: `src/core/ngx_hash.c`; `ngx_hash_init`.
- Technische Änderung: `size--` vor Warn-/Grenzpfad, um Overflow-Randfall zu verhindern.
- Praktischer Effekt: reduziert Risiko von Buffer-Overflow bei Hash-Build unter Grenzlast.
- Wenn der Patch fehlt: potenzielle Speicherfehler/Crashs in Extremkonfigurationen.
- Praktische Bedeutung: **UNVERZICHTBAR**. Sicherheits-/Stabilitätscharakter überwiegt klar. Weglassen ist unnötiges Risiko.
- Für welche Setups relevant: grundsätzlich alle mit Hash-lastigen Tabellen (maps, headers, etc.).
- Risiko: **niedrig-mittel** (Patch selbst klein; fehlender Patch riskant).
- Eignung für höhere nginx-Versionen: **wahrscheinlich bereits upstream gelöst**.
- Portierungsaufwand: gering.
- Einschätzung, ob vermutlich upstream schon gelöst: sehr wahrscheinlich **generischer Bugfix**.
- Kurzfazit in 2 Sätzen: Kleiner Patch mit großem Sicherheitswert. Typischer Kandidat, der in neueren Versionen oft schon enthalten ist.

### nginx-1.29.5-init_cycle_pool_release.patch
- Betroffene Dateien/Funktionen: `src/core/nginx.c`, `src/core/ngx_core.h`, `src/core/ngx_cycle.c`, `src/os/unix/ngx_process_cycle.c`; init/reload lifecycle.
- Technische Änderung: `saved_init_cycle_pool` wird global verwaltet und gezielt freigegeben.
- Praktischer Effekt: klarerer Speicher-Lifecycle bei Init-/Reload-Pfaden.
- Wenn der Patch fehlt: Leaks oder inkonsistente Freigabe in bestimmten Reconfigure-Abläufen möglich.
- Praktische Bedeutung: **STARK EMPFOHLEN**. Für Langläufer mit häufigen Reloads sinnvoll. In statischen Setups weniger sichtbar.
- Für welche Setups relevant: häufige Reloads/Deploys, lange Uptime.
- Risiko: **mittel** (Memory lifecycle sensibel).
- Eignung für höhere nginx-Versionen: **mit Anpassungen portierbar**.
- Portierungsaufwand: mittel.
- Einschätzung, ob vermutlich upstream schon gelöst: teils möglich, aber **unsicher**.
- Kurzfazit in 2 Sätzen: Gute Stabilitätsverbesserung für Reload-Pfade. Aufgrund globaler Lifecycle-Änderung trotzdem sorgfältig testen.

### nginx-1.29.5-initialize_quic_transport_id_variable.patch
- Betroffene Dateien/Funktionen: `src/event/quic/ngx_event_quic_transport.c`; QUIC-Transportcode.
- Technische Änderung: lokale ID-Variable wird initialisiert (`id = 0`).
- Praktischer Effekt: verhindert Nutzung uninitialisierter Daten.
- Wenn der Patch fehlt: potenziell undefiniertes Verhalten in Fehler-/Randpfaden.
- Praktische Bedeutung: **STARK EMPFOHLEN**. Kleiner, defensiver Stabilitätsfix. Für QUIC-Setups sehr sinnvoll.
- Für welche Setups relevant: QUIC aktiviert.
- Risiko: **niedrig**.
- Eignung für höhere nginx-Versionen: **wahrscheinlich bereits upstream gelöst**.
- Portierungsaufwand: minimal.
- Einschätzung, ob vermutlich upstream schon gelöst: wahrscheinlich **generischer Bugfix**.
- Kurzfazit in 2 Sätzen: Typischer Defensive-Codefix. Geringes Risiko, hoher Nutzen pro Zeile.

### nginx-1.29.5-intercept_error_log.patch
- Betroffene Dateien/Funktionen: `src/core/ngx_cycle.h`, `src/core/ngx_log.c`; `ngx_log_error_core`.
- Technische Änderung: Intercept-Callback + Datenpointer in `ngx_cycle_t`, Reentrancy-Guard `entered_logger`.
- Praktischer Effekt: zentrale Error-Logs können von Modulen abgefangen/weiterverarbeitet werden.
- Wenn der Patch fehlt: keine zentrale Intercept-API für Error-Logs.
- Praktische Bedeutung: **NUR BEI BESTIMMTEN SETUPS WICHTIG**. Für Observability-/Lua-Integration nützlich, für Standardbetrieb nicht nötig. Übernahme kann neue Fehlerfläche im Logging eröffnen.
- Für welche Setups relevant: custom Logging, Security Auditing, Telemetrie-Module.
- Risiko: **mittel** (Hook im kritischen Logging-Pfad).
- Eignung für höhere nginx-Versionen: **mit Anpassungen portierbar**.
- Portierungsaufwand: mittel.
- Einschätzung, ob vermutlich upstream schon gelöst: eher **OpenResty/Sonder-API**.
- Kurzfazit in 2 Sätzen: Mächtig für Integrationen, aber kein allgemeiner Pflichtpatch. Logging-Hooks stets vorsichtig behandeln.

### nginx-1.29.5-larger_max_error_str.patch
- Betroffene Dateien/Funktionen: `src/core/ngx_log.h`.
- Technische Änderung: definiert `NGX_MAX_ERROR_STR` (4096), falls nicht bereits gesetzt.
- Praktischer Effekt: längere Fehlermeldungen möglich.
- Wenn der Patch fehlt: längere Meldungen können abgeschnitten sein.
- Praktische Bedeutung: **EHER OPTIONAL**. Komfort für Debugging/Loggingqualität; selten produktionskritisch.
- Für welche Setups relevant: verbose logs, komplexe Fehlertexte.
- Risiko: **niedrig**.
- Eignung für höhere nginx-Versionen: **wahrscheinlich problemlos portierbar**.
- Portierungsaufwand: minimal.
- Einschätzung, ob vermutlich upstream schon gelöst: teils plattformabhängig; **unklar**.
- Kurzfazit in 2 Sätzen: Nützlicher Logging-Komfort. Kein Kernpatch für Funktionalität.

### nginx-1.29.5-log_escape_non_ascii.patch
- Betroffene Dateien/Funktionen: `src/http/modules/ngx_http_log_module.c`; Log-Variable-Escape-Funktionen und Direktiven.
- Technische Änderung: neue Direktive `log_escape_non_ascii`; Escape-Algorithmus parametrisiert.
- Praktischer Effekt: Nicht-ASCII kann deterministisch escaped werden, bessere Parsebarkeit/Robustheit.
- Wenn der Patch fehlt: potenziell problematische Rohbytes in Logs.
- Praktische Bedeutung: **STARK EMPFOHLEN**. Besonders in SIEM/zentralen Logpipelines hilfreich. Ohne Patch steigt Risiko von Parsing-Problemen.
- Für welche Setups relevant: Multi-Locale Traffic, JSON/ELK/SIEM-Logpipeline.
- Risiko: **mittel** (Logformatänderung kann Parser beeinflussen).
- Eignung für höhere nginx-Versionen: **mit Anpassungen portierbar**.
- Portierungsaufwand: gering bis mittel.
- Einschätzung, ob vermutlich upstream schon gelöst: eher **OpenResty-/Betriebsorientierte Erweiterung**.
- Kurzfazit in 2 Sätzen: Praktisch stark für saubere Logs. Vor Rollout Parser-Kompatibilität prüfen.

### nginx-1.29.5-no_Werror.patch
- Betroffene Dateien/Funktionen: `auto/cc/clang`, `auto/cc/gcc`, `auto/cc/icc`.
- Technische Änderung: `-Werror` auskommentiert.
- Praktischer Effekt: Builds scheitern nicht mehr an Warnungen.
- Wenn der Patch fehlt: strengere Builds, aber möglicherweise fragiler bei neueren Compiler-Versionen.
- Praktische Bedeutung: **EHER OPTIONAL**. Gut für Build-Bequemlichkeit/Portabilität, aber Qualitätsschranke sinkt. In kontrollierten CI-Umgebungen oft bewusst unerwünscht.
- Für welche Setups relevant: wechselnde Compiler, ältere Forks auf neuen Toolchains.
- Risiko: **niedrig**.
- Eignung für höhere nginx-Versionen: **wahrscheinlich problemlos portierbar**.
- Portierungsaufwand: minimal.
- Einschätzung, ob vermutlich upstream schon gelöst: typischer **lokaler Build-Policy-Patch**.
- Kurzfazit in 2 Sätzen: Erhöht Build-Toleranz. Technisch bequem, aber nicht zwingend besser.

### nginx-1.29.5-no_error_pages.patch
- Betroffene Dateien/Funktionen: `src/http/ngx_http_core_module.c`; `ngx_http_core_create_loc_conf`, `merge_loc_conf`, `ngx_http_core_error_page`.
- Technische Änderung: neue Direktive `no_error_pages`; Konfliktprüfung gegen `error_page`; spezieller unset-Zustand.
- Praktischer Effekt: Verhalten von Error-Page-Inheritance kann explizit deaktiviert werden.
- Wenn der Patch fehlt: weniger feine Kontrolle über Error-Page-Verhalten.
- Praktische Bedeutung: **NUR BEI BESTIMMTEN SETUPS WICHTIG**. Relevant bei komplexen Multi-Layer-Konfigurationen. Für einfache Sites meist entbehrlich.
- Für welche Setups relevant: große Config-Hierarchien, API-Gateways mit spezifischem Fehlerverhalten.
- Risiko: **mittel** (Konfigsemantik verändert).
- Eignung für höhere nginx-Versionen: **mit Anpassungen portierbar**.
- Portierungsaufwand: mittel.
- Einschätzung, ob vermutlich upstream schon gelöst: eher **Spezialfeature**.
- Kurzfazit in 2 Sätzen: Gute Zusatzkontrolle für komplexe Configs. Kein universeller Pflichtpatch.

### nginx-1.29.5-no_pool.patch
- Betroffene Dateien/Funktionen: `src/core/nginx.h`, `src/core/ngx_array.c/.h`, `src/core/ngx_palloc.c/.h`; Kern-Allocator/Array-Lifecycle.
- Technische Änderung: tiefgreifender Umbau der Pool- und Freigabelogik (inkl. `ngx_pfree`-Pfaden, zusätzlicher Tracking-Strukturen, geändertes Array-Realloc-Verhalten).
- Praktischer Effekt: fundamentales Speicherverhalten weicht vom nginx-Standard ab.
- Wenn der Patch fehlt: Standard-nginx-Poolsemantik bleibt.
- Praktische Bedeutung: **RISIKOREICHER SONDERPATCH**. Nur einsetzen, wenn man genau weiß, warum (z. B. spezielles Debug-/Memory-Verhalten). Für allgemeine Produktion ohne dedizierte Tests riskant.
- Für welche Setups relevant: spezielle OpenResty-Anforderungen, tiefe Memory-Instrumentierung.
- Risiko: **hoch** (Regression, Performance, Modulkompatibilität, Upgrade-Blocker).
- Eignung für höhere nginx-Versionen: **wahrscheinlich inkompatibel mit neueren Versionen**.
- Portierungsaufwand: hoch bis sehr hoch.
- Einschätzung, ob vermutlich upstream schon gelöst: klar **lokaler Sonderpatch**, upstream-untypisch.
- Kurzfazit in 2 Sätzen: Einer der heikelsten Patches im gesamten Satz. Vor Einsatz zwingend Last-/Leak-/Kompatibilitätstests.

### nginx-1.29.5-pcre_conf_opt.patch
- Betroffene Dateien/Funktionen: `auto/options`; configure-Parsing.
- Technische Änderung: neues CLI-Flag `--with-pcre-conf-opt=`.
- Praktischer Effekt: zusätzliche PCRE-Configure-Parameter möglich.
- Wenn der Patch fehlt: weniger Build-Flexibilität.
- Praktische Bedeutung: **EHER OPTIONAL**. Für die meisten Nutzer kein Muss. Relevant für spezielle Build-Tuning-Szenarien.
- Für welche Setups relevant: Custom-PCRE-Builds.
- Risiko: **niedrig**.
- Eignung für höhere nginx-Versionen: **wahrscheinlich problemlos portierbar**.
- Portierungsaufwand: minimal.
- Einschätzung, ob vermutlich upstream schon gelöst: eher **lokale Build-Erweiterung**.
- Kurzfazit in 2 Sätzen: Reiner Build-Komfortpatch. Produktionslaufzeit bleibt praktisch unberührt.

### nginx-1.29.5-privileged_agent_process.patch
- Betroffene Dateien/Funktionen: `src/core/nginx.c`, `src/core/ngx_cycle.h`, `src/os/unix/ngx_process_cycle.c/.h`; Spawn-/Process-Cycle-Logik.
- Technische Änderung: neuer „privileged agent process“ inkl. Konfigflag, Spawn-Routine und Event-Loop.
- Praktischer Effekt: zusätzlicher Prozess mit Master-ähnlichen Rechten wird eingeführt.
- Wenn der Patch fehlt: keine privileged-agent-Architektur.
- Praktische Bedeutung: **RISIKOREICHER SONDERPATCH**. Nur sinnvoll, wenn man dieses spezifische Architekturkonzept wirklich benötigt. Für Standard-Deployments unnötige Komplexität und Sicherheitsfläche.
- Für welche Setups relevant: OpenResty-Setups mit privilegierten Nebenaufgaben.
- Risiko: **hoch** (Privilege-Design, Signal-/Lifecycle-Komplexität).
- Eignung für höhere nginx-Versionen: **unsicher / manuell prüfen**.
- Portierungsaufwand: hoch.
- Einschätzung, ob vermutlich upstream schon gelöst: klar **OpenResty-Sonderpatch**.
- Kurzfazit in 2 Sätzen: Technisch mächtig, aber sicherheitskritisch. Nur bewusst und mit Architekturreview einsetzen.

### nginx-1.29.5-privileged_agent_process_connections.patch
- Betroffene Dateien/Funktionen: `src/core/nginx.c`, `src/core/ngx_cycle.h`, `src/os/unix/ngx_process_cycle.c`; privileged-agent Konfiguration.
- Technische Änderung: `privileged_agent_connections` eingeführt und validiert.
- Praktischer Effekt: Ressourcenlimit des privileged agents konfigurierbar.
- Wenn der Patch fehlt: fixer Connection-Wert, weniger Kontrolle.
- Praktische Bedeutung: **NUR BEI BESTIMMTEN SETUPS WICHTIG**. Relevant nur, wenn privileged agent genutzt wird. Sonst wirkungslos.
- Für welche Setups relevant: Deployments mit aktivem privileged-agent.
- Risiko: **mittel**.
- Eignung für höhere nginx-Versionen: **mit Anpassungen portierbar**.
- Portierungsaufwand: mittel.
- Einschätzung, ob vermutlich upstream schon gelöst: Teil eines **lokalen Patch-Stacks**.
- Kurzfazit in 2 Sätzen: Ergänzungspatch, kein Standalone-Nutzen. Bewertbar nur im Kontext des Hauptpatches.

### nginx-1.29.5-privileged_agent_process_thread_pool.patch
- Betroffene Dateien/Funktionen: `src/core/ngx_thread_pool.c`.
- Technische Änderung: Threadpool-Init wird für privileged-agent-Szenario angepasst.
- Praktischer Effekt: verhindert Nebenwirkungen, wenn neuer Prozesstyp aktiv ist.
- Wenn der Patch fehlt: Threadpool-Verhalten könnte im privileged-agent inkonsistent sein.
- Praktische Bedeutung: **NUR BEI BESTIMMTEN SETUPS WICHTIG**. Nur relevant mit aktivem privileged-agent. Ohne diesen faktisch optional.
- Für welche Setups relevant: privileged-agent + thread pools.
- Risiko: **mittel**.
- Eignung für höhere nginx-Versionen: **mit Anpassungen portierbar**.
- Portierungsaufwand: gering bis mittel.
- Einschätzung, ob vermutlich upstream schon gelöst: **lokaler Ergänzungspatch**.
- Kurzfazit in 2 Sätzen: Notwendiger Folgepatch zum privileged-agent-Feature. Allein betrachtet klein, im Stack aber wichtig.

### nginx-1.29.5-proc_exit_handler.patch
- Betroffene Dateien/Funktionen: `src/core/ngx_cycle.c`, `src/os/unix/ngx_process.c/.h`; `ngx_process_get_status`.
- Technische Änderung: globaler Prozess-Exit-Callback wird eingeführt (`ngx_proc_exit_top_handler`).
- Praktischer Effekt: Erweiterungsmodule können auf Child-Exit reagieren.
- Wenn der Patch fehlt: keine standardisierte Hook-Stelle.
- Praktische Bedeutung: **NUR BEI BESTIMMTEN SETUPS WICHTIG**. Für modulare Erweiterungen wertvoll, für Standardbetrieb nicht zwingend. Weglassen betrifft primär Integrationen.
- Für welche Setups relevant: Module mit eigenem Prozessmanagement.
- Risiko: **mittel** (Hook/Seiteneffekte).
- Eignung für höhere nginx-Versionen: **mit Anpassungen portierbar**.
- Portierungsaufwand: mittel.
- Einschätzung, ob vermutlich upstream schon gelöst: eher **OpenResty-/Integrations-API**.
- Kurzfazit in 2 Sätzen: Gute Erweiterungsstelle für komplexe Plattformen. Für einfache Reverse-Proxy-Nutzung selten notwendig.

### nginx-1.29.5-proxy_host_port_vars.patch
- Betroffene Dateien/Funktionen: `src/http/modules/ngx_http_proxy_module.c`; Proxy-Variablendefinitionen.
- Technische Änderung: Flags von Proxy-Variablen (changeable/nocacheable) werden angepasst.
- Praktischer Effekt: Variablen sind dynamischer und weniger starr gecacht.
- Wenn der Patch fehlt: manche dynamischen Rewrite-/Proxy-Muster funktionieren weniger konsistent.
- Praktische Bedeutung: **STARK EMPFOHLEN**. In dynamischen Proxy-Konfigurationen sehr hilfreich. Für statische Proxy-Ziele geringer Effekt.
- Für welche Setups relevant: komplexe Proxy-Pipelines, variable-basierte Upstreams.
- Risiko: **mittel** (subtile Verhaltensänderungen).
- Eignung für höhere nginx-Versionen: **mit Anpassungen portierbar**.
- Portierungsaufwand: gering bis mittel.
- Einschätzung, ob vermutlich upstream schon gelöst: eher **OpenResty-praktischer Bugfix**.
- Kurzfazit in 2 Sätzen: Verbessert Variablenkonsistenz im Proxy-Alltag. Vor allem für dynamische Setups wertvoll.

### nginx-1.29.5-proxy_ssl_verify_cb_yield.patch
- Betroffene Dateien/Funktionen: `src/event/ngx_event_openssl.c/.h`, `src/stream/ngx_stream_proxy_module.c`; `ngx_ssl_handshake`, `ngx_ssl_try_early_data`.
- Technische Änderung: `SSL_ERROR_WANT_RETRY_VERIFY` wird wie async Zustand behandelt (Events re-arm, `NGX_AGAIN`).
- Praktischer Effekt: Verify-Callbacks können nicht-blockierend/yieldend arbeiten.
- Wenn der Patch fehlt: async Verify-Workflows können fehlschlagen/blockieren.
- Praktische Bedeutung: **NUR BEI BESTIMMTEN SETUPS WICHTIG**. Essenziell bei OpenResty/Lua-getriebenen TLS-Verify-Hooks. Für klassisches TLS ohne solche Hooks meist verzichtbar.
- Für welche Setups relevant: mTLS/verify callback + Lua/asynchrone Integrationen.
- Risiko: **hoch** (Handshake-State-Maschine).
- Eignung für höhere nginx-Versionen: **unsicher / manuell prüfen**.
- Portierungsaufwand: hoch.
- Einschätzung, ob vermutlich upstream schon gelöst: teilweise möglich, aber häufig **spezifisch für OpenResty-Nutzung**.
- Kurzfazit in 2 Sätzen: In bestimmten TLS-Architekturen sehr wichtig. Gleichzeitig wegen Handshake-Komplexität upgrade-kritisch.

### nginx-1.29.5-quic_ssl_lua_yield.patch
- Betroffene Dateien/Funktionen: `src/core/ngx_config.h`, `src/event/quic/ngx_event_quic.c/.h`, `src/event/quic/ngx_event_quic_ssl.c`; `ngx_quic_handshake`.
- Technische Änderung: QUIC/TLS-Handshake akzeptiert zusätzliche WANT-* Zustände; Handler-Sichtbarkeit wird angepasst.
- Praktischer Effekt: bessere Unterstützung für asynchrone Callback-Logik im QUIC-Pfad.
- Wenn der Patch fehlt: QUIC + asynchrone TLS-Hooks können instabil sein oder nicht funktionieren.
- Praktische Bedeutung: **NUR BEI BESTIMMTEN SETUPS WICHTIG**. Für QUIC+Lua/async stark relevant, ohne QUIC vollständig entbehrlich.
- Für welche Setups relevant: HTTP/3/QUIC mit OpenResty-Integrationen.
- Risiko: **hoch**.
- Eignung für höhere nginx-Versionen: **unsicher / manuell prüfen**.
- Portierungsaufwand: hoch.
- Einschätzung, ob vermutlich upstream schon gelöst: teils möglich, aber **versions- und OpenSSL-abhängig**.
- Kurzfazit in 2 Sätzen: Relevanz hoch nur im QUIC-Async-Kontext. Einer der sensibelsten Upgrade-Punkte.

### nginx-1.29.5-resolver_conf_parsing.patch
- Betroffene Dateien/Funktionen: `src/core/ngx_resolver.c`; `ngx_resolver_create`, neuer resolv.conf-Parser.
- Technische Änderung: `resolver ... local=` kann `/etc/resolv.conf` (oder Pfad) parsen und Nameserver übernehmen.
- Praktischer Effekt: einfachere DNS-Konfiguration, weniger doppelte Pflege.
- Wenn der Patch fehlt: Resolver muss manuell in nginx-Konfig gesetzt werden.
- Praktische Bedeutung: **STARK EMPFOHLEN**. Praktischer Betriebsgewinn in dynamischen Infrastrukturumgebungen. Parser-Randfälle erfordern Tests.
- Für welche Setups relevant: Container/Cloud mit wechselnden lokalen Resolvern.
- Risiko: **mittel** (Parser-/Konfigrandfälle).
- Eignung für höhere nginx-Versionen: **mit Anpassungen portierbar**.
- Portierungsaufwand: mittel.
- Einschätzung, ob vermutlich upstream schon gelöst: teilweise, aber **nicht sicher**.
- Kurzfazit in 2 Sätzen: Hoher operativer Nutzen. Parserverhalten bei Sonderformaten unbedingt prüfen.

### nginx-1.29.5-reuseport_close_unused_fds.patch
- Betroffene Dateien/Funktionen: `src/core/ngx_connection.c`, `src/event/ngx_event.c`; FD-Handling bei REUSEPORT.
- Technische Änderung: ungenutzte listen-FDs werden aktiv geschlossen und auf `-1` gesetzt.
- Praktischer Effekt: weniger FD-Leaks/Verwechslungen zwischen Workern.
- Wenn der Patch fehlt: unbenutzte FDs können offen bleiben.
- Praktische Bedeutung: **STARK EMPFOHLEN**. In REUSEPORT-Setups sinnvoll für Stabilität. Ohne REUSEPORT weniger wichtig.
- Für welche Setups relevant: viele Worker + `reuseport`.
- Risiko: **mittel** (falsches Schließen wäre kritisch, aber Logik ist gezielt).
- Eignung für höhere nginx-Versionen: **wahrscheinlich bereits upstream gelöst** oder leicht adaptierbar.
- Portierungsaufwand: gering.
- Einschätzung, ob vermutlich upstream schon gelöst: eher **generischer Stabilitätsfix**.
- Kurzfazit in 2 Sätzen: Solider FD-Hardening-Patch für REUSEPORT. Praktisch sinnvoll bei hoher Workerzahl.

### nginx-1.29.5-safe_resolver_ipv6_option.patch
- Betroffene Dateien/Funktionen: `src/core/ngx_resolver.c`; `ngx_resolver_create`.
- Technische Änderung: `ipv6=off` bleibt gültig, auch wenn Build kein IPv6 hat; nur `ipv6=on` wird dann als Fehler behandelt.
- Praktischer Effekt: robustere, portable Konfigs über unterschiedliche Buildprofile.
- Wenn der Patch fehlt: unnötige Config-Fehler bei `ipv6=off` ohne IPv6-Support.
- Praktische Bedeutung: **STARK EMPFOHLEN**. Verbessert Deploy-Kompatibilität ohne Nebenwirkungen. Weglassen erzeugt vermeidbare Betriebsfehler.
- Für welche Setups relevant: gemischte IPv4/IPv6-Buildlandschaften.
- Risiko: **niedrig**.
- Eignung für höhere nginx-Versionen: **wahrscheinlich bereits upstream gelöst**.
- Portierungsaufwand: gering.
- Einschätzung, ob vermutlich upstream schon gelöst: sieht nach **generischem Robustheitsfix** aus.
- Kurzfazit in 2 Sätzen: Kleiner, sehr sinnvoller Kompatibilitätsfix. Guter Kandidat für allgemeine Nutzung.

### nginx-1.29.5-server_header.patch
- Betroffene Dateien/Funktionen: `src/core/nginx.h`, `src/http/ngx_http_header_filter_module.c`, `src/http/v2/ngx_http_v2_filter_module.c`, `src/http/v3/ngx_http_v3_filter_module.c`.
- Technische Änderung: Server-Identität von nginx auf openresty umgestellt, inkl. h2/h3 Headerkodierung.
- Praktischer Effekt: sichtbar anderes Server-Banner.
- Wenn der Patch fehlt: Header zeigt nginx statt openresty.
- Praktische Bedeutung: **EHER OPTIONAL**. Für Betrieb/Sicherheit kaum relevant. Rein Branding/Distribution.
- Für welche Setups relevant: Produktbranding, Kompatibilitätstests auf Headerwerte.
- Risiko: **niedrig**.
- Eignung für höhere nginx-Versionen: **wahrscheinlich problemlos portierbar**.
- Portierungsaufwand: gering.
- Einschätzung, ob vermutlich upstream schon gelöst: **Fork-Branding**.
- Kurzfazit in 2 Sätzen: Technisch unkritisch. Kann bei Header-abhängigen Tests/Monitoring kleine Anpassungen erfordern.

### nginx-1.29.5-setting_args_invalidates_uri.patch
- Betroffene Dateien/Funktionen: `src/http/ngx_http_variables.c`; Setter für `$args`.
- Technische Änderung: beim Setzen von `$args` wird `valid_unparsed_uri` invalidiert.
- Praktischer Effekt: URI-/Args-Konsistenz bleibt korrekt nach Rewrite/Variablenänderungen.
- Wenn der Patch fehlt: inkonsistentes Verhalten bei weiterverwendeter `unparsed_uri` möglich.
- Praktische Bedeutung: **UNVERZICHTBAR**. Relevanter Konsistenz-Bugfix für dynamische Request-Manipulation. Gerade bei Lua/Rewrites wichtig.
- Für welche Setups relevant: Rewrite-lastige Konfigurationen, API-Gateways.
- Risiko: **niedrig-mittel**.
- Eignung für höhere nginx-Versionen: **wahrscheinlich bereits upstream gelöst**.
- Portierungsaufwand: gering.
- Einschätzung, ob vermutlich upstream schon gelöst: sehr plausibel **generischer Bugfix**.
- Kurzfazit in 2 Sätzen: Schließt eine echte Logiklücke. Weglassen kann subtile Request-Fehler produzieren.

### nginx-1.29.5-single_process_graceful_exit.patch
- Betroffene Dateien/Funktionen: `src/os/unix/ngx_process.c`, `src/os/unix/ngx_process_cycle.c`; `ngx_signal_handler`, `ngx_single_process_cycle`.
- Technische Änderung: Single-Process-Modus unterstützt graceful quit und geordneten Exitpfad.
- Praktischer Effekt: Verhalten ähnelt stärker Worker-Modus beim Shutdown.
- Wenn der Patch fehlt: eher harter Exit/Reconfigure im Single-Mode.
- Praktische Bedeutung: **STARK EMPFOHLEN**. Für Entwicklungs-/Sonderbetriebsarten mit single process hilfreich. In klassischem Master/Worker weniger relevant.
- Für welche Setups relevant: `master_process off`, Debug- oder Embedded-Szenarien.
- Risiko: **mittel**.
- Eignung für höhere nginx-Versionen: **wahrscheinlich bereits upstream gelöst** oder leicht portierbar.
- Portierungsaufwand: gering bis mittel.
- Einschätzung, ob vermutlich upstream schon gelöst: eher **generischer Bugfix**.
- Kurzfazit in 2 Sätzen: Verbessert Betriebssemantik im Single-Mode deutlich. Kein Kernpatch für Standardbetrieb, aber sinnvoll.

### nginx-1.29.5-socket_cloexec.patch
- Betroffene Dateien/Funktionen: `auto/unix`, `src/core/ngx_resolver.c`, `src/event/ngx_event.h`, `src/event/ngx_event_accept.c`, `src/event/ngx_event_connect.c`, `src/os/unix/ngx_process_cycle.c`, `src/os/unix/ngx_socket.h`.
- Technische Änderung: Feature-Checks für `SOCK_CLOEXEC`/`FD_CLOEXEC`; Socket-/Accept-/Connect-Pfade setzen CLOEXEC.
- Praktischer Effekt: weniger FD-Leaks über `execve`, besseres Process-Hardening.
- Wenn der Patch fehlt: Risiko, dass FDs in Kindprozesse „mitgeschleppt“ werden.
- Praktische Bedeutung: **UNVERZICHTBAR**. In sicherheitsbewussten Produktionssystemen ist FD-Hygiene zentral. Weglassen erhöht versteckte Betriebs-/Sicherheitsrisiken.
- Für welche Setups relevant: praktisch alle Unix-Deployments mit Prozesswechseln.
- Risiko: **hoch** (breiter Eingriff in zentrale Socketpfade, aber hoher Nutzen).
- Eignung für höhere nginx-Versionen: **mit Anpassungen portierbar**.
- Portierungsaufwand: mittel bis hoch.
- Einschätzung, ob vermutlich upstream schon gelöst: teilweise sicher vorhanden, aber Details variieren.
- Kurzfazit in 2 Sätzen: Sicherheitsrelevanter Kernpatch mit großer Reichweite. Beim Portieren sehr sorgfältig gegen aktuelle Core-Änderungen prüfen.

### nginx-1.29.5-ssl_cert_cb_yield.patch
- Betroffene Dateien/Funktionen: `src/event/ngx_event_openssl.c`; `ngx_ssl_handshake`, `ngx_ssl_try_early_data`.
- Technische Änderung: behandelt `SSL_ERROR_WANT_X509_LOOKUP` als async Zustand mit `NGX_AGAIN`.
- Praktischer Effekt: Zertifikat-Callbacks können nicht-blockierend fortgesetzt werden.
- Wenn der Patch fehlt: bestimmte async Zertifikats-Workflows scheitern.
- Praktische Bedeutung: **NUR BEI BESTIMMTEN SETUPS WICHTIG**. Für OpenResty/Lua TLS-Integrationen wichtig, sonst meist nicht erforderlich. Übernahme ohne Bedarf erhöht Komplexität.
- Für welche Setups relevant: dynamische Zertifikatslogik, externe PKI-Callbacks.
- Risiko: **hoch**.
- Eignung für höhere nginx-Versionen: **unsicher / manuell prüfen**.
- Portierungsaufwand: hoch.
- Einschätzung, ob vermutlich upstream schon gelöst: teils OpenSSL-versionsabhängig, daher **unsicher**.
- Kurzfazit in 2 Sätzen: Wertvoll für asynchrone TLS-Architekturen. Einer der fragileren Handshake-Patches.

### nginx-1.29.5-ssl_client_hello_cb_yield.patch
- Betroffene Dateien/Funktionen: `src/event/ngx_event_openssl.c`; `ngx_ssl_handshake`, `ngx_ssl_try_early_data`.
- Technische Änderung: analoges async-Handling für `SSL_ERROR_WANT_CLIENT_HELLO_CB`.
- Praktischer Effekt: ClientHello-Callback darf yielden.
- Wenn der Patch fehlt: dynamische ClientHello-Entscheidungen können blockieren/fehlschlagen.
- Praktische Bedeutung: **NUR BEI BESTIMMTEN SETUPS WICHTIG**. Spezifisch für fortgeschrittene TLS-Callbacks. Standard-TLS braucht es meist nicht.
- Für welche Setups relevant: SNI-/ClientHello-basierte dynamische Steuerung.
- Risiko: **hoch**.
- Eignung für höhere nginx-Versionen: **unsicher / manuell prüfen**.
- Portierungsaufwand: hoch.
- Einschätzung, ob vermutlich upstream schon gelöst: **unklar**, stark OpenSSL/NGINX-intern abhängig.
- Kurzfazit in 2 Sätzen: Spezialpatch mit hohem Nutzen im richtigen Kontext. Ohne Kontext eher Komplexitätszuwachs.

### nginx-1.29.5-ssl_sess_cb_yield.patch
- Betroffene Dateien/Funktionen: `src/event/ngx_event_openssl.c`; `ngx_ssl_handshake`, `ngx_ssl_try_early_data`.
- Technische Änderung: berücksichtigt `SSL_ERROR_PENDING_SESSION` zusätzlich im async Handshake-Pfad.
- Praktischer Effekt: Session-Callback-Workflows können asynchron fertiglaufen.
- Wenn der Patch fehlt: Probleme bei asynchronem Session-Lookup/Resume möglich.
- Praktische Bedeutung: **NUR BEI BESTIMMTEN SETUPS WICHTIG**. Essenziell bei externen Session-Backends, sonst oft unnötig. Übernahme erfordert TLS-Regressionstests.
- Für welche Setups relevant: externer Session-Cache/async TLS.
- Risiko: **hoch**.
- Eignung für höhere nginx-Versionen: **unsicher / manuell prüfen**.
- Portierungsaufwand: hoch.
- Einschätzung, ob vermutlich upstream schon gelöst: **unklar**.
- Kurzfazit in 2 Sätzen: Für bestimmte TLS-Architekturen wichtig. Gleichzeitig ein klassischer Upgrade-Stolperstein.

### nginx-1.29.5-stream_balancer_export.patch
- Betroffene Dateien/Funktionen: `src/stream/ngx_stream_upstream_round_robin.c/.h`; RR-Peer-Sessionfunktionen.
- Technische Änderung: `static` entfernt, Funktionen im Header exportiert.
- Praktischer Effekt: andere Module können diese RR-Funktionen direkt nutzen.
- Wenn der Patch fehlt: weniger API-Zugriff für Erweiterungsmodule.
- Praktische Bedeutung: **NUR BEI BESTIMMTEN SETUPS WICHTIG**. Relevant für eigene Stream-Balancer-Module. Für Standardbetrieb ohne eigene Module verzichtbar.
- Für welche Setups relevant: modulare Stream-Erweiterungen.
- Risiko: **mittel** (ABI/API-Sichtbarkeit).
- Eignung für höhere nginx-Versionen: **mit Anpassungen portierbar**.
- Portierungsaufwand: mittel.
- Einschätzung, ob vermutlich upstream schon gelöst: eher **OpenResty-/Modul-Ökosystem-Patch**.
- Kurzfazit in 2 Sätzen: API-Freischaltung statt klassischer Bugfix. Nützlich nur bei aktivem Modulentwicklungsbedarf.

### nginx-1.29.5-stream_proxy_get_next_upstream_tries.patch
- Betroffene Dateien/Funktionen: `src/stream/ngx_stream.h`, `src/stream/ngx_stream_proxy_module.c`; neuer Getter.
- Technische Änderung: Funktion `ngx_stream_proxy_get_next_upstream_tries()` wird eingeführt.
- Praktischer Effekt: Externe Logik kann Retries-Wert lesen.
- Wenn der Patch fehlt: kein standardisierter Zugriff auf diesen Wert.
- Praktische Bedeutung: **EHER OPTIONAL**. Meist nur für Erweiterungen interessant. Für normalen Betrieb kaum spürbar.
- Für welche Setups relevant: eigene Stream-Module/Lua-Brücken.
- Risiko: **niedrig**.
- Eignung für höhere nginx-Versionen: **wahrscheinlich problemlos portierbar**.
- Portierungsaufwand: gering.
- Einschätzung, ob vermutlich upstream schon gelöst: eher **Spezial-API**.
- Kurzfazit in 2 Sätzen: Kleiner Erweiterungspatch ohne großen Core-Impact. Für die meisten Deployments nicht notwendig.

### nginx-1.29.5-stream_proxy_protocol_v2.patch
- Betroffene Dateien/Funktionen: `src/core/ngx_proxy_protocol.c/.h`, `src/mail/ngx_mail_proxy_module.c`, `src/stream/ngx_stream_proxy_module.c`, `src/stream/ngx_stream_upstream.h`; umfangreicher PROXYv2-/TLV-Code.
- Technische Änderung: PROXY protocol v2 schreiben (inkl. IPv4/IPv6) + optionale SSL-TLVs (ALPN, CN, Cipher, Signaturalgorithmus, Key-Info), neue Konfig `proxy_protocol v2`.
- Praktischer Effekt: deutlich erweiterte Metadatenweitergabe zwischen Proxies/Upstreams.
- Wenn der Patch fehlt: nur v1/limitierte PROXY-Funktionalität, keine erweiterten TLVs.
- Praktische Bedeutung: **RISIKOREICHER SONDERPATCH**. Für spezielle LB-/Service-Mesh-Topologien sehr wertvoll, für viele Setups unnötig. Ohne End-to-End-Interoperabilitätstests kann es zu schwer debuggbaren Verbindungsproblemen kommen.
- Für welche Setups relevant: HAProxy/Envoy/LB-Ketten mit PROXYv2/TLV-Requirements.
- Risiko: **hoch** (Netzwerkprotokoll, Buffergrenzen, Interop, Upgrade).
- Eignung für höhere nginx-Versionen: **unsicher / manuell prüfen**.
- Portierungsaufwand: hoch bis sehr hoch.
- Einschätzung, ob vermutlich upstream schon gelöst: teils vorhanden, aber diese Variante wirkt **stark lokal erweitert**.
- Kurzfazit in 2 Sätzen: Sehr leistungsfähig, aber ebenso risikobehaftet. Vor Produktion zwingend Interop- und Lasttests durchführen.

### nginx-1.29.5-stream_proxy_timeout_fields.patch
- Betroffene Dateien/Funktionen: `src/stream/ngx_stream.h`, `src/stream/ngx_stream_proxy_module.c`; Handler-/Timer-Pfade.
- Technische Änderung: Timeout-Werte werden in Session-Kontext abgelegt (`connect_timeout`, `timeout`) und von Timern daraus gelesen.
- Praktischer Effekt: stabilere timeout-Entscheidungen pro Session.
- Wenn der Patch fehlt: stärker srv_conf-basierte Timeouts, weniger kontextstabil.
- Praktische Bedeutung: **STARK EMPFOHLEN**. Für robuste Stream-Proxys unter Last sinnvoll. In einfachen, statischen Setups weniger sichtbar.
- Für welche Setups relevant: Stream-Proxy mit Retries/komplexen Statewechseln.
- Risiko: **mittel**.
- Eignung für höhere nginx-Versionen: **mit Anpassungen portierbar**.
- Portierungsaufwand: mittel.
- Einschätzung, ob vermutlich upstream schon gelöst: **unklar**.
- Kurzfazit in 2 Sätzen: Gute Stabilitätsverbesserung im Timeout-Pfad. Nicht hochriskant, aber versionssensibel.

### nginx-1.29.5-stream_ssl_preread_no_skip.patch
- Betroffene Dateien/Funktionen: `src/stream/ngx_stream_ssl_preread_module.c`; `ngx_stream_ssl_preread_handler`.
- Technische Änderung: Rückgabeverhalten bei erfolgreichem SNI-Preread angepasst (`NGX_DECLINED` statt skip-ähnlichem Pfad).
- Praktischer Effekt: konsistenteres Weiterreichen in nachfolgende Verarbeitung.
- Wenn der Patch fehlt: mögliche Fehlrouten/inkonsistentes preread-Verhalten in Randfällen.
- Praktische Bedeutung: **STARK EMPFOHLEN**. Für SNI-basiertes TCP-Routing sinnvoll. Ohne ssl_preread irrelevant.
- Für welche Setups relevant: stream ssl_preread basiertes Routing.
- Risiko: **mittel**.
- Eignung für höhere nginx-Versionen: **wahrscheinlich bereits upstream gelöst** oder leicht portierbar.
- Portierungsaufwand: gering.
- Einschätzung, ob vermutlich upstream schon gelöst: wahrscheinlich **generischer Bugfix**.
- Kurzfazit in 2 Sätzen: Kleiner Patch mit realem Routing-Nutzen. Besonders relevant für SNI-Layer-4-Setups.

### nginx-1.29.5-upstream_pipelining.patch
- Betroffene Dateien/Funktionen: `src/http/ngx_http_upstream.c`; `ngx_http_upstream_send_request_handler`.
- Technische Änderung: Umschaltbedingung von `u->header_sent` auf `u->request_body_sent`.
- Praktischer Effekt: Request-Body wird vollständig gesendet, bevor Dummy-Handler aktiviert wird.
- Wenn der Patch fehlt: Risiko unvollständiger Upstream-Requests/Hänger.
- Praktische Bedeutung: **UNVERZICHTBAR**. Das ist ein praxisrelevanter Bugfix im HTTP-Upstream-Datenpfad. Fehlt er, können reale Produktionsfehler auftreten.
- Für welche Setups relevant: Proxying mit Request-Bodies, Upload-/API-Verkehr.
- Risiko: **mittel** (Änderung im zentralen IO-Pfad).
- Eignung für höhere nginx-Versionen: **wahrscheinlich bereits upstream gelöst**.
- Portierungsaufwand: gering.
- Einschätzung, ob vermutlich upstream schon gelöst: sehr wahrscheinlich **generischer Bugfix**.
- Kurzfazit in 2 Sätzen: Hoher praktischer Nutzen und plausibler Bugfix-Charakter. In produktiven Proxy-Setups sehr wichtig.

### nginx-1.29.5-upstream_timeout_fields.patch
- Betroffene Dateien/Funktionen: `src/http/ngx_http_upstream.c/.h`; `ngx_http_upstream_connect`, `ngx_http_upstream_send_request`, `ngx_http_upstream_process_upgraded` u. a.
- Technische Änderung: Timeout-Felder (`connect/send/read`) werden in `ngx_http_upstream_t` gespeichert und im Ablauf verwendet.
- Praktischer Effekt: request-lokale, stabilere Timeout-Steuerung.
- Wenn der Patch fehlt: Timeouts hängen stärker direkt an Konfigobjekten, weniger flexibel im Lauf.
- Praktische Bedeutung: **STARK EMPFOHLEN**. Sinnvoll bei komplexen Upstream-Flows, Retries und dynamischer Steuerung. Für simple statische Konfigurationen weniger kritisch.
- Für welche Setups relevant: API-Gateways, dynamische Upstream-Logik.
- Risiko: **mittel**.
- Eignung für höhere nginx-Versionen: **mit Anpassungen portierbar**.
- Portierungsaufwand: mittel.
- Einschätzung, ob vermutlich upstream schon gelöst: **unklar**.
- Kurzfazit in 2 Sätzen: Verbessert Timeouts im Betrieb spürbar. Upgrade erfordert Abgleich mit internen Upstream-Strukturen.

### nginx-1.29.5-win32_max_err_str.patch
- Betroffene Dateien/Funktionen: `src/os/win32/ngx_event_log.c`.
- Technische Änderung: `NGX_MAX_ERROR_STR` auf 4096, falls undefiniert.
- Praktischer Effekt: weniger abgeschnittene Fehlermeldungen auf Windows.
- Wenn der Patch fehlt: kürzere Error-Strings.
- Praktische Bedeutung: **EHER OPTIONAL**. Für Windows-Diagnostik nützlich, sonst irrelevant.
- Für welche Setups relevant: Win32-Builds.
- Risiko: **niedrig**.
- Eignung für höhere nginx-Versionen: **wahrscheinlich problemlos portierbar**.
- Portierungsaufwand: minimal.
- Einschätzung, ob vermutlich upstream schon gelöst: möglich, aber nicht sicher.
- Kurzfazit in 2 Sätzen: Klarer Logging-Komfortpatch für Windows. Kein Einfluss auf Linux-Produktionspfade.

---

## D) Abschlussfazit

### Vermutlich unverzichtbar
- `hash_overflow`, `setting_args_invalidates_uri`, `upstream_pipelining`, `socket_cloexec`.
- Kontextabhängig zusätzlich unverzichtbar: SSL/QUIC-yield-Patches bei asynchronen TLS-Callbacks.

### Nur für OpenResty/Lua/Spezialfeatures wichtig
- `ssl_cert_cb_yield`, `ssl_client_hello_cb_yield`, `ssl_sess_cb_yield`, `proxy_ssl_verify_cb_yield`, `quic_ssl_lua_yield`.
- `privileged_agent_process*`, `intercept_error_log`, `proc_exit_handler`, `stream_balancer_export`, `stream_proxy_get_next_upstream_tries`.

### Bei Upgrade auf höhere nginx-Versionen zuerst prüfen
1. `no_pool.patch`
2. `stream_proxy_protocol_v2.patch`
3. `privileged_agent_process*.patch`
4. `delayed_posted_events.patch`
5. SSL/QUIC-yield-Familie
6. `upstream_timeout_fields.patch` + `stream_proxy_timeout_fields.patch`

### Wahrscheinlich entbehrlich (Branding/Build/Komfort)
- Branding/Kosmetik: `server_header`, `builtin_error_page_footer`.
- Build-Komfort: `no_Werror`, `pcre_conf_opt`, `always_enable_cc_feature_tests`.
- Logging-Komfort: `larger_max_error_str`, `win32_max_err_str`.

