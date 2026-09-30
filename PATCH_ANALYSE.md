# Analyse aller `.patch`-Dateien für **Schutz-/Reverse-Proxy-Betrieb** (nginx/OpenResty)

## A) Gesamtübersicht (für dein Einsatzprofil)

- **Anzahl `.patch`-Dateien:** **42** (rekursiv, unter `nginx-patch/`).

### Für einen Schutz-Proxy am wichtigsten
- `hash_overflow`, `socket_cloexec`, `upstream_pipelining`, `setting_args_invalidates_uri`, `reuseport_close_unused_fds`, `safe_resolver_ipv6_option`, `cache_manager_exit`, `upstream_timeout_fields`, `stream_proxy_timeout_fields`, `resolver_conf_parsing`.
- Diese wirken direkt auf Stabilität, korrekten Request-Lifecycle, sichere Prozess-/FD-Grenzen und robuste Backend-Anbindung.

### Für TLS/SSL und sichere Frontend-Verbindungen am wichtigsten
- `socket_cloexec` (indirekt Hardening), `proxy_ssl_verify_cb_yield`, `ssl_cert_cb_yield`, `ssl_client_hello_cb_yield`, `ssl_sess_cb_yield`, `quic_ssl_lua_yield`.
- **Hinweis:** Die `*_yield`-Patches sind vor allem bei OpenResty-/Lua-Callbacks relevant; ohne solche Flows oft nicht nötig.

### Für Upstream-/Backend-Stabilität am wichtigsten
- `upstream_pipelining`, `upstream_timeout_fields`, `balancer_pool_max_retry`, `balancer_status_code`, `proxy_host_port_vars`, `stream_proxy_timeout_fields`, `stream_proxy_get_next_upstream_tries`, `stream_proxy_protocol_v2` (nur falls genutzt).

### Für Fehlerseiten/Blockseiten/kontrolliertes Error-Handling wichtig
- `no_error_pages`, `balancer_status_code`, `setting_args_invalidates_uri`, `cache_manager_exit`, `single_process_graceful_exit`.
- `builtin_error_page_footer` und `server_header` sind dagegen eher kosmetisch.

### Wahrscheinlich eher unwichtig für deinen Zweck
- `builtin_error_page_footer`, `server_header`, `no_Werror`, `pcre_conf_opt`, `always_enable_cc_feature_tests`, `win32_max_err_str`, `larger_max_error_str` (außer Logging-Detailbedarf).

### Besonders riskante Patches (nur bewusst übernehmen)
- `no_pool`, `delayed_posted_events`, `stream_proxy_protocol_v2`, `privileged_agent_process*`, gesamte TLS/QUIC-yield-Familie.

### Wahrscheinlich upgrade-kritisch (höhere nginx-Versionen)
- `no_pool`, `delayed_posted_events`, `privileged_agent_process*`, `stream_proxy_protocol_v2`, `socket_cloexec`, `upstream_timeout_fields`, `stream_proxy_timeout_fields`, TLS/QUIC-yield-Patches.

---

## B) Übersichtstabelle

| Dateiname | Typ | Relevanz für Schutz-/Proxybetrieb | Relevanz für Fehlerseiten / Blockseiten | Sicherheitsrelevanz | Risiko | Eignung für höhere Versionen | Kurzfazit |
|---|---|---|---|---|---|---|---|
| nginx-1.29.5-always_enable_cc_feature_tests.patch | Build-Anpassung | gering | keine | niedrig | niedrig | portierbar | Build-Konsistenz, kaum Runtime-Effekt |
| nginx-1.29.5-balancer_pool_max_retry.patch | Bugfix/Verhalten | hoch | indirekt | mittel | mittel | mit Anpassungen | stabilere Retry-Entscheidungen |
| nginx-1.29.5-balancer_status_code.patch | Feature/Verhalten | hoch | hoch | mittel | mittel | mit Anpassungen | kontrollierte Finalisierung/Status |
| nginx-1.29.5-builtin_error_page_footer.patch | Branding | gering | mittel (Text) | niedrig | niedrig | portierbar | nur Footer-Branding |
| nginx-1.29.5-cache_manager_exit.patch | Bugfix | mittel | indirekt | niedrig | niedrig | wohl upstream | sauberes Prozessende |
| nginx-1.29.5-daemon_destroy_pool.patch | Stabilität/Workaround | gering | keine | niedrig | niedrig | unsicher | Debug/Leak-Cleanup |
| nginx-1.29.5-delayed_posted_events.patch | Sonderpatch/Event | mittel-hoch | indirekt | mittel | hoch | unsicher | Event-Reihenfolge ändert sich |
| nginx-1.29.5-hash_overflow.patch | Sicherheitsfix | sehr hoch | indirekt | hoch | niedrig-mittel | wohl upstream | Overflow-Risiko reduziert |
| nginx-1.29.5-init_cycle_pool_release.patch | Stabilität | mittel | indirekt | niedrig-mittel | mittel | mit Anpassungen | saubererer Lifecycle |
| nginx-1.29.5-initialize_quic_transport_id_variable.patch | Bugfix | mittel (bei QUIC) | keine | mittel | niedrig | wohl upstream | uninit-Wert verhindert |
| nginx-1.29.5-intercept_error_log.patch | Feature/API | mittel | indirekt | mittel | mittel | mit Anpassungen | besseres Log-Intercept |
| nginx-1.29.5-larger_max_error_str.patch | Logging | gering-mittel | indirekt | niedrig | niedrig | portierbar | längere Fehlermeldungen |
| nginx-1.29.5-log_escape_non_ascii.patch | Verhalten/Logging | mittel | indirekt | mittel | mittel | mit Anpassungen | robustere Log-Auswertung |
| nginx-1.29.5-no_Werror.patch | Build | gering | keine | niedrig | niedrig | portierbar | Build-Komfort |
| nginx-1.29.5-no_error_pages.patch | Feature/Error Handling | mittel-hoch | sehr hoch | mittel | mittel | mit Anpassungen | wichtig für kontrollierte Fehlerpfade |
| nginx-1.29.5-no_pool.patch | Sonderpatch/Speicher | potenziell hoch | indirekt | mittel | hoch | problematisch | tiefer Core-Eingriff |
| nginx-1.29.5-pcre_conf_opt.patch | Build | gering | keine | niedrig | niedrig | portierbar | configure-Option |
| nginx-1.29.5-privileged_agent_process.patch | Feature/Prozess | setup-abhängig | indirekt | hoch | hoch | unsicher | neuer privilegierter Prozess |
| nginx-1.29.5-privileged_agent_process_connections.patch | Feature/Prozess | setup-abhängig | keine | mittel | mittel | mit Anpassungen | Ergänzung zu privileged agent |
| nginx-1.29.5-privileged_agent_process_thread_pool.patch | Bugfix/Prozess | setup-abhängig | keine | mittel | mittel | mit Anpassungen | Ergänzung zu privileged agent |
| nginx-1.29.5-proc_exit_handler.patch | API/Erweiterbarkeit | mittel | indirekt | mittel | mittel | mit Anpassungen | Exit-Hook für Module |
| nginx-1.29.5-proxy_host_port_vars.patch | Verhaltensänderung | hoch | indirekt | mittel | mittel | mit Anpassungen | stabilere Proxy-Variablen |
| nginx-1.29.5-proxy_ssl_verify_cb_yield.patch | TLS/SSL-Verhalten | setup-abhängig hoch | keine | hoch | hoch | unsicher | async verify callback |
| nginx-1.29.5-quic_ssl_lua_yield.patch | QUIC/TLS-Verhalten | setup-abhängig hoch | keine | hoch | hoch | unsicher | async QUIC callback support |
| nginx-1.29.5-resolver_conf_parsing.patch | Feature/Resolver | hoch | indirekt | mittel | mittel | mit Anpassungen | lokale DNS-Resolver automatisiert |
| nginx-1.29.5-reuseport_close_unused_fds.patch | Stabilitätsfix | hoch | indirekt | hoch | mittel | wohl upstream | FD-Leaks vermeiden |
| nginx-1.29.5-safe_resolver_ipv6_option.patch | Bugfix/Resolver | hoch | keine | mittel | niedrig | wohl upstream | robuste resolver-Option |
| nginx-1.29.5-server_header.patch | Branding | gering | gering | niedrig | niedrig | portierbar | Header-Kosmetik |
| nginx-1.29.5-setting_args_invalidates_uri.patch | Bugfix | sehr hoch | hoch (korrekte Flows) | mittel-hoch | niedrig-mittel | wohl upstream | URI/Args-Konsistenz |
| nginx-1.29.5-single_process_graceful_exit.patch | Bugfix/Prozess | mittel | indirekt | niedrig-mittel | mittel | wohl upstream | sauberer single-mode shutdown |
| nginx-1.29.5-socket_cloexec.patch | Sicherheitsfix/Hardening | sehr hoch | indirekt | hoch | hoch | mit Anpassungen | FD-Grenzen über exec |
| nginx-1.29.5-ssl_cert_cb_yield.patch | TLS/SSL-Verhalten | setup-abhängig hoch | keine | hoch | hoch | unsicher | async cert callback |
| nginx-1.29.5-ssl_client_hello_cb_yield.patch | TLS/SSL-Verhalten | setup-abhängig hoch | keine | hoch | hoch | unsicher | async client hello |
| nginx-1.29.5-ssl_sess_cb_yield.patch | TLS/SSL-Verhalten | setup-abhängig hoch | keine | hoch | hoch | unsicher | async session callback |
| nginx-1.29.5-stream_balancer_export.patch | API/Erweiterbarkeit | setup-abhängig | indirekt | niedrig-mittel | mittel | mit Anpassungen | stream RR API export |
| nginx-1.29.5-stream_proxy_get_next_upstream_tries.patch | API/Feature | gering-mittel | keine | niedrig | niedrig | portierbar | Getter für retry-Limits |
| nginx-1.29.5-stream_proxy_protocol_v2.patch | Feature/Netzwerk | setup-abhängig hoch | indirekt | hoch | hoch | unsicher | großer PROXYv2/TLV-Block |
| nginx-1.29.5-stream_proxy_timeout_fields.patch | Stabilität/Timeout | hoch | indirekt | mittel | mittel | mit Anpassungen | konsistentere Stream-Timeouts |
| nginx-1.29.5-stream_ssl_preread_no_skip.patch | Bugfix/Stream | mittel-hoch | indirekt | mittel | mittel | wohl upstream | saubereres preread-Routing |
| nginx-1.29.5-upstream_pipelining.patch | Bugfix/Proxy | sehr hoch | indirekt | hoch | mittel | wohl upstream | verhindert unvollständige Upstream-Requests |
| nginx-1.29.5-upstream_timeout_fields.patch | Verhaltensänderung/Timeout | hoch | indirekt | mittel | mittel | mit Anpassungen | request-lokale Upstream-Timeouts |
| nginx-1.29.5-win32_max_err_str.patch | Logging/Windows | gering | keine | niedrig | niedrig | portierbar | Windows-Log-Komfort |

