# Phase 9 — Coverage-Matrix der Hochrisikopfade

Status je Pfad: `reportable` | `suppressed` | `not_applicable` | `deferred`.

| # | Hochrisikopfad | Status | Begründung / Beleg |
|---|---|---|---|
| 1 | UDS-Protokoll-Framing (MRC1, Provenance, Engine-Service) | **suppressed** (+ CAND-024 low reportable) | Magic/Version/Opcode/Maxima/Reader-Bounds/Trailing-Data/Text-Validierung (`response_companion_transport.c:370-410, 562-623, 660-760`); SO_PEERCRED UID/GID/PID (`:940-985`); Parent-0700/realpath/device/inode (`:180-236`); Traefik `safe_parent`; **Ausnahme:** MSC2-Composite-UDS ohne SO_PEERCRED (CAND-024) |
| 2 | Pfad-/Socket-Sicherheit, Symlink/TOCTOU | **suppressed** | `openat(O_NOFOLLOW)`, Komponenten-Walk ohne `.`/`..`, Ownership, `fchmod 0600` (`event_jsonl.c`); `realpath`-Kanonizität, kein unlink (`traefik_provenance.c`, `response_companion_transport.c`) |
| 3 | Log/Event-Datenoffenlegung (Auth-Header, Bodies, Secrets) | **suppressed** (+ CAND-001 low) | Escape/Sanitize/Redact (`json_escape.c`, `log_sanitize.c`, `redaction.c`), body snippet immer `[redacted body: N bytes]`; Event-Sink 0600/O_NOFOLLOW; Secrets-Scanner clean |
| 4 | Body-Limit-Hoheit / Connector-Defaults | **suppressed** | keine Connector-Trunkierung/Defaults (`body_policy.c` init none; README/`phase4-mode-budget`-Vertrag); Dos-Guard (`dos_guard.c`) |
| 5 | Fail-open bei Engine-/Connector-/Protokollfehler | **suppressed** | Apache `apache_fail_closed*`, `apache_phase4_fail_closed`; NGINX `phase4_error_gate`/`response_body_failure`-Äquivalente im Parent; HAProxy/Traefik Fehlerbrücken; Intervention-Fehler ≠ Allow |
| 6 | Request-Smuggling/Desync (CL.TE/TE.CL/…) | **deferred** | Host-/Engine-Parsing außerhalb Parent; Differential-Test fehlt (CAND-018/019) |
| 7 | WAF-Bypass-Klassen (Transformationen, Kodierung, Duplikate, XML/JSON/Multipart) | **not_applicable** (Engine-Owner) / **suppressed** (Connector-Invariante) | Mapper-Verträge ohne Präfix-Trunkierung; geprüfte Bytes = weitergeleitete Bytes statisch bestätigt; Engine-Familien CAND-022 |
| 8 | TOCTOU / Inspect-then-mutate | **suppressed** (statisch) | ErrorDocument-Seal, `phase4_processed`/`intervention_triggered`/`replacement_body_terminal_sent`-Guards, Replace-Header-Clearing, Temp-File-Größen-Verifikation; Runtime-Differential deferred |
| 9 | Memory Safety (UAF/Double-Free/OOB/Integer) | **suppressed** (statisch) | cppcheck + Mustersuche + Guards; keine ungesicherte Längenarithmetik in geprüften Sinks; ASan/UBSan/LSan/Valgrind **deferred** (CAND-020) |
| 10 | DoS/Ressourcen (kleine Chunks, viele Header, langsam, Leaks, Sättigung) | **suppressed** (statisch) (+ CAND-025 low) | Header-/Event-Limits, Zähler-Sättigung, 32-KiB-Chunks, Deadlines/Timeouts, Slot-Reservierung; **Ausnahme:** Composite-UDS Cleanup ohne Deadline hält Slot (CAND-025); Runtime-Soak **deferred** |
| 11 | Concurrency/Races (UDS, Reload, Rotation, Reconnect) | **suppressed** (statisch) / Race-Tests **deferred** | Mutex um Event-Sink, atomare Flags, Slot-Reservierung, bind/readiness-Guards; CAND-021 |
| 12 | Konfiguration/Build/Supply-Chain | **suppressed** | SHA-Pins aller Actions, https-only, Locks, keine attacker-controlled Caches, kein `pull_request_target`, Token-Weitergabe geprüft; apt-Beobachtung CAND-017 not_applicable |
| 13 | Go-Runtime (Envoy ext_proc/composite, Traefik) | **suppressed** (+ CAND-024/025/026 low) | Agent abgeschlossen: ~14k Zeilen gelesen, `go vet` clean; Injection/Deserialisierung/Fail-open/Frame-Parser/Constant-Time/Leaks negiert; drei Low-Inkonsistenzen registriert |
| 14 | PR-377 Phase-4-Umsetzung | **reportable (low)** upstream | B1/B2/B3 (+B5 deferred); kein Parent-Code betroffen |

## Angreifer- zu Pfad-Zuordnung (Auswahl)

- Gleiche UID lokal: Pfad 1/2 → suppressed (Guards), Same-UID-Rest als dokumentierte Grenze (CAND-Register Limitationen).
- Bösartiger Upstream: Pfad 3/5 → suppressed (Response-Companion-Validierung, Fail-Closed).
- Externer Client: Pfad 6/7 → deferred/not_applicable (Engine/Host).
