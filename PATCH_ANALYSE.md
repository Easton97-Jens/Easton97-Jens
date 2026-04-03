# Analyse aller `.patch`-Dateien im Projekt

## Gesamtübersicht

- **Gefundene `.patch`-Dateien (rekursiv): 42** (alle unter `nginx-patch/`).
- **Auffälligste Patches (hoher Einfluss):**
  - `nginx-1.29.5-no_pool.patch` (massiver Eingriff in Speicherverwaltung/Pool-Allocator).
  - `nginx-1.29.5-stream_proxy_protocol_v2.patch` (großer Funktionsausbau inkl. SSL-TLVs).
  - `nginx-1.29.5-privileged_agent_process*.patch` (neuer Prozesstyp mit Root-Rechten).
  - `nginx-1.29.5-socket_cloexec.patch` (FD-Leak/Exec-Sicherheit in zentralen Socket-Pfaden).
  - `nginx-1.29.5-resolver_conf_parsing.patch` (neue Resolver-Parsing-Logik für `/etc/resolv.conf`).
- **Mögliche kritische Risiken:**
  - **Speicher-/Lebensdauer-Risiko** durch `no_pool` (Abweichung vom nginx-Kernprinzip).
  - **Sicherheits-/Privileg-Risiko** durch privileged-agent-Prozesse (zusätzliche Angriffsfläche).
  - **Protokoll-/Interoperabilitäts-Risiko** bei PROXY v2 + TLV-Erweiterungen.
  - **Handshake-/Event-Risiko** bei mehreren SSL/QUIC-`*_yield`-Patches (Timing/State-Maschine).

---

## Kompakte Tabelle