---

## C) Detailanalyse je Datei

### nginx-1.29.5-always_enable_cc_feature_tests.patch
- Betroffene Dateien/Funktionen: `auto/cc/conf` (Compiler-Featuretests).
- Technische Änderung: Featuretests werden immer ausgeführt.
- Verhalten vorher/nachher: vorher bedingt; nachher erzwungen.
- Relevanz für Schutz-/Proxybetrieb: gering, nur Build-Konsistenz.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: nur indirekt über reproduzierbaren Build.
- Relevanz für Fehlerseiten / Blockseiten: keine.
- Relevanz für Backend-Weiterleitung: keine direkte.
- Relevanz für TLS/SSL/Handshake: keine direkte.
- Relevanz für Logging/Betrieb: gering.
- Was passiert wahrscheinlich, wenn der Patch fehlt: evtl. inkonsistente Compile-Features.
- Praktische Einstufung: **EHER UNWICHTIG FÜR DIESES SZENARIO**.
- Betriebsrisiko: niedrig.
- Sicherheitsrelevanz: niedrig.
- Upgrade-Eignung für höhere Versionen: wahrscheinlich portierbar.
- Kurzfazit: Für Laufzeit-Schutzbetrieb kaum relevant. Als Build-Hygiene nützlich, aber nicht priorisiert.

### nginx-1.29.5-balancer_pool_max_retry.patch
- Betroffene Dateien/Funktionen: `src/http/ngx_http_upstream.c/.h`; `ngx_http_upstream_next`.
- Technische Änderung: notify-Callback bei gecachter Verbindungsstörung mit neuem Flag.
- Verhalten vorher/nachher: vorher weniger Fehlkontext; nachher explizites Signal an Balancer.
- Relevanz für Schutz-/Proxybetrieb: hoch (Retry/Fallback zu Backends).
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: indirekt, da geblockte/abgewiesene Flows trotzdem stabil an Upstream-Logik angebunden bleiben müssen.
- Relevanz für Fehlerseiten / Blockseiten: indirekt über weniger Fehlrouting.
- Relevanz für Backend-Weiterleitung: hoch.
- Relevanz für TLS/SSL/Handshake: keine direkte.
- Relevanz für Logging/Betrieb: mittel (klarere Fehlerpfade).
- Was passiert wahrscheinlich, wenn der Patch fehlt: instabilere Retry-Entscheidungen bei Keepalive-Fehlern.
- Praktische Einstufung: **SEHR WICHTIG FÜR SCHUTZ- UND PROXYBETRIEB**.
- Betriebsrisiko: mittel.
- Sicherheitsrelevanz: mittel.
- Upgrade-Eignung für höhere Versionen: nur mit Anpassungen portierbar.
- Kurzfazit: Für robustes Backend-Failover sinnvoll. Besonders relevant bei Last und Connection-Reuse.

### nginx-1.29.5-balancer_status_code.patch
- Betroffene Dateien/Funktionen: HTTP/Stream-Upstream-Dateien; `ngx_http_upstream_connect`, `ngx_stream_proxy_connect`.
- Technische Änderung: Balancer kann spezielle Statuscodes liefern und sofort finalisieren.
- Verhalten vorher/nachher: vorher mehr Standard-Retry/Fallback; nachher direkter Endstatus möglich.
- Relevanz für Schutz-/Proxybetrieb: hoch (kontrollierte Abbrüche/Antworten).
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: indirekt hoch, weil Security-Entscheidungen oft statuscodebasiert sind.
- Relevanz für Fehlerseiten / Blockseiten: hoch.
- Relevanz für Backend-Weiterleitung: mittel-hoch.
- Relevanz für TLS/SSL/Handshake: keine direkte.
- Relevanz für Logging/Betrieb: mittel.
- Was passiert wahrscheinlich, wenn der Patch fehlt: weniger präzise Steuerung von Error-/Abbruchpfaden.
- Praktische Einstufung: **SEHR WICHTIG FÜR SCHUTZ- UND PROXYBETRIEB**.
- Betriebsrisiko: mittel.
- Sicherheitsrelevanz: mittel.
- Upgrade-Eignung für höhere Versionen: nur mit Anpassungen portierbar.
- Kurzfazit: Gut für kontrolliertes Security/Error-Handling. Kann zentrale Flows verbessern, aber sauber testen.

### nginx-1.29.5-builtin_error_page_footer.patch
- Betroffene Dateien/Funktionen: `src/http/ngx_http_special_response.c`.
- Technische Änderung: Footer-Text auf built-in Fehlerseite von nginx auf openresty.
- Verhalten vorher/nachher: rein kosmetische Textänderung.
- Relevanz für Schutz-/Proxybetrieb: gering.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: keine funktionale.
- Relevanz für Fehlerseiten / Blockseiten: nur optisch.
- Relevanz für Backend-Weiterleitung: keine.
- Relevanz für TLS/SSL/Handshake: keine.
- Relevanz für Logging/Betrieb: keine.
- Was passiert wahrscheinlich, wenn der Patch fehlt: anderes Branding.
- Praktische Einstufung: **EHER UNWICHTIG FÜR DIESES SZENARIO**.
- Betriebsrisiko: niedrig.
- Sicherheitsrelevanz: niedrig.
- Upgrade-Eignung für höhere Versionen: portierbar.
- Kurzfazit: Keine Schutzwirkung. Nur Branding.

