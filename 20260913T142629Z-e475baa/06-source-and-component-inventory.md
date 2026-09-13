# Quell- und Komponentenbestand

## Methode und Evidenzgrenze

Bestandsaufnahme des aktuellen Parent-HEAD `e475baabf0787cbc804f176ae998b62156892825`, des Framework-HEAD `d4f7b69dc264852eac74e1439c0887fcb9fbe372` und des MRTS-HEAD `615b13bacbd008562c17408246c41ab27dca3104`. Für technische Aussagen wurden aktuelle Quell-, Header-, Test-, Build-, Workflow- und maschinenlesbare Konfigurationsdateien herangezogen. README-Dateien, Dokumentationsverzeichnisse, frühere Analysen/Berichte und Findings sind ausdrücklich keine technische Beweisquelle. Dateizahlen sind Bestandsindikatoren, keine LOC-, Qualitäts- oder Reifegradmessung.

Die Pfad- und Modulzuordnung unten ist aus Repository-Dateien abgeleitet. Sie beweist für sich weder Kompilierbarkeit noch Host-Integration oder Laufzeitverhalten. Ausgeführte Ergebnisse stehen separat unter „Ausführung“.

## Parent: Bereiche und Komponenten

Die technische Dateiinventur ergab ungefähr folgende Verteilung in den gefilterten Quell-/Konfigurations-/Testbereichen: `tests/` 238 Dateien, `connectors/` 285, `ci/` 169, `common/` 150, `examples/` 139 und `.github/` 32. Häufige Typen sind Python, C, Header, Shell, Konfiguration und YAML. Diese Zählung wurde ohne Dokumentationsdateien vorgenommen und ist wegen unterschiedlicher Generatoren/Fixtures keine Größenmetrik.

| Bereich | Quellstruktur / Verantwortung | Evidenzhinweis |
|---|---|---|
| `common/include/msconnector/`, `common/src/` | Connector-neutrale Verträge und Implementierungen für Konfiguration, Header-/Body-Limits, Phasen-/Transaktionsverträge, Entscheidungen, Fehler, Regeln, Events, Logging, Speicher und Ressourcen | Öffentliche Datenmodelle und getrennte `common/runtime/`-Runtime sichtbar |
| `common/runtime/` | ModSecurity-Transaktionsverwaltung, Phase-Verarbeitung, Event-Verkettung, Ressourcen- und Lebenszyklusverwaltung | `msconnector_runtime.c`, `http_authorization_service.c`, Response-Companion-Transport/-Client |
| `connectors/apache/` | Apache-Modul, Mapper/Config/Filter/Utilities und Apache-spezifische Lifecycle- und C-Standard-Prüfungen | Autotools-Makefile `Makefile.am`, native Hook-Anbindung |
| `connectors/nginx/` | NGINX-Modul mit Access-, Body-Filter-, Header-Filter-, Log-, Mapper- und Modulquellen | NGINX-Modul-Makefile und native Phasenintegration |
| `connectors/haproxy/` | native Bindings/Mapper, SPOA/SPOP-Agenten und separates HTX-Overlay | HTX-Verzeichnis und eigene Overlay-Buildziele |
| `connectors/envoy/` | C-/Go-Bridges und Go-Module für ext_authz, ext_proc, Response-Observer und zusammengesetzte Dienste | Mehrere eigenständige Executables/Module; nicht ein einziger Envoy-Connector |
| `connectors/traefik/` | Go forwardAuth-Kompatibilitätsdienst, native Middleware sowie UDS-Engine/Response-Observer | getrennte `composite_middleware/`, `native_middleware/`, `response_observer/` |
| `connectors/lighttpd/` | natives Modul, gepatchter Host-Build, Bridge, Stock-Sidecar und Hilfsprogramme | Stock- und Patch-Varianten haben getrennte Build-/Laufzeitziele |
| `connectors/composite_harness/` | Kombination mehrerer Dienste/Adapter und gemeinsame Integrationsfälle | eigenständige Harness-Ebene; kein zusätzlicher Host-Connector |
| `ci/` | Provisionierung, geprüfte Runtime-Artefakte, Host-Preflight, Build-/Source-/Security-/Evidence-Verträge und Run-Harnesses | Zahlreiche Ziele schreiben Outputs; Tests daher mit externen Outputroots ausführen |
| `.github/workflows/` | CI-/Security-Workflowdefinitionen | tatsächliche CI-Jobabdeckung separat von Workflowdateien erfassen |