| Datei | Kurzbeschreibung | Kategorie | Wichtigkeit | Risiko / Einschätzung |
|---|---|---|---|---|
| nginx-1.29.5-always_enable_cc_feature_tests.patch | Erzwingt CC-Feature-Tests im Buildsystem | Build-Kompatibilität | WICHTIG | Geringes Laufzeitrisiko, kann Build-Verhalten ändern |
| nginx-1.29.5-balancer_pool_max_retry.patch | Meldet Fehler bei gecachter Upstream-Verbindung via notify-Flag | Netzwerk/Proxy, Fehlerbehandlung | WICHTIG | Retry-/Failover-Verhalten ändert sich |
| nginx-1.29.5-balancer_status_code.patch | Erlaubt im Balancer explizite HTTP/Stream-Statuscodes zur Finalisierung | Netzwerk/Proxy, Fehlerbehandlung | WICHTIG | Kann Request/Session frühzeitig abbrechen |
| nginx-1.29.5-builtin_error_page_footer.patch | Standard-Fehlerseite zeigt „openresty“ statt „nginx“ | Logging/Branding | OPTIONAL | Praktisch nur kosmetisch |
| nginx-1.29.5-cache_manager_exit.patch | Cache-Manager beendet sich über Worker-Exit statt `exit(0)` | Prozess-/Worker-Management | WICHTIG | Saubereres Shutdown, niedriges Risiko |
| nginx-1.29.5-daemon_destroy_pool.patch | Zerstört Pool im Daemon-Pfad explizit | Fehlerbehandlung, Speicher | OPTIONAL | Vor allem Leak-Tools/ASAN-relevant |
| nginx-1.29.5-delayed_posted_events.patch | Neue Queue für verzögerte posted events | Event-Loop/Performance | KRITISCH | Event-Reihenfolge/Timing kann sich ändern |
| nginx-1.29.5-hash_overflow.patch | Verhindert möglichen Buffer-Overflow bei Hash-Init | Sicherheit, Stabilität | KRITISCH | Sicherheits-/Crash-Fix |
| nginx-1.29.5-init_cycle_pool_release.patch | Freigabe von `init_cycle`-Pool sauberer gesteuert | Speicher/Lifecycle | WICHTIG | Double-free/Leak-Verhalten betroffen |
| nginx-1.29.5-initialize_quic_transport_id_variable.patch | Initialisiert lokale QUIC-ID-Variable defensiv | Fehlerbehandlung (QUIC) | WICHTIG | Verhindert UB/undefinierte Nutzung |
| nginx-1.29.5-intercept_error_log.patch | Hook zum Abfangen von Error-Logs + Reentrancy-Guard | Logging/Debugging | WICHTIG | Logging-Pfad wird erweitert; Hook-Fehler möglich |
| nginx-1.29.5-larger_max_error_str.patch | Erhöht/parametrisiert max. Error-String-Länge | Logging/Debugging | OPTIONAL | Mehr Speicher pro Logzeile |
| nginx-1.29.5-log_escape_non_ascii.patch | Neues Flag `log_escape_non_ascii` im HTTP-Log-Modul | Logging/Kompatibilität | WICHTIG | Logformat ändert sich; Parser-Kompatibilität beachten |
| nginx-1.29.5-no_Werror.patch | Deaktiviert `-Werror` in Compiler-Flags | Build-Kompatibilität | OPTIONAL | Build toleranter, kann Warnungen verdecken |
| nginx-1.29.5-no_error_pages.patch | Neue Direktive `no_error_pages` + Konfliktprüfung mit `error_page` | Fehlerbehandlung | WICHTIG | Konfigurationssemantik ändert sich |
| nginx-1.29.5-no_pool.patch | Ersetzt/ändert Pool-Allokator-Verhalten breitflächig | Kern/Speicherverwaltung | KRITISCH | Sehr hoher Einfluss, Regressionen möglich |
| nginx-1.29.5-pcre_conf_opt.patch | Neues `--with-pcre-conf-opt` für configure | Build-Kompatibilität | OPTIONAL | Laufzeit kaum betroffen |
| nginx-1.29.5-privileged_agent_process.patch | Führt „privileged agent process“ ein | Prozess-/Worker-Management, Sicherheit | KRITISCH | Neuer Prozess mit hohen Rechten |
| nginx-1.29.5-privileged_agent_process_connections.patch | Konfigurierbare Connections für privileged agent | Prozess-/Worker-Management | WICHTIG | Fehlkonfig kann Spawn verhindern |
| nginx-1.29.5-privileged_agent_process_thread_pool.patch | Thread-Pool-Init passt privileged-agent-Fall an | Prozess-/Worker-Management | WICHTIG | Ergänzung zum privileged-agent-Set |
| nginx-1.29.5-proc_exit_handler.patch | Neuer Hook für Prozess-Exit-Ereignisse | Prozess-Management/Integration | WICHTIG | Externe Module können Verhalten einklinken |
| nginx-1.29.5-proxy_host_port_vars.patch | Proxy-Variablen werden changeable/nocacheable | Netzwerk/Proxy | WICHTIG | Variablenauswertung zur Laufzeit verändert |
| nginx-1.29.5-proxy_ssl_verify_cb_yield.patch | SSL verify-callback kann via `NGX_AGAIN` weiterlaufen | SSL/TLS, Fehlerbehandlung | KRITISCH | Handshake-State-Maschine sensibel |
| nginx-1.29.5-quic_ssl_lua_yield.patch | QUIC-Handshake toleriert zusätzliche WANT-* Zustände | QUIC/SSL | KRITISCH | Hoher Einfluss auf QUIC-Handshake |
| nginx-1.29.5-resolver_conf_parsing.patch | `resolver ... local=` liest `/etc/resolv.conf` | DNS/Netzwerk | WICHTIG | Parser-/Edge-Case-Risiko |
| nginx-1.29.5-reuseport_close_unused_fds.patch | Schließt ungenutzte REUSEPORT-FDs explizit | Netzwerk/Worker-Management | WICHTIG | FD-Lebensdauer ändert sich |
| nginx-1.29.5-safe_resolver_ipv6_option.patch | `ipv6=off` ohne IPv6-Support wird toleriert | DNS/Kompatibilität | WICHTIG | Verhindert unnötige Config-Fehler |
| nginx-1.29.5-server_header.patch | Server-Header/Version auf openresty umgestellt (inkl. h2/h3) | Header/Branding | OPTIONAL | Interop gering, eher Identität |
| nginx-1.29.5-setting_args_invalidates_uri.patch | Setzen von `$args` invalidiert `unparsed_uri` | HTTP-Variablen/Fehlerbehandlung | WICHTIG | Korrigiert Konsistenz bei URI-Rewrite |
| nginx-1.29.5-single_process_graceful_exit.patch | Graceful Shutdown auch im Single-Process-Mode | Prozess-/Worker-Management | WICHTIG | Shutdown-Semantik ändert sich |
| nginx-1.29.5-socket_cloexec.patch | Nutzt `SOCK_CLOEXEC`/`FD_CLOEXEC` in Socketpfaden | Sicherheit, Prozess/FD-Handling | KRITISCH | Schützt vor FD-Leaks über exec |
| nginx-1.29.5-ssl_cert_cb_yield.patch | Zertifikat-Callback darf `WANT_X509_LOOKUP` yielden | SSL/TLS | KRITISCH | Handshake-Flow stark betroffen |
| nginx-1.29.5-ssl_client_hello_cb_yield.patch | ClientHello-Callback darf `WANT_CLIENT_HELLO_CB` yielden | SSL/TLS | KRITISCH | Handshake-Flow stark betroffen |
| nginx-1.29.5-ssl_sess_cb_yield.patch | Session-Callback berücksichtigt `SSL_ERROR_PENDING_SESSION` | SSL/TLS | KRITISCH | Handshake-Flow stark betroffen |
| nginx-1.29.5-stream_balancer_export.patch | Exportiert Round-Robin-Funktionen für Stream-Balancer | Stream/Proxy-Erweiterbarkeit | WICHTIG | ABI/API-Sichtbarkeit ändert sich |
| nginx-1.29.5-stream_proxy_get_next_upstream_tries.patch | Getter für `next_upstream_tries` im Stream-Modul | Stream/Proxy | OPTIONAL | Klein, eher Modul-API |
| nginx-1.29.5-stream_proxy_protocol_v2.patch | Implementiert PROXY protocol v2 inkl. optionaler SSL-TLVs | Netzwerk/Proxy, Sicherheit | KRITISCH | Sehr großer, komplexer Netzwerkpatch |
| nginx-1.29.5-stream_proxy_timeout_fields.patch | Persistente Timeout-Felder im Stream-Proxy-Context | Stream/Timeout-Handling | WICHTIG | Timeout-Verhalten ändert sich |
| nginx-1.29.5-stream_ssl_preread_no_skip.patch | `ssl_preread`-Servername wird nicht mehr übersprungen | Stream/SSL-Preread | WICHTIG | Routing/Prerouting-Verhalten ändert sich |
| nginx-1.29.5-upstream_pipelining.patch | Fix: Request-Body-Senden stoppt nicht zu früh | Netzwerk/Proxy, Fehlerbehandlung | KRITISCH | Datenverlust-/Hänger-Bugfix |
| nginx-1.29.5-upstream_timeout_fields.patch | Eigene Timeout-Felder im HTTP-Upstream-State | HTTP-Upstream/Timeout-Handling | WICHTIG | Feineres Timeout-Verhalten |
| nginx-1.29.5-win32_max_err_str.patch | Erhöht Error-String-Limit auf Windows | Windows-Kompatibilität/Logging | OPTIONAL | Geringes Risiko |

