# Phase 12 — Regression und Verhaltensprüfung

## Durchgeführte statische Kontrollfälle

| Fall | Beobachtung | Ergebnis |
|---|---|---|
| Legitime P2/P4 Ingest (Apache/Nginx/HAProxy/Traefik/lighttpd) | Guards, Limits, Fail-Closed-Brücken vorhanden | kein Regelverstoß |
| Späte Intervention (post-commit) | `safe` → log_only + Weiter; `strict` → connection_abort + NGX_ERROR (Parent); PR: analog | Semantik konsistent mit `docs/phase4-mode-budget.md` |
| ProcessPartial / Reject-Grenze | ret==0 akzeptiert mit Kommentar; Ret!=0/!=1 Fehler | konsistent |
| EOS genau einmal | `request_body_eos_released`, `replacement_body_terminal_sent`, `phase4_processed` | konsistent |
| Subrequest/Redirect-Isolation | `r->main`/`ctx->r == r`/`last_buf && r == r->main` | konsistent |
| Replace-Body | Content-Length/ETag/Last-Modified/Accept-Ranges/Content-Type/Encoding geleert | kein Desync-Indikator |
| UDS-Fremd-UID | SO_PEERCRED + 0700-Parent + realpath + device/inode | abgelehnt (Ausnahme CAND-024: MSC2-Composite-UDS ohne Peer-Cred) |
| Redirect-Sink-Familie | Processor/CompositeEnvoy/Middleware/Observer validieren; ForwardAuth nicht (CAND-026) | Inkonsistenz bestätigt |
| Cleanup-Deadline-Familie | Envoy-Processor fatal channel + Supervisor; Composite-UDS Background-ctx (CAND-025) | Inkonsistenz bestätigt |
| Log-Sink | 0600, O_NOFOLLOW, Ownership, Escape/Redact | kein Leak-Indikator |

## Nicht durchgeführte Verhaltensprüfungen (ehrenlich erfasst)

- Kein `make quick-check` / `make test` / `make build-nginx` (Prereqs/Host-Toolchains nicht in dieser Sitzung hergestellt; `make check-bilingual-docs` ist dokumentiert CPU-bound).
- Kein ASan/UBSan/LSan/Valgrind, kein Fuzz, kein Crash-Harness, kein Differential-Parser-Test, kein H2/H3-Runtime, kein CRS-Lauf, kein Soak, kein Race-Injection-Test.
- Kein Runtime-Beweis für PR-377 (keine Build/Materialisierung des PR-Head; 143 Tests nicht ausgeführt).

Diese Lücken sind **Deckungslücken**, keine Bestandsnachweise.
