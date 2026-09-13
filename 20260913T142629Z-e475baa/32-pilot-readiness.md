# Pilotbereitschaft

## Gesamtentscheidung

Ein Pilot mit realem Nutztraffic ist für keinen der geprüften Pfade freigegeben. Ein künftiger isolierter Laborpilot braucht eine separate pfad- und versionsgebundene Abnahme. Produktionsbereitschaft folgt weder aus einem Build noch aus einem begrenzten lokalen Requestlauf.

Die Labels unten bewerten ausschließlich, ob ein Pfad als Kandidat für eine spätere begrenzte Laborpilot-Entscheidung weiter geprüft werden kann. Sie genehmigen keinen Betrieb. `pilot_candidate` bedeutet wiederholte lokale Funktionsbelege mit benennbaren, nicht blockierenden Nachweisen; `pilot_candidate_with_conditions` bedeutet zusätzliche konkrete Abnahmeschritte; `not_ready_for_pilot` gilt bei reproduzierbarem Funktionsfehler oder Start-/Capabilityblockade; `unknown` wäre fehlende ausreichende Evidence ohne belastbare Klassifikation.

| Connector / Variante | Pilotlabel | Belegbasis | Zwingende Bedingungen vor neuer Laborentscheidung | Nutztraffic |
|---|---|---|---|---|
| Apache native | `not_ready_for_pilot` | 3 Basissmokes; Markerregel liefert 413 statt 403 (FND-PARENT-1098) | P2 Intervention/Proxy-Prefetch korrigieren; P4-Containment reparieren; Folgeanfrage und Recovery wiederholen | nicht freigegeben |
| NGINX native | `not_ready_for_pilot` | Modulbuild und kurze Root-/Sourceauflösung bestanden; Config-Load vor Configtest/Start scheitert mit chown-EINVAL für www-data, daemon und nobody (FND-PARENT-1099) | Worker-Ownership in unterstütztem Dateisystem ermöglichen; Configtest/Start/Allow/Block/Reload in drei frischen Läufen | nicht freigegeben |
| HAProxy HTX Overlay | `pilot_candidate_with_conditions` | Drei Host-Smokes; Allow/Block/P1–P3 und P4 log-only; Cleanup bestanden | Rule-ID und Upstreamkorrelation sichern; Responsepayload/Korrelation, Fehler-Follow-up, Recovery und Lastgrenzen abnehmen | nicht freigegeben |
| HAProxy SPOE/SPOP | `not_ready_for_pilot` | 51/54 Beobachtungen; drei Response/P3-Fälle wegen fehlender integrierter Bridge abgewiesen | Response-Companion/Transaction Bridge integrieren oder Profil enger festlegen; Livekorrelation und Same-process Follow-up | nicht freigegeben |
| Envoy ext_authz | `not_ready_for_pilot` | Zwei native Runs: Allow 200/Block 403; optionaler Stock-P3 lieferte reproduzierbar 200 statt 403. Separater Supplemental-Lauf gegen native Endpoints bestand Allow/Block/P3/P4; Body-Enforcement false | Stock-P3-Regel-/Fixtureabweichung klären; Original-URI-Äquivalenz, Response-Body-Enforcement, Failmode/Recovery, Upstreamkorrelation und bounded load nachweisen | nicht freigegeben |
| Envoy ext_proc | `pilot_candidate_with_conditions` | Drei korrigierte Live-Runs inkl. Allow/Block, Bodylimit, P3/P4 und Cancel/Folgeanfrage | exakte Rule-ID/Upstreamkorrelation; bounded load/Tail-Latency; Restart/Reload, Deployment-Isolation, Zielrechte | nicht freigegeben |
| Traefik forwardAuth | `not_ready_for_pilot` | Drei Allow-Smokes 500/protocol_error in leerer Request-Body-Phase (FND-PARENT-1092) | Empty-Body-P2-Sequenz und Companion-UDS beheben; Allow/Block/Observer/Folgeanfrage dreimal prüfen | nicht freigegeben |
| Traefik native middleware | `pilot_candidate_with_conditions` | Drei native Traffic-Runs mit Allow/Block/Altstatus/P1–P4/Keepalive; fünf Upstreamhits | Engine provenance/hash klären; Restart/Rollback/Failure-Recovery; Last-/Ressourcenlimits/Isolation definieren | nicht freigegeben |
| lighttpd stock Sidecar | `not_ready_for_pilot` | 14/33 Contracttests gescheitert; realer Allow-Smoke 502 durch fehlende Address-Metadaten (FND-PARENT-1091) | Client-/Servermetadatenvertrag korrigieren; Backend-Allow/Block, Recovery und Proxyloop-Prüfung wiederholen | nicht freigegeben |
| lighttpd patched native | `pilot_candidate_with_conditions` | Patchbuild/ABI/Config; Baseline plus drei CRS Engine-On Allow/Block/Bypass-Läufe | Engine-On-Konfiguration verbindlich machen; P4/Response, Rule-ID/Upstream, Outputcontainment, Restart/Reload abnehmen | nicht freigegeben |

## Mindestbedingungen vor einer späteren Laborpilot-Entscheidung

1. Exakter Connectorpfad, Hostversion, Connectorrevision, libmodsecurity-Revision und Regelwerk sind gepinnt; keine Übertragung auf Geschwistervarianten.
2. Kalter Build aus dokumentiertem Sourcepin, Configvalidierung und Start ohne vorhandenen Prozess bestehen am echten Host.
3. Mindestens drei getrennte Läufe korrelieren Clientrequest, Transaktions-/Request-ID, Regel-ID, Hostentscheidung und Backendresultat für Allow und Block.
4. Für das Zielprofil sind Bodygrenzen, relevante Responsephasen, Timeout/Abbruch und Fail-open/-closed-Semantik ausdrücklich erprobt.
5. Host-, Engine-, Authz-, Agent-, Observer- und Backendfehler werden kontrolliert injiziert; derselbe Prozess verarbeitet danach eine erfolgreiche Folgeanfrage.
6. Keepalive, State Isolation, begrenzte Parallelität, Cleanup, Reload/Restart und Rollback sind geprüft; Ressourcenlimits sind gemessen und als Grenzwerte definiert.
7. Betreiber können Health, Logs, Metriken, Rule-Reload, Socket-/Prozesszustand und Rollback ohne implizite Sonderpfade nachvollziehen.
8. Zielumgebung gibt Isolation, Rechte, Netzwerk, Secrets, Datenschutz, HA, Backup, Kapazität und Change separat frei.

Diese Analyse ist keine Produktionsfreigabe.