---

## Thematische Gruppierung (zusätzlich)

- **Sicherheit / Hardening:** `hash_overflow`, `socket_cloexec`, teilweise `proxy_ssl_verify_cb_yield`, `ssl_*_yield`, `quic_ssl_lua_yield`, `privileged_agent_process` (aber mit eigenem Sicherheitsrisiko).
- **Performance / Event-Loop:** `delayed_posted_events`, `upstream_timeout_fields`, `stream_proxy_timeout_fields`, `reuseport_close_unused_fds`.
- **Logging / Debugging:** `intercept_error_log`, `larger_max_error_str`, `log_escape_non_ascii`.
- **Fehlerbehandlung / Stabilität:** `cache_manager_exit`, `setting_args_invalidates_uri`, `upstream_pipelining`, `init_cycle_pool_release`, `no_error_pages`.
- **Netzwerk / Proxy / DNS:** `balancer_*`, `proxy_host_port_vars`, `stream_proxy_protocol_v2`, `resolver_conf_parsing`, `safe_resolver_ipv6_option`, `stream_ssl_preread_no_skip`.
- **Prozess-/Worker-Management:** `privileged_agent_process*`, `single_process_graceful_exit`, `proc_exit_handler`.
- **Build/Portabilität:** `always_enable_cc_feature_tests`, `no_Werror`, `pcre_conf_opt`, `win32_max_err_str`.

> **Zusammenhänge/Überschneidungen:**
> - SSL/Yield-Familie: `ssl_cert_cb_yield`, `ssl_client_hello_cb_yield`, `ssl_sess_cb_yield`, `proxy_ssl_verify_cb_yield`, `quic_ssl_lua_yield` greifen alle in Handshake-Zustände ein und sollten zusammen getestet werden.
> - Privileged-Agent-Familie: `privileged_agent_process`, `..._connections`, `..._thread_pool` gehören funktional zusammen.
> - Timeout-Felder: `upstream_timeout_fields` (HTTP) und `stream_proxy_timeout_fields` (Stream) verfolgen dasselbe Muster.
> - Resolver-Familie: `resolver_conf_parsing` + `safe_resolver_ipv6_option` betreffen beide Resolver-Konfiguration.

