# Abdeckung der 975 Vorlagenpunkte

**Stand:** 2026-11-22 UTC · **Ledger-Ausgangsbindung:** Parent `60a7b74e057769503d6b4cb01b2cc9ba8da875c8`, Framework `e1964415efcd3cda11614ce13b7d34331ee0cf06`, MRTS `ee2174431c4edf97e66afe32558ce8454deb2397`. **Spätere getrennte Läufe:** Parent `d21e34eb`, Framework `b4d61912`, MRTS `488e7538`.

Dieser Abgleich ordnet jeden der 975 Listeneinträge aus der Vorlage einer Prüffläche, den betroffenen logischen Profilen und einer Evidenzebene zu. Die vollständige Tabelle liegt im [Vorlagen-Ledger](/var/tmp/codex/ModSecurity-conector/runs/angriffserkennung-e2e-20261122/analysis/vorlagen-checkliste.tsv). Er enthält 975 eindeutige IDs, keine ausgelassene oder doppelte Quellzeile und keine aus einem Build oder Secrets-Scan abgeleitete PASS-Markierung.

Der Ledger entstand aus [01: Methodik und Inventar](01-methodik-und-inventar.md), [03: unabhängigen Prüfungen](03-unabhaengige-pruefungen.md), [04: Bedrohungsmodell](04-bedrohungsmodell-und-pruefflaechen.md) und [05: P4/Kandidaten](05-p4-und-befundkandidaten.md). Spätere Build-/Host-/Framework-Belege stehen getrennt in [02](02-build-und-hostmatrix.md), [06](06-framework-tests.md), [08](08-framework-eigene-tests.md), [09](09-haproxy-host-e2e.md) und [10](10-mrts-zusatzpruefungen.md). Ohne überprüfbare Zuordnung von Testfall, Profil, Variante und Nachweis bleibt der einzelne Vorlagenpunkt hier offen, auch wenn eine Suite bereits einzelne erfolgreiche Ausführungen meldet. Die zusätzlichen Läufe ändern die ursprüngliche Ledger-Revisionsbindung nicht rückwirkend.

## Quelle, Integrität und Zählung

Die Vorlage `.claude/angrifserkennung.md` hat 1.412 logische Zeilen (1.411 LF-Zeichen ohne abschließenden Zeilenumbruch) und 74 Überschriften. Genau 975 Zeilen entsprechen dem Listenmuster; diese verteilen sich auf 54 Abschnitte mit Listeneinträgen. Ihr SHA-256 zum Abgleich ist `9650b81a6446a2ec13eccd1480e3b256c40124b11edb7265e344e1650252617b`.

Die ID `Vxxxx` enthält die ursprüngliche Zeilennummer. `V0993` bezeichnet beispielsweise „doppelte Headers“ im Envoy-Abschnitt. Diese Zeilenidentität ist unabhängig von Framework-Case-IDs und `execution_id`. Die Vorlage beschreibt Prüfziele, Angreifermodelle, Metadaten und Arbeitsmethoden; deshalb sind ihre 975 Einträge keine 975 ausführbaren Tests. Umgekehrt decken 2.697 Framework-Case-Zeilen nicht automatisch diese 975 Anforderungen ab.

| Vorlagenbereich | Listeneinträge | Profilzuordnung |
| --- | ---: | --- |
| Gemeinsame Sicherheits-, Methodik- und Abschlussbereiche | 395 | Alle zehn Profile; konkrete Controls und Laufbelege bleiben profilspezifisch |
| Apache | 77 | `apache` |
| NGINX | 92 | `nginx` |
| HAProxy | 87 | `haproxy-htx` und `haproxy-spoe-spop`; HTX-/SPOP-Unterabschnitte gesondert zugeordnet |
| Envoy | 107 | `envoy-ext-proc` und `envoy-ext-authz`; explizite Modus-/gRPC-/ext_authz-Abschnitte getrennt |
| Traefik | 110 | `traefik-native-uds` und `traefik-forwardauth`; native Writer-/UDS-Unterabschnitte dem nativen Profil zugeordnet |
| lighttpd | 107 | `lighttpd-stock` und `lighttpd-patched`; einzelne Source-Anker und Grenzen separat angegeben |
| **Gesamt** | **975** | Kein Familienergebnis wird als gemeinsamer Profil-PASS übernommen |