### nginx-1.29.5-cache_manager_exit.patch
- Betroffene Dateien/Funktionen: `src/os/unix/ngx_process_cycle.c` (Cache-Manager-Exit).
- Technische Änderung: `exit(0)` ersetzt durch `ngx_worker_process_exit(cycle)`.
- Verhalten vorher/nachher: vorher harter Exit; nachher geordneter Cleanup-Pfad.
- Relevanz für Schutz-/Proxybetrieb: mittel (Prozessstabilität).
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: indirekt über stabilen Worker-/Process-Lifecycle.
- Relevanz für Fehlerseiten / Blockseiten: indirekt (sauberes Shutdown-Verhalten).
- Relevanz für Backend-Weiterleitung: indirekt.
- Relevanz für TLS/SSL/Handshake: keine direkte.
- Relevanz für Logging/Betrieb: mittel.
- Was passiert wahrscheinlich, wenn der Patch fehlt: weniger sauberer Exit, potenzielle Nebenwirkungen im Lifecycle.
- Praktische Einstufung: **SEHR WICHTIG FÜR SCHUTZ- UND PROXYBETRIEB**.
- Betriebsrisiko: niedrig.
- Sicherheitsrelevanz: niedrig.
- Upgrade-Eignung für höhere Versionen: wahrscheinlich schon enthalten / leicht portierbar.
- Kurzfazit: Kleiner, aber sinnvoller Stabilitätsfix. Für Dauerbetrieb empfehlenswert.

### nginx-1.29.5-daemon_destroy_pool.patch
- Betroffene Dateien/Funktionen: `src/os/unix/ngx_daemon.c`; `ngx_daemon`.
- Technische Änderung: zusätzliche Pool-Freigabe für Leak-Cleanup.
- Verhalten vorher/nachher: vorher potenziell Restallokationen; nachher cleaner (ASAN/Valgrind).
- Relevanz für Schutz-/Proxybetrieb: gering.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: keine direkte.
- Relevanz für Fehlerseiten / Blockseiten: keine.
- Relevanz für Backend-Weiterleitung: keine.
- Relevanz für TLS/SSL/Handshake: keine.
- Relevanz für Logging/Betrieb: gering (Debuggability).
- Was passiert wahrscheinlich, wenn der Patch fehlt: eher Tooling-Leaks, kaum Produktionsausfall.
- Praktische Einstufung: **EHER UNWICHTIG FÜR DIESES SZENARIO**.
- Betriebsrisiko: niedrig.
- Sicherheitsrelevanz: niedrig.
- Upgrade-Eignung für höhere Versionen: unsicher, manuell prüfen.
- Kurzfazit: Debug-/Hygienepatch. Für Schutzproxy-Funktion meist nebensächlich.

### nginx-1.29.5-delayed_posted_events.patch
- Betroffene Dateien/Funktionen: `src/event/ngx_event.c`, `src/event/ngx_event_posted.c/.h`.
- Technische Änderung: neue delayed-posted-event Queue und neue Abarbeitungslogik.
- Verhalten vorher/nachher: Event-Reihenfolge/Timing ändern sich spürbar.
- Relevanz für Schutz-/Proxybetrieb: mittel-hoch (unter Last und vielen Nebenmodulen).
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: indirekt hoch, weil Request-/Event-Reihenfolgen Security-Flows beeinflussen können.
- Relevanz für Fehlerseiten / Blockseiten: indirekt (korrekte/zeitige Auslieferung).
- Relevanz für Backend-Weiterleitung: mittel.
- Relevanz für TLS/SSL/Handshake: indirekt.
- Relevanz für Logging/Betrieb: mittel.
- Was passiert wahrscheinlich, wenn der Patch fehlt: anderes Event-Timing; potenziell andere Latenz-/Reihenfolgen.
- Praktische Einstufung: **NUR MIT VORSICHT EINSETZEN**.
- Betriebsrisiko: hoch.
- Sicherheitsrelevanz: mittel.
- Upgrade-Eignung für höhere Versionen: unsicher, manuell prüfen.
- Kurzfazit: Kann in speziellen OpenResty-Eventmustern wichtig sein. Für Upgrade/Regression einer der kritischsten Kandidaten.

### nginx-1.29.5-hash_overflow.patch
- Betroffene Dateien/Funktionen: `src/core/ngx_hash.c`; `ngx_hash_init`.
- Technische Änderung: zusätzlicher Schutz gegen Overflow-Randfall.
- Verhalten vorher/nachher: vorher potenzieller Grenzfehler; nachher robuster.
- Relevanz für Schutz-/Proxybetrieb: sehr hoch.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: indirekt hoch, da Stabilität der Request-Verarbeitung grundlegend ist.
- Relevanz für Fehlerseiten / Blockseiten: indirekt (Crashprävention).
- Relevanz für Backend-Weiterleitung: indirekt hoch.
- Relevanz für TLS/SSL/Handshake: keine direkte.
- Relevanz für Logging/Betrieb: mittel.
- Was passiert wahrscheinlich, wenn der Patch fehlt: potenzielle Speicherfehler/Instabilität in Grenzfällen.
- Praktische Einstufung: **SEHR WICHTIG FÜR SCHUTZ- UND PROXYBETRIEB**.
- Betriebsrisiko: niedrig-mittel.
- Sicherheitsrelevanz: hoch.
- Upgrade-Eignung für höhere Versionen: wahrscheinlich in neueren Versionen enthalten.
- Kurzfazit: Klassischer Sicherheits-/Stabilitätsfix. Für Front-Schutzsystem klar priorisiert.

### nginx-1.29.5-init_cycle_pool_release.patch
- Betroffene Dateien/Funktionen: `nginx.c`, `ngx_core.h`, `ngx_cycle.c`, `ngx_process_cycle.c`.
- Technische Änderung: init-cycle Pool-Lifecycle explizit gespeichert/freigegeben.
- Verhalten vorher/nachher: vorher unklarere Freigabe; nachher kontrollierter.
- Relevanz für Schutz-/Proxybetrieb: mittel.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: indirekt (Langzeitstabilität bei Reloads).
- Relevanz für Fehlerseiten / Blockseiten: indirekt.
- Relevanz für Backend-Weiterleitung: indirekt.
- Relevanz für TLS/SSL/Handshake: keine direkte.
- Relevanz für Logging/Betrieb: mittel.
- Was passiert wahrscheinlich, wenn der Patch fehlt: mögliche Leaks/Altzustände bei Reload-Szenarien.
- Praktische Einstufung: **WICHTIG JE NACH SETUP**.
- Betriebsrisiko: mittel.
- Sicherheitsrelevanz: niedrig-mittel.
- Upgrade-Eignung für höhere Versionen: mit Anpassungen portierbar.
- Kurzfazit: Für häufige Reload-Umgebungen sinnvoll. Bei statischen Setups weniger sichtbar.

### nginx-1.29.5-initialize_quic_transport_id_variable.patch
- Betroffene Dateien/Funktionen: `src/event/quic/ngx_event_quic_transport.c`.
- Technische Änderung: Initialisierung einer lokalen ID-Variable.
- Verhalten vorher/nachher: vorher potenziell uninitialisiert; nachher definiert.
- Relevanz für Schutz-/Proxybetrieb: nur bei QUIC relevant.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: indirekt, falls QUIC-Verkehr gefiltert/beobachtet wird.
- Relevanz für Fehlerseiten / Blockseiten: gering.
- Relevanz für Backend-Weiterleitung: gering.
- Relevanz für TLS/SSL/Handshake: mittel (QUIC-Transportpfad).
- Relevanz für Logging/Betrieb: gering-mittel.
- Was passiert wahrscheinlich, wenn der Patch fehlt: seltene QUIC-Randfehler möglich.
- Praktische Einstufung: **WICHTIG JE NACH SETUP**.
- Betriebsrisiko: niedrig.
- Sicherheitsrelevanz: mittel.
- Upgrade-Eignung für höhere Versionen: wahrscheinlich bereits enthalten.
- Kurzfazit: Kleiner QUIC-Bugfix. Nur mit aktivem QUIC relevant.

### nginx-1.29.5-intercept_error_log.patch
- Betroffene Dateien/Funktionen: `src/core/ngx_cycle.h`, `src/core/ngx_log.c`; zentraler Logger.
- Technische Änderung: Intercept-Handler für Error-Logs plus Reentrancy-Schutz.
- Verhalten vorher/nachher: vorher kein globaler Hook; nachher programmatisches Abfangen möglich.
- Relevanz für Schutz-/Proxybetrieb: mittel.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: hoch indirekt (Security-Events besser ausleitbar).
- Relevanz für Fehlerseiten / Blockseiten: indirekt über bessere Nachvollziehbarkeit.
- Relevanz für Backend-Weiterleitung: gering.
- Relevanz für TLS/SSL/Handshake: keine direkte.
- Relevanz für Logging/Betrieb: hoch.
- Was passiert wahrscheinlich, wenn der Patch fehlt: weniger flexible Incident-Response-Integration.
- Praktische Einstufung: **SEHR WICHTIG FÜR SCHUTZ- UND PROXYBETRIEB**.
- Betriebsrisiko: mittel.
- Sicherheitsrelevanz: mittel.
- Upgrade-Eignung für höhere Versionen: nur mit Anpassungen portierbar.
- Kurzfazit: Für SOC/IR-nahe Logs nützlich. Kein Pflichtpatch für Basis-Proxy, aber operativ wertvoll.