---

## Detailanalyse je Patch-Datei

### 1) nginx-1.29.5-always_enable_cc_feature_tests.patch
- **Technische Änderung:** In `auto/cc/conf` wird die Bedingung so geändert, dass Feature-Tests im Compiler-Setup immer aktiv sind (`if [ 1 ]; then`).
- **Funktionsänderung:** Build-Detektion läuft konsistenter/unabhängig von vorherigen Bedingungen.
- **Risiko/Einfluss:** Eher Build-Zeit; kann auf exotischen Toolchains zu anderen Feature-Flags führen.
- **Bewertung:** **WICHTIG**.

### 2) nginx-1.29.5-balancer_pool_max_retry.patch
- **Technische Änderung:** `ngx_http_upstream_next` ruft bei gecachter Verbindungsstörung `peer.notify(..., NGX_HTTP_UPSTREAM_NOTIFY_CACHED_CONNECTION_ERROR)` auf; neues Notify-Flag in Header.
- **Funktionsänderung:** Balancer-Module erhalten explizites Signal über Fehler auf wiederverwendeter Verbindung.
- **Risiko/Einfluss:** Balancer-Retry/Peer-Selection kann sich deutlich ändern.
- **Bewertung:** **WICHTIG**.

### 3) nginx-1.29.5-balancer_status_code.patch
- **Technische Änderung:** In HTTP- und Stream-Upstream werden Rückgabecodes ab „special response“ direkt finalisiert; Makro `HAVE_BALANCER_STATUS_CODE_PATCH` hinzugefügt.
- **Funktionsänderung:** Balancer kann gezielt HTTP-/Stream-Status als Endzustand zurückgeben.
- **Risiko/Einfluss:** Falscher rc kann Requests/Sessions vorzeitig beenden.
- **Bewertung:** **WICHTIG**.

### 4) nginx-1.29.5-builtin_error_page_footer.patch
- **Technische Änderung:** Footer der eingebauten HTTP-Fehlerseite wird von „nginx“ auf „openresty“ geändert.
- **Funktionsänderung:** Nur Ausgabe-/Branding-Text.
- **Risiko/Einfluss:** Sehr gering.
- **Bewertung:** **OPTIONAL**.

### 5) nginx-1.29.5-cache_manager_exit.patch
- **Technische Änderung:** Im Cache-Manager-Cycle statt `exit(0)` nun `ngx_worker_process_exit(cycle)`.
- **Funktionsänderung:** Shutdown-Routine läuft vollständig (Hooks/Cleanup konsistenter).
- **Risiko/Einfluss:** Normalerweise positiv, geringes Regressionsrisiko.
- **Bewertung:** **WICHTIG**.

### 6) nginx-1.29.5-daemon_destroy_pool.patch
- **Technische Änderung:** In `ngx_daemon()` zusätzliche `ngx_destroy_pool(ngx_cycle->pool)`-Freigabe zur Leak-Bereinigung.
- **Funktionsänderung:** Vor allem für ASAN/Valgrind sauberer.
- **Risiko/Einfluss:** Niedrig, aber Pool-Lebensdauer muss passen.
- **Bewertung:** **OPTIONAL**.

### 7) nginx-1.29.5-delayed_posted_events.patch
- **Technische Änderung:** Neue Queue `ngx_posted_delayed_events`, zusätzliche Verarbeitung in `ngx_process_events_and_timers`, neues Header-Export-Makro.
- **Funktionsänderung:** Delayed posted events werden in separater Schleife/Iteration abgearbeitet.
- **Risiko/Einfluss:** **Hoch**, da Event-Reihenfolge, Latenz und Handler-Aufrufzeitpunkte geändert werden.
- **Bewertung:** **KRITISCH**.

### 8) nginx-1.29.5-hash_overflow.patch
- **Technische Änderung:** In `ngx_hash_init` wird vor Warn-/Berechnungszweig `size--` eingefügt.
- **Funktionsänderung:** Verhindert Größenfehler, der in Overflow münden kann.
- **Risiko/Einfluss:** Sicherheits-/Stabilitätsfix; sehr relevant.
- **Bewertung:** **KRITISCH**.

### 9) nginx-1.29.5-init_cycle_pool_release.patch
- **Technische Änderung:** Global `saved_init_cycle_pool`; Speichern/Freigeben des Init-Cycle-Pools beim Übergang zwischen Cycles.
- **Funktionsänderung:** Definierteres Memory-Lifecycle rund um Reconfigure/Init.
- **Risiko/Einfluss:** Falsches Timing könnte Double-free/Leak erzeugen; Patch zielt auf Vermeidung solcher Fälle.
- **Bewertung:** **WICHTIG**.

