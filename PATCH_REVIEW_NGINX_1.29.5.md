# Security-orientierte Review der `.patch`-Dateien für nginx 1.29.5

**Methodik (konservativ):**
- Wenn ein Patch Netzwerk-Parsing, Speicherverwaltung, SSL/TLS, QUIC, Resolver, Proxying oder Prozessrechte berührt, wird mindestens **„unklar / manuell prüfen“** gesetzt.
- Ohne Upstream-Commit-Abgleich bleibt der Punkt „bereits im aktuellen nginx behoben“ ggf. **unklar**.

## Patchweise Security-Bewertung

### nginx-1.29.5-always_enable_cc_feature_tests.patch
1) Memory/Pointer/Limits: nein direkt. 2) Overflow/UAF-Risiko: indirekt durch fehlerhafte Feature-Erkennung möglich. 3) Parsing/Netzwerkcode: nein. 4) Auth/Header/Error: nein. 5) Angriffsfläche: indirekt (Build-Konfiguration). 6) DoS: indirekt, falls falscher Buildpfad. 7) Umgeht Prüfungen: potenziell Plattformschutzlogik. 8) Robustheit: build-abhängig. 9) Upstream würde globales Erzwingen eher meiden. 10) Tests: Multi-Compiler-Matrix, Sanity-Runs.
**Security-Einstufung:** niedriges Risiko.

### nginx-1.29.5-balancer_pool_max_retry.patch
1) Speicher: nein direkt. 2) Risiko: Retry-Zähler/Notify-Fehlsteuerung kann Ressourcenverbrauch erhöhen. 3) HTTP Upstream-Code betroffen. 4) Error-Handling beeinflusst. 5) Neue Codepfade via notify. 6) DoS: potenziell mehr Retries/Connections. 7) Keine offensichtliche Sicherheitsprüfung entfernt. 8) Robustheit gg. fehlerhafte Upstreams manuell prüfen. 9) Upstream könnte striktere Semantik verlangen. 10) Tests: Retry-Fuzzing, Failover-Regressions.
**Security-Einstufung:** unklar / manuell prüfen.

### nginx-1.29.5-balancer_status_code.patch
1) Speicher: nein direkt. 2) Risiko: falsche Statusbehandlung kann Schutzpfade umgehen. 3) HTTP/Stream Upstream betroffen. 4) Error-Handling klar betroffen. 5) Neuer Codepfad für `>= special response`. 6) DoS indirekt durch falsche Finalisierung. 7) Kein klarer Check-Bypass sichtbar, aber Semantikänderung sensibel. 8) Robustheit bei kaputten Backend-Status testen. 9) Upstream oft vorsichtig bei Balancer-API. 10) Tests: status-code matrix, negative tests.
**Security-Einstufung:** unklar / manuell prüfen.

### nginx-1.29.5-builtin_error_page_footer.patch
Branding-Änderung (`nginx`→`openresty`), kein sicherheitsrelevanter Codepfad.
**Security-Einstufung:** niedriges Risiko.

### nginx-1.29.5-cache_manager_exit.patch
Prozess-Exit-Pfad geändert (`exit` vs cleanup). Memory-Lifecycle betroffen. Risiko für leak/double-free bei falscher Exit-Reihenfolge. Prozess-/Cache-Management sicherheitsnah (DoS-Stabilität).
**Security-Einstufung:** unklar / manuell prüfen.

### nginx-1.29.5-daemon_destroy_pool.patch
Pool wird im Daemon-Pfad zerstört. Direkter Speicherverwaltungs-Eingriff, Double-free/UAF bei veränderter Reihenfolge möglich.
**Security-Einstufung:** mittleres Risiko.

### nginx-1.29.5-delayed_posted_events.patch
Event-Loop-Scheduling geändert. Kein direkter Buffer-Code, aber DoS-Verhalten (CPU-Wakeups, Starvation) möglich.
**Security-Einstufung:** unklar / manuell prüfen.

### nginx-1.29.5-hash_overflow.patch
Expliziter Overflow-Schutz im Hash-Build. Sicherheitsgewinn wahrscheinlich hoch; Regressionrisiko gering.
**Security-Einstufung:** niedriges Risiko (eher Security-Fix).