### nginx-1.29.5-larger_max_error_str.patch
- Betroffene Dateien/Funktionen: `src/core/ngx_log.h`.
- Technische Änderung: größere maximale Error-String-Länge.
- Verhalten vorher/nachher: vorher evtl. truncation; nachher längere Meldungen.
- Relevanz für Schutz-/Proxybetrieb: gering-mittel.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: indirekt (vollständigere Fehltexte).
- Relevanz für Fehlerseiten / Blockseiten: gering.
- Relevanz für Backend-Weiterleitung: keine.
- Relevanz für TLS/SSL/Handshake: keine.
- Relevanz für Logging/Betrieb: mittel.
- Was passiert wahrscheinlich, wenn der Patch fehlt: abgeschnittene Error-Details.
- Praktische Einstufung: **WICHTIG JE NACH SETUP**.
- Betriebsrisiko: niedrig.
- Sicherheitsrelevanz: niedrig.
- Upgrade-Eignung für höhere Versionen: portierbar.
- Kurzfazit: Für Forensik/Incident-Analyse nützlich. Kein Kernpatch für Request-Verhalten.

### nginx-1.29.5-log_escape_non_ascii.patch
- Betroffene Dateien/Funktionen: `src/http/modules/ngx_http_log_module.c`.
- Technische Änderung: neue Direktive `log_escape_non_ascii` und Escape-Verhalten.
- Verhalten vorher/nachher: vorher potenziell rohe Nicht-ASCII-Ausgaben; nachher kontrollierter Escape.
- Relevanz für Schutz-/Proxybetrieb: mittel.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: hoch indirekt (Log-Parsing/Korrelation).
- Relevanz für Fehlerseiten / Blockseiten: indirekt.
- Relevanz für Backend-Weiterleitung: gering.
- Relevanz für TLS/SSL/Handshake: keine.
- Relevanz für Logging/Betrieb: hoch.
- Was passiert wahrscheinlich, wenn der Patch fehlt: schwierigeres SIEM-Parsing, evtl. Log-Artefakte.
- Praktische Einstufung: **SEHR WICHTIG FÜR SCHUTZ- UND PROXYBETRIEB**.
- Betriebsrisiko: mittel.
- Sicherheitsrelevanz: mittel.
- Upgrade-Eignung für höhere Versionen: mit Anpassungen portierbar.
- Kurzfazit: Für saubere Security-Logs sinnvoll. Vor Rollout Logparser testen.

### nginx-1.29.5-no_Werror.patch
- Betroffene Dateien/Funktionen: `auto/cc/clang`, `gcc`, `icc`.
- Technische Änderung: `-Werror` deaktiviert.
- Verhalten vorher/nachher: vorher Build bricht bei Warnungen ab; nachher toleranter.
- Relevanz für Schutz-/Proxybetrieb: gering.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: keine.
- Relevanz für Fehlerseiten / Blockseiten: keine.
- Relevanz für Backend-Weiterleitung: keine.
- Relevanz für TLS/SSL/Handshake: keine.
- Relevanz für Logging/Betrieb: keine direkte.
- Was passiert wahrscheinlich, wenn der Patch fehlt: strengere Builds.
- Praktische Einstufung: **EHER UNWICHTIG FÜR DIESES SZENARIO**.
- Betriebsrisiko: niedrig.
- Sicherheitsrelevanz: niedrig.
- Upgrade-Eignung für höhere Versionen: portierbar.
- Kurzfazit: Build-Policy, nicht Laufzeit-Schutz. Nur CI/Toolchain-Komfort.

### nginx-1.29.5-no_error_pages.patch
- Betroffene Dateien/Funktionen: `src/http/ngx_http_core_module.c`; error_page/no_error_pages Logik.
- Technische Änderung: neue Direktive `no_error_pages`, Konfliktregeln mit `error_page`.
- Verhalten vorher/nachher: vorher nur error_page-Mechanik; nachher explizites Abschalten möglich.
- Relevanz für Schutz-/Proxybetrieb: mittel-hoch.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: hoch indirekt (Block-/Deny-Reaktionen).
- Relevanz für Fehlerseiten / Blockseiten: sehr hoch.
- Relevanz für Backend-Weiterleitung: mittel.
- Relevanz für TLS/SSL/Handshake: keine.
- Relevanz für Logging/Betrieb: mittel.
- Was passiert wahrscheinlich, wenn der Patch fehlt: geringere Steuerbarkeit von Fehler-/Blockseitenpfaden.
- Praktische Einstufung: **SEHR WICHTIG FÜR SCHUTZ- UND PROXYBETRIEB**.
- Betriebsrisiko: mittel.
- Sicherheitsrelevanz: mittel.
- Upgrade-Eignung für höhere Versionen: mit Anpassungen portierbar.
- Kurzfazit: Für kontrollierte Fehler- und Blockantworten relevant. Passt gut zu Schutz-Gateway-Anforderungen.

### nginx-1.29.5-no_pool.patch
- Betroffene Dateien/Funktionen: `ngx_palloc.c/.h`, `ngx_array.c/.h`, `nginx.h`.
- Technische Änderung: tiefe Änderungen am Pool-/Allocator-Verhalten.
- Verhalten vorher/nachher: vorher klassische nginx-Pools; nachher alternative Allokations-/Free-Strategie.
- Relevanz für Schutz-/Proxybetrieb: potenziell groß, aber riskant.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: indirekt hoch (Stabilität unter Last).
- Relevanz für Fehlerseiten / Blockseiten: indirekt.
- Relevanz für Backend-Weiterleitung: indirekt hoch (Memory-Stabilität).
- Relevanz für TLS/SSL/Handshake: indirekt.
- Relevanz für Logging/Betrieb: indirekt über Stabilität.
- Was passiert wahrscheinlich, wenn der Patch fehlt: Standard-nginx-Memoryverhalten.
- Praktische Einstufung: **NUR MIT VORSICHT EINSETZEN**.
- Betriebsrisiko: hoch.
- Sicherheitsrelevanz: mittel.
- Upgrade-Eignung für höhere Versionen: wahrscheinlich problematisch/inkompatibel.
- Kurzfazit: Sehr invasiver Sonderpatch. Für Schutzproxy nur mit umfangreichen Last-/Regressionstests vertretbar.

### nginx-1.29.5-pcre_conf_opt.patch
- Betroffene Dateien/Funktionen: `auto/options`.
- Technische Änderung: neues configure-Flag `--with-pcre-conf-opt`.
- Verhalten vorher/nachher: mehr Build-Optionen für PCRE.
- Relevanz für Schutz-/Proxybetrieb: gering.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: höchstens indirekt über Build-Features.
- Relevanz für Fehlerseiten / Blockseiten: keine.
- Relevanz für Backend-Weiterleitung: keine.
- Relevanz für TLS/SSL/Handshake: keine.
- Relevanz für Logging/Betrieb: keine direkte.
- Was passiert wahrscheinlich, wenn der Patch fehlt: weniger PCRE-Build-Tuning.
- Praktische Einstufung: **EHER UNWICHTIG FÜR DIESES SZENARIO**.
- Betriebsrisiko: niedrig.
- Sicherheitsrelevanz: niedrig.
- Upgrade-Eignung für höhere Versionen: portierbar.
- Kurzfazit: Build-Komfort. Für Laufzeit-Schutzbetrieb kaum relevant.

### nginx-1.29.5-privileged_agent_process.patch
- Betroffene Dateien/Funktionen: `nginx.c`, `ngx_cycle.h`, `ngx_process_cycle.c/.h`.
- Technische Änderung: neuer privilegierter Agent-Prozess mit eigenem Cycle.
- Verhalten vorher/nachher: vorher kein solcher Prozesstyp; nachher zusätzliche Privilege-Komponente.
- Relevanz für Schutz-/Proxybetrieb: setup-abhängig.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: indirekt (kann Integrationen ermöglichen), aber auch neue Angriffsfläche.
- Relevanz für Fehlerseiten / Blockseiten: indirekt.
- Relevanz für Backend-Weiterleitung: indirekt.
- Relevanz für TLS/SSL/Handshake: indirekt.
- Relevanz für Logging/Betrieb: mittel.
- Was passiert wahrscheinlich, wenn der Patch fehlt: kein privileged-agent-Feature.
- Praktische Einstufung: **NUR MIT VORSICHT EINSETZEN**.
- Betriebsrisiko: hoch.
- Sicherheitsrelevanz: hoch.
- Upgrade-Eignung für höhere Versionen: unsicher, manuell prüfen.
- Kurzfazit: Architektur-Sonderfall mit Privilege-Risiko. Nur einsetzen, wenn der konkrete Nutzen belegt ist.