### 10) nginx-1.29.5-initialize_quic_transport_id_variable.patch
- **Technische Änderung:** Lokale Variable `id` in QUIC-Transport-Code wird auf `0` initialisiert.
- **Funktionsänderung:** Verhindert Nutzung uninitialisierter Werte.
- **Risiko/Einfluss:** Geringes Risiko, sinnvoller Defensive-Fix.
- **Bewertung:** **WICHTIG**.

### 11) nginx-1.29.5-intercept_error_log.patch
- **Technische Änderung:** Neue Intercept-Callback-Typen/Felder in `ngx_cycle_t`; Aufruf im zentralen Logger mit Reentrancy-Schutz (`entered_logger`).
- **Funktionsänderung:** Externe Komponenten können Error-Logs programmgesteuert abfangen.
- **Risiko/Einfluss:** Hook-Fehler könnten Logging stören; Guard reduziert Rekursionsrisiko.
- **Bewertung:** **WICHTIG**.

### 12) nginx-1.29.5-larger_max_error_str.patch
- **Technische Änderung:** `NGX_MAX_ERROR_STR` wird (falls undefiniert) auf 4096 gesetzt.
- **Funktionsänderung:** Längere Fehlerzeilen möglich.
- **Risiko/Einfluss:** Gering; etwas mehr Stack/Buffer-Nutzung.
- **Bewertung:** **OPTIONAL**.

### 13) nginx-1.29.5-log_escape_non_ascii.patch
- **Technische Änderung:** Neues Config-Flag `log_escape_non_ascii`; Escape-Funktion im HTTP-Log-Modul erweitert.
- **Funktionsänderung:** Nicht-ASCII kann gezielt escaped werden (default aktiv gemerged auf 1).
- **Risiko/Einfluss:** Logparser/Downstream-Systeme müssen eventuell angepasst werden.
- **Bewertung:** **WICHTIG**.

### 14) nginx-1.29.5-no_Werror.patch
- **Technische Änderung:** `-Werror` in GCC/Clang/ICC Buildskripten auskommentiert.
- **Funktionsänderung:** Compiler-Warnungen brechen Build nicht mehr ab.
- **Risiko/Einfluss:** Höhere Build-Robustheit, aber potenziell weniger Strenge.
- **Bewertung:** **OPTIONAL**.

### 15) nginx-1.29.5-no_error_pages.patch
- **Technische Änderung:** Neue Direktive `no_error_pages`; Konfliktlogik mit `error_page`; Sentinel `NGX_CONF_UNSET_PTR`-Nutzung.
- **Funktionsänderung:** Fehlerseiten-Vererbung/Verhalten kann explizit deaktiviert werden.
- **Risiko/Einfluss:** Konfigurationsverhalten ändert sich merklich.
- **Bewertung:** **WICHTIG**.

### 16) nginx-1.29.5-no_pool.patch
- **Technische Änderung:** Sehr umfangreiche Änderungen an Pool-/Array-Allokation (`ngx_palloc`, `ngx_pfree`, Pool-Datenstrukturen, Array-Realloc-Strategie, Versionsstring).
- **Funktionsänderung:** Weg von klassischem nginx-Pool-Verhalten hin zu einzelner/allgemeinerer Freigabe-Logik.
- **Risiko/Einfluss:** **Sehr hoch** (Performance, Fragmentierung, Lebensdauerannahmen, Modulkompatibilität).
- **Bewertung:** **KRITISCH**.
- **Auffällig/problematisch:** **Unbedingt intensiv testen** (Last, Leak, Module, Reload).

### 17) nginx-1.29.5-pcre_conf_opt.patch
- **Technische Änderung:** Neues configure-Argument `--with-pcre-conf-opt=...`.
- **Funktionsänderung:** Zusätzliche PCRE-Konfigurationsoptionen im Build.
- **Risiko/Einfluss:** Laufzeit gering, Build-Variabilität steigt.
- **Bewertung:** **OPTIONAL**.

### 18) nginx-1.29.5-privileged_agent_process.patch
- **Technische Änderung:** Neue Core-Option `privileged_agent`; Spawn/Loop eines „privileged agent process“ mit eigener Cycle-Logik.
- **Funktionsänderung:** Neben Worker/Master existiert zusätzlicher Helper-Prozess mit erhöhten Rechten.
- **Risiko/Einfluss:** **Hoch** (Security Boundary, Prozessorchestrierung, Signalhandling).
- **Bewertung:** **KRITISCH**.
- **Auffällig/problematisch:** **Sicherheitsaudit dringend empfohlen**.

