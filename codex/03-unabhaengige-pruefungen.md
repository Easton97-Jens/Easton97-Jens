# Unabhängige Go-, C-/C++- und Shell-Prüfungen

**Stand:** 2026-11-22 UTC · **Quellen:** Parent `60a7b74e057769503d6b4cb01b2cc9ba8da875c8`, Framework `e1964415efcd3cda11614ce13b7d34331ee0cf06`.

Die vollständigen Befehle, Start-/Endzeiten und Exitcodes stehen im task-eigenen [Teilbericht](/var/tmp/codex/ModSecurity-conector/runs/angriffserkennung-e2e-20261122/independent/SUMMARY.md), [Ergebnis-JSON](/var/tmp/codex/ModSecurity-conector/runs/angriffserkennung-e2e-20261122/independent/results.json) und der [Diagnosenliste](/var/tmp/codex/ModSecurity-conector/runs/angriffserkennung-e2e-20261122/independent/diagnostics.tsv). Die dortigen Ergebnisse wurden nach Secrets-Scans ausgewertet; keine Quell-, Modul- oder Abhängigkeitsdatei wurde geändert.

Die ergänzenden tatsächlichen Framework-Go-Ausführungen sind im [Framework-Go-Teilbericht](/var/tmp/codex/ModSecurity-conector/runs/angriffserkennung-e2e-20261122/independent/framework-go/SUMMARY.md), [Ausführungsledger](/var/tmp/codex/ModSecurity-conector/runs/angriffserkennung-e2e-20261122/independent/framework-go/final-execution-ledger.json) und [Case-Ledger](/var/tmp/codex/ModSecurity-conector/runs/angriffserkennung-e2e-20261122/independent/framework-go/case-ledger.tsv) belegt: **15/15 Ausführungen, 41/41 beobachtete Leaf-Testfälle, 0 Skips, jeweils mit Race-Instrumentierung**. Die Auswahl umfasst 9 Standardausführungen mit 10 Cases und 6 explizite on-demand-Ausführungen mit 31 Cases.

Nach dem externen Merge änderte sich der Tooling-Lock, während die vier Go-Produktmodule unverändert blieben. Ein separater Neulauf auf Parent `d21e34eb` mit den privat aus dem aktuellen Lock provisionierten Tools **Staticcheck 2026.2.2 (0.8.2)** und **Govulncheck v1.10.0** ist im [aktuellen Ergebnisledger](/var/tmp/codex/ModSecurity-conector/runs/angriffserkennung-e2e-20261122/checks/go-current/results.tsv) mit Zeit und Exit pro Modul erhalten. Staticcheck endete in allen vier Modulen mit Exit 1 und wieder **25 + 2 + 2 + 3 = 32** Diagnosen. Govulncheck endete viermal mit Exit 0; nur Envoy meldete dieselben zwei Kandidaten `GO-2026-6860` und `GO-2026-6866`, beide ausschließlich mit einem `golang.org/x/net`-Modultrace ohne Paket oder Funktion. Der Scanner meldete Datenbankstand 2026-11-11. Alle dreizehn ausgewerteten Ergebnisdateien wurden explizit Secrets-clean geprüft; ein vorübergehender Scannerfehler bei einer einzelnen 196-Byte-Logdatei wurde durch erfolgreichen identischen Rescan aufgelöst. Der Neulauf ändert weder die unten erläuterte Reachability-Grenze noch ein Modulfile.

## Ergebnisübersicht