### nginx-1.29.5-privileged_agent_process_connections.patch
- Betroffene Dateien/Funktionen: `nginx.c`, `ngx_cycle.h`, `ngx_process_cycle.c`.
- Technische Änderung: konfigurierbare Connection-Anzahl für privileged agent.
- Verhalten vorher/nachher: vorher fixer Wert; nachher konfigurierbar/validiert.
- Relevanz für Schutz-/Proxybetrieb: nur falls privileged agent genutzt.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: indirekt.
- Relevanz für Fehlerseiten / Blockseiten: keine direkte.
- Relevanz für Backend-Weiterleitung: gering.
- Relevanz für TLS/SSL/Handshake: keine direkte.
- Relevanz für Logging/Betrieb: gering-mittel.
- Was passiert wahrscheinlich, wenn der Patch fehlt: weniger Steuerung im Sonderprozess.
- Praktische Einstufung: **WICHTIG JE NACH SETUP**.
- Betriebsrisiko: mittel.
- Sicherheitsrelevanz: mittel.
- Upgrade-Eignung für höhere Versionen: mit Anpassungen portierbar.
- Kurzfazit: Folgepatch zum privileged-agent-Stack. Für klassische Schutzproxys meist nicht nötig.

### nginx-1.29.5-privileged_agent_process_thread_pool.patch
- Betroffene Dateien/Funktionen: `src/core/ngx_thread_pool.c`.
- Technische Änderung: Threadpool-Init berücksichtigt privileged-agent-Status.
- Verhalten vorher/nachher: vorher keine Sonderbehandlung; nachher angepasste Threadpool-Logik.
- Relevanz für Schutz-/Proxybetrieb: nur mit privileged agent.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: indirekt.
- Relevanz für Fehlerseiten / Blockseiten: keine.
- Relevanz für Backend-Weiterleitung: keine direkte.
- Relevanz für TLS/SSL/Handshake: keine.
- Relevanz für Logging/Betrieb: gering.
- Was passiert wahrscheinlich, wenn der Patch fehlt: potenzielle Inkonsistenz im Sonderprozess.
- Praktische Einstufung: **WICHTIG JE NACH SETUP**.
- Betriebsrisiko: mittel.
- Sicherheitsrelevanz: mittel.
- Upgrade-Eignung für höhere Versionen: mit Anpassungen portierbar.
- Kurzfazit: Relevanz nur im privileged-agent-Kontext. Sonst praktisch ohne Effekt.

### nginx-1.29.5-proc_exit_handler.patch
- Betroffene Dateien/Funktionen: `ngx_cycle.c`, `ngx_process.c/.h`.
- Technische Änderung: neuer globaler Prozess-Exit-Handler-Hook.
- Verhalten vorher/nachher: vorher keine zentrale Hook-Stelle; nachher erweiterbar.
- Relevanz für Schutz-/Proxybetrieb: mittel.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: indirekt nützlich für Integration/Telemetrie.
- Relevanz für Fehlerseiten / Blockseiten: indirekt.
- Relevanz für Backend-Weiterleitung: keine direkte.
- Relevanz für TLS/SSL/Handshake: keine.
- Relevanz für Logging/Betrieb: mittel.
- Was passiert wahrscheinlich, wenn der Patch fehlt: weniger Integrationspunkte.
- Praktische Einstufung: **WICHTIG JE NACH SETUP**.
- Betriebsrisiko: mittel.
- Sicherheitsrelevanz: mittel.
- Upgrade-Eignung für höhere Versionen: mit Anpassungen portierbar.
- Kurzfazit: Für modulare Plattformen nützlich. Für reinen Reverse-Proxy nicht zwingend.

### nginx-1.29.5-proxy_host_port_vars.patch
- Betroffene Dateien/Funktionen: `src/http/modules/ngx_http_proxy_module.c` (Proxy-Variablenflags).
- Technische Änderung: `proxy_host`, `proxy_port`, `proxy_add_x_forwarded_for` Flags angepasst.
- Verhalten vorher/nachher: vorher stärkere Caching-/Unveränderlichkeitsannahmen; nachher dynamischer.
- Relevanz für Schutz-/Proxybetrieb: hoch.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: indirekt hoch (korrekte Header/Variablen für Entscheidungen).
- Relevanz für Fehlerseiten / Blockseiten: indirekt.
- Relevanz für Backend-Weiterleitung: hoch.
- Relevanz für TLS/SSL/Handshake: gering indirekt.
- Relevanz für Logging/Betrieb: mittel.
- Was passiert wahrscheinlich, wenn der Patch fehlt: subtile Inkonsistenzen in dynamischen Proxy-Setups.
- Praktische Einstufung: **SEHR WICHTIG FÜR SCHUTZ- UND PROXYBETRIEB**.
- Betriebsrisiko: mittel.
- Sicherheitsrelevanz: mittel.
- Upgrade-Eignung für höhere Versionen: mit Anpassungen portierbar.
- Kurzfazit: Für dynamische Reverse-Proxy-Flows wichtig. Hilft, falsche Backend-Routen/Headers zu vermeiden.

### nginx-1.29.5-proxy_ssl_verify_cb_yield.patch
- Betroffene Dateien/Funktionen: `ngx_event_openssl.c/.h`, `ngx_stream_proxy_module.c`.
- Technische Änderung: async Behandlung von `SSL_ERROR_WANT_RETRY_VERIFY`.
- Verhalten vorher/nachher: vorher eher synchroner Pfad; nachher `NGX_AGAIN` mit Event-Rearm.
- Relevanz für Schutz-/Proxybetrieb: hoch, aber nur wenn solche SSL-Callbacks genutzt werden.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: indirekt (sichere TLS-Zulassung vor Request-Inspektion).
- Relevanz für Fehlerseiten / Blockseiten: gering.
- Relevanz für Backend-Weiterleitung: mittel indirekt.
- Relevanz für TLS/SSL/Handshake: sehr hoch.
- Relevanz für Logging/Betrieb: mittel.
- Was passiert wahrscheinlich, wenn der Patch fehlt: bestimmte async Verify-Flows funktionieren nicht stabil.
- Praktische Einstufung: **WICHTIG JE NACH SETUP**.
- Betriebsrisiko: hoch.
- Sicherheitsrelevanz: hoch.
- Upgrade-Eignung für höhere Versionen: unsicher, manuell prüfen.
- Kurzfazit: Für Lua/async-TLS potenziell essenziell. Sonst eher nicht nötig und riskant.

### nginx-1.29.5-quic_ssl_lua_yield.patch
- Betroffene Dateien/Funktionen: QUIC-Dateien inkl. `ngx_quic_handshake`.
- Technische Änderung: zusätzliche WANT-* TLS-Zustände im QUIC-Handshake akzeptiert.
- Verhalten vorher/nachher: vorher strenger; nachher async-freundlicher.
- Relevanz für Schutz-/Proxybetrieb: nur bei QUIC/HTTP3 relevant.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: indirekt, wenn QUIC-Traffic durch Sicherheitsgateway läuft.
- Relevanz für Fehlerseiten / Blockseiten: gering.
- Relevanz für Backend-Weiterleitung: gering-mittel.
- Relevanz für TLS/SSL/Handshake: sehr hoch.
- Relevanz für Logging/Betrieb: mittel.
- Was passiert wahrscheinlich, wenn der Patch fehlt: QUIC + async callback-Szenarien können scheitern.
- Praktische Einstufung: **WICHTIG JE NACH SETUP**.
- Betriebsrisiko: hoch.
- Sicherheitsrelevanz: hoch.
- Upgrade-Eignung für höhere Versionen: unsicher, manuell prüfen.
- Kurzfazit: Spezialpatch für QUIC-Ökosystem. Nur mit QUIC+OpenResty-Callbacks relevant.