### 19) nginx-1.29.5-privileged_agent_process_connections.patch
- **Technische Änderung:** Neue Config `privileged_agent_connections`, Validierung gegen 0, Nutzung für `cycle->connection_n`.
- **Funktionsänderung:** Ressourcenlimit des privileged agents wird konfigurierbar.
- **Risiko/Einfluss:** Fehlkonfiguration kann Spawn verhindern oder Limits unpassend setzen.
- **Bewertung:** **WICHTIG**.

### 20) nginx-1.29.5-privileged_agent_process_thread_pool.patch
- **Technische Änderung:** Threadpool-Initialisierung berücksichtigt `!ngx_is_privileged_agent`.
- **Funktionsänderung:** Verhindert unpassendes Threadpool-Verhalten im privileged agent.
- **Risiko/Einfluss:** Ergänzungspatch zur Stabilisierung des neuen Prozesstyps.
- **Bewertung:** **WICHTIG**.

### 21) nginx-1.29.5-proc_exit_handler.patch
- **Technische Änderung:** Neuer globaler Prozess-Exit-Handler (`ngx_proc_exit_top_handler`) + Default-Handler.
- **Funktionsänderung:** Module können auf Prozessende reagieren.
- **Risiko/Einfluss:** Hook-Reihenfolge/Seiteneffekte möglich.
- **Bewertung:** **WICHTIG**.

### 22) nginx-1.29.5-proxy_host_port_vars.patch
- **Technische Änderung:** Proxy-Variablen (`proxy_host`, `proxy_port`, `proxy_add_x_forwarded_for`) erhalten geänderte Flags (changeable/nocacheable etc.).
- **Funktionsänderung:** Variablen können dynamischer ausgewertet/gesetzt werden.
- **Risiko/Einfluss:** Verhalten in Rewrite-/Proxy-Ketten kann sich subtil ändern.
- **Bewertung:** **WICHTIG**.

### 23) nginx-1.29.5-proxy_ssl_verify_cb_yield.patch
- **Technische Änderung:** SSL-Handshake behandelt `SSL_ERROR_WANT_RETRY_VERIFY` mit Event-Re-Arm und `NGX_AGAIN`; Patch-Makro.
- **Funktionsänderung:** Verify-Callback darf asynchron/yield-artig weiterlaufen.
- **Risiko/Einfluss:** **Hoch** (Handshake-Deadlocks/Spurious Retry bei Fehlern möglich).
- **Bewertung:** **KRITISCH**.

### 24) nginx-1.29.5-quic_ssl_lua_yield.patch
- **Technische Änderung:** QUIC/SSL-Pfade akzeptieren zusätzliche WANT-Fehler (u.a. X509 lookup / client hello callback) und exportieren Handler.
- **Funktionsänderung:** Bessere Unterstützung für nicht-blockierende Callback-/Lua-Workflows im QUIC-Handshake.
- **Risiko/Einfluss:** **Hoch** wegen QUIC-State-Maschine.
- **Bewertung:** **KRITISCH**.

### 25) nginx-1.29.5-resolver_conf_parsing.patch
- **Technische Änderung:** Neuer Parser für `resolv.conf` (default `/etc/resolv.conf`, `local=on/off/path`), inkl. IPv6-Adressaufbereitung.
- **Funktionsänderung:** Resolver-Server können automatisch aus lokaler Systemkonfiguration übernommen werden.
- **Risiko/Einfluss:** Parser-Edge-Cases (Kommentare, Formatabweichungen, Dateiinhalt >2KB) möglich.
- **Bewertung:** **WICHTIG**.

### 26) nginx-1.29.5-reuseport_close_unused_fds.patch
- **Technische Änderung:** Bei REUSEPORT werden ungenutzte Listening-FDs aktiv geschlossen und auf `-1` gesetzt.
- **Funktionsänderung:** Saubereres FD-Management pro Worker.
- **Risiko/Einfluss:** Gut gegen FD-Leaks; falsche Zuordnung könnte Listen-Sockets verlieren.
- **Bewertung:** **WICHTIG**.

### 27) nginx-1.29.5-safe_resolver_ipv6_option.patch
- **Technische Änderung:** `ipv6=off` im resolver-Directive ist ohne IPv6-Support erlaubt; nur `ipv6=on` führt dann zu Fehler.
- **Funktionsänderung:** Robuster gegenüber wiederverwendeten Konfigurationen.
- **Risiko/Einfluss:** Niedrig, verbessert Kompatibilität.
- **Bewertung:** **WICHTIG**.

