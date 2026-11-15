# Phase 1 — Repository- und Policy-Auflösung

## Aufgelöste Autoritätsquellen (Reihenfolge gemäß AGENTS.md)

1. Produkt-Quelltext und eingecheckte Verträge (`common/`, `connectors/`, `docs/`).
2. Root-`Makefile` + komponenteneigene Build-Dateien.
3. Versionierte Architektur-/Connector-/Testing-Doku.
4. Aktuelle Tests, CI-Workflows, Run-scoped Evidence.
5. Lokale Codex-Politiken (`.codex/context/`), geladen: `security-policy.md`, `sonarqube-policy.md`, `protocol-and-hardening.md`, `connector-matrix.md`, `findings-policy.md`, `feasibility-policy.md`, `definition-of-done.md`, `security/connectors/*.md`, `security/checks/*.md` (Auswahl: modsecurity-bypass, request-desync, protocol-framing, filesystem-ipc, memory-lifecycle, resource-exhaustion, logging-disclosure, config-injection, supply-chain, runtime-failure-recovery, response-commit-phase4, evidence-integrity, concurrency-races, http-normalization, advisory-research, finding-validation).

## Identitäten (Stand 2026-11-15)

- Parent HEAD: `fc45442e` (`chore: update submodules (#451)`), Branch `master`, Working Tree enthält nur die zwei geänderten Handoff-Dokus (vor Arbeitsbeginn gescannt, Secrets clean).
- Framework-Submodule: `modules/ModSecurity-test-Framework` @ `31531f74…` (separates Repo, separater Owner).
- MRTS: `tools/MRTS` @ `ee21744…` (read-only by default).
- Secrets-Vorabklärung: alle Parent-Quellverzeichnisse (`common connectors ci scripts tests config examples .github`) via `/usr/local/bin/sonar-with-env analyze secrets` gescannt → Exit 0, keine Funde. Rohausgabe unterdrückt, Exit-Status ausgewertet (gemäß sonarqube-policy).

## Scope-Abgrenzung

- **Autorisierter Fix-Scope:** Parent-eigenes Connector-Material (C/Go/Python/Build/CI im Parent).
- **Kein Fix-Scope (Cross-cutting nur):** Framework, MRTS, libmodsecurity, Apache, NGINX, HAProxy, Envoy, Traefik, lighttpd, Go-Stdlib/Drittanbieter.
- **Keine Änderung an:** `.codex/context/`, Global-Hooks, Sonar-Konfiguration, Workflow-Pins.

## Methoden-Stack

- Statisch: `cppcheck --enable=all` (105 Dateien, Parent), Muster-Greps (`strcpy/sprintf/system/popen/shell=True/eval/exec/pickle/yaml.load`), manuelle Grenzreview (Transport-Framing, Pfad-Safety, Peer-Cred, Log-Sanitizing, JSON-Escape, DoS-Guard, Enforcement/Fail-Closed).
- Delegiert: 3 unabhängige Agenten (Go-Runtime, Python-CI, CI/Supply-Chain) mit Read-Only-Mandat.
- Runtime: keine (Feasibility in [11-limitations.md](11-limitations.md)).

## Durchgeführte Scans (Rohartefakte)

- `/var/tmp/codex/ModSecurity-conector/claude-security-review-20261115/cppcheck-parent.txt` (242 KB, Exit 0; Include-Rauschen herausgefiltert).
- Secrets-Scan-Exit-Codes je Verzeichnis (alle 0).