## Zwei unterschiedliche Statusachsen

`status` beschreibt, welche Art von Untersuchungsbeitrag diesem Punkt bereits zugeordnet ist. Er beschreibt keine vollständige Erfüllung. `target_result` fragt separat, ob der Zieltest mit den nötigen Varianten tatsächlich nachgewiesen ist.

| Untersuchungsstatus | Anzahl | Bedeutung |
| --- | ---: | --- |
| `analytisch_teilweise` | 35 | Methodik, Angreiferklasse oder Kandidatenstruktur im Bericht behandelt; vollständige Erreichbarkeit/Angriffsprüfung bleibt offen |
| `quellbelegt_teilweise` | 22 | Konkreter Sourcepfad oder eine Kontrolle untersucht; der entsprechende Angriff oder Host-/Clienteffekt ist nicht allein dadurch bewiesen |
| `laufbelegt_teilweise` | 12 | Punktgenaue Host-/Clientprobe ausgeführt; der breitere Vorlagenpunkt bleibt mit klar benannter Scopegrenze offen |
| `nicht_nachgewiesen` | 891 | Thematisch zugeordnet, aber kein individuell passender abgeschlossener Nachweis verfügbar |
| `ausserhalb_auftrag` | 15 | Fix-/Delivery-spezifische Aktion der Vorlage; der aktuelle Benutzerauftrag ist Untersuchung und Bericht |
| **Gesamt** | **975** | **Keine Zeile hat `passed` oder `failed` als Zieltestergebnis erhalten** |

| Zielnachweisstatus | Anzahl | Interpretation |
| --- | ---: | --- |
| `not_proven` | 938 | Individueller Zielnachweis bzw. konkrete vollständige Untersuchungsanforderung offen |
| `not_a_target_test` | 22 | Vier Methodik- und 18 Kandidaten-/Statusmetadatenpunkte; kein ausführbarer Testfall |
| `out_of_scope` | 15 | Zwölf Fix-Anforderungen sowie fixbezogene Nachprüfungen und Delivery-SHA-Abgleich |
| **Gesamt** | **975** | Zahlen sind Anforderungsdispositionen, keine gemessene Testabdeckungsquote |

Die 22 Quellteilbelege, zwölf engen Laufteilbelege und 13 analytisch behandelten Angreifermodelle gehören weiterhin zu den 938 offenen Zielnachweisen. Ein behandeltes Bedrohungsmodell ist keine ausgeführte Angriffsserie. Auch `not_a_target_test` bedeutet hier keine allgemeine technische Nichtanwendbarkeit einer Sicherheitsanforderung.

Die Laufteilbelege betreffen `V0444`–`V0447`, `V0450`, `V0573`, `V0654`, `V0657`, `V0659`, `V0689`, `V1251` und `V1412`. Beispielsweise enthält `V0689` nun den echten Apache-H1-Allow-Request aus dem Minimalruntime-Resultat; das Vorlagenkapitel verlangt diese Kontrolle für jeden Fix, und es wurde in diesem Analyseauftrag kein Fix geprüft. Bei `V0659` ist ein Apache-H1-Abbruch nach begonnenem Body beobachtet, die genaue clientseitig sichtbare Bytezahl jedoch nicht gemessen. `V1412` belegt einen erlaubten Stock-Sidecar-Folgerequest, keinen vollständigen Stock-lighttpd-Host. Deshalb bleiben alle zwölf `target_result=not_proven`. Der reproduzierbare [Ledger-Reconciler](/var/tmp/codex/ModSecurity-conector/runs/angriffserkennung-e2e-20261122/analysis/reconcile-template-evidence.py) bewahrt die [ursprüngliche Tabelle](/var/tmp/codex/ModSecurity-conector/runs/angriffserkennung-e2e-20261122/analysis/vorlagen-checkliste.initial.tsv) und ändert nur diese zwölf IDs; alle Laufbelege sind an Parent `60a7b74e`/Framework `e1964415` gebunden. Der spätere Revisionswechsel und seine getrennten Nachprüfungen stehen im [Gesamtbericht](00-gesamtbericht.md).

