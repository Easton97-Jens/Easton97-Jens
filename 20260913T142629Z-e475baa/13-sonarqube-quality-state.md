# SonarQube-Qualitätszustand

## Erfasste Analysen

Die aktuelle SonarQube-Cloud-Abfrage erfolgte am 2026-09-13 über den vorgeschriebenen authentifizierten Wrapper. Die Revisionen stimmen mit den zuvor lokal beobachteten Heads überein:

| Scope/Projekt-Key | Analysezeit UTC | analysierte Revision | Quality Gate |
|---|---|---|---|
| Parent `Easton97-Jens_ModSecurity-conector` | 2026-09-13 13:51:06 | `e475baabf0787cbc804f176ae998b62156892825` | OK |
| Framework `Easton97-Jens_ModSecurity-test-Framework` | 2026-09-10 15:10:05 | `d4f7b69dc264852eac74e1439c0887fcb9fbe372` | OK |

Beide Gates meldeten neue-Code-Bedingungen mit Reliability-, Security- und Maintainability-Rating 1, niedriger neuer Duplikation (Parent 0,2 %, Framework 0,0 %) und 100 % Hotspot-Review. Das sind die gemeldeten Gate-Kennzahlen, keine Aussage über nicht erfasste Pfade oder produktive Laufzeit.

## Gesamtmetriken und offene Issues

| Metrik | Parent | Framework |
|---|---:|---:|
| gemeldetes ncloc | 702.376 | 142.865 |
| Bugs | 0 | 0 |
| Vulnerabilities | 0 | 0 |
| Security Hotspots | 0 | 0 |
| Code Smells | 2 | 1 |
| duplizierte Zeilen / Blöcke | 1.875 / 81 | 0 / 0 |
| Duplikationsanteil | 0,2 % | 0,0 % |
| gemeldete technische Schuld | 26 min | 6 min |
| offene Issues in der aktuellen Abfrage | 2 | 1 |

Coverage-, Line-Coverage- und Branch-Coverage-Messwerte fehlten in der Abfrage für beide Projekte. Sie sind deshalb **nicht verfügbar**; sie dürfen weder als null Prozent noch als vollständige Abdeckung gelesen werden.

Die Parent-Issue-Liste enthielt zwei offene Einträge: HAProxy-C-Regel S924, Severity MAJOR, bei Zeile 5817; sowie Framework-Regel S1192 bei Zeile 112 mit Severity CRITICAL. Das eigenständige Framework-Projekt führte denselben S1192-Eintrag bei Zeile 112. Der Parent-Projektumfang schließt den verschachtelten Framework-Teilbaum ein; die Parent-Zählung ist daher kein ausschließlich Parent-eigener Satz. Die S1192-Duplikation wird im kombinierten Scope nicht als zwei unterschiedliche Codefehler interpretiert.

Die Issues sind aktuelle Sonar-Signale und müssen anhand Quellkontext, Regelbegründung, Reichweite und akzeptiertem Risiko triagiert werden. Dieses Analysepaket nimmt keine automatische Schließung oder Sicherheitsbewertung allein aus der Sonar-Severity vor.

## Dependency-Risk/SCA-Abfrage

Ein frischer Sonar-SCA-Lauf wurde mit dem vorgeschriebenen Wrapper gegen task-eigene Wegwerfkopien beider Revisionen angestoßen. Beide Abfragen scheiterten ausschließlich daran, dass die aktuelle Verbindung keine SCA-Berechtigung/Entitlement bereitstellte. Das ist eine Zugriffs- bzw. Produktberechtigungsgrenze; daraus folgt weder „keine Risiken“ noch ein nachgewiesenes verwundbares Paket. Ein verwertbarer aktueller Sonar-SCA-Bericht liegt für Parent und Framework nicht vor.

## Auslegung und Grenzen

Die Gates sind grün und die gemeldeten neuen Code-Bedingungen erfüllt. Zugleich bleiben die offenen Issues sichtbar, Coverage fehlt, und der Parent-Projektumfang überschneidet sich mit dem separaten Framework-Projekt. Die zwei Projektmessungen sind darum keine addierbaren disjunkten Qualitätsbestände. Sonar erfasst nur die jeweilige konfigurierte Analysebasis und kann lokale Build-/Runtime-Tests, vollständige Sicherheitsvalidierung oder produktive Einsatzreife nicht ersetzen.

Die hier zitierten Werte sind aktuelle Cloud-Readbacks, keine README- oder Altbericht-Angaben. Die Abfrage war lesend; Projektkonfiguration, Issues und Quality Gates wurden nicht verändert.
