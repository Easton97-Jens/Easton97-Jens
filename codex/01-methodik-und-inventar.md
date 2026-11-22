# E2E-Auswertung: Auftrag, Methode und Bestand

**Stand:** 2026-11-22 UTC · **Status:** laufende Untersuchung · **Lauf-ID:** `angriffserkennung-e2e-20261122`

## Auftrag und Auslegungsgrenze

Die Datei [`.claude/angrifserkennung.md`](../../../.claude/angrifserkennung.md) ist nach Klarstellung des Benutzers die Vorlage für die zu prüfenden Bereiche. Sie umfasst 1.412 logische Zeilen (1.411 LF-Zeichen ohne abschließenden Zeilenumbruch), 74 Überschriften und 975 Listenpunkte. Ein Listenpunkt ist ein Prüfziel oder eine Untersuchungsfrage, nicht automatisch ein existierender ausführbarer Test. Die Vorlage verlangt stellenweise Fixes und Delivery; der konkrete Auftrag umfasst eine neue Auswertung, Builds und Tests. Deshalb werden etwaige Fix- und Delivery-Schritte als Empfehlungen/Grenzen eingeordnet und nicht eigenmächtig ausgeführt.

Der separate ausführliche [Vorlagen-Ledger](/var/tmp/codex/ModSecurity-conector/runs/angriffserkennung-e2e-20261122/analysis/vorlagen-checkliste.tsv) enthält für jeden Listenpunkt Zeile, Abschnitt, Text und Abdeckungsstatus. Die Quelle wurde vor der Auswertung mit dem vorgeschriebenen Sonar-Secrets-Scanner geprüft (Exit 0). [Kapitel 07](07-vorlagen-abdeckung.md) erläutert die vollständige, konservative Zuordnung: 975 von 975 Quellpunkten sind dispositioniert; ein thematisch ähnlicher Test oder Build schließt einen Zielnachweis nicht automatisch.

## Revisions- und Besitzgrenzen

| Einheit | Startsnapshot für die ursprünglichen Laufbelege | Git-Grenze |
| --- | --- | --- |
| Parent | `60a7b74e057769503d6b4cb01b2cc9ba8da875c8`, Branch `master`, bei Start sauber | Connector-Produkt, Common, Root-Orchestrierung |
| Framework | `e1964415efcd3cda11614ce13b7d34331ee0cf06`, lokales `master`, bei Start sauber, 1 Commit hinter `origin/master` | Wiederverwendbare Testfälle, Runner, Normalizer und Berichte |
| MRTS | `ee2174431c4edf97e66afe32558ce8454deb2397`, bei Start sauber | Eigenständige verschachtelte Git-Grenze, hier read-only |

Der [historische AI-Handoff](../../../docs/AI-HANDOFF.md) nennt frühere SHAs und ist keine aktuelle Laufidentität. Parent, Framework und MRTS werden weder in einer Ergebniszeile noch in einer Delivery-Behauptung vermischt.

Während der Untersuchung aktualisierte ein externer Merge den Parent auf `d21e34eb42b7e12793f670e318954798293bb897`, das Framework auf `b4d619127a3fbd2a4074998e874c592d693413b9` und MRTS auf `488e75388d917615feecab91650c3278b9c78b1e`. Die geprüften Revisionsdiffs ändern keine Connector-Produktquelle und keine Framework-Python-Testquelle; sie ändern Parent-Workflows/Tooling-/Handoff-Verträge, Framework-/MRTS-Gitlinks und Dokumentation beziehungsweise das MRTS-Vererbungsmanifest. Frühere Resultate bleiben an den Startsnapshot gebunden. Der spätere aktuelle Inventar-/Archivcheck bestand mit Exit 0; neue Testversuche müssen die drei aktuellen Refs vor und nach der Ausführung prüfen. [Gesamtbericht](00-gesamtbericht.md) und [Framework-Bericht](08-framework-eigene-tests.md) führen die getrennten Resultate.

## Zehn logische Profile

