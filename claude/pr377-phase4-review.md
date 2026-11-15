# Bewertung upstream PR owasp-modsecurity/ModSecurity-nginx#377 (Phase 4)

**Stand:** PR `master-phase4`, OPEN, Head `7a5a336c58a2a6a42e8e7e34787f8da855088132` (abgerufen 2026-11-15 via `gh pr view/diff`).
**Vergleichsbasis:** Parent `master` @ `fc45442e`, insb. `d420a12c` (#448) und Nachfolger.
**Methode:** vollständiger Diff-Durchles der sicherheitsrelevanten Dateien (`body_filter.c`, `access.c`, `header_filter.c`, `module.c`-Config, `log_metadata.h`, H2-Patch-Header), Abgleich gegen Parent-Quellen. **Kein Build, keine Runtime** (Proof Gap, siehe unten).

## Gesamturteil

Der PR setzt das Parent-Phase-4-Modell (`off`/`safe`/`strict`, Late-Intervention, Engine-Limit-Hoheit) korrekt und mit hoher Sorgfalt um. Die historischen Lücken des Standalone-Connectors sind geschlossen; der Parent ist in diesen Punkten bereits weiter bzw. gleichwertig. Es bleiben konkrete Verbesserungspunkte (B1–B6), aber **kein reproduzierter, validierter Exploit** im PR-Umfang.

## Bestätigte Stärken (mit Beleg im Diff)

- **File-backed Response-Bodies werden inspiziert** (`ngx_http_modsecurity_append_file_response_body`, 32 KiB-Chunks, short-read = Fehler). Der alte Code las nur `buf->pos` → P4-Bypass bei file-backed Responses. Parent hat dies bereits (`connectors/nginx/src/ngx_http_modsecurity_body_filter.c:375-489`).
- **Request-Temp-File-TOCTOU-Guard**: Größe vor/nach dem Lesen verifiziert, short read = Fehler (`access.c`-Diff). Parent-Äquivalent in `ngx_http_modsecurity_access.c:847-913`.
- **`msc_append_*` ret==0 = ProcessPartial** explizit dokumentiert und akzeptiert; nur `!=0 && !=1` ist Fehler → kein stilles Fail-open.
- **EOS genau einmal, Subrequest-Isolation**: `last_buf = source->last_buf && r == r->main`, `last_in_chain` für Subrequests, `replacement_body_terminal_sent` vor Dispatch (kein Double-EOS).
- **Replace-Pfad säubert Header** (`ngx_http_clear_content_length/last_modified/etag/accept_ranges`, Content-Type/Encoding weg, `content_length_n = 0`, `header_only = 1`) → kein Response-Desync nach Body-Ersatz.
- **Fail-Closed**: `phase4_error_gate` (`connection->error = 1`, `NGX_ERROR`), `phase4_failed` sperrt Resumption; `phase4_processed` verhindert doppeltes `msc_process_response_body`.
- **Zähler sättigen** statt künstlichem Delivery-Limit; Integer-Overflow-Guards bei `bytes_seen/inspected`.
- **JSON-Escape, Redaction, Rule-ID-Extraktion aus vollständigen Metadaten** (keine Text-Matching-Extraktion aus Engine-Logzeilen).
- **H2-Strict-Reset** via Host-Core-Patch mit Idempotenz-/Drift-Prüfung und unpatched-Baseline-CI-Beweis.

## Offene Punkte / Verbesserungen

| ID | Stelle | Problem | Schwere | Empfehlung |
|---|---|---|---|---|
| B1 | `phase4_handle_intervention` pre-commit-Zweig | Event-Log-Fehler vor Commit → `response_body_failure` → **500 statt 403**, dabei geht das Intervention-Event verloren (Audit-Loss bei vollgeschriebenem/nicht schreibbarem Log) | niedrig/mittel | Gewünschten Status beibehalten, Log-Fehler als `error.log`-Diagnose (wie post-commit Safe); oder bewusst 503 mit eigenem Event |
| B2 | `module.c`-Config | `modsecurity_phase4_body_limit` deprecated/ignored akzeptiert — **widerspricht der aktuellen Parent-Politik** ("removed, not silently accepted", `docs/phase4-mode-budget.md`) | niedrig (Divergenz) | Entfernen oder explizit als Standalone-Kompatibilität kennzeichnen; Rückport-Konflikt vermeiden |
| B3 | `phase4_handle_intervention` (`phase4_headers_checked`) | Nur **ein** spätes P4-Event pro Request; weitere Matches in späteren Chunks werden nicht separat protokolliert | niedrig | Absicht dokumentieren oder pro Chunk/Intervention aggregieren |
| B4 | `log_metadata.h` | Redundantes `intervention`-Feld neben `rule_id` (Review-Vorschlag abgelehnt) → Verwechslungsrisiko in Evidence | niedrig | Trennen/dokumentieren |
| B5 | H2-Patch-Betrieb | Prompt-Strict-Reset nur mit gepatchtem Host-Binary; Dynamic-Module-Installation ohne Rebuild bleibt "nicht prompt" | mittel (operational) | Preflight/Readiness-Check für Patch-Präsenz im Betreiber-Workflow |
| B6 | Architektur | PR hat **keine** Common-Runtime-Gegenstücke des Parent (MRC1-Protokoll, Peer-Cred, Dos-Guard, Event-Pipeline, Path-Policy) | info | Parent als Referenz nutzen, falls upstream diese Schicht nachziehen will |

## Zur Frage "zusammen mit dem Parent-Stand"

- Der PR adaptiert `d420a12c` (#448). Eltern-Nachfolger (#445/#447/#450/#451) betreffen **nicht** nginx (#445: Apache/Envoy/CI; #447/#450/#451: Pins/CI/Submodule). Für nginx ist der PR daher funktional aktuell; konzeptionelle Nachzügler (Common-Runtime-Validierungen, `phase4_fail_control`/`phase4_observation`-Trennung) existieren nur im Parent.
- Der Parent hat B1-analog gelöst: `phase4_log_failure` vs. `phase4_fail_control` sind getrennt (`connectors/nginx/src/ngx_http_modsecurity_body_filter.c:54-57`); der PR verschmilzt beides im pre-commit-Zweig.

## Proof Gaps (keine Unterdrückung)

- Kein Build des PR-Head, keine Ausführung der 143 Unit-Tests, kein H2-Reset-Repro, kein Differential-Parser-Test, kein Sanitizer-Lauf. Diese Punkte sind `deferred`, nicht `suppressed`.