### nginx-1.29.5-init_cycle_pool_release.patch
Globale Pool-Lebensdauer geändert. Direkter Eingriff in Memory-Lifecycle; UAF/double-free/leak-Risiken real.
**Security-Einstufung:** hohes Risiko.

### nginx-1.29.5-initialize_quic_transport_id_variable.patch
Defensive Initialisierung in QUIC-Transport-Parsing-Kontext. Typisch Bugfix; dennoch QUIC sicherheitskritisch.
**Security-Einstufung:** unklar / manuell prüfen.

### nginx-1.29.5-intercept_error_log.patch
Neuer Logging-Codepfad/Interception. Gefahr: ungewollte Datenoffenlegung, Log-Injection, Reentrancy-Probleme.
**Security-Einstufung:** mittleres Risiko.

### nginx-1.29.5-larger_max_error_str.patch
Erhöht Limits für Fehlerstrings. String-/Buffer-Limits betroffen; kann truncation-Probleme reduzieren, aber größere Buffers/handling müssen geprüft werden.
**Security-Einstufung:** unklar / manuell prüfen.

### nginx-1.29.5-log_escape_non_ascii.patch
Verschärft Escaping in Logs, typischerweise sicherheitsfördernd (Log-Injection/Encoding-Risiken sinken).
**Security-Einstufung:** niedriges Risiko.

### nginx-1.29.5-no_Werror.patch
Build-Policy-Patch, keine Runtime-Logik. Indirekt riskant, weil Warnungen leichter übersehen werden.
**Security-Einstufung:** niedriges Risiko.

### nginx-1.29.5-no_error_pages.patch
Error-Handling verändert/unterdrückt. Kann Schutzsignale/Diagnose verschlechtern, evtl. Info-Leak reduzieren oder erhöhen (kontextabhängig).
**Security-Einstufung:** unklar / manuell prüfen.

### nginx-1.29.5-no_pool.patch
Breitflächige Änderungen an Pool/Speicherverwaltung. Stark erhöhtes Risiko für UAF, leaks, invalid frees, race-nahe Lifetime-Bugs.
**Security-Einstufung:** kritisch.

### nginx-1.29.5-pcre_conf_opt.patch
Neue Build-Option für PCRE-Konfiguration. Risiko von unsicheren Build-Flags/Regex-Verhalten indirekt.
**Security-Einstufung:** unklar / manuell prüfen.

### nginx-1.29.5-privileged_agent_process.patch
### nginx-1.29.5-privileged_agent_process_connections.patch
### nginx-1.29.5-privileged_agent_process_thread_pool.patch
Ändert Prozessrechte/Privileged-Agent-Architektur inkl. Connection/Thread-Pool-Pfaden. Sehr hohe Angriffsflächen-Relevanz (privilege boundaries, IPC, FD handling, race conditions).
**Security-Einstufung:** hohes Risiko.

### nginx-1.29.5-proc_exit_handler.patch
Neuer Exit-Hook/API. Kann Modulexits beeinflussen; Memory-/Order-Risiken möglich.
**Security-Einstufung:** unklar / manuell prüfen.

### nginx-1.29.5-proxy_host_port_vars.patch
Neue Variablen in Proxy-Kontext; Header/Request-Routing nahe. Risiko: spoofing/misuse in Configs, aber meist kontrollierbar.
**Security-Einstufung:** unklar / manuell prüfen.

### nginx-1.29.5-proxy_ssl_verify_cb_yield.patch
### nginx-1.29.5-ssl_cert_cb_yield.patch
### nginx-1.29.5-ssl_client_hello_cb_yield.patch
### nginx-1.29.5-ssl_sess_cb_yield.patch
### nginx-1.29.5-quic_ssl_lua_yield.patch
Ändert TLS/SSL/QUIC Callback-Flows mit Yield/Async. Hohe Komplexität: Reentrancy, state confusion, verification bypass-Risiko, handshake deadlocks/DoS.
**Security-Einstufung:** hohes Risiko.

### nginx-1.29.5-resolver_conf_parsing.patch
Resolver-Parsing-Code geändert. Netzwerk-/Parsing-sensibel; kann robustheitssteigernd oder parser-bug-introduzierend sein.
**Security-Einstufung:** unklar / manuell prüfen.

### nginx-1.29.5-reuseport_close_unused_fds.patch
FD-Handling verändert. Kann leaks reduzieren (positiv), aber falsches Schließen kann Availability treffen.
**Security-Einstufung:** unklar / manuell prüfen.