| Familie | Getrennte Profile und Konsequenz |
| --- | --- |
| Apache | `apache` als direktes natives HTTPD-Modul |
| NGINX | `nginx` als direktes natives HTTP-Modul |
| HAProxy | `haproxy-htx` und `haproxy-spoe-spop` mit erforderlichem HTX-Response-Companion; rohe SPOP-P1/P2-Belege beweisen P3/P4 nicht |
| Envoy | `envoy-ext-proc` und `envoy-ext-authz` mit erforderlichem Response-Observer |
| Traefik | `traefik-native-uds` und `traefik-forwardauth` mit erforderlichem Response-Observer |
| lighttpd | `lighttpd-stock` als HTTP/1.1-Sidecar und `lighttpd-patched` als eigenes Core-/Modul-Paar |

Die Profile stammen aus [aktueller Connector-Übersicht](../../../docs/connectors/README.md) und [lokalem Security-Delta](../../context/security/connectors/README.md). Ein Familien-Build oder ein Teilservice-PASS wird niemals zu einem Profil-E2E-PASS hochgestuft.

## Tatsächliches Framework-Testinventar

Die aktuelle Framework-Datei `connector_suite/config/testing/active-cases.json` verwendet Schema 5; die Testkarte `connector_suite/test-map.tsv` wurde unabhängig abgeglichen.

| Auswahl | Testfallzeilen | Unterschiedliche Ausführungen |
| --- | ---: | ---: |
| Standard | 100 | 80 |
| On-demand | 2.597 | 1.144 |
| Gesamt | **2.697** | **1.224** |

Die Standardausführungen bestehen aus 44 Python-, 27 Native- und 9 Go-Selektoren. Im Framework wurden außerdem 449 Dateien `connector_suite/modsecurity_connector_tests/**/test_*.py`, 155 Dateien `tests/**/test_*.py` und 200 YAML-Fallquellen unter `tests/cases/` gefunden. Nur 84 der 449 Connector-Testdateien werden von den aktuellen 1.181 Python-Inventarselektoren direkt ausgewählt; 365 weitere benötigen eine eigene Discovery beziehungsweise begründete Disposition. Weitere `test_*.py` außerhalb dieser beiden Verzeichnisse verhindern zudem, dass die 604 Python-Dateien als vollständige Repo-Gesamtzahl missverstanden werden. [Kapitel 08](08-framework-eigene-tests.md) untersucht die Framework-eigenen und unregistrierten Quellen getrennt.

`make test` delegiert im Parent-Checkout an `test-active` und startet nur die Standardauswahl. On-demand benötigt `ON_DEMAND_TESTS=1`, `--on-demand` **und** einen expliziten Gruppen-, Fall- oder Ausführungsselektor. Gruppen überlappen; eine mehrfach ausgeführte `execution_id` zählt als ein Zieltest mit mehreren Versuchen, nicht als zusätzliche Abdeckung. Diese Kampagne ist ausdrücklich breiter als die normale 100-Fall-Standard-Suite und verändert deren Auswahl nicht.

Die [versionierte Testdokumentation](../../../docs/testing-and-evidence.md) nennt noch Schema 4 und 1.893/839 On-demand-Fälle/-Ausführungen. Für diesen Lauf gelten die beobachteten Schema-5-Zahlen der gepinnten Framework-Quelle. Das ist eine Dokumentabweichung, kein Testergebnis.

## Nachweisschichten und Status

1. Quelle, Schema, Dokumentation und statische Analyse;
2. Kompilation und Link;
3. Konfiguration laden;
4. Unit-/Contract-/Self-Test;
5. Prozessstart und Readiness;
6. Host-/Client-Smoke;
7. vollständige Request-/Response-Laufzeit mit P1–P4, Allow/Block, Fehler/Recovery;
8. kanonische Evidenzvalidierung;
9. Berichts-/Scanner-Readback.

Ein PASS einer Schicht belegt keine spätere Schicht. Für ausgeführte Prüfungen gelten `passed`/`failed`; fehlgeschlagene Voraussetzungen werden als separate Setupversuche dokumentiert. Ein anwendbarer Zieltest ohne Ausführung bleibt eine ausdrücklich ungedeckte Lücke; `not_applicable` braucht einen technischen Grund. P4 wird getrennt nach Regelmatch, Engine-Intervention, Connectorentscheidung, Hostaktion, Commit-Zeitpunkt und clientseitig sichtbarem Ergebnis beurteilt. H1, TLS-H2, h2c und H3 sind voneinander unabhängige Transportbelege.

