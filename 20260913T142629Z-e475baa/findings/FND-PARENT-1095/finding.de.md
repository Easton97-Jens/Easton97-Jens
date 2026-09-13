# FND-PARENT-1095 — Archivextraktion kann Quellbesitz in dieser Sandbox nicht wiederherstellen

- Kategorie `tooling`; Repository/Eigentümerschaft: Hostumgebung / `host_environment`; Priorität P2; Schwere `not_applicable`; Konfidenz `reproduced`; Status `validated`; Release-Blocker: nein; sicherheitsrelevant: nein.
- Beobachtet: Standardextraktionen der NGINX- und Traefik-Archive scheitern beim Wiederherstellen von UID 502/GID 50 (`Cannot change ownership ... Invalid argument`). Die Extraktion desselben Archivs mit `--no-same-owner` gelingt unverändert. Erwartet wird eine sichere Extraktion gepinnter Archive im autorisierten Laufverzeichnis mit dokumentierter, integritätswahrender Eigentümerstrategie.
- Auswirkung: Quellbuilds können in eingeschränkten Umgebungen vor der Kompilierung abbrechen, obwohl das Archiv gültig ist. Der Kontrolllauf spricht gegen Archivbeschädigung; ein Produktdefekt ist nicht gezeigt.
- Betroffene Dateien/Symbole: Externe NGINX-/Traefik-Quellarchive; lokale Extraktionsaufrufe/Werkzeuge.
- Voraussetzungen/Reproduktion: Gepinntes Archiv im eingeschränkten Laufverzeichnis mit Standardoptionen inklusive Eigentümerwiederherstellung extrahieren; mit demselben Archiv und `--no-same-owner` vergleichen. Siehe `evidence.md` und Befehlsnachweis des Laufs.
- Ursache: Die Sandbox kann die im Archiv verzeichneten numerischen Eigentümer nicht setzen; betroffene Extraktionsaufrufe müssen genau lokalisiert werden.
- Vorgeschlagene Behebung: Extraktionsmodus verwenden, der nicht benötigte numerische Eigentümer nicht wiederherstellt, dabei aber Schutz gegen Pfadtraversierung, Prüfsummen und erwartete Quellbaumprüfung erhält.
- Abnahme: NGINX- und Traefik-Archive lassen sich unter dem Laufverzeichnis reproduzierbar extrahieren; Manifest-/Prüfsummen- und Nach-Extraktionsprüfungen bestehen; keine Eigentümerprivilegien werden erweitert.
- Validierung/Regression: beide Extraktionen wiederholen, Prüfsummen und Quellenidentität prüfen, Traversierungs-/Symlinkablehnung testen und nachgelagerte Quell-/Config-Builds ausführen. Kontrolle: Extraktion desselben Archivs mit `--no-same-owner` besteht.
- Abhängigkeiten/Blocker: genaue Extraktionsaufrufe und unveränderliche Archivbelege. Verwandte Findings: keine. Restrisiko: betrifft diese eingeschränkte Umgebung; Verhalten auf Produktionshosts wird nicht abgeleitet. Historie: Lauf `20260913T142629Z-e475baa`.
