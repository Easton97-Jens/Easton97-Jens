# Phase 10/11 — Fixes und Change-aware Bypass-Review

## Phase 10: Fix jedes validierten Connector-lokalen Findings

**Kein Fix durchgeführt.** Begründung (keine Stille Herabstufung):

1. Kein Kandidat hat eine reproduzierte, validierte Exploitbarkeit im Parent-Scope. Der einzige reportable Kandidat (CAND-001) ist niedrig (Evidence-Integrität, kein Speicherfehler) und statisch, nicht runtime-validiert.
2. Repo-Politik `security-policy.md`: „Do not patch speculative source patterns before establishing reachability or a broken control."
3. Das vorgeschriebene Werkzeug `$codex-security:fix-finding` ist in dieser Umgebung **nicht vorhanden**; kein gleichwertiger Ersatz wurde installiert (Installationsverbot gemäß AGENTS.md).

**Fix-Vorschlag (unapplied, für Owner):** CAND-001, `haproxy_spop_diagnostic_runtime.c:2667`:
```c
(void)snprintf(rule_id, sizeof(rule_id), "%u",
    decision->rule_id > 0 ? (unsigned int)decision->rule_id : 0U);
```
Alternative: `%d` mit `int` und Dokumentation negativer IDs als Engine-Fehlercode. Regressionstest-Vorschlag: `rule_id=-5` → Event enthält `-5` (bzw. `0`), konsistent zum Wire-Pfad; legitimer Kontrollfall `rule_id=12345` bleibt `12345`.

## Phase 11: Change-aware Bypass-Review

- Ohne Fix n/v. Für CAND-001 geprüft: einzige `%u`-mit-`int`-Instanz im Scope (Zeile 1969 castet korrekt, 5040/5041 nutzt `%d`); Äquivalenz-Sinks nicht betroffen. Ein Fix an 2667 schließt die Instanz vollständig.
- PR-377 B1–B6: Upstream-Owner; keine Parent-Änderung autorisiert. B2 wäre bei Rückport ein Politik-Konflikt (`modsecurity_phase4_body_limit` entfernt vs. deprecated-akzeptiert) und müsste vor Rückport entschieden werden.

## Weitere Fix-Vorschläge (unapplied, Go-Pass; gleiche Begründung: kein Runtime-Repro, kein `$codex-security:fix-finding`, keine Patch-Autorisierung)

- **CAND-024** (`internal/compositetraefik/uds.go` Serve / `composite_middleware/middleware.go` dial): SO_PEERCRED-Prüfung wie am Response-Observer-UDS einführen (uid+gid, beide Richtungen); legitimer Kontrollfall: Observer-Pfad bleibt unverändert funktional; Bypass-Variante: gleiche-UID-Prozess ohne Reservierungsberechtigung wird abgewiesen.
- **CAND-025** (`uds.go:169`): Cleanup-Kontext mit Deadline statt `context.Background()`; zusätzlich fatal channel/Supervisor-Restart wie im Envoy-Processor (`processor.go:360-370`); legitimer Kontrollfall: normaler Request-Ende-Cleanup terminiert; Bypass-Variante: gewedgte Engine-Session wird nach Deadline erzwungen freigegeben.
- **CAND-026** (`forwardauth.go:237-246`): `Decision.RedirectURL` über denselben Validator wie Geschwister-Sinks (`validRedirectURL`/`\r\n`-Reject); legitimer Kontrollfall: normale Redirect-URL wird gesetzt; Bypass-Variante: URL mit CR/LF wird abgelehnt oder maskiert.

Alle drei sind niedrig; kein Speicherfehler; kein eigenständig ausnutzbarer Pfad ohne zusätzliche Preconditions.

## Autorisierungs-Verzicht

Host-/Upstream-Schwachstellen (H2-Host-Patch, Engine-Familien) werden nur als Cross-cutting dokumentiert; kein Patch ohne Autorisierung.
