# Phase 5 — Finding-Discovery-Pässe (unabhängig)

| Pass | Methode | Scope | Ergebnis |
|---|---|---|---|
| D1 | Muster-Grep (strcpy/strcat/sprintf/system/popen/shell=True/eval/exec/pickle/yaml.load/unsafe memcpy) | `common/`, `connectors/` (C/H), `ci/`, `scripts/`, `connectors/*/harness` | 3 strcpy (Traefik Provenance, alle durch `safe_parent`-Längenguard abgesichert → CAND-011 suppressed); 90 memcpy-Stellen mit Grenzchecks bemustert; Python-Greps: nur trusted-by-design `exec(compile(...))` auf SHA-gepinnten/quellgesicherten Dateien |
| D2 | `cppcheck --enable=all` (105 Dateien) | Parent C/C++ | 63 Meldungen: überwiegend Include-Rauschen/Style; 1 echter Typ-Mismatch (CAND-001), Rest false positives mit Gegenbeleg (Register) |
| D3 | Secrets-Scanner (`sonar-with-env analyze secrets`) | alle Parent-Quellverzeichnisse + geänderte Handoffs | Exit 0 überall; keine Secrets |
| D4 | Manuelle Grenz-Review | MRC1-Transport-Framing, Pfad-Safety (realpath/O_NOFOLLOW/0700/Peer-Cred), Event-JSONL-Sink, JSON-Escape, Redaction, Dos-Guard, Blocking-/Enforcement-Semantik, Apache EOS/ErrorDocument, NGINX last_buf/Subrequest, Traefik Provenance, lighttpd ABI-Guard | Guards bestätigt; kein Speicherfehler-Kandidat reproduzierbar |
| D5 | PR-377-Diff-Review (upstream) | `body_filter.c`, `access.c`, `header_filter.c`, Config, H2-Patch | 6 Verbesserungspunkte B1–B6, kein validierter Exploit |
| D6 | Delegierte Agenten (Read-Only) | Go-Runtime (Envoy ext_proc/composite/Traefik), Python CI/Scripts, CI/Supply-Chain | Python: keine erreichbaren Defekte (31 Dateien, 7 Kategorien negiert); CI: keine Defekte (5 Kategorien, Pin/Transport/Permission/Injection/Cache negiert); Go: ~14k Zeilen gelesen, `go vet` clean, 3 Low-Findings (CAND-024/025/026) |

## Deduplikation (Phase 6)

Kandidaten wurden nach Root-Control-Datei + Sink + Instanzschlüssel zusammengeführt; unabhängig erreichbare Instanzen (verschiedene Sinks/Call-Stellen) bleiben getrennt. Helper-Äquivalenz wurde nicht als Zusammenfassung benutzt.

## Validierung (Phase 7)

Jeder Kandidat: statischer Pfad, Trigger-Szenario, stärkster Gegenbeleg, Validierungsmethode, Status. Nicht-reproduzierbare Kandidaten werden nicht wegen fehlender Runtime unterdrückt, sondern als `deferred` mit Proof Gap geführt.