## Laufumgebung und Ressourcengrenzen

Die großen Builds, Caches, Logs, temporären Dateien und Evidenzen liegen im eigenen externen [Hauptlaufbereich](/var/tmp/codex/ModSecurity-conector/runs/angriffserkennung-e2e-20261122) sowie in getrennten kurzen task-eigenen Zusatzroots unter `/var/tmp/codex/ModSecurity-conector/runs/`; die MRTS-Zusatztests nutzen den gemäß MRTS-Regeln eigenen [MRTS-Runroot](/var/tmp/codex/MRTS/runs/angriffserkennung-parent-audit-20261122). Der Storage-Preflight mit 40 GiB geschätzter Spitze bestand: 188,68 GiB verfügbar, prognostiziert 148,68 GiB Rest; 8 logische CPUs und anfangs etwa 22 GiB frei verfügbares RAM. Das Haupttask-Manifest wurde mit dem Repository-Werkzeug registriert. Kurze UDS-Temp-Roots werden im Cleanup-Material separat erfasst; einzelne reale Tests erfordern Pfade unter dem `AF_UNIX`-Limit und teils einen durchquerbaren Parent für Fremd-UID-Proben.

Die vorhandenen Parent- und Framework-Umgebungen enthalten CPython 3.15.2. Der Framework-Interpreter ist ein bestehender, lock-kompatibler venv unter dem externen Root; `pip check` bestand, aber er wurde in dieser Kampagne nicht frisch installiert. Die Buildvorbereitung materialisiert gepinnte Quellen in den eigenen Cache. Das Testinventar und die Runtime-Kette müssen weiterhin gegen die tatsächlichen Artefakte geprüft werden.

| Werkzeug/Host | Beobachtete lokale Identität oder Verfügbarkeit |
| --- | --- |
| GCC / Clang / Go / cppcheck | 15.2.0 / 21.1.8 / 1.27.4 / 2.22.0 |
| Apache / NGINX / HAProxy / lighttpd | 2.4.66 (Ubuntu) / 1.28.3 (Ubuntu) / 3.2.25 (Ubuntu) / 1.4.82 |
| `shellcheck`, `valgrind`, `staticcheck`, `govulncheck`, Bear, `clang-tidy` | vorhanden, Version/Prüfumfang je Kommando im Ergebnisbericht |
| `envoy`, `traefik`, `shfmt`, `scan-build`, `golangci-lint` | im aktuellen PATH nicht nachgewiesen; gepinnte Build-/Materialisierungspfade getrennt prüfen |
| `pkg-config libmodsecurity` | im Default-Suchpfad nicht gefunden; eine eigens gebaute SDK-Instanz muss separat bewiesen werden |

Der kanonische Sonar-SSH-Starter wurde als erwarteter Symlink zum installierten Client und über Capabilities geprüft. Für die gelesenen Dateien wurden Secrets-Scans mit Exit 0 durchgeführt; dies ist **keine** vollständige Sonar-Codeanalyse und kein Quality-Gate-Ergebnis. Die Vorschau für einen extern verwalteten Codex-Security-Deep-Scan zeigte Standardgrenzen bis 40 Discovery-Läufe und 96 Stunden; durch diese Vorschau wurde kein Scan gestartet.

## Quellautorität und erkennbare Abweichungen

Der aktuelle Root-[Makefile](../../../Makefile) delegiert viele Ziele an Framework `connector.mk`, aber `build-haproxy` baut direkt die SPOP-Runtime und `build-lighttpd` das direkte Modul. Für native HTX-, Stock-Sidecar- und patched-native-Profile sind zusätzliche komponenteneigene Targets erforderlich. Die gegenteilige Kurzzuordnung in `docs/build/README.md` wird nicht als Buildbeweis verwendet.

Diese Analyse ist keine Produktionsfreigabe.
