# Codequalität und technische Schuld

## Aktuelle Qualitätsmessung

Die aktuell gelesenen Sonar-Projekte melden:

| Messwert | Parent (Analyse 2026-09-13, `e475baa…`) | Framework (Analyse 2026-09-10, `d4f7b69…`) |
|---|---:|---:|
| ncloc | 702.376 | 142.865 |
| Quality Gate | OK | OK |
| Bugs / Vulnerabilities / Hotspots | 0 / 0 / 0 | 0 / 0 / 0 |
| offene Code Smells | 2 | 1 |
| Duplikationsanteil / doppelte Zeilen | 0,2 % / 1.875 | 0,0 % / 0 |
| duplizierte Blöcke | 81 | 0 |
| technische Schuld | 26 min | 6 min |
| Coverage / Line / Branch Coverage | Messwerte fehlen | Messwerte fehlen |

Diese Metriken hängen am jeweiligen Sonar-Projekt und Analyzer-Umfang. Parent erfasst den verschachtelten Framework-Teilbaum, daher sind die zwei Zeilen nicht als unabhängige Summanden geeignet. Fehlende Coverage ist keine gemessene Abdeckung von null und erlaubt keine Aussage über Testqualität.

Offene Signale: Parent führte zwei Issues, HAProxy-C-S924 (MAJOR, Zeile 5817) und das verschachtelte Framework-S1192 (Zeile 112, CRITICAL); Framework führte S1192 separat. Die Klassifizierung/Suppression des Sonar-Issues wurde in dieser Analyse nicht geändert. Severity allein beweist weder Exploitierbarkeit noch tatsächliche Priorität.

## Quell- und Architekturkomplexität

Der Bestand enthält sechs Connectorfamilien mit zehn getrennten Integrationsformen, unterschiedliche native und Go-Service-Pfade sowie gemeinsame C-API-/Runtime-Komponenten. Die lokale technische Dateiinventur fand getrennte große Bereiche für Connectoren, Common, Tests, CI und Beispiele. Die Zahlen sind Dateizählungen je Sprache/Verzeichnis und keine LOC-, Qualitäts- oder Fehlerquote.

Die konkreten Qualitätsrisiken entstehen an den Nahtstellen: native Eigentums-/Lebenszeitgrenzen, begrenzte Header-/Body-Puffer, HTTP-/Host-Phasen, Go-CGo-Aufrufe, UDS-Framing, Prozesssteuerung und parallele Connector-Konfiguration. Der gemeinsame SDK-Vertrag und C17-Checks reduzieren Drift, können aber Host-spezifische Nebenwirkungen nicht ausschließen. Die abgeschlossenen Source-/Runtime-Matrizen enthalten die jeweiligen Limits und tatsächlich getesteten Phasen.

## Durchgeführte Prüfungen

Die lokale Common-Serie bestand für C17-Helfer, SDK-Vertrag, Sicherheitsvertrag, Speicher-/Lebenszeitkontrollen, Flow-Integrität, Authorization-Service-Timeout und Adapter-Verträge. Die Prüfschritte enthalten lokale Kompilation und konkrete Loopback-Tests für Timeout/Admission/Cancellation sowie Begleitprozess-Bereinigung. Das ist ein positiver, eng abgegrenzter Nachweis für Common.

Die connectorübergreifende C17-/Adoption-/Wiring-Serie bestand nach dem vorgesehenen Apache-Ausgabepfad-Override. NGINX-C17 bestand nach Bereitstellung der zuvor fehlenden Build-Header. Diese Quell-/Build-Prüfungen belegen die geprüfte C17-Konformität und Verdrahtung, keine Host-Kompatibilität. HAProxy 3.2.23 bestand mit ModSecurity 3.0.16 den HTX-Smoke und zwei isolierte Wiederholungen; der SPOE/SPOP-Vektor bestand 51 von 54 Beobachtungen, wobei drei Response-/P3-Fälle an der nicht integrierten Companion-Brücke abgewiesen wurden.

## Debt-Bewertung

Die Sonar-Schuldschätzungen (26 bzw. 6 Minuten) sind klein im Verhältnis zu dem breiten Mehrsprach-/Mehrhost-Bestand, quantifizieren aber nur die in Sonar erkannten und modellierten Remediationsaufwände. Sie erfassen nicht den Integrationsaufwand, fehlende Coverage-Messung, Setup-/Toollücken oder die Validierung aller Laufzeitprofile. Die wichtigste belastbare Qualitätsgrenze dieses Datenstands ist daher die fehlende Coverage-Messung sowie die begrenzte Runtime-Ausführung, nicht ein aus den kleinen Schuldzahlen abgeleiteter niedriger Gesamtrisiko-Status.

## Bewertungsgrenze

Es wurden keine Quellcodeänderungen zur Verbesserung von Linting, Stil, Tests oder Metriken vorgenommen. Die hier genannten Werte sind aktuelle Cloud-/lokale Prüfergebnisse; frühere Reports und Dokumentationsdateien wurden ausgeschlossen. SCA-Entitlement- und Security-Scan-Finalisierungslücken sind in den zugehörigen Berichten geführt.