### nginx-1.29.5-resolver_conf_parsing.patch
- Betroffene Dateien/Funktionen: `src/core/ngx_resolver.c`.
- Technische Änderung: `resolver local=...` parst resolv.conf (inkl. Pfadoption).
- Verhalten vorher/nachher: vorher manuelle Resolverpflege; nachher automatische Übernahme möglich.
- Relevanz für Schutz-/Proxybetrieb: hoch.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: indirekt hoch (Domain-/API-Lookups, externe Services).
- Relevanz für Fehlerseiten / Blockseiten: indirekt (Fallback/Fehlerpfade bei DNS-Problemen).
- Relevanz für Backend-Weiterleitung: hoch.
- Relevanz für TLS/SSL/Handshake: indirekt (OCSP/Upstream-DNS).
- Relevanz für Logging/Betrieb: mittel.
- Was passiert wahrscheinlich, wenn der Patch fehlt: mehr manueller Resolver-Aufwand, potenziell Konfigdrift.
- Praktische Einstufung: **SEHR WICHTIG FÜR SCHUTZ- UND PROXYBETRIEB**.
- Betriebsrisiko: mittel.
- Sicherheitsrelevanz: mittel.
- Upgrade-Eignung für höhere Versionen: mit Anpassungen portierbar.
- Kurzfazit: Operativ nützlich für robuste DNS-Pfade. Parser-Randfälle trotzdem testen.

### nginx-1.29.5-reuseport_close_unused_fds.patch
- Betroffene Dateien/Funktionen: `ngx_connection.c`, `ngx_event.c`.
- Technische Änderung: ungenutzte REUSEPORT-FDs werden explizit geschlossen.
- Verhalten vorher/nachher: vorher potenzielle offene FDs; nachher sauberer FD-Zustand.
- Relevanz für Schutz-/Proxybetrieb: hoch.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: indirekt (stabiler Frontend-Betrieb unter Last).
- Relevanz für Fehlerseiten / Blockseiten: indirekt.
- Relevanz für Backend-Weiterleitung: indirekt.
- Relevanz für TLS/SSL/Handshake: indirekt.
- Relevanz für Logging/Betrieb: mittel.
- Was passiert wahrscheinlich, wenn der Patch fehlt: höhere Chance auf FD-Leak-/Betriebsartefakte.
- Praktische Einstufung: **SEHR WICHTIG FÜR SCHUTZ- UND PROXYBETRIEB**.
- Betriebsrisiko: mittel.
- Sicherheitsrelevanz: hoch.
- Upgrade-Eignung für höhere Versionen: wahrscheinlich bereits enthalten / leicht portierbar.
- Kurzfazit: Solider Hardening-/Stabilitätsfix. Für hochlastige Frontends sehr sinnvoll.

### nginx-1.29.5-safe_resolver_ipv6_option.patch
- Betroffene Dateien/Funktionen: `src/core/ngx_resolver.c`.
- Technische Änderung: `ipv6=off` bleibt erlaubt, wenn Build ohne IPv6 erfolgt.
- Verhalten vorher/nachher: vorher unnötiger Konfigfehler möglich; nachher tolerant.
- Relevanz für Schutz-/Proxybetrieb: hoch (robuste Deployment-Konfigs).
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: indirekt (stabile Startup-/Reload-Pfade).
- Relevanz für Fehlerseiten / Blockseiten: gering.
- Relevanz für Backend-Weiterleitung: mittel (Resolververfügbarkeit).
- Relevanz für TLS/SSL/Handshake: indirekt.
- Relevanz für Logging/Betrieb: mittel.
- Was passiert wahrscheinlich, wenn der Patch fehlt: Config kann in bestimmten Builds unnötig fehlschlagen.
- Praktische Einstufung: **SEHR WICHTIG FÜR SCHUTZ- UND PROXYBETRIEB**.
- Betriebsrisiko: niedrig.
- Sicherheitsrelevanz: mittel.
- Upgrade-Eignung für höhere Versionen: wahrscheinlich bereits enthalten.
- Kurzfazit: Kleiner, aber praxisstarker Robustheitsfix. Geringes Risiko, hoher Betriebsnutzen.

### nginx-1.29.5-server_header.patch
- Betroffene Dateien/Funktionen: `nginx.h`, HTTP/2-/HTTP/3-Headerfilter.
- Technische Änderung: Server-Header/Version auf openresty angepasst.
- Verhalten vorher/nachher: Identitätstext geändert.
- Relevanz für Schutz-/Proxybetrieb: gering.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: keine funktionale.
- Relevanz für Fehlerseiten / Blockseiten: gering (Darstellung).
- Relevanz für Backend-Weiterleitung: keine.
- Relevanz für TLS/SSL/Handshake: keine.
- Relevanz für Logging/Betrieb: gering.
- Was passiert wahrscheinlich, wenn der Patch fehlt: Header zeigt nginx.
- Praktische Einstufung: **EHER UNWICHTIG FÜR DIESES SZENARIO**.
- Betriebsrisiko: niedrig.
- Sicherheitsrelevanz: niedrig.
- Upgrade-Eignung für höhere Versionen: portierbar.
- Kurzfazit: Branding, nicht Schutzlogik. Für Security-Betrieb kaum Bedeutung.

### nginx-1.29.5-setting_args_invalidates_uri.patch
- Betroffene Dateien/Funktionen: `src/http/ngx_http_variables.c` (Setter für `$args`).
- Technische Änderung: setzt `valid_unparsed_uri = 0`, wenn `$args` verändert wird.
- Verhalten vorher/nachher: vorher potenziell inkonsistent; nachher URI/Args konsistent.
- Relevanz für Schutz-/Proxybetrieb: sehr hoch.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: hoch indirekt (korrekter Request-Lifecycle vor Security-Entscheidungen).
- Relevanz für Fehlerseiten / Blockseiten: hoch (korrekte Umleitungen/Abweisungen).
- Relevanz für Backend-Weiterleitung: hoch.
- Relevanz für TLS/SSL/Handshake: keine.
- Relevanz für Logging/Betrieb: mittel.
- Was passiert wahrscheinlich, wenn der Patch fehlt: falsche/alte URI-Zustände, subtile Rewrite-/Proxyfehler.
- Praktische Einstufung: **SEHR WICHTIG FÜR SCHUTZ- UND PROXYBETRIEB**.
- Betriebsrisiko: niedrig-mittel.
- Sicherheitsrelevanz: mittel-hoch.
- Upgrade-Eignung für höhere Versionen: wahrscheinlich bereits enthalten.
- Kurzfazit: Wichtiger Konsistenzfix für sicherheitsnahe Request-Flows. Priorisiert übernehmen.

### nginx-1.29.5-single_process_graceful_exit.patch
- Betroffene Dateien/Funktionen: `ngx_process.c`, `ngx_process_cycle.c`.
- Technische Änderung: graceful quit im single-process Modus.
- Verhalten vorher/nachher: vorher eher hart; nachher geordneter Shutdown.
- Relevanz für Schutz-/Proxybetrieb: mittel (besonders Sonderbetriebsmodi).
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: indirekt.
- Relevanz für Fehlerseiten / Blockseiten: indirekt.
- Relevanz für Backend-Weiterleitung: indirekt.
- Relevanz für TLS/SSL/Handshake: keine direkte.
- Relevanz für Logging/Betrieb: mittel.
- Was passiert wahrscheinlich, wenn der Patch fehlt: abruptes Verhalten im single-mode.
- Praktische Einstufung: **WICHTIG JE NACH SETUP**.
- Betriebsrisiko: mittel.
- Sicherheitsrelevanz: niedrig-mittel.
- Upgrade-Eignung für höhere Versionen: wahrscheinlich bereits enthalten.
- Kurzfazit: Für `master_process off`/Debug-Betrieb sinnvoll. Im Standardbetrieb weniger kritisch.

### nginx-1.29.5-socket_cloexec.patch
- Betroffene Dateien/Funktionen: `auto/unix`, Resolver/Accept/Connect/Socket-Pfade, `ngx_socket.h`.
- Technische Änderung: `SOCK_CLOEXEC`/`FD_CLOEXEC` Detection und Anwendung.
- Verhalten vorher/nachher: vorher potenzieller FD-Vererbungsleak; nachher stärker geschlossen.
- Relevanz für Schutz-/Proxybetrieb: sehr hoch.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: indirekt hoch (stabile/sichere Prozessgrenzen).
- Relevanz für Fehlerseiten / Blockseiten: indirekt.
- Relevanz für Backend-Weiterleitung: mittel (saubere FD-Landschaft).
- Relevanz für TLS/SSL/Handshake: indirekt.
- Relevanz für Logging/Betrieb: hoch (schwer auffindbare FD-Probleme vermeiden).
- Was passiert wahrscheinlich, wenn der Patch fehlt: höheres Risiko von FD-Leaks über exec und Betriebsartefakten.
- Praktische Einstufung: **SEHR WICHTIG FÜR SCHUTZ- UND PROXYBETRIEB**.
- Betriebsrisiko: hoch (weil breit eingreifend, trotz Nutzen).
- Sicherheitsrelevanz: hoch.
- Upgrade-Eignung für höhere Versionen: nur mit Anpassungen portierbar.
- Kurzfazit: Hardening-relevant und praktisch wichtig. Beim Portieren besonders sorgfältig validieren.

