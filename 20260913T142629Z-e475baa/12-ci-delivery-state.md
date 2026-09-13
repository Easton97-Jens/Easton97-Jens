# CI- und Delivery-Zustand

## Geltungsbereich und Stichtag

Dieses Kapitel verbindet aktuelle Workflow-Definitionen mit einer Live-Abfrage des öffentlichen GitHub-Zustands. Repository-Head bei der Abfrage: Parent `e475baabf0787cbc804f176ae998b62156892825` (`master`), Framework `d4f7b69dc264852eac74e1439c0887fcb9fbe372` (`master`). Beide lokalen Heads stimmten mit `origin` überein. Die Aussagen über grüne Runs beziehen sich ausschließlich auf diese Revisionen und die beim Abruf sichtbaren Runs; sie sind keine Garantie für spätere Commits oder andere Runner-Konfigurationen.

## Live-Beobachtung bei GitHub

Für den Parent wurden 14 erfolgreiche Push-Workflow-Runs am exakten Parent-Head gelesen. Sichtbar waren unter anderem `test-traefik`, `verified-report-governance`, `test-haproxy`, `test-envoy`, `test-lighttpd`, `protocol-contract`, Scorecard, `quick-framework-check`, `test-nginx`, `test-common`, Workflow-Sicherheitslint, `test-apache`, `lint` und CodeQL. Erfolg bedeutet hier, dass GitHub den jeweiligen Run als erfolgreich meldete. Er beweist nicht, dass jeder Job einen Server gebaut, gestartet und mit Verkehr getestet hat.

Die beobachteten Jobnamen begrenzen den Umfang erkennbar: `traefik-contract`, `haproxy-structure`, `envoy-contract`, `lighttpd-contract`, `nginx-structure` und `common-structure` sind Vertrags- bzw. Strukturjobs. `test-apache` enthielt zusätzlich `apache-autotools-bootstrap`; `protocol-contract` meldete den Client-Preflight als übersprungen und den Vertragsjob als erfolgreich. Die CodeQL-Läufe umfassten Actions, begrenzten C/C++-Umfang, Envoy-Go, Traefik-Go und den vertrauenswürdigen Go-Version-Resolver. Das sind nützliche statische bzw. begrenzte Build-/Fuzz-Prüfungen, aber kein Laufzeitergebnis für alle zehn Integrationspfade.

Für das Framework waren am exakten Framework-Head die Workflows `lint`, CodeQL, `five-connectors-with-crs-no-mrts-contract`, Scorecard, `test-common`, CI-Security-Python-Qualität und CI-Security-Workflow-Lint erfolgreich. Ein erfolgreicher Vertragstest bleibt ein Vertragsnachweis. Er ersetzt keinen Live-Test. Scheduled Scorecard-/Bereinigungsruns wurden separat als erfolgreich beobachtet; sie ändern die Aussage über die konkrete Push-Revision nicht.

Die GitHub-Repository-Metadaten zeigten für Parent und Framework aktivierte Secret-Scanning-, Push-Protection- und Dependabot-Security-Update-Einstellungen. Das beweist die angezeigte Konto-/Repository-Konfiguration, nicht die Erkennung jeder Geheimnisart, die Vollständigkeit der Historienbereinigung oder das Fehlen von Schwachstellen. Beim Parent waren Secret-Validity-Prüfungen und Provider-Muster nicht aktiviert.

## Branch-Schutz und Delivery-Governance

Am Parent galt Ruleset `19138299` „Protect master“: Löschen und nicht-fast-forward Updates waren blockiert, Pull Requests benötigten die Auflösung von Review-Threads, und die sechs erforderlichen Statuskontexte lauteten `actions`, `bounded-c-cpp`, `envoy-go`, `traefik-go`, `actionlint` und `zizmor`. Die Regel verlangte keine Reviews und keine Code-Owner-Freigabe; es waren keine Bypass-Akteure eingetragen. Strikte Statuskontexte binden den Merge an aktualisierte Checks, während die fehlende Mindestzahl von Reviews eine Governance-Lücke für unabhängige Begutachtung darstellt.

Beim Framework galt Ruleset `19700778`: Löschen, nicht-fast-forward Updates und ungelöste Review-Threads waren geschützt. Es waren null erforderliche Reviews, keine Code-Owner-Freigabe und keine erforderlichen Statuschecks konfiguriert. Die Schutzregeln verhindern bestimmte Git-Operationen, garantieren aber ohne erforderliche Checks keine bestandene CI vor einem Merge.

Es wurden keine Branch-, Pull-Request-, Commit-, Push- oder Merge-Aktionen für diese Analyse ausgeführt. Das ist eine Aussage zum Analyseablauf; Delivery bleibt außerhalb der Autorisierung.

## Workflow-Design aus aktuellem Quellstand