| Prüfung | Tatsächlich ausgeführter Scope | Ergebnis und Reichweite |
| --- | --- | --- |
| `go test -p 2 -count=1 ./...` | vier Parent-Module: Envoy `ext_proc`; Traefik `native_middleware`, `response_observer`, `composite_middleware` | 4 × Exit 0, **0 Go-Testfälle**: alle elf Pakete meldeten `[no test files]`. Nur Kompilierungsnachweis der Standard-Buildkonfiguration. |
| `go vet -p 2 ./...` | dieselben vier Module | 4 × Exit 0; statische Go-Vet-Prüfung. |
| `go test -race -p 2 -count=1 ./...` | dieselben vier Module | 4 × Exit 0, ebenfalls 0 Testfälle. Race-Instrumentierung wurde gebaut, aber keine Nebenläufigkeitssequenz ausgeführt. |
| Framework-Go-Inventar mit `--execution ID --strict-skips --race` | alle 15 aktuellen Go-Inventar-IDs, 41 Cases, unveränderte Source-Bindings und Go-Overlays | 15 × terminaler Exit 0, 41 beobachtete Leaf-Tests, 0 Skips. Fünf anfängliche Socket-Pfadlängenfehler bestanden nach privater TMPDIR-Verkürzung. Tatsächlich ausgeführte Vertrags-/Unit- und Nebenläufigkeitstests; kein Host-E2E-Nachweis. |
| Staticcheck 2026.2.2 | dieselben vier Module | 4 × Exit 1 nach task-eigener Cachekorrektur; 32 Diagnosen: Envoy 25, Traefik Native 2, Observer 2, Composite 3. Qualitätshinweise, keine validierten Sicherheitslücken. |
| Cppcheck 2.22.0 | 105 ausgewählte Parent-C-Dateien aus `common/` und `connectors/` | Exit 1; 98 Diagnosen: 96 Style und 2 Error. Beide Error-Meldungen betreffen fehlenden Host-Buildkontext/Makros, nicht einen beobachteten Komponentenbuild. |
| ShellCheck 0.11.0 | 29 Parent-Shellskripte aus `ci/` und `connectors/` | Exit 1; 56 Diagnosen in 16 Dateien: 54 Warning, 2 Info. 53 × SC1007 am gültigen `CDPATH= cd`-Muster; weitere SC2016, SC1091, SC2034. |
| `bash -n` | dieselben 29 Shellskripte | Alle 29 Syntaxprüfungen Exit 0. Kein Laufzeitnachweis. |
| Govulncheck 1.8.0 | vier Go-Module, source/symbol mode, Datenbankstand 2026-11-11 | Vier Kommandos Exit 0. Traefik: keine Finding-Objekte. Envoy: zwei `golang.org/x/net`-Kandidaten nur auf Modulebene, ohne Import-/Symboltrace. |
| `go list -deps ./...` | Envoy `ext_proc`, Standard-Buildtags, aktuelle Plattform, ohne Framework-Testoverlay | Exit 0; 348 Pakete. `golang.org/x/net/html` ist nicht im Importgraphen enthalten. |
| Actionlint v1.7.12 | alle 35 Parent-Workflows auf dem ursprünglichen Parent-HEAD `60a7b74e`; separater Neulauf auf `d21e34eb` | Beide Läufe Exit 1 mit genau einer Diagnose `[workflow-call]`: ungültiges `$/.github/workflows/reusable-five-connectors-profile.yml` in `all-connectors-no-crs.yml:14:11`. |
| `check-common-http-header-fuzz ON_DEMAND_TESTS=1` | Common-HTTP-Header-Fuzzer, libFuzzer mit ASan und UBSan | Exit 0; 433.566 Runs in 16 Sekunden. Zeitlich begrenzter Fuzz-Nachweis für diesen Harness. |
| `check-common-helpers-c17` | Common-Helper-Smoke mit GCC sowie separat `CC=clang` | Beide Exit 0, jeweils `common_helper_smoke: pass`. |
| `check-common-helpers-c23` | Common-Helper-Smoke mit GCC | Exit 0, `common_helper_smoke: pass`. C23 ist eine zusätzliche Diagnose und ersetzt den C17-Vertrag nicht. |
| Valgrind `--leak-check=full --show-leak-kinds=all --error-exitcode=99` | task-eigenes `checks/common/build/common-memory-safety/smoke` | Exit 0; 1 Allokation/1 Freigabe, 0 Bytes bei Ende, 0 Fehler. Kein Host-/Gesamtleaknachweis. |

### Go-Testgrenze

Die produktiven Go-Module deklarieren `go 1.26.9`; lokal wurde Go 1.27.4 mit `GOTOOLCHAIN=local`, `GOWORK=off`, `GOFLAGS=-mod=readonly` und externen Go-Caches benutzt. Die direkte `go test`-Auswahl enthält in diesem Checkout keine `*_test.go`-Dateien. Die tatsächlichen Framework-Go-Fälle wurden anschließend mit dem Framework-eigenen Python 3.15.2 und unverändertem Adapter `modsecurity_test_framework.connector` ausgeführt. Die 15 Inventar-IDs sind im Ausführungsledger einzeln aufgeführt; ihre 41 Case-IDs verweisen auf terminale, vom Runner geprüfte `summary.json`-Belege. Builds mit dem `libmodsecurity`-Tag sind aus diesen Aufrufen nicht ableitbar; diese konkreten Selektoren benötigten keinen SDK-Pfad.