## Abgleich nach Prüffläche

| Bereich der Vorlage | Vorhandener Beitrag | Was weiterhin nachgewiesen werden muss |
| --- | --- | --- |
| Angreifermodelle und Angriffsflächen | Bericht 04 behandelt externe Clients, Backend, lokale UIDs, Namespace-/Mandantengrenzen sowie Konfigurationsautorität; Inventar in Bericht 01 | Vollständige konkrete Listener-, Rechte-, Lifetime-, Sink- und Kontrollpunktinventur je Deployment/Profile |
| Parser-/Normalisierungsdifferenzen, Smuggling, WAF-Bypass | Source-Kontrollen für Headerduplikate, Sequenzen und repräsentationsbezogene Grenzen | Je Variante Wire-/Host-/Common-/Engine-/Backendvergleich; Status allein reicht nicht. H2/H3 und Kompression haben eigene Lücken |
| Inspect-then-mutate und Redirects | Apache-Redirect-Guards und profilbezogene Commit-/Writerpfade in 04/05 | Reale ErrorDocument-, Retry-, Cache-, Filter-/Middlewareketten und Datenidentität vor/nach Prüfung |
| Zustandsmaschinen, Memory Safety, Concurrency | Konkrete Sequenz-/TTL-/Single-use-/Offsetkontrollen; generische Cppcheck-Diagnosen in 03 | Transitionsequenzen, Callback/Cleanup/Cancel-Races, ASan/UBSan/LSan/Valgrind/Fuzzing und echte getaggte/native Laufkonfigurationen |
| DoS und Ressourcenmissbrauch | Inventar und Sourcekontrollen liefern Ansatzpunkte | Begrenzte Lastversuche, pro Ressource Owner/Limit/Abrechnung/Cleanup/Recovery und beobachtete Verstärkung |
| Datenoffenlegung und Logs | Privacy-/Evidenzgrenzen sind Bestandteil der Berichtsmethodik | Individuelle Laufdaten-/Fehler-/Audit-/Injectionproben ohne unzulässige sensitive Speicherung |
| Intervention und sichtbares Ergebnis | Bericht 05 trennt neun Nachweisschritte; konkrete Source-Grenzen bei allen Profilen | Rule-Match, Hostaktion, Clientbytes/-status/-reset, Backendkontakt, Cleanup und gesunder Folgerequest aus demselben Lauf |
| Konfiguration, Build und Supply Chain | Identitäten/Toolinventar in 01; Go-Advisory-Kandidaten und Shell-/Staticchecks in 03 | Injection-/Traversal-/Archive-/Cache-/ABI-/Provenienz-Zielprüfungen einzeln; erfolgreiche Kompilierung beweist diese nicht |
| Kandidaten und Cross-cutting | `P4-STOCK-EOS-001` in Bericht 05 inzwischen am isolierten Stock-Sidecar mit Clientbytes reproduziert; bekannte patched-Strict-Grenze getrennt | Vollständiger Stock-lighttpd-Hostpfad, konkrete Schutzgarantie, weitere Varianten und Severity; kein Vollständigkeitsnachweis aller Kandidaten |
| Fixes und Delivery | Auftragseingrenzung dokumentiert | Kein Fix-/Commit-/PR-Erfolg behauptet; diese Vorlagenaktionen sind aus diesem Berichtsauftrag nicht abgeleitet |

