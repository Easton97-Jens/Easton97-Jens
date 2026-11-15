# Phase 6/7/9 — Finding-Register (Dedupliziert, Validiert, Bewertet)

Felder gemäß Auftrag: ID | Instanzschlüssel | Einstiegspunkt | attacker-controlled Source | nächster Kontrollpunkt | Root-Control-Datei:Zeile | Sink/gebrochene Kontrolle | Implementierung | Voraussetzungen | Auswirkung | stärkster Gegenbeleg | Validierungsmethode | Status | Artefakte.

## Reportable

### CAND-001 — Format-String-Typ-Mismatch `%u` mit `int rule_id`
- **Instanz:** `connectors/haproxy/src/haproxy_spop_diagnostic_runtime.c:2667` (einzige Instanz; Zeile 1969/1970 zeigt den korrekten Cast-Paradigma).
- **Einstrittspunkt:** SPOP-Diagnostic-Runtime, Event-Serialisierung für `MSCONN_EVENT_RESPONSE_BLOCKED`/Phase4-Hard-Abort.
- **Source:** `decision->rule_id` (`int`, `haproxy_modsecurity_binding.h:35`) aus `JSON_FIELD_INT("rule_id", ...)` (Zeile 2836) ohne Positivitäts-Guard.
- **Kontrollpunkt:** keiner zwischen JSON-Feld und `snprintf`.
- **Sink:** `snprintf(rule_id, sizeof(rule_id), "%u", decision->rule_id)`.
- **Implementierung:** negativer `rule_id` wird als unsigned gelesen → Event-JSON enthält z.B. `4294967291` statt `-5`; Wire-Pfad (1969) castet nur `>0`, Event-Pfad nicht → Inkonsistenz.
- **Voraussetzung:** Regel-Engine/Decision liefert negative rule_id (Fehler- oder Platzhalterwert).
- **Auswirkung:** Evidence-/Forensik-Integrität (rule_id identifiziert Regeln in Audit/Evidence); kein Speicherfehler, kein Exploit.
- **Gegenbeleg:** technisch UB nach C-Standard, praktisch definiertes Wrap; keine Korruption; cppcheck `[invalidPrintfArgType_uint]`.
- **Validierung:** statisch bestätigt; Runtime-Repro `deferred` (Build-Prereqs nicht hergestellt).
- **Status:** **reportable (low)**.
- **Artefakte:** `cppcheck-parent.txt`; Register; Fix-Vorschlag in [08-fixes.md](08-fixes.md).

### CAND-012/013/014 — upstream PR #377 (außerhalb Parent-Fix-Scope)
- siehe [pr377-phase4-review.md](pr377-phase4-review.md) B1/B2/B3. **Status: reportable (low, upstream-Owner)**. Kein Parent-Code betroffen; Rückport-Konflikt bei B2.

### CAND-015 — H2-Strict-Reset ohne Host-Patch nicht prompt (PR #377 B5)
- **Status: deferred (operational, dokumentiert; Runtime-Proof fehlt).**

## Suppressed (mit Gegenbeleg)

| ID | Stelle | Meldung | Gegenbeleg | Status |
|---|---|---|---|---|
| CAND-002 | `common/src/event.c:162` | cppcheck Null-Deref `dst` | Standard-C99-Sizing-Idiom `snprintf(NULL,0,...)`; Aufrufer `write_event_json_parts` validiert `dst`/`dst_size` vor Zeile 915; Sizing-Call Zeile 904 | suppressed |
| CAND-003 | `connectors/nginx/src/ngx_http_modsecurity_module.c:1194` | cppcheck Syntaxfehler | `ngx_http_set_ctx` ist nginx-Makro; cppcheck kann Header nicht auflösen | suppressed |
| CAND-004 | `common/runtime/response_companion_client.c:526-527` | unused `connect_deadline`/`fd` | Verwendung im `#else` (Linux)-Zweig ab Zeile 541+; cppcheck-Präprozessor-Modell | suppressed |
| CAND-005 | `response_companion_transport.c:1050,2193` | always-true Identity-Guards | Guards sind fail-closed-Konstrukte (Peer-Identität wird geprüft, "always true" ist die Invariante) | suppressed |
| CAND-006 | `common/src/error.c:108`, `transaction_id.c:13`, `transaction_state.c:116` | redundant conditions | Harmlose Redundanz (`ch==127` neben `ch>126`); keine Verhaltensänderung | suppressed |
| CAND-007 | `connectors/lighttpd/stock_sidecar/stock_sidecar.c:168` | `written<=0` always true | Defensiver Abschluss der Send-Schleife; `written>0`/EAGAIN-Pfade korrekt | suppressed |
| CAND-008 | `connectors/lighttpd/module/mod_msconnector.c:625,669,670,939` | `ctx!=NULL` always true | Konstruktionsinvariante nach `get_module_ctx`-Guard | suppressed |
| CAND-009 | `haproxy_spop_diagnostic_runtime.c:5491` | `decision_log[0]=='\0'` always false | Konfigurationsinvariante (nicht-leeres Log-Feld) | suppressed |
| CAND-010 | `haproxy_modsecurity_htx_filter.c:695` | Null-Deref `decision` | Guard Zeile 684 `if (decision == NULL) return 0;` | suppressed |
| CAND-011 | `connectors/traefik/src/traefik_provenance.c:319,342,351` | `strcpy` ungesichert | `safe_parent` lehnt `strlen(path) >= sizeof(parent)` ab; `server.path` ist `char[sizeof(sun_path)]` (108, Zeile 48) → alle drei Kopien durch denselben Guard begrenzt; `bind`-Race durch lstat/ENOENT/0700/Ownership abgesichert | suppressed |
| CAND-016 | `common/src/json_escape.c:188-190` | theoretischer OOB-Read bei `src==NULL && src_size>0` | kein Aufrufer kombiniert NULL mit Größe>0 (`bounded_c_string_size`/Aufrufer-Validierung); Helfer ist intern | suppressed |
| CAND-017 | `.github/workflows` apt-get unpinned (5 Stellen) | Supply-Chain-Beobachtung | aktuelle Pin-Policy deckt Actions/Tools/Wheels/Archive/Toolchains ab, nicht OS-Pakete; keine Verletzung (CI-Agent-Kategorie 1) | not_applicable (Policy-Lücke, kein Defekt) |

