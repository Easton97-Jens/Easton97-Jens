# Belegtreue und Aussagekraft

## Bewertungsprinzip

Der Lauf unterscheidet aktuelle Implementierungsverträge, erfolgreiche Prozessausführung und tatsächlich beobachtetes Laufzeitverhalten. Ein Quelltextvertrag beweist zunächst, dass ein Test oder Workflow etwas prüft. Ein grüner CI-Run beweist den Erfolg der tatsächlich gestarteten Jobs. Ein echter Runtime-Nachweis braucht darüber hinaus die konkrete Host-/Adapter-Binärdatei, Konfiguration, Start und Bereitschaft, Clientverkehr, Hostentscheidung und Rückmeldung/Upstream-Ergebnis. Diese Ebenen werden nicht zusammengezogen.

## CI-Ergebnisse gegen Workflow-Aussage

Die Live-Abfrage ergab 14 erfolgreiche Parent-Runs und mehrere erfolgreiche Framework-Runs am jeweils exakten beobachteten Head. Jobnamen und Workflowdefinitionen zeigen die tatsächliche Testtiefe: `*-contract` und `*-structure` bezeichnen Prüfungen von Verträgen bzw. Gerüst/Struktur. Sie sind valide, aber kein Nachweis, dass ein Proxy als Server gestartet wurde. `apache-autotools-bootstrap`, Common-C17-/Parser-Fuzz- und die ausgewählten Go-Build-/Fuzz-Jobs haben konkretere Ausführungsbelege, decken aber weiterhin nur ihre abgegrenzten Ziele ab.

Der Parent hat einen Workflow, der fünf Connectoren mit CRS und ohne MRTS als Runtime-Matrix aufführt, exakte Parent-/Framework-/MRTS-SHAs kontrolliert und 120 Minuten zulässt. Er läuft nur bei passendem Pull-Request-Pfadfilter oder manuell; der aktuelle exakte-Head-Run-Überblick bewies keinen vollständigen Lauf dieses gesamten Profils. NGINX gehört nicht zu dieser Fünfermatrix. Die Existenz des Workflows darf nicht als Ausführung aller zehn verlangten Integrationspfade dargestellt werden.

Das Framework führt `live_executed` als Voraussetzung für eine Pass-Klassifizierung seiner Evidence-Runner; Statuswerte umfassen `pass`, `fail`, `blocked`, `not_executable` und `skipped`, und erwartete Fehler (`xfail`) werden bei unerwartetem Verhalten zu Fehlern. Die Framework-Quellverträge verhindern damit bestimmte Kurzschlüsse zwischen Vertragstest und Live-Nachweis. Der tatsächlich sichtbare Framework-Workflowname `five-connectors-with-crs-no-mrts-contract` bleibt jedoch seinem Namen nach ein Contract-Lauf und darf nicht mit einer erfolgreich ausgeführten Runtime-Matrix verwechselt werden.

## Sonar-Daten und Scope-Wahrheit

Die Parent-Sonar-Analyse bezieht den verschachtelten Framework-Teilbaum ein, während Framework als eigenes Sonar-Projekt zusätzlich analysiert wird. Parent- und Framework-Metriken überlappen daher. Die bei beiden Analysen fehlenden Coverage-/Line-/Branch-Messwerte sind fehlende Messungen, keine Nullwerte und keine implizite Testabdeckung. Das grüne Quality Gate bezieht sich nur auf die ausgewiesenen Gatebedingungen. Es löscht die zwei Parent- und eine Framework-Issue-Einträge nicht auf und ersetzt keine Runtime-Prüfung.

## Lokale Ausführung und Artefaktwahrheit

Die Common-SDK-Vertrags-, Sicherheits-, Memory-Safety-, Flow-Integritäts-, Authorization-Service-Timeout- und Adapter-Vertragsprüfungen bestanden. Der Parent-C17-/Adoption-/Wiring-Lauf bestand nach Setzen des vorgesehenen `APACHE_C_STANDARDS_OUT`-Overrides; der anfängliche schreibgeschützte Ausgabepfad war ein Setup-Hindernis, kein Produktkompilierungsfehler. NGINX-C17 hielt zunächst mit Exit 77 wegen fehlender Header an; nach Bereitstellung der gepinnten Build-Voraussetzungen bestanden Build und C17-Lauf. Framework-Vertragstests bestanden: `test-contract-api` 20/20, Makefile-Vertrag 3/3; der vollständige CI-Security-Python-Lauf bestand im isolierten Wiederholungslauf mit 292/292 nach einem ersten timingbedingten 291/292 unter paralleler Last.

Ein früher Common-Teststart scheiterte an einem nicht vorhandenen Scratch-Unterverzeichnis; nach Einrichtung des privaten Run-Unterverzeichnisses bestand die Suite. Ein erster stiller Provisionierungsversuch endete durch Operator-Abbruch ohne verwertbares Ergebnis. Der kontrollierte Wiederholungsversuch baute die gepinnten Runtime-Komponenten für Apache, NGINX und HAProxy erfolgreich; die jeweiligen Host-Tests sind separat zu werten.

Ein Git-Status während paralleler Connector-Prüfungen zeigte die temporären Dateien `connectors/.libs/profile_registry.o`, `connectors/profile_registry.lo`, `connectors/profile_registry.o` und `connectors/profile_registry.slo`. Sie waren nicht Teil des sauberen Baselines und stammen aus dem Analyse-Build. Diese Parent-Artefakte wurden gehasht und quarantänisiert; der Parent-Checkout war anschließend sauber. Nach dauerhafter Übernahme der Hash- und Ergebnisbelege wurde die Quarantäne zusammen mit der exakt registrierten externen Taskwurzel entfernt. Der abschließende Parent-Status blieb sauber.

