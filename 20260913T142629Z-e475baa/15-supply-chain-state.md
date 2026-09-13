# Supply-Chain-Zustand

## Identitäten und Abhängigkeitsgrenzen

Parent-Head: `e475baabf0787cbc804f176ae998b62156892825`. Framework-Submodul: `d4f7b69dc264852eac74e1439c0887fcb9fbe372`. MRTS-Untermodul: `615b13bacbd008562c17408246c41ab27dca3104`. Beide Gitlinks stimmten mit den separat beobachteten Checkout-Revisionen überein. MRTS wurde im Rahmen dieser Parent-/Framework-Prüfung nicht verändert.

Der Framework-Laufzeitkomponenten-Manifestbestand pinnt unter anderem Envoy 1.39.1, Traefik 3.7.13, lighttpd 1.4.85, nginx 1.31.5 und HAProxy 3.2.23 mit expliziten SHA-256-Hashes. Er führt außerdem ModSecurity 3.0.16 und CRS 4.29.0 als feste Quellenstände sowie Apache HTTP Server 2.4.68, APR 1.7.6, APR-util 1.6.5 und PCRE2 10.48 auf. Die Checksums und Commits sind Provenienz-/Identitätskontrollen; sie belegen weder die Fehlerfreiheit der upstream Quellen noch eine unabhängige Signatur jeder Quelle.

Die Repository-Abfrage `make runtime-components-inventory` lief erfolgreich und meldete die open-host-Artefakte zunächst als fehlend, während gepinnte opt-in Quellen verfügbar waren. `make doctor-quick` lief ebenfalls erfolgreich. Anschließende Provisionierung baute die gepinnten Runtime-Komponenten für Apache, NGINX und HAProxy. Bei NGINX scheiterte die normale Archivextraktion am Setzen gespeicherter Eigentümer; dieselbe gepinnte Quelle ließ sich mit `--no-same-owner` extrahieren. Das ist als reproduzierbarer Provisions-/Umgebungsblocker in FND-PARENT-1095 festgehalten, nicht als Integritätsfehler.

## CI und Update-Automation

Die Actions in den überprüften Sicherheitsworkflows sind an Commit-SHAs gepinnt. Der Security-Lint-Workflow installiert seine Python-CI-Abhängigkeiten mit `--require-hashes`, ausschließlich Wheels und einer gesperrten Requirements-Datei. Security-Tools wie actionlint und Gitleaks werden über `ci/tools/fetch_security_tool.py` bezogen; Workflows beschreiben Prüfsummenvalidierung vor Nutzung. OSV-Scanner und Scorecard werden ebenfalls an Action-SHAs aufgerufen. CodeQL nutzt die gehashte Action-Identität und getrennte Analysejobs.

`dependabot.yml` deckt aktuell wöchentliche Pip-Aktualisierungen am Repository-Root mit Cooldown und einer Obergrenze offener PRs ab. Aus dieser Datei geht keine eigene Dependabot-Updatequelle für Go-Module, Actions oder externe Laufzeitkomponenten hervor. Das bedeutet nicht, dass diese Abhängigkeiten unverwaltet sind: CodeQL, OSV, explizite Update-Tools und gepinnte Runtime-Provisionierung existieren zusätzlich. Es weist aber auf getrennte Updatepfade hin, die jeweils auf aktuelle Lauf- und Manifestbelege angewiesen sind.

Im OSV-Pull-Request-Workflow werden Basis und Head getrennt gescannt; beide Scanner-Schritte sind `continue-on-error`, und der anschließende Reporter soll den Vergleich mit `--fail-on-vuln=true` auswerten. Der Zeitplanpfad führt einen rekursiven Scan mit einem weiterlaufenden Schritt aus. Für die Supply-Chain-Bewertung ist deshalb der Abschluss des gesamten Vergleichs-/Reporterjobs maßgeblich; ein Scanner-Einzelschritt genügt nicht.

## Aktueller SCA-Befund und fehlende Sicht

Ein frischer Sonar-SCA-Lauf wurde für beide exakten Projekt-Revisionen über den vorgeschriebenen Authentifizierungswrapper in Wegwerfkopien gestartet. Beide Anfragen scheiterten an einer auf der aktuellen Verbindung fehlenden SCA-Berechtigung. Es gibt dadurch keinen verwertbaren Sonar-Abhängigkeitsrisikobericht für Parent oder Framework. Der Befund wird als Entitlement-/Zugriffsblocker klassifiziert, nicht als negatives Scanergebnis.

Die lokale Umgebung hatte kein `osv-scanner` oder `gitleaks`, aber der Repository-Code enthält versionierte CI-Provisionierungswege. Das ist eine lokale Werkzeuglücke, keine Aussage, dass der Workflow diese Werkzeuge nicht ausführen kann. Ein frischer lokaler OSV-Scan wurde nicht erstellt. Die begrenzte Prüfung offizieller Upstream-Advisories ergab für ModSecurity 3.0.16 eine bedingte High-Advisory zu `t:hexDecode` ohne eingetragene behobene Version; die Anwendbarkeit hängt von Regel-/Transformationsnutzung ab und ist als FND-PARENT-1094 erfasst. Ein anderes Multipart-Advisory ist in 3.0.16 behoben. Das ist ein konkreter Upstream-Risikohinweis, kein Nachweis, dass die betroffene Transformation in allen Deployments erreichbar ist.

Die Expat-Provisionierung zeigte, dass ein als `latest-release` abgefragter Manifeststand eine andere Release-/Commit-Identität und damit einen anderen Cache-Schlüssel ergab als der anfangs erfasste gepinnte Commit. Diese Drift ist als FND-PARENT-1093 dokumentiert; sie begrenzt Reproduzierbarkeit, beweist für sich keine Manipulation oder Schwachstelle.

## Risikoabwägung

Vorhandene Kontrollen: feste externe Komponentenidentitäten, Hash-Locks für ausgewählte Pip-Installationen, SHA-gepinnte Actions, Prüfsummenprüfung für Tool-Downloads, OSV-/CodeQL-/Scorecard-Workflows und GitHub Dependabot-Metadaten.

Offene Grenzen: fehlende Sonar-SCA-Berechtigung; kein frisches lokales OSV-Ergebnis; unterschiedliche Updatekanäle je Ökosystem; einzelne OSV-Scannerfehler werden toleriert und müssen anhand des Reporter-/Workflow-Endstatus beurteilt werden; gepinnte Versionen können bekannte oder später bekannt werdende Schwachstellen enthalten. Das ModSecurity-Advisory ist die konkrete bedingte Ausnahme, die eine Prüfung der tatsächlich verwendeten Regeln erfordert. Der Expat-Befund betrifft zunächst Herkunfts- und Reproduzierbarkeitsevidenz.

## Technische Belegquellen

Verwendet wurden aktuelle manifests-/workflow-/lock-/Provisionierungsquellen, namentlich `.github/dependabot.yml`, `.github/workflows/ci-security-{codeql,osv,scorecard,secrets,workflow-lint}.yml`, `requirements-ci.lock`, Go-Modulmanifeste sowie die Runtime-Komponentenmanifest- und Provisionierungsimplementierung im Framework-Quellbaum. Dokumentationsseiten und frühere Supply-Chain-Berichte wurden nicht als technische Zustandsbelege verwendet.
