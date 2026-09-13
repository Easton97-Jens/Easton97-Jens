# Sicherheitszustand

## Umfang und Verfahren

Die Prüfung umfasst den Parent bei `e475baabf0787cbc804f176ae998b62156892825`, das separate Framework bei `d4f7b69dc264852eac74e1439c0887fcb9fbe372` sowie MRTS als read-only-Abhängigkeit bei `615b13bacbd008562c17408246c41ab27dca3104`. Die Quellprüfung konzentriert sich auf aktuelle C-/Go-/Python-Implementierungen, Parser, HTTP-Grenzen, Puffer- und Lebenszyklusverwaltung, UDS/Netzwerkpfade, Konfiguration, Build-/Workflow-Ausführung und Security-Tooling. Repository-Dokumentation, historische Audits, frühere Finding-Akten, Issue-/PR-Texte und Commit-Nachrichten wurden nicht als technische Belege genutzt.

Der standardisierte Codex-Security-Scan mit Threat-Model-, Discovery-, Validierungs- und Attack-Path-Phasen wurde für Parent und Framework abgeschlossen. Die run-lokalen `scan-manifest.json`, `findings.json`, `coverage.json` und Abschlussberichte enthalten null validierte Schwachstellen; beide Abdeckungsberichte kennzeichnen den Scope dennoch als teilweise. Das Ergebnis ist ein begrenzter Scan ohne bestätigte Vulnerability, keine erschöpfende Sicherheitsfreigabe. MRTS war als read-only Abhängigkeit in der Scope-Betrachtung, nicht als unabhängiges Audit-Ziel.

## Kontrollen mit aktuellem Quell-/Workflow-Beleg

- Die GitHub-Workflows verwenden überwiegend minimale globale `contents: read`-Berechtigungen; SARIF-Schreibrechte werden den betreffenden Analysejobs separat zugeteilt.
- In den untersuchten Security-Workflows sind Actions an vollständige Commit-SHAs gebunden.
- Der CodeQL-Workflow trennt Actions, C/C++ und ausgewählte Go-Module. Für Common-C sind ein C17-Build und HTTP-Header-Fuzzer vorgesehen; Traefik-Go hat einen begrenzten Parser-Fuzz-Schritt.
- Der OSV-Workflow scannt Dependency-Manifeste und erstellt bei Pull Requests einen Basis-/Head-Vergleich. Der Secret-Workflow scannt Pull-Request-Commit-Ranges mit Redaktion; die historische Suche auf dem Default Branch ist als advisory konfiguriert.
- actionlint/zizmor- und Fixture-Prüfungen sind in Workflow-Security-CI integriert. Die aktuelle Head-Abfrage meldete die einschlägigen Security-Lint- und CodeQL-Runs als erfolgreich.
- Die Live-GitHub-Repository-Einstellungen meldeten Secret Scanning, Push Protection und Dependabot Security Updates aktiviert. Diese Metaeinstellungen sind nur Konfigurationsnachweis und keine Vollständigkeitsgarantie.
- Lokale Common-SDK-Vertrags-/Sicherheits-/Memory-Safety-/Flow-Integritätschecks einschließlich HTTP-Authorization-Service-Timeout-Smoke liefen in dieser Analyse erfolgreich. Die genauen Kommandos und Grenzen sind im zentralen Befehlsnachweis geführt.

## Aktuelle Messungen und deren Grenze

SonarQube meldete für die analysierten Revisionen Quality Gates `OK`, 0 Bugs, 0 Vulnerabilities und 0 Security Hotspots; gleichzeitig fehlten Coverage-Messwerte, und es gab offene Code-Issues. Ein Sonar-SCA-Lauf war wegen nicht verfügbarer SCA-Berechtigung nicht auswertbar. Keine dieser Aussagen beweist die Abwesenheit von Sicherheitsfehlern: Tool-Regeln, analysierte Dateien, Build-Extraktion, Scope und erreichbare Pfade begrenzen die Erkennung.

## Gezielte Prüfpfade und verbleibende Unsicherheit

Die unabhängige Quellprüfung und Laufzeitversuche ließen zwei gezielte Fragen offen:

1. Apache übernimmt möglicherweise `intervention.url` in den `Location`-Header. Ob ein kontrollierbarer Requestwert die Intervention erreicht und die Header-Schutzlogik umgeht, ist nicht nachgewiesen; der Security-Scan markiert dies als `needs_follow_up`.
2. Für Envoy ext_authz bleibt die URI-Äquivalenz bei der konfigurierten `/auth`-Pfadpräfix-Weiterleitung offen. Ein Retry mit direkten kurzen privaten UDS-Pfaden erreichte native Allow-/Blocktransaktionen und einen separaten P3/P4-safe/log-only-Ergänzungslauf; er verglich jedoch nicht abschließend die geschützte URI mit der Callback-URI. Die URI-Frage ist kein bestätigter Exploit.

Der zuvor betrachtete NUL-Parserpfad ist anhand des aktuellen Quellverhaltens als sicher behandelt: die Längen-/Validierungslogik verhindert die angenommene Verkürzung. Daraus wurde kein Finding abgeleitet. Der funktionale Befund beim Apache-413-Verhalten ist als run-lokales Finding FND-PARENT-1098 erfasst; er beschreibt eine Host-/Filterphasenabweichung, keine bestätigte Sicherheitslücke.

Diese Punkte bleiben Hypothesen/Kandidaten. Es gibt keine auf Grundlage dieser drei Beobachtungen bestätigte Schwachstellenmeldung. Vor einer Promotion braucht es einen nachgewiesenen Input-zu-Sink-Pfad, verletzte Invariante, realistischen Einfluss und Gegenbeweisprüfung. Ein sicherheitsrelevanter Kandidat darf nicht allein durch ein Muster im Quelltext als ausnutzbar dargestellt werden.

## Status, Findings und Einschränkungen

Die run-lokalen Findings FND-PARENT-1091 bis FND-PARENT-1099 erfassen die wesentlichen reproduzierten Funktions-, Build-/Betriebs- und Evidenzgrenzen samt Akzeptanz- und Validierungskriterien. Sie sind keine bestätigten Security-Vulnerability-Meldungen. Die kanonischen Finding-Akten außerhalb des Laufverzeichnisses wurden nicht geändert.

Weder grünes Sonar-Gate noch erfolgreiche CI-Workflow-Lints ersetzen Angriffsflächenvalidierung. Framework und Parent bleiben getrennte Sicherheitsräume; MRTS wurde nicht als beschreibbarer Scope behandelt. Die dokumentierten Hostläufe decken mehrere reale Kontrollpfade ab, aber die Apache-Frage, die offene Envoy-ext_authz-URI-Gleichwertigkeit sowie nicht gestartete Profile begrenzen Aussagen zur Laufzeit-Exploitierbarkeit.