Der erste Lauf aller 15 IDs bestand für 10 Ausführungen. Fünf erreichten den echten Testcode, scheiterten jedoch beim Unix-Socket-Bind im zu langen temporären Pfad mit `bind: invalid argument`. Nur `TMPDIR` wurde auf das task-eigene `/var/tmp/codex/ModSecurity-conector/runs/angriffserkennung-e2e-20261122/t` (UID 0, Modus 0700) verkürzt. Alle fünf unveränderten Selektoren bestanden danach mit `--race --strict-skips`. Erstversuche und Wiederholungen bleiben in den [Erstresultaten](/var/tmp/codex/ModSecurity-conector/runs/angriffserkennung-e2e-20261122/independent/framework-go/results.json) und [Wiederholungen](/var/tmp/codex/ModSecurity-conector/runs/angriffserkennung-e2e-20261122/independent/framework-go/retry-results.json) erhalten. Kein Skip oder Schutzcheck wurde abgeschwächt. Weitere bewahrte Go-Testquellen außerhalb dieser Inventar-IDs sind durch 15/15 nicht automatisch abgedeckt.

### Cppcheck-Interpretation

Die zwei Error-Diagnosen betreffen `APR_TIME_T_FMT` in `connectors/apache/src/mod_security3.c:721` und eine NGINX-Syntaxinterpretation in `connectors/nginx/src/ngx_http_modsecurity_module.c:1194`. Der generische Lauf erhielt nur `-Icommon/include`, keine echte Compilation Database, keine vollständigen Host-SDK-Includes oder Hostmakros. Beide Meldungen sind **Analysekonfigurationsgrenzen** und bleiben bis zum echten C17-/Hostbuild ungeklärt. C++17-Evaluator- und Framework-Quellen waren nicht in dieser 105-Dateien-Auswahl; deren native Build-/Analyseziele werden getrennt betrachtet. Scannerhinweise werden nicht automatisch zu Findings hochgestuft.

### Abhängigkeitskandidaten

Govulncheck meldete bei Envoy `golang.org/x/net v0.61.0` ohne importierten Paketpfad oder Symbolkette:

