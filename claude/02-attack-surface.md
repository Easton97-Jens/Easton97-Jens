# Phase 2 — Angriffsflächen-Inventur (Parent-Scope)

Format: Fläche | Owner | Angreiferkontrolle | Lebensdauer | nächster Kontrollpunkt | gefährlicher Sink | Status dieser Untersuchung.

| Fläche | Owner | Angreiferkontrolle | Lebensdauer | Kontrollpunkt | Sink | Status |
|---|---|---|---|---|---|---|
| Öffentliche Listener (Host-gebunden; Parent betreibt keine) | Host | hoch | Request | Host | — | not_applicable (Host-Owner) |
| HTTP/1.x Request-/Response-Hooks (P1–P4) | Connector-Adapter | mittel (Bytes/Header/Body über Host) | Transaction | Mapper-Vertrag, Dos-Guard, Body-Policy | Engine-Ingest, Host-Action | inventarisiert, statisch geprüft |
| gRPC ext_proc / ext_authz Streams (Envoy) | `connectors/envoy/ext_proc` | hoch (Frame-Inhalt) | Stream/Session | Processor-State-Machine, Peer-Identität | Mutation, Local Reply | delegierter Go-Pass |
| Traefik Go-Middleware (native + composite) | `connectors/traefik` | hoch | Request | ResponseWriter-Wrapper, UDS-Client | Header/Body-Weitergabe | delegierter Go-Pass |
| SPOE/SPOP + HTX-Overlay (HAProxy) | `connectors/haproxy` | hoch | Agent-Session | Frame-Längen/Opcode-Validierung | Reply, Local-Reply | statisch geprüft |
| Private UDS-Protokolle (MRC1, Provenance, Engine-Service) | `common/runtime`, `connectors/traefik` | gleiche UID / andere UID | Socket-Instanz | Magic/Version/Opcode/Länge/Maxima, SO_PEERCRED, Parent-0700, realpath | memcpy aus Payload | geprüft, Guards bestätigt |
| Konfigurationsparser (Direktiven) | `common/src/config_parser.c` | Operator | Startup | Validierung, Fail-Closed | Regel-Load, Engine | geprüft |
| Environment-Übergaben | Build/CI/Makefile | Operator/CI | Prozess | Pin-Verträge, Locks | Download, Build | delegierter CI-Pass |
| Temp-/Runtime-Verzeichnisse | Build-Orchestrierung | CI/Operator | Lauf | `BUILD_ROOT`/`EVIDENCE_ROOT` außerhalb Checkout, mkdtemp, Exclusive-Create | Datei-Schreiben | delegierter Python-Pass |
| Logs / Event-JSONL / Evidence | `common/src/event*.c`, `log_sanitize.c` | Request-Daten | Transaction/Run | JSON-Escape, Sanitize, Redact, Größen-Guards | Datei-Sink (O_NOFOLLOW, 0600, Ownership) | geprüft |
| Regel-/CRS-Ladepfade | `common/src/rule_loader.c` | Operator/Dateisystem | Startup | Pfad-Policy, Hash-Verträge | Engine-Regeln | statisch geprüft |
| Build/Materialisierung (Make, Submodule, Workflows) | Root/CI | CI/Operator | Build | Pins, Locks, SHA-Admission | Checkout, Install | delegierter CI-Pass |
| Fehler/Timeout/Cancel/Cleanup-Pfade | alle Adapter | n/a | Transaction | Fail-Closed-Brücken, EOS-Guards, Cleanup-Handler | — | Stichprobe Apache/NGINX/Traefik |
| Zustände mit Request/Connection/Worker/Prozess-Lebensdauer | Adapter + Runtime | n/a | siehe State-Machines | ctx-Isolation (`r->main`, pool cleanup, eos_released), Registry-Handles | UAF/Double-Cleanup | Stichprobe |
| Nach-WAF-Mutationswege | Adapter-Filter | Host/Upstream | Response | Phase-4 Commit-Guards, Safe/Strict | Body/Header-Änderung | dokumentiert als Beweislücke (Runtime) |

## State-Machine-Stichproben (Vorgabe Phase 4/8)

- Apache: Input-Filter EOS genau einmal (`request_body_eos_released`), mod_proxy Replay-EOS nach P2 detach, ErrorDocument-Brücke, Phase-Sequence Fail-Closed.
- NGINX: `last_buf = source->last_buf && r == r->main` (Subrequest-Isolation), Pool-Cleanup-Registrierung, error_page-Capture.
- Traefik: Provenance-Server Slots, bind/readiness/cleanup race guards, 0700-Parent, Peer-Cred.
- HAProxy: HTX Block-Typen/EOH/EOH-Guards, SPOE Frame-Längen/Maxima.

## Nicht inventarisiert (Deckungslücke, siehe 11)

H2/H3-Runtime-Pfade, CRS-Regelwerke, Host-interne Parser, libmodsecurity-Engine, MRTS, Framework-Runner.