## Framework und MRTS

Das Framework ist ein separates Git-Repository und enthält connectorübergreifende Testfälle, Runtime-Component-Lock/Provisionierung, Host-Harnesses, Test-Runner und Evidence-Finalisierung. Im gefilterten Bestand wurden 407 Testdateien, 108 CI-Dateien und 18 Workflowdateien gezählt. Seine Statusverträge unterscheiden mindestens `pass`, `fail`, `blocked`, `not_executable` und `skipped`; ein Lauf gilt nach den geprüften Runner-Verträgen nur mit `live_executed` als echter Live-Ausführung. Status und generierte Berichte aus einem Testmatrix-Ziel dürfen nicht als aktuelle Ausführung dieses Laufs ausgegeben werden.

MRTS ist ein drittes, verschachteltes Repository. Der aktuelle Bestand umfasst unter anderem Infrastrukturkonfiguration, generierte Artefakte sowie Feature-Demo-Testdaten. Diese Dateien sind nicht mit Parent- oder Framework-Quellen gleichzusetzen. Generatoren können eine externe Ausgabe annehmen; Infrastruktur-/Orchestrierungsziele haben dagegen eigene Seiteneffekte und werden nur aus einer disposable Kopie beurteilt.

## Gepinnte Runtime-Komponenten

Aus den aktuellen Framework-Lock- und Provisionierungsquellen ergeben sich unter anderem diese vorgesehenen Identitäten: Envoy `1.39.1`, Traefik `3.7.13`, lighttpd `1.4.85`, HAProxy `3.2.23`, NGINX `1.31.5`, Apache HTTP Server `2.4.68`, APR `1.7.6`, APR-util `1.6.5`, PCRE2 `10.48`, OpenSSL `4.0.1`, AWS-LC `5.5.0`, ModSecurity v3 `3.0.16`, CRS `v4.29.0`, go-ftw `2.5.0` und albedo `0.3.0`. Die Lockdaten enthalten Prüfsummen/Commit-Identitäten für die jeweils gepinnten Inputs. Ein Lockeintrag ist nur eine Sollidentität; er belegt nicht, dass ein lokales Artefakt geladen oder der Host tatsächlich gestartet wurde.

## Ausführung

- `make runtime-components-inventory`: **passed**, Exit 0. Die Ausgabe zeigte für anfangs noch nicht provisionierte Host-Runtime-Komponenten fehlende lokale Artefakte und kennzeichnete verfügbare Pins als opt-in.
- `make doctor-quick`: **passed**, Exit 0. Der Schnellcheck meldete installierten Apache/APXS/libmodsecurity als bereit, installierten NGINX als blockiert, Source-Build-Prerequisites als bereit und GitHub als erreichbar. Das ist ein Diagnoseziel, kein vollständiger Runtime-Test.
- Die gepinnten Apache-, NGINX-, Envoy-, Traefik- und lighttpd-Runtime-Artefakte wurden im registrierten externen Run-Root gebaut oder für ihre jeweiligen Tests vorbereitet. Versionen und konkrete Laufzeitergebnisse sind pfadweise in `10-connector-state-matrix.md` sowie im Build-/Runtime-Bericht erfasst. Beim NGINX-Quellarchiv erforderte die wiederholte Extraktion `--no-same-owner`, da die normale Extraktion an nicht erlaubter Eigentümerübernahme scheiterte.

## Ausführung und Reichweite

Die vorhandenen Build- und Laufzeitnachweise sind keine Aussage über Produktionsfreigabe. HAProxy HTX- und SPOE/SPOP-Ergebnisse werden als getrennte Pfade geführt; die aktuelle Laufzeitbewertung ist in der Connector-Matrix begrenzt dokumentiert. Inventar, Pin und lokaler erfolgreicher Build belegen jeweils nur ihre eigene Stufe.