| ID | Offizielle Paket-/Symbolgrenze | Bewertung dieses Laufs |
| --- | --- | --- |
| [GO-2026-6860](https://pkg.go.dev/vuln/GO-2026-6860), CVE-2026-78661 | `golang.org/x/net/html`, HTML-Parse-Funktionen vor v0.62.0 | Modulversion trifft das Advisory; das betroffene Paket ist im geprüften Envoy-Standardbuild nicht importiert. |
| [GO-2026-6866](https://pkg.go.dev/vuln/GO-2026-6866), CVE-2026-97045 | `golang.org/x/net/html.Render` vor v0.62.0 | Gleiche Modulgrenze; das betroffene Paket ist im geprüften Standardbuild nicht importiert. |

Die zwei Fälle sind **Dependency-Kandidaten ohne importierten betroffenen Paketpfad im ausgewählten Standardbuild**. Der [Importgraph](/var/tmp/codex/ModSecurity-conector/runs/angriffserkennung-e2e-20261122/independent/framework-go/envoy-importgraph.log) und das [Aufrufprotokoll](/var/tmp/codex/ModSecurity-conector/runs/angriffserkennung-e2e-20261122/independent/framework-go/envoy-importgraph-command.json) grenzen dies auf Standard-Buildtags, aktuelle Plattform und den geprüften Source-Graphen ein. Andere Tags/Plattformen und ein ausgeliefertes Binary wurden nicht untersucht. Exit 0 des Govulncheck-JSON-Kommandos widerlegt seine Finding-Objekte nicht. Es erfolgte keine Änderung von `go.mod` oder `go.sum`.

### Workflowdiagnose

Actionlint beanstandet die tatsächliche `uses`-Zeile in `.github/workflows/all-connectors-no-crs.yml:14`: `$/.github/workflows/reusable-five-connectors-profile.yml` entspricht weder dem erlaubten relativen Format `./path/to/workflow.yml` noch `owner/repo/path/to/workflow.yml@ref`. Der Aufruf ist damit in beiden geprüften Parent-Revisionen fehlerhaft. Die ursprüngliche Diagnose und der exakte Scope sind in [actionlint.log](/var/tmp/codex/ModSecurity-conector/runs/angriffserkennung-e2e-20261122/independent/actionlint.log) und [actionlint-result.json](/var/tmp/codex/ModSecurity-conector/runs/angriffserkennung-e2e-20261122/independent/actionlint-result.json) erhalten. Ein vollständiger zweiter Lauf über die 35 Workflows des späteren Parent-HEAD `d21e34eb` endete ebenfalls Exit 1 mit genau derselben Diagnose; sein [separates Log](/var/tmp/codex/ModSecurity-conector/runs/angriffserkennung-e2e-20261122/independent/actionlint-current-d21e34eb.log) wurde Secrets-clean geprüft. Im Analyseauftrag erfolgte keine Korrektur.

### Native Common-Diagnostik

Die ergänzenden Root-Läufe sind durch die Secrets-geprüften Logs für [Header-Fuzzing](/var/tmp/codex/ModSecurity-conector/runs/angriffserkennung-e2e-20261122/checks/common/logs/check-common-http-header-fuzz.log), [GCC C17](/var/tmp/codex/ModSecurity-conector/runs/angriffserkennung-e2e-20261122/checks/common/logs/check-common-helpers-c17.log), [GCC C23](/var/tmp/codex/ModSecurity-conector/runs/angriffserkennung-e2e-20261122/checks/common/logs/check-common-helpers-c23.log), [Clang C17](/var/tmp/codex/ModSecurity-conector/runs/angriffserkennung-e2e-20261122/checks/common/logs/check-common-helpers-c17-clang.log) und [Valgrind](/var/tmp/codex/ModSecurity-conector/runs/angriffserkennung-e2e-20261122/checks/common/logs/valgrind-common-memory.log) belegt. Die erfolgreichen Harnesses haben ihren konkreten Common-Scope. Sie beweisen keine vollständige Memory Safety, keine Leakfreiheit aller Prozesse und keine Host-/Connector-Laufzeitqualifikation.

Ein zusätzlicher generischer clang-tidy-Lauf wurde hier nicht ausgeführt: Für diesen Teilauftrag lag keine eigene echte Compilation Database mit vollständigem Hostkontext vor. Die bereits bei Cppcheck sichtbaren Konfigurationsgrenzen werden dadurch nicht als neue Codefehler dupliziert. Native C17-/C++17-Analysewege bleiben eigenständige Nachweise.

## Ausführungs- und Schutzgrenzen

Der erste Staticcheck-Versuch scheiterte am geerbten nicht beschreibbaren `/root/.cache/staticcheck`. Danach wurden `XDG_CACHE_HOME` und `STATICCHECK_CACHE` nur auf task-eigene externe Verzeichnisse gesetzt; der wiederholte Lauf erreichte echte Diagnosen. Beide Versuche sind im externen Ergebnisprotokoll erhalten. Alle 285 ausgewählten Go-/C-/Header-/Shell-Dateien wurden vor dem Inhaltszugriff in 32 vollständigen Byte-Batches mit dem vorgeschriebenen Secrets-Scanner und Exit 0 geprüft. Hinzu kamen alle 27 eindeutigen an die Go-Selektoren gebundenen Framework-Quellen in neun Byte-Batches sowie die aktuellen Workflowdateien. Ergebnislogs wurden vor Auswertung ebenfalls mit Exit 0 geprüft. Kein Sonar-Codequalitätsresultat wird aus einem Secrets-PASS abgeleitet.

Vor dem ergänzenden Framework-Go-Lauf beanspruchte der Teilroot 0,531 GiB; der Storage-Check bestand. Go-Abhängigkeitsdateien blieben unverändert. Alle Prozesse dieses unabhängigen Teilauftrags sind terminal. Die vorliegenden Prüfungen beweisen weder Hostverkehr noch die Abwesenheit aller Sicherheitslücken.

Diese Analyse ist keine Produktionsfreigabe.