## Warum die unabhängigen Prüfungen keine pauschalen Zeilen schließen

Die zwölf direkten Go-Aufrufe (`test`, `vet`, `test -race` für vier Module) endeten mit Exit 0; `test` und `race` führten dabei **null Testfälle** aus. Das liefert Kompilierung, Vet und Race-Instrumentierungsbau, aber keinen ausgeführten Nebenläufigkeitsangriff. Der Ledger weist deshalb bei Memory-/Race-/Concurrency-Punkten ausdrücklich auf diese Grenze hin. Funktionale Framework-Go-Fälle benötigen ihre eigenen projizierten Selektoren und Resultate.

Cppcheck prüfte 105 C-Dateien und meldete 98 Diagnosen; der Lauf hatte keine vollständige Host-Compilation-Database. Staticcheck meldete 32 Diagnosen. ShellCheck meldete 56 Diagnosen in 29 Skripten, während alle 29 `bash -n`-Syntaxprüfungen bestanden. Diese Resultate stehen als statische Evidenz in Bericht 03 und schließen keine beliebige Buffer-, Injection-, Lifecycle- oder Runtimeanforderung der Vorlage. Die zwei module-only Go-Advisories sind Kandidaten ohne nachgewiesene Symbolerreichbarkeit.

## Besonders konkrete offene Einträge

`V0444` besitzt Source-Teilbelege für Commitbuchhaltung, aber noch keinen allgemeinen Clientcommit-Nachweis. `V0657` betrifft Apache Safe/Strict; ein gelesener Aktionszweig ersetzt den echten Transportabbruch nicht. `V1212` betrifft Peer Credentials; Common-Companion-SO_PEERCRED und ein nativer Traefik-Client ohne eigenen Peerbeleg dürfen nicht zusammen als globaler Erfolg gewertet werden. `V1309`–`V1311` und `V1408` betreffen lighttpd-Offsetgrenzen; die überprüfte C-Bedingung ersetzt keine Grenzwert-/Sequenzprobe.

Bei lighttpd Stock wurde inzwischen in zwei Sidecar-/Clientproben der ganze Content-Length-Body trotz nachfolgender Strict-Abortaktion empfangen; [Bericht 05](05-p4-und-befundkandidaten.md) enthält den Nachweis und seine Hostgrenze. Der vollständige Stock-lighttpd-Hostpfad und ein verletztes Schutzversprechen sind damit noch nicht belegt. Beim patched-Profil gibt der späte Strict-Branch explizit `PLUGIN_BODY_HOOK_CONTINUE` zurück. Beide Punkte bleiben separate Lücken; ein Abortereignis oder Precommit-Reject kann sie nicht gegenseitig schließen. Die konservativen Ledgerstatus bleiben `not_proven`, solange die breiteren Vorlagenziele nicht punktgenau erfüllt sind.

Am aktuellen Apache-Host wurde außerdem die alte Custom-MIME-Precommit-Fixture zweimal gegen das verifizierte Modul ausgeführt: Sie scheiterte bei tatsächlich sichtbarem HTTP 200 und 44/44 Originalbytes, weil sie vor EOS einen 403 erwartet. Der aktuelle Produktcode und die Reader-Dokumentation beschreiben jedoch genau die progressive Präfixfreigabe für alle MIME-Typen. [Bericht 05](05-p4-und-befundkandidaten.md) führt dies als konkreten Testvertragskonflikt, nicht als neuen MIME-Bypass. Eine getrennte aktuelle Strict-Hostfixture bestand mit beobachtetem Verbindungsabbruch; weitere Transport- und Bytegrenzen bleiben offen. Diese Einzelresultate schließen keine allgemeinen P4-/Smuggling-/Datenoffenlegungszeilen des Ledgers.