### nginx-1.29.5-ssl_cert_cb_yield.patch
- Betroffene Dateien/Funktionen: `src/event/ngx_event_openssl.c`.
- Technische Änderung: async Behandlung von `SSL_ERROR_WANT_X509_LOOKUP`.
- Verhalten vorher/nachher: vorher synchron/fehlernäher; nachher async-fähig.
- Relevanz für Schutz-/Proxybetrieb: nur bei async TLS-Callbacks.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: indirekt, da TLS-Zulassung Vorstufe aller Security-Regeln.
- Relevanz für Fehlerseiten / Blockseiten: keine direkte.
- Relevanz für Backend-Weiterleitung: indirekt.
- Relevanz für TLS/SSL/Handshake: sehr hoch.
- Relevanz für Logging/Betrieb: mittel.
- Was passiert wahrscheinlich, wenn der Patch fehlt: TLS-Callback-Sonderfälle können fehlschlagen.
- Praktische Einstufung: **WICHTIG JE NACH SETUP**.
- Betriebsrisiko: hoch.
- Sicherheitsrelevanz: hoch.
- Upgrade-Eignung für höhere Versionen: unsicher, manuell prüfen.
- Kurzfazit: Für spezielle TLS-Architekturen relevant, sonst entbehrlich. Handshake-Regressionen aktiv testen.

### nginx-1.29.5-ssl_client_hello_cb_yield.patch
- Betroffene Dateien/Funktionen: `src/event/ngx_event_openssl.c`.
- Technische Änderung: async Support für `SSL_ERROR_WANT_CLIENT_HELLO_CB`.
- Verhalten vorher/nachher: vorher weniger callback-freundlich; nachher async-fähig.
- Relevanz für Schutz-/Proxybetrieb: nur bei entsprechenden TLS-Callbacks.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: indirekt.
- Relevanz für Fehlerseiten / Blockseiten: keine direkte.
- Relevanz für Backend-Weiterleitung: indirekt.
- Relevanz für TLS/SSL/Handshake: sehr hoch.
- Relevanz für Logging/Betrieb: mittel.
- Was passiert wahrscheinlich, wenn der Patch fehlt: ClientHello-basierte Speziallogik kann brechen.
- Praktische Einstufung: **WICHTIG JE NACH SETUP**.
- Betriebsrisiko: hoch.
- Sicherheitsrelevanz: hoch.
- Upgrade-Eignung für höhere Versionen: unsicher, manuell prüfen.
- Kurzfazit: Spezialpatch für fortgeschrittene TLS-Callbacks. Ohne Bedarf nicht priorisieren.

### nginx-1.29.5-ssl_sess_cb_yield.patch
- Betroffene Dateien/Funktionen: `src/event/ngx_event_openssl.c`.
- Technische Änderung: async Behandlung von `SSL_ERROR_PENDING_SESSION`.
- Verhalten vorher/nachher: vorher potenziell harte Fehler; nachher wartender Handshakepfad.
- Relevanz für Schutz-/Proxybetrieb: nur bei externen/async Session-Callbacks.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: indirekt.
- Relevanz für Fehlerseiten / Blockseiten: keine direkte.
- Relevanz für Backend-Weiterleitung: indirekt.
- Relevanz für TLS/SSL/Handshake: sehr hoch.
- Relevanz für Logging/Betrieb: mittel.
- Was passiert wahrscheinlich, wenn der Patch fehlt: Session-Resume-/Lookup-Sonderfälle instabil.
- Praktische Einstufung: **WICHTIG JE NACH SETUP**.
- Betriebsrisiko: hoch.
- Sicherheitsrelevanz: hoch.
- Upgrade-Eignung für höhere Versionen: unsicher, manuell prüfen.
- Kurzfazit: Nischenrelevant, aber in betroffenen Setups kritisch. Upgrade-Priorität hoch.

### nginx-1.29.5-stream_balancer_export.patch
- Betroffene Dateien/Funktionen: `ngx_stream_upstream_round_robin.c/.h`.
- Technische Änderung: Export bisher statischer RR-Funktionen.
- Verhalten vorher/nachher: vorher intern; nachher API für andere Module.
- Relevanz für Schutz-/Proxybetrieb: nur bei eigenen Stream-Erweiterungen.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: meist gering.
- Relevanz für Fehlerseiten / Blockseiten: indirekt.
- Relevanz für Backend-Weiterleitung: setup-abhängig.
- Relevanz für TLS/SSL/Handshake: keine direkte.
- Relevanz für Logging/Betrieb: gering.
- Was passiert wahrscheinlich, wenn der Patch fehlt: weniger Erweiterbarkeit.
- Praktische Einstufung: **WICHTIG JE NACH SETUP**.
- Betriebsrisiko: mittel.
- Sicherheitsrelevanz: niedrig-mittel.
- Upgrade-Eignung für höhere Versionen: mit Anpassungen portierbar.
- Kurzfazit: Modul-API-Patch. Für Standard-Schutzproxy selten zwingend.

### nginx-1.29.5-stream_proxy_get_next_upstream_tries.patch
- Betroffene Dateien/Funktionen: `src/stream/ngx_stream.h`, `ngx_stream_proxy_module.c`.
- Technische Änderung: Getter für `next_upstream_tries`.
- Verhalten vorher/nachher: vorher kein API-Zugriff; nachher verfügbar.
- Relevanz für Schutz-/Proxybetrieb: gering-mittel.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: gering.
- Relevanz für Fehlerseiten / Blockseiten: keine.
- Relevanz für Backend-Weiterleitung: gering indirekt.
- Relevanz für TLS/SSL/Handshake: keine.
- Relevanz für Logging/Betrieb: gering.
- Was passiert wahrscheinlich, wenn der Patch fehlt: weniger Erweiterungsoptionen.
- Praktische Einstufung: **EHER UNWICHTIG FÜR DIESES SZENARIO**.
- Betriebsrisiko: niedrig.
- Sicherheitsrelevanz: niedrig.
- Upgrade-Eignung für höhere Versionen: portierbar.
- Kurzfazit: Kleine API-Erweiterung. Für klassischen Schutz-Proxy kaum entscheidend.

### nginx-1.29.5-stream_proxy_protocol_v2.patch
- Betroffene Dateien/Funktionen: `ngx_proxy_protocol.c/.h`, stream/mail proxy-Dateien.
- Technische Änderung: umfassende PROXYv2-Implementierung inkl. TLVs (auch SSL-Metadaten).
- Verhalten vorher/nachher: vorher weniger Metadaten/Protokollumfang; nachher stark erweitert.
- Relevanz für Schutz-/Proxybetrieb: hoch, **wenn** PROXYv2 in Infrastruktur verwendet wird.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: indirekt hoch (korrekte Client-Kontextweitergabe).
- Relevanz für Fehlerseiten / Blockseiten: indirekt.
- Relevanz für Backend-Weiterleitung: sehr hoch (Transport-Metadaten).
- Relevanz für TLS/SSL/Handshake: mittel (SSL-TLVs transportseitig).
- Relevanz für Logging/Betrieb: mittel-hoch.
- Was passiert wahrscheinlich, wenn der Patch fehlt: fehlende PROXYv2/TLV-Funktionen, evtl. falscher Clientkontext.
- Praktische Einstufung: **WICHTIG JE NACH SETUP** (und bei Aktivierung **nur mit Vorsicht**).
- Betriebsrisiko: hoch.
- Sicherheitsrelevanz: hoch.
- Upgrade-Eignung für höhere Versionen: unsicher, manuell prüfen.
- Kurzfazit: Sehr nützlich in PROXYv2-LB-Ketten. Gleichzeitig einer der portierungs- und regressionskritischsten Patches.

