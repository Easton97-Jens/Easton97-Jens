# FND-RUN-003 — Framework-Branchschutz verlangt weder Checks noch Reviews

- Kategorie `github_governance`; Repository/Eigentümerschaft: Framework / `framework`; Priorität P2; Schwere `not_applicable`; Konfidenz `confirmed`; Status `validated`; Release-Blocker: nein; sicherheitsrelevant: nein.
- Beobachtet: Der lesende Ruleset-Readback für Framework-Regelsatz `19700778` zeigte null erforderliche Statuschecks und null erforderliche Reviews; ungelöste Review-Threads sind geschützt. Der Lauf meldet erfolgreiche CI-Jobs am beobachteten Framework-Head, aber dieser Regelsatz verlangt keinen davon.
- Erwartet: Der Policy-Eigentümer legt für geschützte Branch-Merges erforderliche CI-Prüfungen und unabhängige Reviews fest, und der Regelsatz erzwingt sie.
- Auswirkung: Merges können ohne erforderliches CI-Ergebnis oder unabhängige Freigabe erfolgen. Das schwächt die Governance-Absicherung, obwohl die aktuell beobachtete CI grün war.
- Betroffener Umfang: Framework-GitHub-Regelsatz `19700778`; Einstellungen für erforderliche Statuschecks und Reviews.
- Voraussetzungen/Reproduktion: Framework-Regelsatz auslesen; der erfasste Lauf-Readback meldete null erforderliche Reviews und null erforderliche Statuschecks.
- Evidenz: siehe `evidence.md`; Bericht `12-ci-delivery-state.md` dokumentiert Regelsatzverhalten und aktuellen CI-Status.
- Ursache: Der Regelsatz konfiguriert keine erforderlichen Checks oder Mindestzahl an Reviews; der beabsichtigte Sollzustand folgt nicht aus diesem Readback.
- Vorgeschlagene Behebung: Framework-Policy-Eigentümer legt erforderliche Checks und Review-Anforderungen fest; erst danach autorisiert konfigurieren und den wirksamen Ruleset-Readback erneut prüfen.
- Abnahme: Genehmigte Governance-Policy ist dokumentiert; erforderliche CI-Prüfungen und Review-Anzahl entsprechen ihr; der wirksame Ruleset-Readback bestätigt die Durchsetzung ohne Erweiterung von Bypassrechten.
- Validierung/Regression: exakte Ruleset-Einstellungen nach autorisierter Änderung erneut auslesen; erwartete geschützte Mergebedingungen testen und bestätigen, dass erforderliche Checks/Reviews im normalen Mergeablauf nicht übersprungen werden.
- Abhängigkeiten/Blocker: Der aktuelle Sollwert für Reviews/Checks muss vom Eigentümer bestätigt werden. Verwandte Findings: keine. Restrisiko: Der aktuelle Regelsatz verlangt weder CI noch Reviews. Historie: lesende Framework-Regelsatzbeobachtung in Lauf `20260913T142629Z-e475baa`; keine Remoteänderung vorgenommen.