### 28) nginx-1.29.5-server_header.patch
- **Technische Änderung:** `NGINX_VER` sowie Server-Header-Strings in HTTP/1, HTTP/2 (HPACK bytes), HTTP/3 auf „openresty“ umgestellt.
- **Funktionsänderung:** Sichtbarer Server-Identifier geändert.
- **Risiko/Einfluss:** Funktional gering, nur Identität/Erkennbarkeit.
- **Bewertung:** **OPTIONAL**.

### 29) nginx-1.29.5-setting_args_invalidates_uri.patch
- **Technische Änderung:** Neuer Setter für `$args`, der `r->valid_unparsed_uri = 0` setzt, bevor er delegiert.
- **Funktionsänderung:** Nach Änderung von Query-Args wird unparsed URI neu bewertet.
- **Risiko/Einfluss:** Bugfix für Konsistenz bei Rewrite/Variablenmanipulation.
- **Bewertung:** **WICHTIG**.

### 30) nginx-1.29.5-single_process_graceful_exit.patch
- **Technische Änderung:** Signalbehandlung und `ngx_single_process_cycle` erweitert für echtes graceful shutdown (`ngx_quit`) statt hartem Exit.
- **Funktionsänderung:** Single-Process-Modus nähert sich Worker-Verhalten beim Beenden an.
- **Risiko/Einfluss:** Shutdown-Timing/Modulexit kann sich ändern.
- **Bewertung:** **WICHTIG**.

### 31) nginx-1.29.5-socket_cloexec.patch
- **Technische Änderung:** Build-Feature-Checks für `SOCK_CLOEXEC`/`FD_CLOEXEC`; Nutzung in accept/connect/socket-Pfaden; Leak-Check-Ausnahmefeld ergänzt.
- **Funktionsänderung:** File-Deskriptoren werden bei `execve` sicherer geschlossen.
- **Risiko/Einfluss:** **Hoch relevant** für Sicherheit/Robustheit bei Prozesswechseln.
- **Bewertung:** **KRITISCH**.

### 32) nginx-1.29.5-ssl_cert_cb_yield.patch
- **Technische Änderung:** `SSL_ERROR_WANT_X509_LOOKUP` führt zu Event-Re-Arm + `NGX_AGAIN` im Handshake.
- **Funktionsänderung:** Async-Zertifikat-Callback-Flows möglich.
- **Risiko/Einfluss:** Handshake-Logik sensibel, dennoch für nicht-blockierende Integrationen oft nötig.
- **Bewertung:** **KRITISCH**.

### 33) nginx-1.29.5-ssl_client_hello_cb_yield.patch
- **Technische Änderung:** Analoge Behandlung für `SSL_ERROR_WANT_CLIENT_HELLO_CB`.
- **Funktionsänderung:** Async ClientHello-Callback möglich.
- **Risiko/Einfluss:** Wie oben: hoher Einfluss auf TLS-State.
- **Bewertung:** **KRITISCH**.

### 34) nginx-1.29.5-ssl_sess_cb_yield.patch
- **Technische Änderung:** Zusätzliche Behandlung von `SSL_ERROR_PENDING_SESSION` (plus bestehende X509-Logik).
- **Funktionsänderung:** Asynchrone Session-Callbacks sauberer integrierbar.
- **Risiko/Einfluss:** Hoher Einfluss auf Session-Reuse/Handshake-Pfade.
- **Bewertung:** **KRITISCH**.

### 35) nginx-1.29.5-stream_balancer_export.patch
- **Technische Änderung:** Entfernt `static` bei Round-Robin-Funktionen, exportiert Deklarationen im Header.
- **Funktionsänderung:** Andere Module können Stream-RR-Session-Funktionen nutzen.
- **Risiko/Einfluss:** ABI/API-Änderung; geringer Laufzeitimpact.
- **Bewertung:** **WICHTIG**.

### 36) nginx-1.29.5-stream_proxy_get_next_upstream_tries.patch
- **Technische Änderung:** Neue Funktion `ngx_stream_proxy_get_next_upstream_tries()` plus Patch-Makro.
- **Funktionsänderung:** Externer Zugriff auf `next_upstream_tries`.
- **Risiko/Einfluss:** Klein; eher Erweiterbarkeit.
- **Bewertung:** **OPTIONAL**.

