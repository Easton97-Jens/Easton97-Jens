# Deep-Security-Untersuchung — Parent-Connector-Scope (Claude Code)

**Datum:** 2026-11-15
**Untersuchungsleiter:** Claude Code (Sitzung `ModSecurity-conector`)
**Scope:** Parent-Repo `Easton97-Jens/ModSecurity-conector` @ `master` (HEAD `fc45442e`), Parent-eigenes Material: `common/`, `connectors/`, `ci/`, `scripts/`, `tests/`, `config/`, `examples/`, `.github/`, Root-Build.
**Nicht im Fix-Scope:** Framework-Submodule (`modules/ModSecurity-test-Framework`), MRTS, Host-Engines (libmodsecurity, Apache, NGINX, HAProxy, Envoy, Traefik, lighttpd) — eigene Repos/Owners; dort nur Cross-cutting-Dokumentation.
**Arbeitsartefakte:** `/var/tmp/codex/ModSecurity-conector/claude-security-review-20261115/` (cppcheck-Rohreport, Scanner-Outputs, Compile-Proben).

## Phasen-Status (14 Phasen gemäß Auftrag)

| # | Phase | Status | Beleg |
|---|-------|--------|-------|
| 1 | Repository- und Policy-Auflösung | abgeschlossen | [01-scope-policy.md](01-scope-policy.md) |
| 2 | Angriffsflächen-Inventur | abgeschlossen (Parent-Scope) | [02-attack-surface.md](02-attack-surface.md) |
| 3 | Repository-weites Threat Model | abgeschlossen | [03-threat-model.md](03-threat-model.md) |
| 4 | Connector-spezifisches Threat Model | abgeschlossen (6 Profile) | [03-threat-model.md](03-threat-model.md) |
| 5 | Finding-Discovery-Pässe | 6 eigene Pässe + 3 delegierte Pässe | [04-discovery-passes.md](04-discovery-passes.md) |
| 6 | Semantische Deduplizierung | abgeschlossen | [05-finding-register.md](05-finding-register.md) |
| 7 | Validierung jedes Kandidaten | abgeschlossen (statisch); Runtime-Repros offen | [05-finding-register.md](05-finding-register.md) |
| 8 | Attack-Path-Analyse | abgeschlossen für Candidaten | [05-finding-register.md](05-finding-register.md) |
| 9 | Severity/Reportability | abgeschlossen | [05-finding-register.md](05-finding-register.md), [06-coverage-matrix.md](06-coverage-matrix.md) |
| 10 | Fix validierter Connector-Findings | **kein validierter Fix durchgeführt** (Begründung in 08) | [08-fixes.md](08-fixes.md) |
| 11 | Change-aware Bypass-Review | n/v (kein Fix) | [08-fixes.md](08-fixes.md) |
| 12 | Regression/Verhaltensprüfung | statische Kontrollfälle; Runtime ausgesetzt | [09-regression.md](09-regression.md) |
| 13 | Dokumentation/Evidence/Delivery | dieses Verzeichnis | [README.md](README.md) |
| 14 | Scope-/Integritäts-Reconciliation | abgeschlossen | [10-reconciliation.md](10-reconciliation.md) |

## Gesamtergebnis (Kurzfassung)

- **Kein reproduzierter, validierter Exploit** im Parent-Connector-Scope. Kein hochschweres Finding.
- **Fünf niedrigschwere reportable Kandidaten:** CAND-001 (`%u`/`int rule_id` in HAProxy SPOP Event-JSON), CAND-024 (MSC2-Composite-UDS ohne SO_PEERCRED, Geschwister-Inkonsistenz), CAND-025 (Composite-UDS-Cleanup ohne Deadline hält Admission-Slot), CAND-026 (ForwardAuth `Location`-Sink ohne CRLF-Validierung), CAND-012/013/014 (upstream PR #377, B1–B3). Alle mit Fix-Vorschlag, unapplied (keine Runtime-Repro, keine Patch-Autorisierung, `$codex-security:fix-finding` nicht vorhanden).
- 11 Kandidaten `suppressed` mit Gegenbelegen, 1 `not_applicable`, 6 `deferred` mit Proof Gap.
- **Deckungsgrenzen sind materiell:** kein Host-Build, kein ASan/UBSan/LSan, kein Fuzzing, kein Differential-Parser-Test, keine H2/H3-Laufzeit, keine CRS-Regression, Submodule und Host-Engines nicht geprüft. Siehe [11-limitations.md](11-limitations.md).
- Repo-interne Governance (Sonar-Triage 2026-10-28) dispositioniert 83 verbleibende Kandidaten; diese Untersuchung hat keine neue Hochschwere-Klasse gegenüber diesem Stand gefunden.
- **Ergänzung:** Bewertung des aktuell offenen upstream PRs [owasp-modsecurity/ModSecurity-nginx#377](https://github.com/owasp-modsecurity/ModSecurity-nginx/pull/377) ("Implement Phase 4 handling") gegen den Parent-Stand: [pr377-phase4-review.md](pr377-phase4-review.md) — korrekt umgesetzt, mit sechs konkreten Verbesserungspunkten B1–B6 (kein reproduzierter Exploit).
