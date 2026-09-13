# FND-RUN-006 — SonarQube-SCA-Entitlement verhindert aktuelle Abhängigkeitsrisikoanalyse

- Kategorie `external_dependency`; Repository/Eigentümerschaft: SonarQube Cloud / `sonarqube_configuration`; Priorität P2; Schwere `not_applicable`; Konfidenz `reproduced`; Status `blocked`; Release-Blocker: nein; sicherheitsrelevant: ja (nur Bewertungslücke).
- Beobachtet: Authentifizierte SCA-/Dependency-Risk-Abfragen gegen temporäre Quellkopien der exakten Revisionen waren für Parent und Framework nicht verfügbar, weil die aktuelle SonarQube-Verbindung/der Plan das erforderliche Entitlement nicht bereitstellte. Das erfasste Ergebnis lautet `blocked_external_dependency`, Exit 1.
- Erwartet: Ein aktueller autorisierter SCA-Bericht oder eine genehmigte unabhängige SBOM-/Advisory-Bewertung ordnet betroffene Komponenten, Versionen und Abhängigkeitspfade für beide Projektumfänge zu.
- Auswirkung: Aktuelle Abhängigkeitsrisiken bleiben über diesen SCA-Pfad ungeprüft. Das ist weder ein Beleg für das Fehlen verwundbarer Abhängigkeiten noch für ein konkret verwundbares Paket.
- Betroffener Umfang: SonarQube-Cloud-SCA-Entitlement für Parent- und Framework-Projektumfänge.
- Voraussetzungen/Reproduktion: erforderlichen authentifizierten Wrapper für Dependency-Risk-/SCA-Analyse auf task-eigenen Quellkopien der exakten Revisionen verwenden; der Lauf wurde für beide Umfänge am Entitlement blockiert.
- Evidenz: siehe `evidence.md`; Laufberichte `13-sonarqube-quality-state.md` und `22-test-and-command-evidence.md` dokumentieren die Grenze.
- Ursache: Das aktuelle Konto-/Plan-Entitlement stellt die SCA-Funktion für diese Projektabfragen nicht bereit.
- Vorgeschlagene Behebung: Autorisiertes Entitlement beschaffen oder einen genehmigten unabhängigen Scanner einsetzen und eine aktuelle SBOM mit Komponentenversionen und Pfadzuordnung samt Advisory-Bewertung aufbewahren.
- Abnahme: Für beide exakten Parent-/Framework-Revisionen liegt ein aktueller SCA-Bericht oder ein genehmigtes Äquivalent mit Komponenten-/Versions-/Pfadzuordnung und dokumentierten offenen Advisories vor; die vorherige blockierte Abfrage wird nicht als Risikofreiheitsbeleg verwendet.
- Validierung/Regression: Nach Entitlementänderung erneut über `/usr/local/bin/sonar-with-env` abfragen oder die Ausgabe des genehmigten unabhängigen Scanners gegen exakte Revisionen und SBOM validieren; sicherstellen, dass Ergebnisse nicht wegen Zugriffsfehler leer sind.
- Abhängigkeiten/Blocker: SCA-Entitlement oder Genehmigung eines alternativen Scanners. Verwandte Findings: FND-RUN-007 zur fehlenden Coverage-Messung (separates Problem). Restrisiko: Abhängigkeitsexposition ist derzeit unbekannt. Historie: Lauf `20260913T142629Z-e475baa`; Plan- und Projekteinstellungen wurden nicht verändert.
