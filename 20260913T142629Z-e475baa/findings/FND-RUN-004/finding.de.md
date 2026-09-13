# FND-RUN-004 — Framework hat vier veraltete, verwaiste Worktree-Registrierungen

- Kategorie `tooling`; Repository/Eigentümerschaft: Framework / `framework`; Priorität P2; Schwere `not_applicable`; Konfidenz `reproduced`; Status `validated`; Release-Blocker: nein; sicherheitsrelevant: nein.
- Beobachtet: Der lesende Aufruf `git worktree list --porcelain` meldet vier externe Framework-Worktree-Registrierungen als `prunable`; die registrierten Arbeitsverzeichnisse fehlen. Die aktuelle Liste nennt `detectiononly-apache-haproxy-20260826`, `framework-defensive-security-audit-pr`, `merge-pr360-pr115-master` und `pr344-runtime-input` unterhalb der externen Framework-Worktree-Wurzel.
- Erwartet: Registrierte Worktree-Metadaten entsprechen erreichbaren Arbeitsverzeichnissen oder ein eigentümerbestätigter Cleanup entfernt ausschließlich verifizierte veraltete Registrierungen.
- Auswirkung: Veraltete Einträge erschweren Repository-Status und künftige Worktree-Lifecycle-Operationen; Quellbaumkorruption oder Produktlaufzeitfolgen sind nicht belegt.
- Betroffener Umfang: Framework-Git-Worktree-Metadaten und die vier externen Registrierungen.
- Voraussetzungen/Reproduktion: `git worktree list --porcelain` im Framework-Checkout ausführen; der aktuelle Readback markiert alle vier Einträge als `prunable`.
- Evidenz: siehe `evidence.md`; `03-git-and-submodule-state.md` enthält die lesende Boundary-Zusammenfassung des Laufs.
- Ursache: Registrierungen bestehen fort, obwohl ihre externen Arbeitsverzeichnisse verschwunden sind; zuständiger Eigentümer und Übertragung eventuell benötigter Commits/Arbeit sind ungeklärt.
- Vorgeschlagene Behebung: Eigentümer feststellen und Branch-/Commit-Erreichbarkeit sowie etwaige notwendige Arbeit prüfen, bevor ein separat autorisierter Worktree-Prune ausgeführt wird.
- Abnahme: Jede Registrierung ist entweder als gültiger wiederherstellbarer Worktree nachgewiesen oder wird erst nach Eigentümerbestätigung und Erreichbarkeitsprüfung entfernt; die abschließende Worktree-Liste enthält keine ungeklärten verwaisten Registrierungen.
- Validierung/Regression: Exakte Pfade, Branch-/Commit-Erreichbarkeit und sauberen Status vor Cleanup prüfen; nach autorisierter Bereinigung `git worktree list --porcelain` wiederholen und bestätigen, dass unbeteiligte Registrierungen unverändert sind.
- Abhängigkeiten/Blocker: Eigentümerzuordnung und Erreichbarkeitsprüfung. Verwandte Findings: keine. Restrisiko: Veraltete Metadaten bestehen fort; es wurde nichts bereinigt. Historie: lesende Beobachtung im Lauf `20260913T142629Z-e475baa`.