## Berichtseinschränkungen

Die Security-Scan-Artefakte sind finalisiert: null validierte Schwachstellen, teilweise Abdeckung und zwei gezielte `needs_follow_up`-Fragen (Apache-Redirect-Header und Envoy-URI-Präfix). Sonar-SCA hatte keinen verfügbaren Entitlement-Zugriff. Für alle zehn angeforderten Laufzeitprofile liegen run-lokale per-path Evidence-Zusammenfassungen vor; deren tatsächliche Resultate lauten:

| Profil | Tatsächlich beobachtetes Ergebnis |
|---|---|
| Apache | Gepinnter Build, Konfiguration und Minimal-Smoke dreimal bestanden (Allow 200, Deny 403). Vollständiger Lauf scheiterte bei Phase 2: erwartete 403 wurde 413, `AP_FILTER_ERROR`/`mod_proxy`-Prefetch; ein späterer Phase-4-Schritt traf zusätzlich eine Harness-Ausgabepfadgrenze. |
| NGINX | Gepinnter Build bestanden. Retry mit direktem kurzem Pfad versuchte unterstützte Worker-Identitäten `www-data`, `daemon` und `nobody`; das Dateisystem verweigerte jeden Eigentumswechsel mit `EINVAL`, noch vor Config-Test/Start. |
| HAProxy HTX | Gepinnter HAProxy 3.2.23 mit ModSecurity 3.0.16: Build/Smoke und zwei isolierte Wiederholungen bestanden. Je Lauf Allow 200, P1 403/429, P2/P3 403 (P2 ohne Upstream), P4 ausschließlich log-only 200; Prozesse beendet. Kein Response-Payload-Artefakt. |
| HAProxy SPOE/SPOP | Sweep beobachtete 54 Fälle: 51 bestanden, 3 Response-/P3-Fälle bereits beim Start wegen `response-companion=none` ausdrücklich abgewiesen. SPOP-Protokoll-/Binding-Selbsttests bestanden, einschließlich malformed Notify und Metadata-Cleanup. Follow-up-after-error und Live-Response-Korrelation wurden nicht separat nachgewiesen; die integrierte Shared-Transaction-/Response-Bridge fehlt. |
| Envoy ext_authz | Der zuvor zu lange UDS-Pfad wurde durch direkte kurze private Pfade (77/79 Byte) beseitigt. Native Config/Start, Allow 200 und Block 403 bestanden zweimal; ergänzende task-lokale mode-0600-Regeln im unveränderten Runner bestanden Allow 200, Block 403, P3 403 und P4 safe/log-only 200. |
| Envoy ext_proc | Laufzeitvektor bestanden: Allow/Stream 200, P1/P2/P3 Deny 403, Body-Limit 413, P3 Redirect 302, P4 safe/log-only 200, Transport-Cancel mit anschließendem Follow-up; Cleanup bestanden. |
| Traefik forwardAuth | Build/Konfiguration bestanden, aber drei Smokes scheiterten mit 500 vor Companion-UDS-/Blockpfad. Source-Trace weist auf fehlenden P2-Beginn bei aktiviertem Buffering und leerem GET-Body; FND-PARENT-1092. |
| Traefik nativ | Drei Smokes bestanden: Allow 200, Deny 403, Alternative 429, Body/P3-Deny 403, P4 safe 200 und Keepalive-Follow-up 200. Separater 9,819-s Ressourcenlauf beobachtete 141.924 KiB aufsummierten RSS; das ist eine Stichprobe, kein Grenzwert. |
| lighttpd Stock | Gepinnter Build bestanden. Sidecar-Vertrag scheiterte 14/33 Fällen; fehlende Client-/Server-Adressmetadaten führten zur Zurückweisung beim Transaktionsbeginn. Kein gültiger Stock-Host-Smoke. |
| lighttpd gepatcht | Gepinnter Core/Modul-Build und ABI-Prüfung bestanden. CRS-Smokes nach Aktivierung der Engine dreimal mit Allow 200, Block 403 und Bypass 403 bestanden; Ressourcenläufe 3,179 s/96.688 KiB und 3,231 s/96.560 KiB Peak-RSS. |

Diese Tabelle beschreibt ausschließlich beobachtete Teilprofile. Erfolgreiche Minimal-Smokes oder begrenzte Wiederholungen ersetzen keinen nicht erreichten Lifecycle-Schritt. NGINX erreichte keinen Config-Test/Start, nutzte keinen root-Worker und hinterließ keinen Prozess/Listener/Request. Beim Envoy-ext_authz-Retry scheiterte das optionale Stock-P3-Profil reproduzierbar an einem vom Fixture nicht ausgegebenen erwarteten Responseheader; Response-Body-Enforcement ist false, URI-/Originalpfadäquivalenz bleibt offen. Eventkorrelation, Markerentfernung, Observer und Cleanup bestanden im Ergänzungslauf. Der HAProxy-Lane-Verbrauch betrug rund 290 MiB; Peak-RSS-/FD-Sampling wurde nicht erhoben. Externe Advisory-Quellen und frühere Berichte wurden nicht als Ersatz für Laufzeitevidenz verwendet.