### nginx-1.29.5-safe_resolver_ipv6_option.patch
Resolver-Optionen sicherer gemacht (laut Name). Parsing/Resolver bleibt sicherheitskritisch.
**Security-Einstufung:** unklar / manuell prüfen.

### nginx-1.29.5-server_header.patch
Header-Ausgabe/Branding geändert. Geringe direkte Security-Wirkung (Fingerprinting policy).
**Security-Einstufung:** niedriges Risiko.

### nginx-1.29.5-setting_args_invalidates_uri.patch
Request-Parsing/Konsistenzfix (`$args` invalidiert URI). Potenziell sicherheitsrelevant (Cache key, routing correctness).
**Security-Einstufung:** unklar / manuell prüfen.

### nginx-1.29.5-single_process_graceful_exit.patch
Prozess-/Signalpfad geändert. DoS/Shutdown-Verhalten betroffen.
**Security-Einstufung:** unklar / manuell prüfen.

### nginx-1.29.5-socket_cloexec.patch
FD/CLOEXEC-Schutzpfad. Eher Sicherheitsverbesserung (FD-Leaks in child exec).
**Security-Einstufung:** niedriges Risiko.

### nginx-1.29.5-stream_balancer_export.patch
Exportiert interne Stream-Balancer-Symbole/APIs; vergrößert Integrationsfläche.
**Security-Einstufung:** unklar / manuell prüfen.

### nginx-1.29.5-stream_proxy_get_next_upstream_tries.patch
### nginx-1.29.5-stream_proxy_timeout_fields.patch
Stream-Proxy Upstream-/Timeout-Pfade geändert. DoS-/Retry-/resource-control-relevant.
**Security-Einstufung:** unklar / manuell prüfen.

### nginx-1.29.5-stream_proxy_protocol_v2.patch
Proxy protocol v2 parsing/handling erweitert. Netzwerk-Parsing => mindestens manuell prüfen; potenzielle parser bugs.
**Security-Einstufung:** unklar / manuell prüfen.

### nginx-1.29.5-stream_ssl_preread_no_skip.patch
TLS preread parsing flow geändert; potenzielle parser/state corner cases.
**Security-Einstufung:** unklar / manuell prüfen.

### nginx-1.29.5-upstream_pipelining.patch
Upstream HTTP-Verhaltensänderung; kann Request/Response-Kopplung und Ressourcenverbrauch beeinflussen.
**Security-Einstufung:** unklar / manuell prüfen.

### nginx-1.29.5-upstream_timeout_fields.patch
Upstream timeout-Datenfelder erweitert; indirekte DoS-Steuerung/telemetry semantics.
**Security-Einstufung:** unklar / manuell prüfen.

### nginx-1.29.5-win32_max_err_str.patch
Win32 error string limit erhöht; String-/Buffer-Limit touched, aber begrenztes Risiko.
**Security-Einstufung:** unklar / manuell prüfen.

---

## Security-Tabelle (kompakt)