### 37) nginx-1.29.5-stream_proxy_protocol_v2.patch
- **Technische Änderung:** Große Erweiterung für PROXY Protocol v2 (Header, AF_INET/AF_INET6, TLV-Handling, optionale SSL-TLV-Daten wie ALPN/CN/Cipher/SigAlg/KeyAlg); neue Config-Ausprägung `proxy_protocol v2`.
- **Funktionsänderung:** Stream/Mail-Proxy kann PROXYv2 aktiv erzeugen, inkl. Zusatzmetadaten.
- **Risiko/Einfluss:** **Sehr hoch** (Interoperabilität mit Gegenstellen, Puffergrenzen, Zertifikatsmetadaten).
- **Bewertung:** **KRITISCH**.
- **Auffällig/problematisch:** **Besonders gründlich testen** mit Zielsystemen/LBs.

### 38) nginx-1.29.5-stream_proxy_timeout_fields.patch
- **Technische Änderung:** Neuer Stream-Proxy-Context speichert `connect_timeout`/`timeout`; Timer setzen diese Context-Felder statt nur srv_conf.
- **Funktionsänderung:** Timeout-Werte bleiben im Sessionkontext konsistent.
- **Risiko/Einfluss:** Mittel; kann Timeouts unter Last/Retry verändern.
- **Bewertung:** **WICHTIG**.

### 39) nginx-1.29.5-stream_ssl_preread_no_skip.patch
- **Technische Änderung:** Bei erfolgreichem Servername-Preread wird nicht mehr „skip“-artig fortgefahren, sondern klar `NGX_DECLINED` zurückgegeben.
- **Funktionsänderung:** SSL preread SNI-Verarbeitung wird konsistenter in der Filterkette.
- **Risiko/Einfluss:** Routing kann sich ändern (meist Fix-Charakter).
- **Bewertung:** **WICHTIG**.

### 40) nginx-1.29.5-upstream_pipelining.patch
- **Technische Änderung:** Bedingung von `u->header_sent` auf `u->request_body_sent` geändert.
- **Funktionsänderung:** Upstream schreibt Request-Body weiter, statt zu früh in Dummy-Handler zu wechseln.
- **Risiko/Einfluss:** Wichtiger Bugfix gegen unvollständige Upstream-Requests.
- **Bewertung:** **KRITISCH**.

### 41) nginx-1.29.5-upstream_timeout_fields.patch
- **Technische Änderung:** Neue Felder `connect_timeout/send_timeout/read_timeout` direkt in `ngx_http_upstream_t`; Timer benutzen diese Felder.
- **Funktionsänderung:** Timeout-Werte sind request-spezifisch stabiler/überschreibbar.
- **Risiko/Einfluss:** Kann Timeout-Verhalten in Spezialfällen ändern.
- **Bewertung:** **WICHTIG**.

### 42) nginx-1.29.5-win32_max_err_str.patch
- **Technische Änderung:** Definiert `NGX_MAX_ERROR_STR` auf 4096 in Win32-Event-Log-Pfad.
- **Funktionsänderung:** Längere Fehlertexte unter Windows.
- **Risiko/Einfluss:** Gering.
- **Bewertung:** **OPTIONAL**.

---

## Fazit

### Wahrscheinlich unverzichtbar (in vielen Produktions-Setups)
- `hash_overflow`, `socket_cloexec`, `upstream_pipelining`.
- SSL/Yield-Familie (`ssl_*_yield`, `proxy_ssl_verify_cb_yield`, `quic_ssl_lua_yield`) **falls** Lua/OpenResty-Callbacks asynchron arbeiten.
- `delayed_posted_events` in Stacks, die auf dieses Event-Verhalten angewiesen sind.

### Eher optional
- Branding/Anzeige: `server_header`, `builtin_error_page_footer`.
- Build-Komfort: `no_Werror`, `pcre_conf_opt`, `always_enable_cc_feature_tests` (technisch relevant, aber nicht zwingend Laufzeit-Kernfunktion).
- Log-Komfort: `larger_max_error_str`, teilweise `log_escape_non_ascii` (abhängig von Logpipeline).

### Unbedingt manuell genauer prüfen
1. **`no_pool.patch`** (größtes Regressionspotenzial).
2. **`stream_proxy_protocol_v2.patch`** (Interoperabilität + Buffer/TLV-Korrektheit).
3. **`privileged_agent_process*.patch`** (Security/Privileges, Prozessdesign).
4. **Alle SSL/QUIC Yield-Patches gemeinsam** (Handshake-State-Races/Deadlocks).
5. **Resolver-Patches** bei ungewöhnlichen DNS-Umgebungen (`resolver_conf_parsing`, `safe_resolver_ipv6_option`).

