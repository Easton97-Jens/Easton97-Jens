# Repository-Integrität und technische Evidenzbasis

## Beweisregel

Diese Analyse behandelt ausschließlich aktuelle technische Primärartefakte und frische Ausführungen als Zustandsbeleg. Ausgeschlossen sind insbesondere `README*`, `docs/`, `reports/`, `CHANGELOG*`, `CONTRIBUTING*`, `SECURITY.md`, `COMPILE_*`, Markdown in Connector-/Common-/Example-Bereichen, bestehende `.codex`-Analysen/-Findings/-Runs/-Reports, Issue-/PR-Beschreibungen, Commit-Nachrichten und historische Chat- oder Testerzählungen.

Policy- und `AGENTS`-Dateien steuern die Ausführung, belegen aber keinen technischen Produktzustand. Bestehende generierte Reports dürfen als zu prüfende Writer-/Governance-Oberfläche inventarisiert, nicht als Wahrheit über ausgeführte Tests übernommen werden.

## Aktuelle, zulässige Quelloberfläche

Die Zählung verwendet jeweils `git ls-files`, entfernt die oben ausgeschlossenen Dokument-/Historienpfade und gruppiert die verbleibenden getrackten Dateien. Sie misst Dateien, nicht Codezeilen oder Qualität.

| Boundary | Hauptbereiche und Dateizahlen | Dominante technische Typen |
| --- | --- | --- |
| Parent | `tests` 238, `connectors` 285, `ci` 169, `common` 150, `examples` 139, `.github` 32, `scripts` 9, Root 8 | Python 340, C 135, Header 102, Shell 99, Conf 94, YAML/YML 110, Go 46, JSON 27 |
| Framework | `tests` 407, `ci` 108, `.github` 18, Root 9, Python-Paket 4, `src` 2 | YAML/YML 258, Python 157, Shell 46, Conf 24, JSON 22 |
| MRTS | `config_infra` 204, `generated` 172, `feature_demo` 30, `config_tests` 16, `mrts` 5, `tools` 4 | YAML 196, Load-Dateien 139, Conf 78, Python 10 |

## Technische Eingänge

Der Parent enthält als direkt überprüfbare Eingänge:

- ein Root-`Makefile` mit getrennten Targets für Build, Konfigurationsladen, request-freien Start, Runtime-Smoke, No-CRS-Baseline und Full-Lifecycle;
- connectorlokale Makefiles für Envoy, HAProxy, Traefik und lighttpd sowie Apache-Autotools;
- Go-Module für Envoy `ext_proc` und drei Traefik-Komponenten;
- aktuelle CI-Workflows und Shell/Python-Harnesses;
- C/C++- und Go-Implementierungen, Header, Maschinenkonfiguration und Tests;
- gepinnte Runtime-Komponenten- und Provenienzlogik in Parent/Framework;
- zwei getrennte Submodule mit eigenem Git- und Instruktions-Boundary.

Die zehn verlangten Betriebswege werden nicht aus einem gemeinsamen Connector-Label abgeleitet, sondern getrennt geführt: Apache, NGINX, HAProxy HTX, HAProxy SPOE/SPOP, Envoy `ext_authz`, Envoy `ext_proc`, Traefik `forwardAuth`, Traefik native Middleware, lighttpd stock/Sidecar und lighttpd patched/native.

## Aussageklassen

Jede spätere Aussage wird einer Evidenzklasse zugeordnet:

1. `source_backed`: direkt durch aktuelle Source-/Build-/Test-/Workflow-Zeilen gestützt;
2. `configured`: maschinenlesbar konfiguriert, aber noch nicht ausgeführt;
3. `build_observed`: frischer Build mit beobachtetem Exit und Artefakt;
4. `startup_observed`: realer Hostprozess erreichte nachweisbar Readiness;
5. `traffic_observed`: Client-, Host- und Upstream-Ereignis sind kausal korreliert;
6. `recovery_observed`: Fehler/Reaktion/Folgeanfrage und Cleanup wurden frisch beobachtet;
7. `remote_readback`: aktuelle read-only API-/CLI-Abfrage;
8. `hypothesis`: prüfbare Vermutung, ausdrücklich kein Finding;
9. `blocked` oder `not_applicable`: mit präzisem Grund und Attempt-Ladder.

Ein vorhandener Testname, Workflow oder Capability-Eintrag belegt nur eine vorgesehene Oberfläche. Er belegt weder Ausführung noch Bestehen noch Hostwirkung.

## Reproduzierbarkeit und Grenzen

- Stichtag: `2026-09-13`; Parent/Framework/MRTS-SHAs stehen in `03-git-and-submodule-state.md`.
- Die technische Quellzählung ist reproduzierbar über RTK-präfixiertes `git ls-files` plus explizite Ausschlussfilter.
- Extern bezogene Komponenten müssen URL/Revision/Digest und eine temporäre, isolierte Ablage besitzen.
- Alte Run- oder Reportdaten dürfen nur Gegenstand einer Writer-/Wahrheitsprüfung sein; kein späteres Ergebnis darf sie als frischen Testerfolg hochstufen.

## Integritätsurteil am Startpunkt

- Alle drei maßgeblichen Arbeitsbäume waren ohne getrackte oder ungetrackte Änderungen.
- Beide verschachtelten Gitlinks entsprachen bytegenau dem ausgecheckten Child-HEAD.
- Die autorisierte Run-Ausgabe liegt in einem ignorierten, eng begrenzten Parent-Pfad; Produktquellen und Submodule bleiben unverändert.
- Externes Build-/Runtime-Material wird nicht in die Checkouts geschrieben, sondern unter einem privaten, manifestierten Run-Root erzeugt.
- Vier nicht mehr vorhandene Framework-Worktree-Pfade sind als Metadatenhygiene-Risiko erfasst; sie ändern den aktuellen Framework-Tree oder Gitlink nicht.

Die Startintegrität ist damit lokal belegt. Beim Runtime-Provisioning entstanden anschließend vier task-eigene, ungetrackte Parent-Buildartefakte. Der Hauptagent hat sie exakt gehasht und in die registrierte externe Tempquarantäne verschoben; danach meldet `git status` wieder `## master...origin/master`. Damit ist der Parent-Arbeitsbaum erneut clean. Die endgültige Boundary-Prüfung von Framework und MRTS sowie die vollständige Prozess-/Tempreinigung bleiben Teil des Abschlussabgleichs. Remote-Frische, Branch Protection, CI und Sonar sind getrennte read-only Nachweise.
