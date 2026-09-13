# FND-RUN-007 — Für beide Projekte fehlen SonarQube-Gesamtabdeckungsmetriken

- Kategorie `evidence_gap`; Repository/Eigentümerschaft: Parent und Framework / `sonarqube_configuration`; Priorität P2; Schwere `not_applicable`; Konfidenz `reproduced`; Status `validated`; Release-Blocker: nein; sicherheitsrelevant: nein.
- Beobachtet: SonarQube-Messwertabfragen für die exakten Revisionen enthielten weder Gesamt-Coverage noch Line- oder Branch-Coverage für Parent (`e475baabf0787cbc804f176ae998b62156892825`) oder Framework (`d4f7b69dc264852eac74e1439c0887fcb9fbe372`), obwohl beide Quality Gates `OK` meldeten.
- Erwartet: Relevante Test-/Coverage-Berichte werden in jedes korrekt abgegrenzte Sonar-Projekt importiert; die resultierenden Messwerte sind auf diese Berichte zurückführbar.
- Auswirkung: Testabdeckung ist anhand dieser Analysen aggregiert nicht messbar; fehlende Werte stützen weder eine Nullabdeckungs- noch eine ausreichende Abdeckungsbehauptung. Die Parent-Analyse umfasst zudem den verschachtelten Framework-Baum, sodass sich Projektumfänge überschneiden.
- Betroffener Umfang: SonarQube-Projektanalyse/Coverage-Import für Parent und Framework.
- Voraussetzungen/Reproduktion: Messwerte für beide exakt analysierten Revisionen abfragen; Felder für Coverage, Line- und Branch-Coverage fehlen.
- Evidenz: siehe `evidence.md`; Berichte `13-sonarqube-quality-state.md`, `18-code-quality-and-debt.md` und `22-test-and-command-evidence.md` nennen Revisionen und fehlende Messwerte.
- Ursache: In den aktuellen Projektanalysen lagen keine Coverage-Messwerte vor; ob Berichte nicht erzeugt, nicht importiert oder durch den Analyseumfang ausgeschlossen wurden, ist nicht geklärt.
- Vorgeschlagene Behebung: Disjunkte oder ausdrücklich überlappende Projektumfänge festlegen, Erzeugung/Import relevanter Coverage-Berichte konfigurieren und importierte Messwerte gegen die Quellberichte prüfen.
- Abnahme: Beide Projekte weisen aktuelle numerische Gesamt-/Line-/Branch-Messwerte oder eine ausdrücklich abgegrenzte und begründete Nichtanwendbarkeit aus; importierte Werte stimmen mit gespeicherten Coverage-Berichten überein und Projektgrenzen sind dokumentiert.
- Validierung/Regression: Analyse der exakten Revisionen mit Coverage-Berichten wiederholen; Messwerte und Berichtspfade prüfen; Überschneidung Parent/Framework nachvollziehen und fehlende Werte nicht als null interpretieren.
- Abhängigkeiten/Blocker: Pipeline für Berichtserzeugung/-import und Projektumfangsrichtlinie klären. Verwandte Findings: FND-RUN-006 zum SCA-Entitlement ist getrennt. Restrisiko: Coverage bleibt ungemessen. Historie: lesender Sonar-Messwert-Readback im Lauf `20260913T142629Z-e475baa`.