## Reportable aus Go-Pass (Agent D6, abgeschlossen; alle ~14k Zeilen gelesen, `go vet` clean auf 4 Modulen)

### CAND-024 — Fehlende SO_PEERCRED-Prüfung am MSC2-Companion-UDS (Geschwister-Inkonsistenz)
- **Instanz:** `connectors/envoy/ext_proc/internal/compositetraefik/uds.go:114-138` (Serve) + `connectors/traefik/composite_middleware/middleware.go:210-213` (dial).
- **Einstiegspunkt:** UDS-Endpunkt des Composite-Traefik-MSC2-Kanals.
- **Source:** bösartiger lokaler Prozess **gleicher UID** (Precondition).
- **Kontrollpunkt:** nur `ListenPrivate` (0600 + Owner-Only-Parent); keine Peer-Identität.
- **Sink:** `opReserve`-Frames → `admitCapacity` (Coordinator, 128 Slots).
- **Auswirkung:** begrenzte Selbst-DoS: Slots erschöpft → `ErrLimit` → 503 für legitimen Traffic; kein Memory-Exhaustion, kein Datenleck.
- **Gegenbeleg:** Response-Observer-UDS prüft uid+gid in beide Richtungen (`internal/responseobserver/peercred_linux.go`, `cmd/msconnector-envoy-response-observer/main.go:270-285`); HMAC-Lease-Token/Reservierungen sind constant-time (`coordinator.go:1373, 746`); 0600/Owner-Only ist eine echte, aber schwächere Grenze.
- **Validierung:** statisch bestätigt (Vorhandensein der Prüfung am Geschwisterpfad, Abwesenheit hier); Runtime-Repro `deferred` (gleiche UID + Reserve-Schleife).
- **Status: reportable (low).**

### CAND-025 — Session-Cleanup ohne Deadline hält Admission-Slot unbegrenzt
- **Instanz:** `connectors/envoy/ext_proc/internal/compositetraefik/uds.go:169` (`context.Background()`).
- **Auswirkung:** gewedgter nativer CGo-Aufruf (documented uninterruptible case) → `entry.finish` → `lockCommonRuntimeMutex` pollt forever auf Background-ctx; Slot wird erst nach `handle`-Rückkehr freigegeben; 128 solche Sessions schließen Listener für neue Peers.
- **Kontrast:** Envoy-Processor fängt dieselbe Klasse via `reportFatal` + Supervisor-Restart ab (`internal/processor/processor.go:360-370`); Traefik-UDS-Server hat keinen fatal channel.
- **Status: reportable (low)**; Runtime-Repro `deferred`.

### CAND-026 — Unvalidierter Redirect-Sink in ForwardAuth writeDecision
- **Instanz:** `connectors/envoy/ext_proc/internal/compositetraefik/forwardauth.go:237-246`.
- **Sink:** `Location`-Header aus `Decision.RedirectURL` ohne CRLF/Control/Längen-Validierung; alle Geschwister-Sinks validieren (`processor.go:1557-1596`, `compositeenvoy/server.go:741-780`, `composite_middleware/middleware.go:588-602` lehnt `\r\n` ab, `traefik response_observer/observer.go:732-734`).
- **Voraussetzung:** Regel mit Redirect-Ziel, das unsanitizierte Request-Daten mit CRLF trägt.
- **Auswirkung:** begrenzt — URL ist Engine-Output, nicht verbatim Request-Header; Go `net/http` rewritet CR/LF zu Leerzeichen.
- **Status: reportable (low, defense-in-depth-Inkonsistenz)**; kein unabhängiger Exploit.

## Deferred (Proof Gap, nicht unterdrückt)

| ID | Gegenstand | Fehlender Beweis |
|---|---|---|
| CAND-018 | Differential Parser (Client/Host/Connector/Mapper/Engine/Upstream/Log) | Runtime + Host-Build |
| CAND-019 | Request-Smuggling-Familien (CL.TE/TE.CL/…) | Runtime + Host |
| CAND-020 | ASan/UBSan/LSan/Valgrind, Fuzz, Crash-Harness | Build der Hosts |
| CAND-021 | Race-/Concurrency-Injection (UDS, Reload, Log-Rotation, Reconnect) | Runtime + Test-Harness |
| CAND-022 | Upstream-Advisory-Regression-Seeds (Engine/Host-Familien) | Owner-Repos; keine Engine im Parent |
| CAND-023 | Go-Pass | **abgeschlossen** → CAND-024/025/026 |

## Angewandte Deduplikation

- CAND-005/006/007/008/009/010 sind separate Instanzen verschiedener Dateien; keine Zusammenführung über Helper.
- CAND-012/013/014 sind drei unabhängige Instanzen im PR (verschiedene Dateien/Sinks), nicht zusammengefasst.
- CAND-011 ist eine Instanz (ein Guard schützt alle drei Kopien; Fix würde alle gleichzeitig schließen).