| Dateiname | Betroffene Komponente | Mögliche Schwachstellenklasse | Risiko-Einstufung | Begründung | Empfohlene Tests | Empfehlung |
|---|---|---|---|---|---|---|
| nginx-1.29.5-always_enable_cc_feature_tests.patch | Build/Toolchain | Fehlkonfiguration | niedriges Risiko | Plattformguards global überschrieben | Compiler-Matrix, smoke tests | überarbeiten |
| nginx-1.29.5-balancer_pool_max_retry.patch | HTTP upstream | DoS durch Retry-Fehlsteuerung | unklar / manuell prüfen | Notify/Retry-Semantik neu | failover fuzz, retry limits | manuell prüfen |
| nginx-1.29.5-balancer_status_code.patch | HTTP/Stream upstream | Error-path bypass | unklar / manuell prüfen | special-response Finalisierung geändert | status-code regression | manuell prüfen |
| nginx-1.29.5-builtin_error_page_footer.patch | HTTP special response | keine relevante Klasse | niedriges Risiko | nur Branding | basic regression | übernehmen |
| nginx-1.29.5-cache_manager_exit.patch | Process/cache manager | UAF/double-free/leak (order) | unklar / manuell prüfen | Exit-Cleanup-Pfad geändert | reload/quit stress + asan | manuell prüfen |
| nginx-1.29.5-daemon_destroy_pool.patch | Process/memory pool | Double-free/UAF | mittleres Risiko | explizites destroy vor exit | asan/lsan, daemon fork tests | überarbeiten |
| nginx-1.29.5-delayed_posted_events.patch | Event loop | CPU DoS/starvation | unklar / manuell prüfen | Poll-/Timer-Verhalten geändert | event-loop perf/stress | manuell prüfen |
| nginx-1.29.5-hash_overflow.patch | Core hash | Buffer/Integer overflow | niedriges Risiko | wirkt wie Schutzfix | hash boundary tests | übernehmen |
| nginx-1.29.5-init_cycle_pool_release.patch | Core lifecycle | UAF/double-free/leak | hohes Risiko | globale Pool-Lifetime geändert | full lifecycle + asan | nicht übernehmen |
| nginx-1.29.5-initialize_quic_transport_id_variable.patch | QUIC | Uninit memory/state | unklar / manuell prüfen | QUIC parsing-nah | quic interop + fuzz | manuell prüfen |
| nginx-1.29.5-intercept_error_log.patch | Logging | Log injection/data leak | mittleres Risiko | neuer interception-Pfad | malformed log payload tests | überarbeiten |
| nginx-1.29.5-larger_max_error_str.patch | Core logging | Buffer/limit handling | unklar / manuell prüfen | Limits geändert | long-string regression | manuell prüfen |
| nginx-1.29.5-log_escape_non_ascii.patch | HTTP log | Injection/encoding | niedriges Risiko | Escaping wird strenger | unicode/header fuzz | übernehmen |
| nginx-1.29.5-no_Werror.patch | Build | latent bug admission | niedriges Risiko | Warnungen werden toleriert | warning audit CI | überarbeiten |
| nginx-1.29.5-no_error_pages.patch | HTTP error handling | Fehlerpfad-Schwächung | unklar / manuell prüfen | error behavior geändert | 4xx/5xx regression | manuell prüfen |
| nginx-1.29.5-no_pool.patch | Core memory | UAF/double-free/leak/overflow | kritisch | invasive Memory-Architekturänderung | asan/ubsan/fuzz/stress | nicht übernehmen |
| nginx-1.29.5-pcre_conf_opt.patch | Build/regex | Regex DoS/unsafe opts | unklar / manuell prüfen | neue Build-Flags möglich | regex corpus perf tests | manuell prüfen |
| nginx-1.29.5-privileged_agent_process.patch | Process privileges | Priv-esc/race/FD misuse | hohes Risiko | neue privilege boundary | privilege separation tests | nicht übernehmen |
| nginx-1.29.5-privileged_agent_process_connections.patch | Process/conn | Priv-esc/DoS | hohes Risiko | privileged conn paths | IPC+FD stress tests | nicht übernehmen |
| nginx-1.29.5-privileged_agent_process_thread_pool.patch | Process/thread pool | Race/privilege misuse | hohes Risiko | privileged + threads | tsan + stress | nicht übernehmen |
| nginx-1.29.5-proc_exit_handler.patch | Core process API | UAF/order bugs | unklar / manuell prüfen | neuer exit hook | module unload tests | manuell prüfen |
| nginx-1.29.5-proxy_host_port_vars.patch | HTTP proxy | Header spoof/misrouting | unklar / manuell prüfen | neue vars in routing | header spoof regression | manuell prüfen |
| nginx-1.29.5-proxy_ssl_verify_cb_yield.patch | TLS verify callback | verify bypass/state confusion | hohes Risiko | async/yield im verify-flow | tls handshake fuzz | nicht übernehmen |
| nginx-1.29.5-quic_ssl_lua_yield.patch | QUIC/TLS | state confusion/deadlock | hohes Risiko | yield in critical callbacks | quic+tls race tests | nicht übernehmen |
| nginx-1.29.5-resolver_conf_parsing.patch | Resolver parser | Parser bug/overflow | unklar / manuell prüfen | parsing changed | resolv.conf fuzz | manuell prüfen |
| nginx-1.29.5-reuseport_close_unused_fds.patch | Socket/FD | FD misuse/DoS | unklar / manuell prüfen | fd-close logic changed | fd leak + churn tests | manuell prüfen |
| nginx-1.29.5-safe_resolver_ipv6_option.patch | Resolver | parser/validation bug | unklar / manuell prüfen | resolver option parsing | ipv6 option fuzz | manuell prüfen |
| nginx-1.29.5-server_header.patch | HTTP header filter | fingerprinting policy | niedriges Risiko | header cosmetics/policy | header regression | übernehmen |
| nginx-1.29.5-setting_args_invalidates_uri.patch | HTTP request parsing | request confusion/cache key | unklar / manuell prüfen | args/uri coherence fix | malformed URI tests | manuell prüfen |
| nginx-1.29.5-single_process_graceful_exit.patch | Process signals | shutdown DoS/race | unklar / manuell prüfen | signal flow changed | signal storm tests | manuell prüfen |
| nginx-1.29.5-socket_cloexec.patch | Core socket/exec | FD leak across exec | niedriges Risiko | close-on-exec hardening | fork/exec FD tests | übernehmen |
| nginx-1.29.5-ssl_cert_cb_yield.patch | TLS cert callback | state confusion/bypass | hohes Risiko | yield in cert callback | tls callback fuzz | nicht übernehmen |
| nginx-1.29.5-ssl_client_hello_cb_yield.patch | TLS client hello | parser/state bug | hohes Risiko | callback control-flow change | hello corpus fuzz | nicht übernehmen |
| nginx-1.29.5-ssl_sess_cb_yield.patch | TLS session callback | UAF/state confusion | hohes Risiko | async session callback path | resumption fuzz | nicht übernehmen |
| nginx-1.29.5-stream_balancer_export.patch | Stream upstream API | unsafe extension surface | unklar / manuell prüfen | exports internals | ABI/module regression | manuell prüfen |
| nginx-1.29.5-stream_proxy_get_next_upstream_tries.patch | Stream proxy | DoS via retry | unklar / manuell prüfen | retry semantics changed | stream failover stress | manuell prüfen |
| nginx-1.29.5-stream_proxy_protocol_v2.patch | Proxy protocol parser | parser overflow/confusion | unklar / manuell prüfen | network parsing touched | proxyv2 fuzz corpus | manuell prüfen |
| nginx-1.29.5-stream_proxy_timeout_fields.patch | Stream proxy | timeout misuse/DoS | unklar / manuell prüfen | timeout flow changed | timeout boundary tests | manuell prüfen |
| nginx-1.29.5-stream_ssl_preread_no_skip.patch | Stream TLS preread | parser/state confusion | unklar / manuell prüfen | preread behavior changed | preread fuzz tests | manuell prüfen |
| nginx-1.29.5-upstream_pipelining.patch | HTTP upstream | request smuggling/mixup/DoS | unklar / manuell prüfen | pipelining path changed | pipeline ordering fuzz | manuell prüfen |
| nginx-1.29.5-upstream_timeout_fields.patch | HTTP upstream | timeout/resource misuse | unklar / manuell prüfen | timeout fields changed | timeout regression | manuell prüfen |
| nginx-1.29.5-win32_max_err_str.patch | Win32 logging | buffer/limit handling | unklar / manuell prüfen | error string limit changed | long error string tests | manuell prüfen |

## Konkrete Security-Teststrategie (gesamt)

1. **Memory-Safety CI:** `asan + ubsan + lsan` für alle Prozess-/Pool-/Exit-Patches.
2. **Fuzzing:**
   - HTTP request line/headers, chunked, unusual encodings.
   - Stream + PROXY v2 parser corpora.
   - TLS client_hello/cert/verify/session callback Flows.
   - QUIC transport parameter parser.
   - Resolver config parser (`resolv.conf` Mutationen).
3. **DoS-Tests:**
   - Retry storms (HTTP/stream upstream), timeout edge cases.
   - Event-loop starvation/high wake-up scenarios.
   - FD exhaustion/reuseport churn/fork-exec leakage.
4. **Regression/Security Policy:**
   - Header handling, server tokens, error handling semantics.
   - Privilege boundary tests für privileged-agent Patches.
5. **Race/Threading:** TSAN auf thread-pool/privileged-agent Änderungen.

## Was noch fehlt (unklar)

- Exakter Upstream-Abgleich pro Patch (Commit-IDs, nginx 1.29.5 vs aktueller HEAD).
- Herkunft und Wartungsziel jedes Patches (OpenResty-spezifisch vs generisch).
- Ob lokale Drittmodule diese Patches zwingend benötigen.