Die Workflows im Parent verwenden überwiegend `contents: read` als globale Berechtigung und geben Schreibrechte gezielt an Jobs weiter, die SARIF hochladen. Drittanbieter-Actions in den eingesehenen Security-Workflows waren an vollständige Commit-SHAs gebunden. `ci-security-codeql.yml` läuft bei Pull Request, Push auf `master`, Zeitplan und manuellem Start; es trennt Actions, C/C++ und die Go-Module. Der C/C++-Job baut den begrenzten Common-C17-Umfang und führt den HTTP-Header-Fuzzer aus. Traefik-Go hat einen 15-Sekunden-Fuzz-Schritt; Envoy-Go wird gebaut. Diese Jobaufteilung begrenzt und benennt analysierte Bereiche, deckt jedoch nicht den gesamten nativen Connector-Code ab.

`ci-security-osv.yml` scannt im geplanten/manuellen Lauf Manifestdaten und vergleicht bei Pull Requests Basis und Head; SARIF wird hochgeladen. Die Scan-Schritte für Basis/Head sind als fortsetzbar trotz Fehler definiert (`continue-on-error`), während der Reporter auf Schwachstellen fehlschlagen soll. Das Ergebnis muss daher anhand des vollständigen Jobverlaufs und SARIF beurteilt werden, nicht anhand eines isolierten grünen Scan-Schritts.

`ci-security-secrets.yml` lädt Gitleaks über einen Repository-Downloader mit Prüfsummenprüfung. Pull Requests scannen die exakte Commit-Range mit Redaktion; der geplante Default-Branch-Lauf scannt die Historie, ist jedoch ausdrücklich beratend und fehlerfortsetzend. `ci-security-workflow-lint.yml` führt actionlint und zizmor mit sicheren/unsicheren Fixture-Kontrollen aus und enthält APR-util-Provenienztests. `ci-security-scorecard.yml` erzeugt SARIF, veröffentlicht es nicht über den Scorecard-Mechanismus (`publish_results: false`) und lädt es im Default-Branch-Pfad mit einer separaten Berechtigung hoch.

Die produktnahen CI-Workflows sind unterschiedlich tief. Das ist aus Workflow-Quelltext und Live-Jobnamen ersichtlich: mehrere Connector-Workflows heißen bzw. führen nur Struktur- und Vertragstests aus. Für Apache existiert ein separater Autotools-Bootstrapjob mit installierten Apache-/ModSecurity-Voraussetzungen. Der Parent-Workflow `test-connectors-with-crs-no-mrts.yml` definiert einen ausführlicheren manuellen/Pull-Request-Lauf für fünf Connectoren (Apache, Envoy, HAProxy, lighttpd, Traefik), genaue Parent-/Framework-/MRTS-SHA-Prüfungen und ein 120-Minuten-Limit. NGINX ist nicht Teil dieser Matrix. Der Lauf deckt zudem nur `with-crs/no-mrts` ab.

Die Dependabot-Quelle enthält derzeit ausschließlich wöchentliche Pip-Updates am Repository-Wurzelverzeichnis mit sieben Tagen Cooldown und maximal fünf offenen Pull Requests. Sie beschreibt keine eigenen Ökosystem-Einträge für Go-Module, GitHub-Actions oder externe Host-Komponenten. OSV-/CodeQL-/Scorecard-Workflows ergänzen dies, aber ein erfolgreiches Ergebnis darf nicht als lückenloser Update-Prozess interpretiert werden.

## Befund und verbleibende Grenzen

Die Live-CI war an beiden beobachteten Heads grün. Der Beweiswert ist für Governance-, Struktur-, Vertrags-, Workflow- und einzelne begrenzte Build-/Analysejobs gut, für flächendeckenden Connector-Betrieb jedoch begrenzt. Es gibt keine erforderliche Mindestzahl an Reviews in den beiden untersuchten Rulesets; beim Framework fehlen erforderliche Checks ganz. Ein Teil der Parent-Statuskontexte ist verpflichtend, aber die Kontrollen sind nicht gleichbedeutend mit zehn vollständigen Laufzeitprofilen.

Die aktuelle technische Beurteilung der zehn Pfade steht in `10-connector-state-matrix.md`, `16-runtime-readiness.md` und `25-build-runtime-matrix.md`. Historische Dokumente und frühere Reports wurden nicht als Nachweis verwendet.

## Primärbelege

- Aktuelle Parent-Workflows: `.github/workflows/ci-security-codeql.yml`, `ci-security-osv.yml`, `ci-security-scorecard.yml`, `ci-security-secrets.yml`, `ci-security-workflow-lint.yml`, `test-common.yml`, `test-apache.yml`, `test-connectors-with-crs-no-mrts.yml`, `dependabot.yml`.
- Aktuelle Framework-Workflow-Definitionen und Live-Run-Abfrage am Framework-SHA `d4f7b69dc264852eac74e1439c0887fcb9fbe372`.
- GitHub-API/CLI-Live-Readback vom 2026-09-13 für Repository-Metadaten, Rulesets und Runs am exakt beobachteten Head; es wurden keine Remote-Schreiboperationen ausgeführt.