Ein gepinnter OWASP-CRS-v4.30.0-Checkout und seine echte Preamble wurden im Taskroot vorbereitet. Die versionierte SQLi-CRS-Fixture erhielt am Apache-Host HTTP 403 mit Regel 942270; eine task-eigene legitime Kontrollanfrage mit derselben Preamble erhielt HTTP 200. Das ist ein enges H1-Allow/Block-Paar für genau diesen Host und diese Regel, kein Nachweis für die gesamte fünf-Connector-CRS-/MRTS-Matrix oder alle Angriffsvarianten der Vorlage. Der Ledger bleibt bei breiteren CRS-Zielen konservativ.

Nach dem Revisionswechsel wurden außerdem alle 60 aktuellen NGINX-Auswahlpfade versucht, eine HAProxy-SPOP-Auswahl mit 161 Fällen und gezielten Nachprüfungen durchgeführt sowie alle 449 ergänzenden Connector-Testmodule des Frameworks dispositioniert. Die NGINX-Ergebnisse enthalten 57 reale Host-PASS, eine veraltete Safe-Assertion und zwei vorhostige Konfigurationsfehler; HAProxy trennt 110 effektiv erfolgreiche SPOP-Fälle, 51 ohne PASS und einen kanonisch validierten Zwei-Fall-H1-Basisbeleg von den weiterhin offenen P3/P4-/Profilzielen. Diese Ergebnisse erweitern die Evidenzbasis in [02](02-build-und-hostmatrix.md), [08](08-framework-eigene-tests.md) und [09](09-haproxy-host-e2e.md), erfüllen aber keinen der breiten 938 zielbezogenen Vorlagenpunkte vollständig. Die bestehenden zwölf `laufbelegt_teilweise`-Zeilen bleiben ein enger, revisionsgebundener Snapshot; zusätzliche aktuelle Teilbelege werden nicht als 975er-PASS-Quote ausgegeben.

Auch die aktuellen originalen Native-CRS-IDs für Envoy, gepatchtes lighttpd und Traefik bestanden je drei deklarierte H1-Fälle mit realen Allow-/SQLi-Clientstatuswerten. Ihre Kontrakte sind validiert, die Hostruntime-Attestierung steht jeweils ausdrücklich auf `UNATTESTED`; [06](06-framework-tests.md), [11](11-lighttpd-crs-host.md) und [12](12-traefik-crs-host.md) halten diese Schichtgrenze fest. Diese Fälle schließen weder P4-/H2/H3- noch die breiten CRS-/MRTS-Zeilen der Vorlage vollständig und ändern die konservative Ledger-Statuszahl deshalb nicht.

## Regeln für die spätere Laufreconciliation

Eine Zeile darf erst einen ausgeführten Zielnachweis erhalten, wenn ein konkretes Artefakt ihren Scope trägt: exakte Test-/Execution-ID, Parent-/Framework-/MRTS-Identität soweit relevant, Profil, Regeln/Konfiguration, Transport, Versuch, terminaler Exit und fachliches Ergebnis. Ein SetUp-Skip, fehlendes SDK, zu langer Socketpfad oder gescheiterte Admission ist ein eigener Prerequisiteversuch und keine Ausführung des Zielangriffs. Ein unveränderter Retry behält den früheren Versuch.

Falls ein Framework-Test mehrere Vorlagenpunkte tatsächlich prüft, muss seine Beobachtung jeden zugeordneten Punkt abdecken; ein ähnlicher Dateiname oder gemeinsame Themenwörter reichen nicht. Ohne diese Zuordnung bleibt `not_proven` bestehen. Eine technisch belegte `not_applicable`-Disposition braucht einen profilspezifischen Grund; fehlende Tools oder fehlende Runner sind kein solcher Grund.

Dieser Ledger ist der prüfbare Abgleich der derzeit belegten Berichte, keine abgeschlossene E2E-Testkampagne. Offene Einträge bleiben sichtbar und verhindern die Behauptung vollständiger Vorlagenabdeckung.

**Diese Analyse ist keine Produktionsfreigabe.**
