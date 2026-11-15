# Feasibility- und Abschlussstatusmodell (keine Vollständigkeitsbehauptung)

## Status

**Teilweise abgeschlossen — statische Tiefenprüfung mit materiellen Deckungslücken.** Es wird keine exhaustive Abdeckung beansprucht; kein stiller Downgrade.

## Was abgedeckt ist

- Parent-Quellen (`common/`, `connectors/` C/H, Go, Python-Harness) statisch: cppcheck, Muster-Pässe, manuelle Grenz-Review, Transport/Framing/Pfad/Peer-Cred/Log/Redaction/Escape/Dos-Guard/Enforcement-Semantik, Apache/NGINX/HAProxy/lighttpd/Traefik/Envoy-Connector-Lifecycle-Guards.
- CI/Supply-Chain und Python-Skripte (delegierte Pässe, read-only).
- Upstream PR #377 als statischer Diff-Read gegen Parent-Stand.

## Was fehlt (und welche Abdeckung dadurch fehlt)

| Lücke | Fehlende Abdeckung |
|---|---|
| Kein Host-/Engine-Build in dieser Sitzung | keine Runtime-Repros, keine Intervention-Visible-Status-Beweise, keine P4-Commit-Szenarien |
| Keine Sanitizer/Fuzzer/Crash-Harness | Memory-Safety-Beweise nur statisch (Proof Gap CAND-020) |
| Kein Differential-Parser-Test | Desync/Bypass-Kandidaten nicht beobachtet (CAND-018/019) |
| Kein H2/H3-Runtime | H2/H3-Übersetzung, queued-reset-Prompt-Verhalten unbewiesen (CAND-015) |
| Kein CRS-/Regelwerk-Lauf | Regelentfernung/Target-Änderung/ctl-Szenarien nur konzeptionell |
| Kein Soak/Race-Injection | DoS-/Race-Klassen statisch beurteilt, nicht belastet |
| Framework/MRTS/Hosts nicht im Scope | deren Grenzen unverifiziert |
| Go-Agent (CAND-023) ausstehend | Envoy/Traefik-Runtime-Ergebnis unvollständig |
| `$codex-security:fix-finding` nicht vorhanden | vorgeschriebener Fix-Weg nicht maschinell ausführbar |
| Kein `make quick-check`/`make test` | Repo-eigene Gates nicht neu ausgeführt |

## Feasibility-Klassifikation

- **Machbar und getan:** statische Analyse, Scanner, Diff-Review, Dokumentation.
- **Machbar, aber nicht getan (Ressource/Prereq):** Runtime-Beweise (Build/Hosts/Sanitizer/Fuzz) — Aufwand außerhalb dieser Sitzung; `ON_DEMAND_TESTS`/gesonderte Autorisierung nötig.
- **Nicht machbar hier:** Upstream-/Host-Repos ändern; Framework/MRTS-Änderungen; Live-Advisory-Forschung jenseits der eigenen Kenntnis.

## Abschlusskriterien-Abgleich

- Alle relevanten Dateien/Runtime-Flächen inventarisiert: **im Parent-Scope ja** (Host/Engine/Framework ausgenommen, dokumentiert).
- Hochrisikogrenzen mit Coverage-Eintrag: **ja** ([06-coverage-matrix.md](06-coverage-matrix.md)).
- Kandidaten mit Discovery/Validation/Attack-Path: **statisch ja; Runtime für CAND-001/012-015/018-023 offen (deferred, nicht suppressed)**.
- Validierte Connector-Findings behoben: **keine validierten (kein Repro) → kein Fix; Vorschlag dokumentiert**.
- Originalangriff nach Fix nicht reproduzierbar: n/v (kein Fix).
- Legitime Kontrollfälle: statisch dokumentiert ([09-regression.md](09-regression.md)).
- Bypass-Variante pro Fix: n/v.
- Globale Findings protokolliert: CAND-012/013/014/015 (upstream), CAND-017 (Policy-Beobachtung), CAND-022 (Engine/Host-Familien).
- Ausgeführte/nicht-ausgeführte Tests ehrlich erfasst: ja ([09-regression.md](09-regression.md)).
- Doku/Change-Record konsistent mit Diff: dieses Verzeichnis; kein Repo-Code-Diff.
- Parent/Framework/MRTS-Grenzen verifiziert: ja (Identitäten oben).
- SHA-Reconciliation bei Delivery: keine Delivery (kein Commit/PR).
