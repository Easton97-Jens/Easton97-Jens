# Testsystem-Analyse

## Testebenen

Die aktuelle Struktur enthält connector-neutrale C-Unit-/Smokeprogramme, Python-Quell-/Build-/Konfigurationsverträge, Go-Unit- und Fuzztests, connectorlokale Host-Harnesses sowie Framework-Testsets und MRTS-Orchestrierung. Diese Testarten beantworten unterschiedliche Fragen: ein statischer Vertragscheck beweist nicht das tatsächliche Hostverhalten; ein Service-Selftest beweist keinen Proxy- oder Serverstart; ein Runtime-Receipt ist nur so stark wie seine Prozess-, Client-, Upstream- und Host-Ereignis-Korrelation.

Der Root-Makefile fasst Tests nicht zu einer universellen Suite zusammen. Relevante Zielgruppen sind `check-common-*`, `check-*-c17`, `build-*`, `check-config-*`, `start-smoke-*`, `runtime-smoke-*`, `test-*`, Framework-Testtargets sowie optionale CRS-/MRTS-Matrizen. Einige Testziele schreiben Ergebnisse, Reports oder Zwischenartefakte. Für diese Analyse wurden Build-/Temp-/Evidence-Ausgaben nach extern umgeleitet.

## Fresh execution

| Ausführung | Status | Beobachteter Umfang / Begrenzung |
|---|---|---|
| Common Helper/API/Security/Memory/Flow/Timeout/Adapter/Directive Suite | `passed` | Der Root-Lauf meldete Exit 0. Sie umfasste echte native Helper-Ausführung sowie Loopback-Timeout-, Admission-, Cancellation- und Companion-Cleanup-Pfade. Kein Proxy-Host wurde damit gestartet. |
| Apache Common-Adoption im ersten Connectorpaket | `passed` | Quell-/Vertragsprüfung; danach stoppte der Sammellauf am nicht beschreibbaren Standardoutput des Apache-C17-Skripts. |
| Connector-C17-/Lifecycle-/Overlay-/Common-Adoption-Paket | `passed` für ausgeführte Apache-C17-/Cleanup- und Common-Adoption-Prüfungen; übrige Einzelchecks separat | Die erste Apache-Ausführung scheiterte nur am nicht beschreibbaren Standardoutput. Die Wiederholung mit externem `APACHE_C_STANDARDS_OUT` bestand. Connector-Builds und Runtime-Verkehr sind getrennt in der Pfadmatrix ausgewiesen. |
| Framework-Testziele in disposable Kopie | `passed` nach isolierter Wiederholung | `test-contract-api`: 20 bestanden; `test-makefile-contract`: 3 bestanden; Protokollclient-Prüfung bestanden. Erster vollständiger Security-Contract-Lauf: 291/292 unter paralleler Last, wegen eines 1-s-Timinglimits. Isolierter Wiederholungssatz: 3/3; vollständiger Retry: 292/292, Exit 0. |
| MRTS-Orchestrierung | Bewusst außerhalb des ausführbaren Scopes | Das MRTS-Originalcheckout blieb read-only; für seine orchestrierten Szenarien lag in dieser Parent-Aufgabe keine Schreibautorisierung für eine disposable MRTS-Ausführung vor. Daher wird kein Laufresultat behauptet. |

Die Runtime-Component- und Diagnoseziele sind abgeschlossen und im Buildbericht dokumentiert. Die connectorbezogenen Build-, Konfigurations- und Laufzeitresultate sind außerdem in der Pfadmatrix und den zugehörigen per-path Run-Evidenzen festgehalten.

## Framework-Testverträge

Aus den aktuellen Framework-Runner-/Makefile-Quellen wurden insbesondere `test-contract-api`, `test-makefile-contract`, `test-protocol-client` und `test-ci-security-contract` als getrennte Prüffamilien identifiziert. Der Testmatrix-Generator schreibt generierte Reports und darf nur in disposable Pfaden ausgeführt werden. `pass` muss an eine tatsächliche Liveausführung gebunden sein; übersprungene/nicht ausführbare Fälle erhalten eigene Statuswerte und werden nicht in grüne Liveabdeckung umgedeutet. Eine Sammel-Smoke-Route, die nur Apache/NGINX und einen separaten HAProxy-Fall umfasst, ersetzt keine vollständige Connector-/Profilmatrix.

## Abdeckung und Kausalität

Für jedes Runtime-Ergebnis müssen mindestens Host- und Connectoridentität, konkrete Konfiguration, Listener-/Prozessbeobachtung, Clientrequest/-response, Upstreamwirkung, Rule-ID/Phase/Intervention sowie eventuelle Fehler und Cleanup nachvollziehbar zusammenpassen. Besonders bei ext_authz/forwardAuth ist der Request-Service von P3/P4-Antwortbeobachtung zu unterscheiden. Canceled Clientrequests oder ein ausbleibender Upstreamrequest gelten nur mit passenden Host-/Runtime-Ereignissen als bestätigte Blockierung.

## Laufzeit- und Abdeckungsgrenzen

Die zehn Integrationspfade wurden mit konkreten Builds, Konfigurationsprüfungen und je nach Profil Start-/Verkehrsversuchen untersucht. Ergebnisse, Wiederholungen, Ressourcenmessungen sowie begrenzte beziehungsweise nicht erreichte Phasen stehen in `10-connector-state-matrix.md` und den zugehörigen per-path Run-Evidenzen. `live_executed` bleibt für einzelne Fälle vorbehalten, bei denen Host, Client, Upstream und Regelereignis tatsächlich korreliert wurden. MRTS-Orchestrierung ist eine dokumentierte Scope-Disposition, kein Testergebnis.