### nginx-1.29.5-stream_proxy_timeout_fields.patch
- Betroffene Dateien/Funktionen: `src/stream/ngx_stream.h`, `ngx_stream_proxy_module.c`.
- Technische Änderung: Timeoutfelder im Session-Kontext statt nur srv_conf.
- Verhalten vorher/nachher: vorher weniger kontextstabil; nachher konsistenter je Session.
- Relevanz für Schutz-/Proxybetrieb: hoch.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: indirekt (verlässliche Verbindungsabbrüche).
- Relevanz für Fehlerseiten / Blockseiten: indirekt.
- Relevanz für Backend-Weiterleitung: hoch.
- Relevanz für TLS/SSL/Handshake: indirekt.
- Relevanz für Logging/Betrieb: mittel.
- Was passiert wahrscheinlich, wenn der Patch fehlt: weniger deterministische Timeoutpfade.
- Praktische Einstufung: **SEHR WICHTIG FÜR SCHUTZ- UND PROXYBETRIEB**.
- Betriebsrisiko: mittel.
- Sicherheitsrelevanz: mittel.
- Upgrade-Eignung für höhere Versionen: mit Anpassungen portierbar.
- Kurzfazit: Für stabile Backend-Kommunikation relevant. Besonders bei Last/Retries sinnvoll.

### nginx-1.29.5-stream_ssl_preread_no_skip.patch
- Betroffene Dateien/Funktionen: `src/stream/ngx_stream_ssl_preread_module.c`.
- Technische Änderung: angepasstes Return-Verhalten im preread-Handler.
- Verhalten vorher/nachher: vorher mögliche skip-Inkonsistenz; nachher klareres Weiterreichen.
- Relevanz für Schutz-/Proxybetrieb: mittel-hoch (bei SNI-basiertem Routing).
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: indirekt (richtige Zielzuordnung vor Security-Pipelines).
- Relevanz für Fehlerseiten / Blockseiten: indirekt.
- Relevanz für Backend-Weiterleitung: hoch in preread-Setups.
- Relevanz für TLS/SSL/Handshake: mittel (SNI-Auswertung).
- Relevanz für Logging/Betrieb: mittel.
- Was passiert wahrscheinlich, wenn der Patch fehlt: Fehlrouten/Randfehler im preread-Pfad.
- Praktische Einstufung: **SEHR WICHTIG FÜR SCHUTZ- UND PROXYBETRIEB** (wenn `ssl_preread` aktiv).
- Betriebsrisiko: mittel.
- Sicherheitsrelevanz: mittel.
- Upgrade-Eignung für höhere Versionen: wahrscheinlich bereits enthalten.
- Kurzfazit: Kleiner, praxisrelevanter Routingfix. Für SNI-L4-Proxys wichtig.

### nginx-1.29.5-upstream_pipelining.patch
- Betroffene Dateien/Funktionen: `src/http/ngx_http_upstream.c`.
- Technische Änderung: Dummy-Handler erst nach vollständig gesendetem Request-Body.
- Verhalten vorher/nachher: vorher potenziell zu frühes Umschalten; nachher korrekt.
- Relevanz für Schutz-/Proxybetrieb: sehr hoch.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: indirekt hoch (korrekte Weiterleitung nach Security-Entscheidung).
- Relevanz für Fehlerseiten / Blockseiten: indirekt (weniger Backendretry-/502-Sonderfälle).
- Relevanz für Backend-Weiterleitung: sehr hoch.
- Relevanz für TLS/SSL/Handshake: keine direkte.
- Relevanz für Logging/Betrieb: mittel.
- Was passiert wahrscheinlich, wenn der Patch fehlt: unvollständige Upstream-Requests/Hänger möglich.
- Praktische Einstufung: **SEHR WICHTIG FÜR SCHUTZ- UND PROXYBETRIEB**.
- Betriebsrisiko: mittel.
- Sicherheitsrelevanz: hoch.
- Upgrade-Eignung für höhere Versionen: wahrscheinlich bereits enthalten.
- Kurzfazit: Kernrelevanter Proxy-Bugfix. Für Gateway vor Backends klar priorisiert.

### nginx-1.29.5-upstream_timeout_fields.patch
- Betroffene Dateien/Funktionen: `src/http/ngx_http_upstream.c/.h`.
- Technische Änderung: eigene Timeout-Felder im Request-Upstream-State.
- Verhalten vorher/nachher: vorher stärker globale Konfigkopplung; nachher request-lokale Timeouts.
- Relevanz für Schutz-/Proxybetrieb: hoch.
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: indirekt (stabile Abbruch-/Failover-Entscheidungen).
- Relevanz für Fehlerseiten / Blockseiten: indirekt (korrekte Timeout-Fehlerpfade).
- Relevanz für Backend-Weiterleitung: hoch.
- Relevanz für TLS/SSL/Handshake: indirekt.
- Relevanz für Logging/Betrieb: mittel.
- Was passiert wahrscheinlich, wenn der Patch fehlt: weniger präzises Timeoutverhalten bei komplexen Flows.
- Praktische Einstufung: **SEHR WICHTIG FÜR SCHUTZ- UND PROXYBETRIEB**.
- Betriebsrisiko: mittel.
- Sicherheitsrelevanz: mittel.
- Upgrade-Eignung für höhere Versionen: mit Anpassungen portierbar.
- Kurzfazit: Für robuste Backend-Kommunikation relevant. Portierung wegen interner Strukturen sorgfältig prüfen.

### nginx-1.29.5-win32_max_err_str.patch
- Betroffene Dateien/Funktionen: `src/os/win32/ngx_event_log.c`.
- Technische Änderung: größerer Error-String für Win32.
- Verhalten vorher/nachher: weniger truncation auf Windows.
- Relevanz für Schutz-/Proxybetrieb: gering (bei Linux praktisch keine).
- Relevanz für ModSecurity/CrowdSec-nahe Abläufe: gering.
- Relevanz für Fehlerseiten / Blockseiten: keine.
- Relevanz für Backend-Weiterleitung: keine.
- Relevanz für TLS/SSL/Handshake: keine.
- Relevanz für Logging/Betrieb: nur Windows.
- Was passiert wahrscheinlich, wenn der Patch fehlt: kürzere Windows-Fehlerlogs.
- Praktische Einstufung: **EHER UNWICHTIG FÜR DIESES SZENARIO**.
- Betriebsrisiko: niedrig.
- Sicherheitsrelevanz: niedrig.
- Upgrade-Eignung für höhere Versionen: portierbar.
- Kurzfazit: Plattformspezifischer Komfortpatch. Für typische Linux-Schutzgateways kaum relevant.

---

## 10) Abschlussfazit

### Für meinen Einsatzzweck **sehr wichtig**
- `hash_overflow`, `socket_cloexec`, `upstream_pipelining`, `setting_args_invalidates_uri`, `upstream_timeout_fields`, `stream_proxy_timeout_fields`, `balancer_pool_max_retry`, `balancer_status_code`, `safe_resolver_ipv6_option`, `resolver_conf_parsing`, `reuseport_close_unused_fds`, `no_error_pages`.

### Für Fehlerseiten / Blockseiten / Security-Flows wichtig
- Direkt: `no_error_pages`, `balancer_status_code`, `setting_args_invalidates_uri`.
- Indirekt stark: `upstream_timeout_fields`, `upstream_pipelining`, `cache_manager_exit`, `single_process_graceful_exit`, `log_escape_non_ascii`, `intercept_error_log`.

### Nur bei speziellen Features wichtig
- TLS/QUIC async: `proxy_ssl_verify_cb_yield`, `ssl_cert_cb_yield`, `ssl_client_hello_cb_yield`, `ssl_sess_cb_yield`, `quic_ssl_lua_yield`.
- Spezialarchitektur/API: `privileged_agent_process*`, `proc_exit_handler`, `stream_balancer_export`, `stream_proxy_get_next_upstream_tries`, `stream_proxy_protocol_v2` (nur wenn PROXYv2/TLV wirklich gebraucht wird).

### Eher unwichtig für meinen Schutz-/Proxybetrieb
- `builtin_error_page_footer`, `server_header`, `no_Werror`, `pcre_conf_opt`, `always_enable_cc_feature_tests`, `win32_max_err_str`, `larger_max_error_str` (außer Incident-Detailbedarf).

### Vor Übernahme besonders kritisch prüfen
- `no_pool`, `delayed_posted_events`, `stream_proxy_protocol_v2`, `privileged_agent_process*`, alle TLS/QUIC-yield-Patches, `socket_cloexec` (wegen breiter Core-Eingriffe), `upstream_timeout_fields`, `stream_proxy_timeout_fields`.

### Bei Upgrade auf höhere nginx-Versionen zuerst prüfen (Priorität)
1. `no_pool.patch`
2. `delayed_posted_events.patch`
3. `stream_proxy_protocol_v2.patch`
4. `privileged_agent_process.patch` + Folgepatches
5. `proxy_ssl_verify_cb_yield.patch`, `ssl_*_yield.patch`, `quic_ssl_lua_yield.patch`
6. `socket_cloexec.patch`
7. `upstream_timeout_fields.patch`, `stream_proxy_timeout_fields.patch`

