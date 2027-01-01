# Nativer NGINX-Build unter Ubuntu 26.04 x86-64

`scripts/build-nginx.sh` baut NGINX und die ausgewählten Zusatzkomponenten für
einen nativen Host. NPMplus dient als technische Vergleichsbasis für Module und
Patches. Seine Weboberfläche, Datenbank, Container-Einstiegsskripte und automatisch
erzeugten Proxy-Host-Konfigurationen werden damit nicht installiert.

Das Ziel ist ein nachvollziehbarer Build mit gehärteten eigenen Artefakten,
gezielter Modulauswahl und einer getrennt überprüfbaren Laufzeitkonfiguration.
Compilerflags allein stellen weder sichere TLS-Einstellungen noch eine aktive
WAF, korrekt erneuerte Zertifikate oder eine gehärtete Dienstkonfiguration her.

## Pfade und Konfiguration

Standardmäßig liegen die installierten Komponenten unter `/opt/nginx`:

| Bestandteil | Standardpfad |
| --- | --- |
| NGINX | `/opt/nginx/sbin/nginx` |
| NGINX-Konfiguration | `/opt/nginx/conf` |
| NGINX-Logs | `/opt/nginx/logs` |
| NGINX-PID | `/opt/nginx/run/nginx.pid` |
| NGINX-Temporärdateien | `/opt/nginx/temp` mit getrennten Unterverzeichnissen |
| Eigenes OpenSSL | `/opt/nginx/openssl` |
| Eigenes curl/libcurl für ModSecurity | `/opt/nginx/curl` |
| OpenSSL-Konfiguration | `/opt/nginx/openssl/ssl/openssl.cnf` |
| LuaJIT | `/opt/nginx/luajit` |
| ModSecurity | `/opt/nginx/modsecurity` |
| open-appsec-Buildartefakte | `/opt/nginx/openappsec` |
| Optionaler OTel Collector | `/opt/nginx/otelcol` |

`PREFIX`, `OPENSSL_PREFIX`, `LUAJIT_PREFIX`, `MODSECURITY_PREFIX` und `APPSEC_PREFIX`
sind konfigurierbar. Nicht ausdrücklich gesetzte Komponentenpfade werden aus
`PREFIX` abgeleitet. `WORKDIR` bezeichnet einen separaten, für den Buildbenutzer
beschreibbaren Arbeitsbereich; Standard ist `.build/nginx` im Repository.
`CI_DIR` liegt standardmäßig unter `WORKDIR/ci` und enthält Buildprotokolle und
Prüfergebnisse. Installierte
Programme, Bibliotheken, Provider und Konfigurationen bleiben root-eigen. Nur
notwendige Log-, Cache-, ACME- und Dienstzustandsverzeichnisse erhalten gezielte
Schreibrechte für ihren jeweiligen Laufzeitbenutzer. Der Standardworker ist
`NGINX_USER=www-data` mit `NGINX_GROUP=www-data`. Das Skript legt `run` und `logs`
root-eigen an; die Unterverzeichnisse in `temp` gehören dem Worker. Ein später
eingerichteter Dienst muss Logs und PID mit dem gewählten Master-/Worker-Modell
passend benutzen. ACME-Zustand separat anlegen. Keine globalen Bibliotheken
nach `/usr/lib` kopieren und nicht den gesamten Installationsbaum einem Worker
übereignen.

Die gemeinsame Konfiguration ist eine Datei mit erlaubten `KEY=value`-Einträgen.
Sie wird als Daten eingelesen, niemals als Shellskript ausgeführt. Keine
`export`-Anweisungen, Befehle, `$HOME`-Expansion oder `$(...)` verwenden. Pfade
vollständig angeben. Das Buildskript unterstützt `--config DATEI` sowie
`--interactive`; `--help` beschreibt die Schnittstelle. Dateieinträge überschreiben
gleichnamige geerbte Umgebungsvariablen; für in der Datei fehlende Werte können
Umgebungswerte weiterhin gelten. Danach kommen die Standardwerte zum Zug.
Interaktive Eingaben ändern die angezeigten Werte. Der Builddialog fragt die vier
Komponentenpfade einzeln ab und erhält ausdrücklich konfigurierte eigene Pfade.
Noch aus `PREFIX` abgeleitete Standardpfade folgen einer Änderung dieses Präfixes.
Eine Konfiguration mit
dem Build zusammen aufbewahren, damit spätere Updates dieselben Entscheidungen
verwenden können.

Zuerst die Beispieldatei kopieren und die gewünschten Werte bearbeiten:

```bash
cp examples/native-nginx.conf ./native-nginx.conf
```

Auf dem Ubuntu-Zielhost zunächst die benötigten Pakete einrichten, danach als
normaler Buildbenutzer den Gesamtbuild ausführen:

```bash
bash scripts/build-nginx.sh --config ./native-nginx.conf deps
bash scripts/build-nginx.sh --config ./native-nginx.conf all
```

Oder die Entscheidungen vor der Ausführung interaktiv eingeben:

```bash
bash scripts/build-nginx.sh --interactive all
```

Für eine feste Parallelität kann der Dialog mit einer Vorgabe gestartet werden:

~~~bash
bash scripts/build-nginx.sh --interactive --jobs 4 all
~~~

`--jobs N` hat Vorrang vor `JOBS` aus Konfiguration bzw. Umgebung und
überspringt die Job-Abfrage. Ohne Vorgabe verwendet der Build `nproc` nach
Anwendung des CPU-Limits. Im Dialog übernimmt Enter den angezeigten Wert. Bei
ungültigen Eingaben fragt der Dialog erneut.

Mit `--cpus N`, `CPU_LIMIT=N` in der Konfigurationsdatei oder der CPU-Abfrage
im Dialog beschränkst du den Build und seine Kindprozesse auf N der bereits
verfügbaren logischen CPUs. `--cpus N` hat Vorrang vor der Datei und überspringt
die CPU-Abfrage. `0` behält die vorhandene CPU-Zuweisung bei. Das Limit gilt
für diesen Aufruf. Eine ausdrücklich gewählte Jobzahl bleibt davon unabhängig.

~~~bash
bash scripts/build-nginx.sh --interactive --cpus 3 --jobs 3 all
~~~

Die Schritte sind `deps`, `clone`, `rust`, `luajit`, `openssl`, `curl`, `modsecurity`,
`patches`, `configure`, `build`, `install`, `lua`, `openappsec`, `verify` und
`manifest`; `all` führt den Build einschließlich Installation und Prüfung aus.
**`deps` ist kein Bestandteil von `all`** und muss bei noch fehlenden Paketen zuvor
ausgeführt werden. Dieselbe Konfigurationsdatei bei Einzelschritten jeweils erneut
übergeben. Das Skript startet oder lädt NGINX nicht automatisch neu und richtet
keinen externen WAF-Agenten ein.
Das Einrichten von Betriebssystempaketen und die Installation unter `/opt`
benötigen Administratorrechte. Die eigentlichen Compilerläufe gehören in den
unprivilegierten Arbeitsbereich. Bei den optionalen Go- und Python-Quellprofilen
installiert `deps` bei Bedarf das Bootstrap-Go und die CPython-Header.
Ohne gesetztes `TMPDIR` nutzt der Build `WORKDIR/tmp` (0700), damit
Compilerproben auch bei einem mit `noexec` eingebundenen `/tmp` laufen.
`GOTMPDIR` folgt dem Ordner, falls es nicht separat gesetzt wurde.
Die Installation setzt die benötigten Dateirechte ausdrücklich;
eine strengere `sudo`-Umask muss nicht geändert werden.
Das Manifest inventarisiert keine Worker-Temporärdaten, und der TLS-Test
verwendet eigene temporäre Verzeichnisse statt der Produktionspfade.

LDAP und NTLM sind getrennte Module. Das NGINX-LDAP-Modul ist standardmäßig
ausgeschaltet, weil die Ubuntu-LDAP/SASL-Bibliotheken ein zweites OpenSSL
in den NGINX-Prozess laden können. NTLM bleibt eingeschaltet.
PCRE2 10.50 ist der gebündelte NGINX-Quellstand; der PCRE2-Stand einer
separat gelinkten Bibliothek wird dadurch nicht automatisch geändert.
 Vor einem Update eine bestehende Installation
und ihre Konfiguration sichern und die neue Version zuerst separat abnehmen.

## Gewählte Funktionen

Ein im Build vorhandenes Modul wird erst durch seine Konfiguration aktiv. Die
folgende Auswahl beschreibt den vorgesehenen Standardumfang:

| Funktion | Auswahl | Nutzen und Betriebsgrenze |
| --- | --- | --- |
| HTTP/3 | `ENABLE_HTTP3=1` | QUIC für HTTP-Clients; benötigt einen passenden UDP-Listener und eine zu OpenSSL passende Konfiguration |
| Brotli | `ENABLE_BROTLI=1` | Kompression geeigneter HTTP-Antworten |
| Zstd | `ENABLE_ZSTD=1` | Weitere HTTP-Kompressionsoption; tatsächliche Clientunterstützung beachten |
| HTTP-Lua/LuaJIT | `ENABLE_HTTP_LUA=1` | Laufzeit für bewusst eingebundene Lua-Erweiterungen; kein automatisch eingerichteter CrowdSec-Bouncer |
| ModSecurity | `ENABLE_MODSECURITY=1` | Engine und NGINX-Anbindung; Regeln, Ausnahmen und Audit-Logging bleiben gesonderte Konfiguration |
| open-appsec | `ENABLE_OPENAPPSEC=1` | NGINX-Attachment und benötigte Buildartefakte; Agent, Policy und Betriebsmodus separat einrichten |
| GeoIP2 | `ENABLE_GEOIP2=1` | Auswertung einer separat gepflegten GeoIP-Datenbank; Geodaten ersetzen keine Authentifizierung |
| ACME | `ENABLE_ACME=1` | Zertifikatsautomatisierung mit dem gepinnten `nginx-acme`-Modul; Challenge und Zustand müssen konfiguriert sein |
| FIPS-Provider | `ENABLE_FIPS=1` | Eigener OpenSSL-Provider mit konfigurierten FIPS-Eigenschaften; siehe Grenzen unten |
| HTTP-Status | Im NGINX-Build | `stub_status` für lokale Basis-Metriken |
| `auth_request` | Im NGINX-Build | Authentifizierungsprüfung durch einen gesonderten HTTP-Dienst |
| HTTP/Stream-Real-IP | Im NGINX-Build | Verarbeitung von Clientadressinformationen ausschließlich aus vertrauenswürdigen Quellen |
| Stream | Im NGINX-Build | TCP-/UDP-Weiterleitung für geeignete Nicht-HTTP-Dienste |
| VTS | `ENABLE_VTS=0` | Optional für detailliertere HTTP-/Virtual-Host-Statistiken |
| STS | `ENABLE_STS=0` | Optional für Stream-Statistiken; Collector- und Exportermodul müssen zusammen passen |

Mail-Module, `ngx_waf` und das C++-Testmodul sind nicht Teil dieser Auswahl.
Auch das OTel-Tracingmodul wird für das gewählte Metriksetup nicht zusätzlich
gebaut. Eine Lockdatei kann weitere Repository-Einträge für andere Werkzeuge
enthalten; das allein bedeutet nicht, dass sie in diesen NGINX-Build gelangen.

VTS und STS werden für den unten beschriebenen `stub_status`-Receiver nicht
benötigt. Bei späterem Bedarf liefern ihre eigenen Statusendpunkte zusätzliche
Daten; dafür muss auch die Überwachung angepasst werden. Die Schnittstellen sind
in [VTS](https://github.com/vozlt/nginx-module-vts) und
[STS](https://github.com/vozlt/nginx-module-sts) dokumentiert.

## Was die Buildhärtung nachweist

Die einzelnen Buildsysteme müssen Compiler- und Linkeroptionen tatsächlich
übernehmen. NGINX, CMake-Projekte, Autotools, LuaJIT und Rust verwenden dafür
unterschiedliche Schnittstellen. Ein globales `CFLAGS` ist kein Nachweis, dass
alle beteiligten Komponenten mit diesen Flags entstanden sind.

Für selbst gebaute C-/C++-Teile sind insbesondere Stackschutz, Fortify bei
aktivierter Optimierung, Stack-Clash-Schutz sowie passende PIE/PIC- und Linkerflags
relevant. Die genauen angewandten Flags stehen im Skript und in den Buildprotokollen.
Bei der Artefaktprüfung zählen ELF-Eigenschaften wie RELRO, sofortige
Symbolauflösung und ein nicht ausführbarer Stack. Ein PIE-Hauptprogramm und eine
PIC-Bibliothek erfüllen verschiedene Rollen. Compileroptionen und ELF-Eigenschaften
sind getrennte Prüfebenen; Optimierungen können beispielsweise einen
Stack-Canary-Verweis aus einem sehr kleinen Artefakt entfernen.

Die Grenzen sind ebenfalls konkret: Ubuntu-Pakete wie Systembibliotheken werden
nicht nachträglich mit den eigenen Flags neu gebaut. Handgeschriebener Assembler
und zur Laufzeit erzeugter JIT-Code unterliegen nicht automatisch den gleichen
C-Compilerprüfungen. Fremde Binärpakete, der OpenTelemetry-Collector und externe
WAF-Agenten gehören zu eigenen Liefer- und Updateketten. Daher gibt es keine
belastbare Zusage „alle Komponenten überall identisch gehärtet“ allein aufgrund
eines einzigen Flagprofils. Grundlagen:
[GCC-Instrumentierungsoptionen](https://gcc.gnu.org/onlinedocs/gcc/Instrumentation-Options.html)
und [GNU-ld-Optionen](https://sourceware.org/binutils/docs/ld/Options.html).

Standard ist Clang mit `-O2`, generischem x86-64-Ziel, Stack-Protector,
Stack-Clash-Schutz, `_FORTIFY_SOURCE=3`, Formatprüfungen und RELRO/NOW/NX-Linkerflags.
`ENABLE_CET=1` fordert zusätzlich die geprüfte CET-Compileroption an;
`ENABLE_LTO=0` hält LTO zunächst ausgeschaltet. Die Unterstützung optionaler
Compileroptionen wird vor dem Einsatz geprüft. Das ist kein Nachweis vollständiger
CET-Abdeckung von Assembler, JIT-Code oder fremden Systembibliotheken.

Eine konkrete Ausnahme ist LuaJIT: Sein gepinntes
[`src/Makefile`](https://github.com/openresty/luajit2/blob/a9381a0912c2423a51fb1986d2d6f19ca9e8daed/src/Makefile)
setzt nach den äußeren Compilerflags sowohl `-U_FORTIFY_SOURCE` als auch
`-fno-stack-protector`. Beide Upstream-Vorgaben bleiben erhalten. Der
[OpenResty-Maintainer erklärt in Issue #91](https://github.com/openresty/luajit2/issues/91#issuecomment-617539959),
dass LuaJIT Stack-Protector nicht unterstützt; der aktuelle Pin deaktiviert ihn
weiterhin. Ein späteres `TARGET_CFLAGS` könnte dies technisch überschreiben,
belegt aber keine unterstützte Konfiguration. Für Fortify enthält derselbe
Thread einen älteren Nutzerbericht über erfolgreiche Debian-9/10-Tests mit
Fortify 2, keine Freigabe für dieses Ubuntu-26.04-/Clang-/Fortify-3-Profil.

Der [native CI-Lauf](https://github.com/Easton97-Jens/Easton97-Jens/actions/runs/43783504573)
bestätigt die Grenze: LuaJIT-Programm und
LuaJIT-Bibliothek haben keine Canary-/Fortify-Symbole. Die übrigen elf geprüften
ELF-Artefakte weisen beide Symbolmerkmale auf. Alle 13 Artefakte erfüllen die
geprüften RELRO-/NOW-/NX-Eigenschaften; die drei ausführbaren Programme,
einschließlich LuaJIT, sind PIE. Für LuaJIT werden Stack-Canaries und Fortify
deshalb ausdrücklich nicht als erfüllt ausgewiesen. Ein Flag im äußeren
Make-Aufruf reicht als Nachweis nicht aus.

Die Lockdatei fixiert konkrete Quellstände. Ein Pin sichert die Wiederholbarkeit
der Auswahl; Sicherheitsupdates erfordern trotzdem eine bewusste Aktualisierung,
Kompatibilitätsprüfung und erneute Abnahme. Ein erfolgreicher Download oder Build
belegt nicht die Fehlerfreiheit eines Drittmoduls.

Vor dem ersten Build unterscheidet die Prüfung echte ELF-/Archivdateien von
Textmanifesten. Einige gepinnte Quellen enthalten Binärdateien als Testeingaben,
etwa BoringSSLs Archivtests. Solche Dateien werden nur dann als unveränderte
Quelldaten anerkannt, wenn ihr Inhalt exakt dem Git-Blob in `HEAD` entspricht.
Ein geänderter oder lediglich neu gestagter Binärinhalt bleibt ein Abbruchgrund;
ein bestehendes Buildprofil verhindert zusätzlich die Wiederverwendung bei
geänderten Flags oder Buildvorgaben.

### OpenResty-Patches und vorhandene CVE-Korrekturen

`ENABLE_OPENRESTY_PATCHES=0` ist zunächst der Standard. Bei Aktivierung wird
ausschließlich das zur tatsächlichen NGINX-Version passende Verzeichnis aus dem
gepinnten OpenResty-Stand verwendet; fehlende oder nicht anwendbare ausgewählte
Patches beenden den Schritt. `ENABLE_TLS_DYN_SIZE=0` ist ebenfalls zunächst aus;
eine Aktivierung braucht den ausdrücklich angegebenen geprüften Dateinamen
`TLS_DYN_PATCH`.

Für den ursprünglichen Abgleich wurden alle **38 ausgewählten Patchnamen** als
echte Dateien im gepinnten
[OpenResty-Verzeichnis für NGINX 1.31.8](https://github.com/openresty/openresty/tree/1779c93a7eb5ab5b3c0fc45b9224107db9f3829e/patches/nginx/1.31.8)
gefunden. Das beweist ihre Existenz, noch nicht ihre gemeinsame Buildkompatibilität.
Der echte CI-Build zeigte anschließend, dass die alphabetische Anwendung
Abhängigkeiten zwischen Patches verletzt. Der neue Helper
[`scripts/order-nginx-patches.py`](../scripts/order-nginx-patches.py) liest deshalb
die Reihenfolge und Versionsbedingungen aus dem gepinnten OpenResty-Rezept
[`util/mirror-tarballs`](https://github.com/openresty/openresty/blob/1779c93a7eb5ab5b3c0fc45b9224107db9f3829e/util/mirror-tarballs).
Zusätzliche ausgewählte Patches erhalten ausschließlich ausdrücklich geprüfte
Einordnungen aus [`deps/nginx-patch-order.tsv`](../deps/nginx-patch-order.tsv):
`initialize_quic_transport_id_variable` kommt vor dem Rezept;
`resolver_hosts` folgt auf `resolver_conf_parsing` und erhält damit die geprüfte
Abfolge vor `safe_resolver_ipv6_option`. Fehlt für einen ausstehenden Patch eine
verifizierte Einordnung für diese Version, bricht der Schritt ab.

Der Sortierhelfer liest seine Eingabedateien nur innerhalb des Repositorys oder
der ausdrücklich gesetzten Verzeichnisse `WORKDIR` und `CI_DIR`. Diese Wurzeln
müssen absolute, kanonische Verzeichnisse sein. Pfade mit `..`, Ausbrüche über
Symlinks und Eingaben, die keine regulären Dateien sind, werden abgewiesen.
Das Buildskript exportiert die beiden Verzeichnisse bereits. Bei einem direkten
Aufruf des Helfers mit Dateien außerhalb des Repositorys muss `WORKDIR` oder
`CI_DIR` vorher auf das tatsächlich vorgesehene Verzeichnis gesetzt werden.

Der vollständige Abgleich hat außerdem alte Kontextzeilen in mehreren Dateien
dieses Versionsordners gefunden. Die eng begrenzten Anpassungen liegen sichtbar
unter `patches/nginx/1.31.8/`. Das Manifest
[`deps/nginx-patch-overrides.json`](../deps/nginx-patch-overrides.json) bindet sie
an beide Repository-Commits sowie an die SHA256-Prüfsummen des Originals und der
angepassten Datei. Eine Änderung eines dieser Werte verlangt eine erneute
Prüfung. Die hinzugefügten und entfernten Nutzcodezeilen bleiben gegenüber den
OpenResty-Patches unverändert; angepasst werden Kontext und Patchformat.

Die gepinnten Originaldateien bleiben erhalten. Arbeitskopien unter
`CI_DIR/normalized-patches` erhalten nötigenfalls ein fehlendes abschließendes
LF; `git apply --recount` zählt die tatsächlichen Hunkzeilen. Kontext- und
Whitespace-Abgleich bleiben strikt. Original und abweichende Arbeitskopie werden
mit ihren Prüfsummen protokolliert. Unpassender Kontext wird weiterhin abgelehnt.

Die Produktionsliste enthält nun **35 aktive Einträge**. Drei ursprüngliche
Einträge bleiben mit begründeter Deaktivierung dokumentiert:

| Patch | Grund für die Deaktivierung bei NGINX 1.31.8 |
| --- | --- |
| `hash_overflow` | Das OpenResty-Rezept sieht ihn nur für Versionen vor 1.7.7 vor; das betroffene Verhalten ist in 1.31.8 bereits auf anderem Quellstand korrigiert. |
| `setting_args_invalidates_uri` | Im Rezept nur für Versionen vor 1.7.1 vorgesehen; die Korrektur ist in 1.31.8 bereits anders umgesetzt. |
| `no_pool` | Eine gesonderte Option zur Fehlersuche bei Speicherproblemen in OpenRestys [`util/configure`](https://github.com/openresty/openresty/blob/1779c93a7eb5ab5b3c0fc45b9224107db9f3829e/util/configure); für den vorgesehenen Produktionsbuild bewusst deaktiviert. |

Auf dem frischen gepinnten NGINX-Quellstand werden damit **34 Patches angewendet**.
Der verbleibende aktive Eintrag `CVE-2026-9256` ist ein gesonderter Fall: Seine zwölf
Änderungen sind im verwendeten
[NGINX-Quellstand](https://github.com/nginx/nginx/tree/c2c44702c2fbc572e4cfb0a52331061d7fcaca16)
bereits enthalten. Ein isolierter Vorwärts-Dry-Run erkannte alle zwölf als schon
vorhanden; die reine Rückwärtsprüfung bestätigte diesen Befund.

Der CVE-Eintrag bleibt als nachvollziehbarer Prüfpunkt in der Liste. Der Build
meldet bei vorhandenen Änderungen `already-in-source` und lässt die Quellen
unverändert. Eine Rückwärtsprüfung ist nur eine Erkennungsmethode:
**Der Patch wird niemals rückwärts angewendet.** Das Protokoll
`CI_DIR/applied-patches.txt` enthält Status und SHA256 der geprüften Patchdateien;
`CI_DIR/patches-order.txt` hält die ermittelte Anwendungsreihenfolge und
`CI_DIR/nginx-source.patch` den tatsächlichen Quelldiff fest. Die Existenz
dieses bereits integrierten Fixes begründet keinen Sicherheitsgewinn durch
erneutes Patchen.

Nach einer bewusst geprüften Änderung der Patchauswahl synchronisiert
`python3 scripts/check-nginx-patches.py --write` die kanonische Liste
`deps/nginx-patches.conf`, ihre vorhandene Spiegelkopie `.deps/nginx-patches.conf`
und deren SHA256-Datei. Das Prüfsummenziel wird vor dem Schreiben auf unzulässige
Symlinks und Dateialiase geprüft. Die Darstellung der Liste und die aus dem
OpenResty-Rezept abgeleitete Ausführungsreihenfolge werden getrennt gepflegt.

### Welche weiteren Patches einschalten?

Der Name eines Patches ist kein Nachweis für einen zusätzlichen Sicherheitsgewinn.
Für den aktuellen Ubuntu-/Proxy-Aufbau gilt folgende Einordnung der deaktivierten
Einträge. Grundlage sind die Dateien des oben verlinkten, fest gepinnten
OpenResty-Verzeichnisses und dessen Anwendungsrezept.

| Eintrag | Entscheidung und Grund |
| --- | --- |
| `stream_proxy_protocol_v2` | Funktion nativ seit NGINX 1.31.4; auf unterstützten Backends mit `proxy_protocol v2;` einschalten. Für 1.31.8 existiert kein entsprechender OpenResty-Backport. |
| `always_enable_cc_feature_tests` | Auf Ubuntu nicht zusätzlich nötig: Der Patch erweitert den Compiler-Featuretest-Pfad auf Windows; der Linux-Pfad läuft bereits. |
| `no_Werror` | Deaktiviert lassen. Er entfernt den generellen Abbruch bei Compilerwarnungen und behebt damit keine Ursache eines Typ- oder API-Konflikts. |
| `no_pool` | Debugoption, kein Produktions-Härtungsprofil. |
| `hash_overflow`, `setting_args_invalidates_uri` | Historische Backports; die oben dokumentierten Versionsgrenzen sind überschritten. |
| `privileged_agent_process` und seine beiden Erweiterungen | Nur für eine Anwendung, die OpenRestys gesonderten privilegierten Lua-Prozess ausdrücklich benötigt. Dieser läuft mit den Rechten des Master-Prozesses; die bisher geplante HTTP-Lua-/CrowdSec- und externe open-appsec-Einbindung verlangt diese Zusatzfunktion nicht. |
| `builtin_error_page_footer` | Ändert die Produktaufschrift der eingebauten Fehlerseite von nginx zu openresty; keine Sicherheitskorrektur. |
| `no_error_pages` | Fügt eine Direktive zum Abschalten geerbter Fehlerseiten-Zuordnungen hinzu; nur bei entsprechendem konkretem Konfigurationsbedarf nötig. |

Die vorhandenen TLS-/QUIC-Yield-Patches unterstützen asynchrone Lua-TLS-Callbacks;
die Stream-Balancer-Erweiterungen sind ebenfalls Funktionen, keine pauschalen
Sicherheitsupdates für jeden TCP-Proxy. Resolver-, Session-Cleanup- und
Dateideskriptor-Anpassungen bleiben in der geprüften Auswahl erhalten. Ein
einfacher HTTP-/Stream-Proxy benötigt daher nicht automatisch sämtliche
OpenResty-Erweiterungen; das Buildprofil bleibt ausdrücklich wählbar.

Für CVEs ist zusätzlich die
[offizielle NGINX-Advisoryliste](https://nginx.org/en/security_advisories.html)
maßgeblich. Der geprüfte Pin 1.31.8 liegt beispielsweise bereits oberhalb der dort
genannten Fixstände 1.31.7 für HTTP/3-Body-Injection, TLS-Session-Ticket-Forgery und
die AIO-Use-after-free-Korrektur. Alte Backports hierfür erneut anzuwenden ersetzt
keine Prüfung des tatsächlich verwendeten Quellstands.

### Dynamische TLS-Record-Größen (optional)

`ngx_http_tls_dyn_size` bleibt in der Lockdatei und im Buildskript enthalten.
Es liefert Patches für den NGINX-Quellcode, kein nachladbares NGINX-Modul.
Der Standard ist `ENABLE_TLS_DYN_SIZE=0`; die bisherigen vollständigen CI-Builds
verwenden diese deaktivierte Einstellung.

Für den gepinnten NGINX 1.31.11 verwendet das Skript standardmäßig die Datei
[nginx__dynamic_tls_records_1.31.11+.patch](https://github.com/nginx-modules/ngx_http_tls_dyn_size/blob/4665761d6c8c3f5ae9cc3650c08aa91aa95554e3/nginx__dynamic_tls_records_1.31.11%2B.patch).
Die ältere Datei für 1.29.2+ passt nicht auf 1.31.11. Für einen abweichenden
NGINX-Pin muss ein kompatibler Dateiname ausdrücklich als TLS_DYN_PATCH
gewählt werden. Die Patchprüfung bleibt verbindlich; bei aktivierter Option
prüft die temporäre NGINX-Konfiguration auch die Direktive ssl_dyn_rec_enable.

Die Auswahl für einen gesondert abzunehmenden Build lautet:

~~~ini
ENABLE_TLS_DYN_SIZE=1
TLS_DYN_PATCH=nginx__dynamic_tls_records_1.31.11+.patch
~~~

Die dynamischen TLS-Records werden nach einem erfolgreichen Build zusätzlich
in einem passenden `http`- oder HTTP-`server`-Block mit
`ssl_dyn_rec_enable on;` aktiviert. Der Patch beginnt mit kleinen TLS-Records,
vergrößert sie bei längerem Datentransfer und setzt sie nach Leerlauf zurück.
Dies ist eine Optimierung für HTTPS über TCP, keine zusätzliche Verschlüsselung
und keine QUIC-Record-Optimierung. Ob sie bei den tatsächlichen Verbindungen
hilft, muss gemessen werden. Quelle:
[Upstream-Beschreibung und Direktiven](https://github.com/nginx-modules/ngx_http_tls_dyn_size/blob/afb50796c16a2a8cdebfdd86ebb8806b05db3a35/README.md).

Die Datei enthält außerdem eine gesonderte Änderung:
`NGX_SSL_MAX_SESSION_SIZE` wird von 8192 auf 16384 erhöht. Diese Änderung stammt
ebenfalls aus dem unveränderten Upstream-Patch. Es wurde keine angepasste
TLS-Dyn-Patchdatei unter `patches/nginx/1.31.8/` abgelegt; die dortigen 15 Dateien
sind ausschließlich die zuvor beschriebenen OpenResty-Kontextanpassungen.

### Nachweise aufbewahren

Während des Builds erscheinen Beginn, Abschluss und Laufzeit jedes Schritts
direkt im Terminal. Bei einem Fehler nennt die Meldung den betroffenen Schritt,
Exitcode, die Skriptzeile und den Protokollpfad. Die tatsächlich ausgewählten
Compiler- und Linkerflags werden ausgegeben; die Compilerläufe bleiben durch
`tee` live sichtbar und werden gleichzeitig in den Komponentenprotokollen gesichert.

`CI_DIR/hardening-flags.txt`, die komponentenbezogenen Buildprotokolle,
`build-manifest.txt`, `installed-packages.txt` und `artifact-sha256.txt` dokumentieren
Compiler, Quellen, Systempakete und erzeugte Artefakte. `verify` schreibt unter
`CI_DIR/verification` unter anderem `elf.tsv`, `dependencies.log`, Provider- und
FIPS-Operationsprotokolle sowie den temporären NGINX-TLS-Konfigurationstest.
Fehlende Canary-/Fortify-Symbole werden getrennt von den harten ELF-Eigenschaften
erfasst; daraus allein lässt sich die Abdeckung einzelner Funktionen nicht ablesen.
Der Verifier öffnet keinen Listener und ersetzt somit keinen TLS-Handshaketest
gegen den später tatsächlich gestarteten Dienst.

Daneben existiert `scripts/test-nginx-runtime.sh` als separater CI-Smoke-Test.
Er startet vorübergehend eine isolierte NGINX-Instanz auf Loopback und prüft HTTP,
`stub_status`, echte TLS-1.2-/TLS-1.3-Verbindungen sowie bei aktivierter Auswahl
Lua/JSON und die Ladefähigkeit des open-appsec-Moduls. Die Moduleinbindung ist
dabei ein ABI-/Ladetest, keine Prüfung eines aktiven WAF-Agenten. Der Test stoppt
seine eigene Instanz wieder und schreibt `CI_DIR/runtime-summary.txt` sowie
Einzelprotokolle. Er gehört nicht zum `all`-Schritt und verändert keine
Produktionskonfiguration. Er prüft auch keinen HTTP/3-Handshake.
Bei aktiviertem ModSecurity prüft er zusätzlich das private curl gegen denselben
TLS-Endpunkt: TLS 1.2 und TLS 1.3 müssen mit der passenden CA funktionieren;
eine fremde CA muss den konkreten Zertifikatsfehler 60 auslösen. Die Ergebnisse
stehen in `CI_DIR/private-curl-runtime-summary.txt` und den Einzelprotokollen.

`scripts/test-nginx-proxy-protocol.py` prüft zusätzlich die native TCP-Ausgabe
von PROXY Protocol v2 gegen einen eigenen Loopback-Testempfänger: binärer Kopf,
ursprüngliche Client-Adresse und Ports sowie unveränderte Nutzdaten in beide
Richtungen. Auch dieser Test startet ausschließlich seine eigene temporäre
NGINX-Instanz und benötigt keinen externen Dienst. Er weist keine Unterstützung
eines konkreten RustDesk- oder Gameserver-Backends nach.

## OpenSSL und FIPS: drei getrennte Aussagen

1. **Provider vorhanden und geladen:** Der passende FIPS-Provider wird gebaut,
   installiert und durch die private OpenSSL-Konfiguration aktiviert.
2. **Operation innerhalb der vorgesehenen Grenzen:** Die tatsächlich verwendete
   API, der Algorithmus und seine Parameter müssen die Anforderungen erfüllen.
3. **Offiziell validiertes Modul in passender Betriebsumgebung:** Dafür sind eine
   konkrete Validierung und deren Security Policy erforderlich.

Dieser Build erbringt keinen Nachweis einer CMVP-Validierung des eigenen
OpenSSL-4.1-Artefakts oder des gesamten NGINX-Stacks. Die Formulierung
„FIPS-Provider aktiviert“ ist wesentlich enger als „komplettes System
FIPS-validiert“. Auch ein erfolgreicher Provider-Selbsttest oder ein
FIPS-Statusmodul beweist keine genehmigte Kryptografie in jeder Erweiterung.
OpenSSL erläutert Provider-Auswahl, `fips=yes`, APIs und Operationsindikatoren in
der [FIPS-Moduldokumentation](https://docs.openssl.org/4.1/man7/fips_module/).

Das private OpenSSL verwendet sein eingebautes `OPENSSLDIR` unter
`/opt/nginx/openssl/ssl`. Globale `OPENSSL_CONF`- oder `OPENSSL_MODULES`-Werte für
den ganzen Host sind hier keine geeignete Lösung: Betriebssystembibliotheken
oder andere Programme können eine andere OpenSSL-ABI und eigene Kryptokonfiguration
benutzen. ModSecurity verwendet deshalb eine eigene libcurl unter `PREFIX/curl`,
gebaut aus dem in `.deps/deps.lock` festgelegten offiziellen curl-Commit
`3163ec065643ba20709f190111f42c3e1fe95273` (offizieller Release-Tag `curl-8_23_0`).
Dieser unveränderte Git-Quellstand meldet beim Build **`8.23.0-DEV`**:
[curlver.h](https://github.com/curl/curl/blob/3163ec065643ba20709f190111f42c3e1fe95273/include/curl/curlver.h)
enthält genau diese Zeichenfolge; erst die Upstream-Erstellung der Release-Archive
setzt sie über
[scripts/maketgz](https://github.com/curl/curl/blob/3163ec065643ba20709f190111f42c3e1fe95273/scripts/maketgz)
auf die Archivversion. Der Build ändert oder verdeckt diese Kennzeichnung nicht.
Die bisherige Kette
NGINX → ModSecurity → System-libcurl lud zusätzlich OpenSSL 3. Der neue
`curl`-Buildschritt liegt zwischen `openssl` und `modsecurity`; explizite
Bibliothekspfade, private pkg-config-Metadaten und RUNPATH binden libcurl an
dieselbe private OpenSSL-Installation. Die
[CMake-Optionen dieses curl-Stands](https://github.com/curl/curl/blob/3163ec065643ba20709f190111f42c3e1fe95273/docs/INSTALL-CMAKE.md)
schalten LDAP, SSH, GSSAPI und GSASL ab, damit diese optionalen System-Backends
keine zweite Kryptobibliothek einbringen. HTTP(S), HTTP/2, IDN, Public-Suffix-
Prüfungen und gzip/Brotli/Zstd bleiben verfügbar. Diese Änderung betrifft nur
das private curl für ModSecurity; das curl des Betriebssystems bleibt bestehen.

Der Verifier kontrolliert alle durch `ldd` aufgelösten OpenSSL-Abhängigkeiten
jedes ausgewählten Artefakts. Jede fremde `libssl` oder `libcrypto` ist ein
Fehler – auch eine allein geladene alte ABI oder dieselbe ABI aus einem anderen
Pfad. Zusätzlich muss ModSecurity direkt die private libcurl laden. Der
gezielte Aufruf `verify-nginx-build.sh --dependencies-only ARTEFAKT` prüft diese
Abhängigkeitsgrenze ohne Listener oder FIPS-Operationstest. Bereits nach der
curl-Installation läuft diese Prüfung; der abschließende `verify`-Schritt prüft
den gesamten ausgewählten Artefaktsatz erneut.

Ein einheitlicher OpenSSL-Ladepfad ist noch keine CMVP-Validierung und kein
Nachweis, dass jede Erweiterung ausschließlich genehmigte Provider-Operationen
verwendet. Auf Updates müssen eigene und systemverwaltete Abhängigkeiten
getrennt geprüft werden; die vorhandenen ACME-/QUIC-Grenzen gelten weiterhin.

**Konkrete ACME-Grenze:** Der gepinnte `nginx-acme`-Stand
`0e2edfb58fca6fa383510e8e274ac46008ef8dcd` verwendet unter anderem
`EcKey::generate`, `Rsa::generate` und `openssl::sha::sha256`. Diese Aufrufe sind
in [`src/conf/pkey.rs`](https://github.com/nginx/nginx-acme/blob/0e2edfb58fca6fa383510e8e274ac46008ef8dcd/src/conf/pkey.rs)
und [`src/jws.rs`](https://github.com/nginx/nginx-acme/blob/0e2edfb58fca6fa383510e8e274ac46008ef8dcd/src/jws.rs)
sichtbar. Eine Verknüpfung mit dem privaten OpenSSL beweist deshalb keine
durchgängige Provider-Nutzung dieser ACME-Kryptografie. OpenSSL fordert für
diesen Zweck geeignete High-Level-APIs statt älterer Low-Level-Kryptografie.
Eine strenge Validierungsaussage würde eine gesonderte Prüfung und gegebenenfalls
eine Änderung dieses Codepfads voraussetzen.

**Konkrete QUIC-Grenze:** NGINX führt QUIC-Paketkryptografie außerhalb der
gewöhnlichen TLS-Record-Schicht aus. Ein erfolgreicher HTTP/3-Verbindungsaufbau
und ein geladener FIPS-Provider reichen daher nicht als Nachweis für jede
Paketoperation. Besonders zu prüfen sind die konkreten AES-GCM-Aufrufe und ihre
IV-Erzeugung: OpenSSL beschreibt extern gelieferte IVs bei AES-GCM-Verschlüsselung
als nicht genehmigte Operation, erkennbar am Operationsindikator.
Quelle: [OpenSSL AES-Parameter](https://docs.openssl.org/4.1/man7/EVP_CIPHER-AES/).
HTTP/3 bleibt eine bewusst aktivierbare Funktion mit eigener Abnahme; es erhält
hier kein pauschales FIPS-Prädikat.

## Sicheren Datenverkehr zur Laufzeit einrichten

Für öffentliche HTTPS-Dienste müssen Zertifikatskette, Name, Erneuerung,
Protokollversionen, Schlüssel und tatsächlich ausgehandelte Parameter geprüft
werden. HTTP/3 verwendet UDP; HTTP/1.1 und HTTP/2 über TLS verwenden TCP. Ein
kompiliertes HTTP/3-Modul öffnet nicht selbst einen Port und erzeugt keine
`Alt-Svc`-Konfiguration. Die
[NGINX-HTTP/3-Dokumentation](https://nginx.org/en/docs/http/ngx_http_v3_module.html)
beschreibt Listener und Abhängigkeiten.

TLS am äußeren NGINX verschlüsselt nicht automatisch die Verbindung zum Backend.
Für ein entferntes HTTPS-Backend gehören mindestens `proxy_ssl_verify on`, eine
passende Vertrauenskette, der erwartete Zertifikatsname und gegebenenfalls SNI zur
Konfiguration. Der Name muss zum tatsächlichen Backend passen. NGINX prüft
Upstream-Zertifikate mit der Standardkonfiguration nicht automatisch.
Quelle: [`proxy_ssl_verify` und verwandte Direktiven](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_ssl_verify).

Vertraue `X-Forwarded-For`, `X-Real-IP` oder PROXY-Protokoll nur von explizit
festgelegten vorgeschalteten Proxys. Bei direkter Internetanbindung kann NGINX
weitergeleitete Header aus seiner eigenen bekannten Clientadresse neu setzen.
Eine pauschale Vertrauensregel für das gesamte Internet würde eine
Clientadressfälschung ermöglichen. Bei TCP/UDP sind PROXY-Protokoll und
Adressweitergabe gesonderte Funktionen; ein Gameserver muss dieses Protokoll
verstehen, bevor es eingeschaltet wird. Quellen:
[HTTP Real-IP](https://nginx.org/en/docs/http/ngx_http_realip_module.html) und
[Stream Real-IP](https://nginx.org/en/docs/stream/ngx_stream_realip_module.html).

NGINX-Worker sollten einen eigenen unprivilegierten Benutzer verwenden. Die
systemd-Härtung muss zum tatsächlichen Modulbetrieb passen: LuaJIT und ein
aktivierter PCRE-JIT brauchen zur Laufzeit ausführbaren generierten Code.
`MemoryDenyWriteExecute=yes` darf daher nicht blind aus einer anderen Unit
übernommen werden. Schreibrechte für ACME-Zustand, temporäre Dateien und Logs
gezielt festlegen. Quelle:
[`MemoryDenyWriteExecute` in systemd.exec](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html).

## ModSecurity, CrowdSec und open-appsec

CRS kann optional aus dem in `deps.conf` und `.deps/deps.lock` gepinnten
Quellcommit (CRS 4.32.0) installiert werden:

~~~bash
bash scripts/build-nginx.sh --config ./native-nginx.conf --install-crs all
# Nur nachträglich Regeln und Grundkonfiguration installieren, ohne Neukompilierung:
bash scripts/build-nginx.sh --config ./native-nginx.conf crs
~~~

Alternativ `INSTALL_CRS=1` in der nativen Konfigurationsdatei setzen oder im
interaktiven Build auswählen (Standard: aus). Auch beim separaten `install`-Schritt
steht `--install-crs` zur Verfügung. Die Installation legt unter
`PREFIX/crs` die Regeln, Plugins und `crs-setup.conf` an. Die Grundkonfiguration
und `unicode.mapping` stammen aus dem exakt gepinnten ModSecurity-Quellcommit.
Unter `PREFIX/conf/modsec_includes.conf` werden die Dateien in der richtigen
Reihenfolge eingebunden. Bestehende eigene Konfigurationen und CRS-Verzeichnisse
werden nicht überschrieben; ein CRS-Update ist ein eigener, zu prüfender Vorgang.

Erst nach Prüfung der Einstellungen in der eigenen NGINX-Konfiguration
(standardmäßiger Präfix):

~~~nginx
modsecurity on;
modsecurity_rules_file /opt/nginx/conf/modsec_includes.conf;
~~~

Die Installation ändert `nginx.conf` nicht und startet oder lädt den Dienst nicht
neu. Prüfe mit `sudo /opt/nginx/sbin/nginx -t`.

ModSecurity braucht neben Engine und NGINX-Connector eine passende Konfiguration
und Regeln, häufig das OWASP Core Rule Set. `SecRuleEngine DetectionOnly` protokolliert
Treffer, ohne die üblichen blockierenden Regelaktionen anzuwenden. Ein bewusst
aktivierter Blocking-Betrieb verlangt getestete Regeln und Ausnahmen, insbesondere
für Webhooks, Uploads und WebSockets. Die vorhandene separate ModSecurity- und
CrowdSec-Einrichtung wird durch den Build nicht ersetzt. Quellen:
[ModSecurity-Referenz](https://github.com/owasp-modsecurity/ModSecurity/wiki/Reference-Manual-%28v3.x%29#secruleengine)
und [CRS-Installation](https://coreruleset.org/docs/1-getting-started/1-1-crs-installation/).

### CrowdSec NGINX-Lua-Bouncer (optional)

Der native Build verwendet die eigene LuaJIT- und NGINX-Lua-Installation.
`lua-resty-openssl` (1.10.0) wird aus dem Lock nach `PREFIX/lualib` installiert.
Der Laufzeittest prüft die private OpenSSL-Version, SHA-256 und das Einlesen eines temporären Schlüssels.
Die Upstream-Dateien bleiben unverändert; dies ist keine mTLS- oder FIPS-Zertifizierung. Deshalb
nicht das distributionsgebundene NGINX-Bouncer-Paket oder dessen Installationsskript
für `/etc/nginx` ausführen. Stattdessen:

~~~bash
bash scripts/build-nginx.sh --config ./native-nginx.conf --install-crowdsec all
# Auf einem bereits installierten Build mit Lua-Modulen:
bash scripts/build-nginx.sh --config ./native-nginx.conf crowdsec
~~~

`INSTALL_CROWDSEC=1` in der nativen Konfiguration oder die interaktive Auswahl ist
gleichwertig. Standard: aus. Der Schritt installiert den gepinnten
[NGINX-Bouncer v1.2.6](https://github.com/crowdsecurity/cs-nginx-bouncer/releases/tag/v1.2.6)
und die gepinnte Lua-Bibliothek v1.0.19 mit den von Upstream vendorten
Lua-Abhängigkeiten nach `PREFIX/crowdsec`, getrennt von den vorhandenen Lua-Modulen.
Er installiert keine CrowdSec-Engine, erzeugt keinen Schlüssel und überschreibt
keine vorhandene Bouncer-Konfiguration. Der Benutzer entscheidet über IP-Sperren,
AppSec und CAPTCHA separat; der Beispielmodus ist deaktiviert, nur IP-Bans sind
vorselektiert. mTLS, CAPTCHA und AppSec sind nicht Teil dieser Abnahme.

Zur Aktivierung für den Standardpräfix:

1. CrowdSec Security Engine / Local API muss erreichbar sein. Auf dem LAPI-Host
   einen eigenen Schlüssel erzeugen: `sudo cscli bouncers add nginx-proxy -o raw`.
   Den Schlüssel nicht in Git, Shell-Historie oder Chat kopieren.
2. `sudo install -m 0600 /opt/nginx/conf/crowdsec/bouncer.conf.example /opt/nginx/conf/crowdsec/bouncer.conf`
   **nur** wenn die Zieldatei noch nicht existiert. Mit
   `sudoedit /opt/nginx/conf/crowdsec/bouncer.conf` die tatsächliche LAPI-Adresse,
   `API_KEY` und nach bewusster Freigabe `ENABLED=true` setzen. Bei einer entfernten
   LAPI TLS mit Zertifikatsprüfung verwenden; keine unverschlüsselte Übertragung
   des API-Schlüssels.
3. Im `http`-Block der eigenen NGINX-Konfiguration einmalig einfügen:

~~~nginx
include /opt/nginx/conf/crowdsec/crowdsec-nginx.conf;
~~~

Vorhandene `lua_package_path`-, `init_by_lua_block`- und
`access_by_lua_block`-Direktiven mit dem Snippet zusammenführen statt doppelt
anzulegen. Proxy-Weiterleitungen müssen die tatsächliche Client-IP ausschließlich
von ausdrücklich vertrauenswürdigen Proxies übernehmen.
4. `sudo /opt/nginx/sbin/nginx -t` ausführen. Erst danach kontrolliert starten
   oder neu laden. Die LAPI-Anbindung, ein zulässiger Request und eine lokale
   Testentscheidung müssen auf dem Zielserver separat geprüft werden.

Wenn CrowdSec auch NGINX-Protokolle auswerten soll, die NGINX-Collection auf
dem Engine-Host installieren und dessen Acquisition für die tatsächlich
konfigurierte Access-Log-Datei einrichten. Kein automatischer Eingriff in
die Engine. Siehe [offizielle Anleitung](https://docs.crowdsec.net/docs/bouncers/nginx/).
 Das
open-appsec-NGINX-Attachment kommuniziert wiederum mit dem separat betriebenen
open-appsec-Agenten; seine Anwesenheit allein bedeutet noch keinen aktiven Schutz.
Agentverbindung, Policy, Erkennungs-/Blockiermodus und Ausfallverhalten müssen
praktisch überprüft werden. Quelle:
[open-appsec für vorhandenes NGINX](https://docs.openappsec.io/getting-started/start-with-linux/install-open-appsec-for-linux).

HTTP-WAF-Regeln schützen keine beliebigen proprietären TCP-/UDP-Spielprotokolle.
Diese benötigen ihre eigenen Protokoll-, Server-, Firewall- und gegebenenfalls
DDoS-Schutzmaßnahmen.

## Dienste hinter NGINX

### WebSockets und n8n

WebSocket-Upgrades müssen vom HTTP-Proxy weitergereicht werden. Ein übliches
Muster ist eine `map` für den `Connection`-Header sowie passende `Upgrade`- und
`Connection`-Header in der Proxy-Location. Für lange ruhende Verbindungen die
Anwendungs-Pings und `proxy_read_timeout` passend wählen; unbegrenzt offene
Verbindungen sind kein allgemeiner Standard. Quelle:
[NGINX-WebSocket-Proxy](https://nginx.org/en/docs/http/websocket.html).

n8n erhält seine tatsächlich öffentliche HTTPS-Adresse, eine eigene Subdomain
und die richtige Anzahl vertrauenswürdiger HTTP-Proxy-Hops. Für genau einen
vorgeschalteten NGINX ist `N8N_PROXY_HOPS=1` passend; ein weiterer HTTP-Proxy oder
CDN davor verändert diese Zahl, gewöhnliches Router-NAT nicht.
`N8N_EDITOR_BASE_URL` beschreibt die Editor-Adresse. Aktuelle n8n-Versionen ab
2.30.0 unterstützen `N8N_WEBHOOK_URL`; das ältere `WEBHOOK_URL` ist seit 2.35.0
abgekündigt. Für ältere n8n-Versionen deren Dokumentation und vorhandene Variable
beachten. Quellen:
[Webhook-URLs hinter Reverse Proxy](https://docs.n8n.io/deploy/host-n8n/configure-n8n/basic-configuration/configuration-examples/configure-webhook-urls-with-reverse-proxy.md)
und [n8n-Deployment-Variablen](https://docs.n8n.io/deploy/host-n8n/configure-n8n/basic-configuration/use-environment-variables/deployment.md).

Die Clientadresse und `X-Forwarded-Host`/`X-Forwarded-Proto` am letzten
vertrauenswürdigen Proxy korrekt setzen. Editor-Authentifizierung und öffentlich
erreichbare, von externen Diensten aufgerufene Webhooks brauchen passende getrennte
Regeln. Eine interaktive Anmeldung vor jeder Webhook-URL würde deren Aufruf durch
diese Dienste unterbrechen. WebSocket- und Webhook-Funktion nach WAF-Aktivierung
erneut prüfen.

### RustDesk und Gameserver

RustDesk verwendet für seinen nativen OSS-Betrieb gewöhnlich TCP 21115–21117
und UDP 21116. TCP 21118 und 21119 sind seine WebSocket-Endpunkte. TCP 21114 gehört
zur Pro-HTTP-API und ist keine pauschale zusätzliche OSS-Pflichtfreigabe. Die
konkreten Einstellungen der installierten Variante bleiben maßgeblich.
Quelle: [RustDesk-Self-Hosting](https://rustdesk.com/docs/en/self-host/).

Ein HTTPS-Reverse-Proxy auf Port 443 ersetzt die nativen TCP-/UDP-Verbindungen
nicht automatisch. RustDesk-WebSocket-Clients können passend eingerichtet werden;
dieser Weg hat andere Relay-/P2P-Eigenschaften. Die internen WebSocket-Ports nur
für NGINX erreichbar machen: Die RustDesk-Dokumentation weist ausdrücklich darauf
hin, dass diese Ports weitergereichte IP-Header vertrauen. NGINX muss die
Clientadresse selbst kontrolliert setzen. Quellen:
[RustDesk-OSS-Installation](https://rustdesk.com/docs/en/self-host/rustdesk-server-oss/install/)
und [RustDesk-WebSocket-FAQ](https://rustdesk.com/docs/en/self-host/rustdesk-server-pro/faq/).

Andere Gameserver über `stream` nur mit ihren tatsächlich benötigten TCP-/UDP-Ports
konfigurieren. Ohne Angabe des Spiels existiert keine sinnvolle allgemeine
Portliste. TCP-/UDP-Weiterleitung fügt dem Anwendungsprotokoll auch keine
automatische Verschlüsselung hinzu. Quelle:
[NGINX-Stream-Proxy](https://nginx.org/en/docs/stream/ngx_stream_proxy_module.html).

### PROXY Protocol v2 gezielt aktivieren

Der gepinnte NGINX 1.31.8 unterstützt ausgehendes PROXY v2 bereits nativ. Die
Direktive lautet `proxy_protocol v2;`; `proxy_protocol on;` sendet weiterhin v1,
und der Standard ist `off`. Diese Ausgangsfunktion besteht seit 1.31.4. Das
[konkrete Beispiel](../examples/nginx-stream-proxy-v2.conf) aktiviert sie nur in
einem einzelnen Stream-Server. Es ist für ein Backend gedacht, das zuerst einen
PROXY-v2-Kopf verarbeitet. RustDesk, Spiele und andere Dienste erhalten diese
Einstellung nur, wenn ihre jeweilige Serverimplementierung sie unterstützt.
Quelle: [Stream-Proxy-Direktive](https://nginx.org/en/docs/stream/ngx_stream_proxy_module.html#proxy_protocol).

Eingehend hat `listen ... proxy_protocol;` eine andere Aufgabe: Es erwartet auf
diesem Port von einem vorgeschalteten Proxy bereits einen PROXY-Kopf und erkennt
v1/v2 automatisch. Für normale direkte Clients diesen Listen-Zusatz weglassen.
Solche Empfangsports nur für den vertrauenswürdigen vorgeschalteten Proxy
freigeben; `set_real_ip_from` eng auf dessen Adressen beschränken. Die Direktive
regelt, wessen gemeldete Clientadresse übernommen wird; sie ist keine Firewall.
Quellen: [Stream-Core](https://nginx.org/en/docs/stream/ngx_stream_core_module.html#listen)
und [Stream-RealIP](https://nginx.org/en/docs/stream/ngx_stream_realip_module.html).

Bei eigener TLS-Terminierung erzeugt der native Writer zusätzlich TLS-Metadaten,
darunter SNI, ALPN, TLS-Version, Cipher und Angaben zu Clientzertifikaten. Bei
TLS-Passthrough fehlen diese aus einer eigenen TLS-Verbindung abgeleiteten Werte.
Beliebige empfangene TLVs werden nicht unverändert weitergereicht. Der aktuelle
[Core-Writer](https://github.com/nginx/nginx/blob/c2c44702c2fbc572e4cfb0a52331061d7fcaca16/src/core/ngx_proxy_protocol.c)
enthält außerdem die zu OpenSSL 4 passenden const-Typen für die X509-Abfragen;
der untersuchte alte 1.31.3-Patch ist hierfür nicht erforderlich.

#### Was der alte OpenResty-Patch tatsächlich ändert

Verglichen wurden der vollständige
[`stream_proxy_protocol_v2`-Patch für 1.31.3](https://github.com/openresty/openresty/blob/1779c93a7eb5ab5b3c0fc45b9224107db9f3829e/patches/nginx/1.31.3/nginx-1.31.3-stream_proxy_protocol_v2.patch)
und der oben verlinkte native Writer einschließlich seiner Stream-Aufrufstellen.
Die beiden Implementierungen sind nicht bytegleich:

| Bereich | Alter OpenResty-Patch | Gepinnter NGINX 1.31.8 |
| --- | --- | --- |
| Stream-Konfiguration | Fügt `off/on/v2`, größere Puffer und den IPv4-/IPv6-Writer hinzu | Nativ enthalten |
| TLS-Angaben | Schreibt TLS-Version, Cipher, Zertifikatsstatus, Client-CN und Signatur-/Schlüsselalgorithmus | Ebenfalls vorhanden, wenn NGINX selbst TLS terminiert |
| SNI und CRC32c | Im Patch ausdrücklich nicht implementiert | Im nativen Writer implementiert |
| ALPN | Innerhalb des SSL-TLV-Unterbereichs geschrieben | Eigenes TLV auf der oberen Ebene |
| Zertifikatsprüfung | Ohne Clientzertifikat bleibt `verify` durch Nullinitialisierung 0; `CERT_CONN` hängt von erfolgreicher Prüfung ab | Beginnt mit `verify=1`; unterscheidet aktuelles Zertifikat und wiederaufgenommene Sitzung |
| OCSP-Fehler | Verhindert `CERT_CONN`, ändert den Prüfstatus aber nicht | Setzt bei sonst gültiger Prüfung den Fehlerstatus auf `CERT_REVOKED` |
| Client-CN/X509 | Rohe ASN.1-Bytes und ältere nicht-const Zeigertypen | Konvertierung in UTF-8 und Behandlung der OpenSSL-4-const-API |
| NPN | Fallback, falls kein ALPN ausgehandelt wurde | Nur ALPN; kein NPN-Fallback |
| Mail-Aufruf | Ergänzt beim vorhandenen Mail-Writer-Aufruf den Versionsparameter `1` | Begründet keine Pflicht zum Bau des Mail-Moduls |

Die [PROXY-Spezifikation von HAProxy](https://github.com/haproxy/haproxy/blob/master/doc/proxy-protocol.txt)
beschreibt ALPN als eigenes TLV, den Client-CN in UTF-8 und `verify=0` für ein
vorgelegtes, erfolgreich geprüftes Zertifikat. Das spricht für die native
Umsetzung. Der NPN-Fallback ist ein tatsächlicher Legacy-Unterschied; der alte
Patch aktiviert NPN allerdings nicht selbst. Der gepinnte Stream-TLS-Code
registriert einen ALPN-Callback und keinen NPN-Advertise-Callback.

**Entscheidung:** Den alten Backport für diesen Pin deaktiviert lassen und
`proxy_protocol v2;` bei einem geeigneten Backend gezielt verwenden. Im
OpenResty-Verzeichnis für 1.31.8 gibt es diesen Patch nicht mehr. Für den
vorgesehenen TLS-1.2-/TLS-1.3-Aufbau ist kein Bedarf am alten NPN-Verhalten belegt.
Ein Backend, das von der alten TLV-Anordnung oder Zertifikatsdarstellung abhängt,
benötigt einen eigenen Kompatibilitätstest. Diese Entscheidung beruht auf dem
verglichenen Code und seinen Unterschieden.

PROXY v2 und seine CRC32c-Prüfsumme verschlüsseln oder authentifizieren keine
Metadaten. Auch bei `proxy_ssl on` sendet NGINX den PROXY-Kopf vor dem TLS-Handshake
zum Backend. Die Backend-Strecke muss deshalb bei entsprechendem Schutzbedarf
gesondert geschützt sein. Außerdem lehnt der gepinnte NGINX eingehend
`listen ... udp proxy_protocol` ausdrücklich ab; ausgehende UDP-Unterstützung
des Writers bedeutet keine beidseitige Unterstützung für jeden UDP-Dienst.
Belege: [Stream-Proxy-Sendepfad](https://github.com/nginx/nginx/blob/c2c44702c2fbc572e4cfb0a52331061d7fcaca16/src/stream/ngx_stream_proxy_module.c)
und [Stream-Core-Prüfung](https://github.com/nginx/nginx/blob/c2c44702c2fbc572e4cfb0a52331061d7fcaca16/src/stream/ngx_stream_core_module.c).

### DynDNS und ACME

DynDNS aktualisiert die Adressauflösung; die ACME-Challenge muss trotzdem
erreichbar und korrekt eingerichtet sein. Der hier gepinnte
[`nginx-acme`-Stand](https://github.com/nginx/nginx-acme/blob/0e2edfb58fca6fa383510e8e274ac46008ef8dcd/README.md)
unterstützt HTTP-01 und TLS-ALPN-01, aber keine DNS-01-Konfiguration. HTTP-01 nutzt
TCP 80, TLS-ALPN-01 TCP 443. Wildcards erfordern einen DNS-01-fähigen ACME-Weg.
Eine DynDNS-API zum Ändern von A/AAAA ist noch kein Nachweis, dass derselbe Anbieter
auch benötigte TXT-Einträge automatisiert verwalten kann. Quelle:
[Let's-Encrypt-Challenges](https://letsencrypt.org/docs/challenge-types/).

Für das Modul einen persistenten, nur passend berechtigten `state_path` festlegen;
sonst geht der Accountzustand bei einem Neustart verloren. DNS-A/AAAA-Einträge,
Firewall und Portweiterleitung müssen zur tatsächlichen Erreichbarkeit passen.
Ein falsch gesetzter AAAA-Eintrag kann die Zertifikatsvalidierung trotz
funktionierendem IPv4 verhindern. Quelle:
[Let's Encrypt und IPv6](https://letsencrypt.org/docs/ipv6-support/).
Zertifikatsablauf und echte Erneuerung überwachen; eine einmalige Ausstellung
beweist die spätere Erneuerbarkeit nicht.

## Monitoring über OTel, Prometheus, Grafana und Loki

Für die gewünschten NGINX-Basismetriken genügt `stub_status` plus der
NGINX-Receiver im OpenTelemetry Collector Contrib. **Das ist Metrikerfassung.**
Das NGINX-Modul `ngx_otel` wäre eine separate Entscheidung für verteilte Traces.
Die lokale Statusschnittstelle bleibt auf Loopback; der Collector sendet die
Werte verschlüsselt und mit gegenseitiger Zertifikatsprüfung zum Monitoring-PC.

Eine vollständige native Einrichtung mit interaktiver Eingabe oder Datei,
geprüftem Release-Download, beiden Collector-Rollen, systemd-Unit und Prometheus-Job
steht unter
[`examples/nginx-observability/README.de.md`](../examples/nginx-observability/README.de.md).
Grafana nutzt dort die vorhandene Prometheus-Datenquelle. InfluxDB2 braucht für
seine bisherigen Datenquellen kein zusätzliches NGINX-Modul. Logs können über
Grafana Alloy nach Loki gehen; bestehende CrowdSec-Logformate bleiben dabei
berücksichtigt.

## Abnahme auf dem Zielhost

Nach dem Build `verify` mit derselben Konfiguration ausführen, mit der gebaut wurde.
Danach die reale Dienstkonfiguration mit dem installierten `nginx -t` prüfen.
Zusätzlich gehören mindestens folgende Prüfungen zur Inbetriebnahme:

- Ausgehandelte TLS-Version, Zertifikatsname, vollständige Kette und Erneuerung
  auf den tatsächlich veröffentlichten Hostnamen prüfen.
- HTTP/3 über einen echten QUIC-Client sowie den TCP-Fallback prüfen, falls aktiviert.
- Bei HTTPS-Upstreams auch einen falschen Zertifikatsnamen beziehungsweise eine
  nicht vertrauenswürdige CA als negativen Test behandeln.
- n8n-Webhooks, Editor-WebSockets, RustDesk-Modus und die tatsächlich eingesetzten
  Gameserver getrennt testen.
- WAF-Treffer, gewünschten Blockiermodus, Ausnahmen und Verhalten bei fehlendem
  Agenten überprüfen.
- Die gesamte Metrikkette bis Grafana und die Aktualität der Quellmesswerte prüfen.

Quell- und Konfigurationsprüfungen dieses Repositorys ersetzen keinen vollständigen
Build auf Ubuntu 26.04 und keine Abnahme mit den eigenen Zertifikaten, DNS-Namen,
Agenten und Backends. Diese Trennung hält nachvollziehbar fest, welche Aussagen
bereits am Build und welche erst im tatsächlichen Betrieb überprüft werden können.


## Zentrale Compiler- und OpenSSL-Optionen

Die lesbare, deklarative Datei `.deps/build-flags.conf` ist die gemeinsame Quelle für `build-nginx.sh` und `build_test_unbound.sh`. Dort stehen `BUILD_CC_OPT`, `BUILD_LD_OPT`, die NGINX-Configure-Basisoptionen und zwei getrennte OpenSSL-Profile. Das vollständige Profil `OPENSSL_TEST_ENABLE_OPTIONS`/`OPENSSL_TEST_DISABLE_OPTIONS` wurde aus dem bisherigen Unbound-Testskript übertragen. Das NGINX-Profil `OPENSSL_NGINX_OPTIONS` wählt davon nur geeignete Optionen plus private Build-Einstellungen, darunter `no-ktls` für die bewusste FIPS-Abgrenzung. `enable-fips` wird ausschließlich über `ENABLE_FIPS` ergänzt. Damit werden experimentelle oder eventuell nicht unterstützte Testoptionen nicht ungeprüft auf den produktiven NGINX-Build übertragen.

Die Datei wird **nicht als Shellcode ausgeführt**: Der gemeinsame Leser erlaubt nur deklarierte Schlüssel und einfache Flag-Zeichen. Ungültige, fehlende oder doppelte Einstellungen führen zum Abbruch. OpenSSL selbst prüft beim `./Configure` die Unterstützung; ein unbekanntes Flag führt zu einem sichtbaren Fehler. Änderungen an der zentralen Flagdatei werden im NGINX-Buildprofil berücksichtigt und erzwingen einen frischen Build-Arbeitsbereich. Compiler- und Linkerflags bleiben im Terminal und in den Buildprotokollen sichtbar.


### Gemeinsame Flags für den Custom-Unbound-Build

`scripts/build-custom-unbound.sh` liest jetzt dieselbe deklarative `.deps/build-flags.conf` über `scripts/lib/build-flags.sh`. Die Compiler- und Linkerflags aus `BUILD_CC_OPT` beziehungsweise `BUILD_LD_OPT` werden in OpenSSL, AWS-LC, BoringSSL, optionale CMake-/Autotools-Abhängigkeiten und Unbound übernommen und in der Konsole protokolliert. `OPENSSL_UNBOUND_OPTIONS` enthält genau die zuvor im Custom-Unbound-Skript direkt angegebenen OpenSSL-Configure-Optionen, getrennt vom umfangreichen experimentellen `OPENSSL_TEST_*`-Profil und vom privaten NGINX-OpenSSL-FIPS-Profil. Nicht unterstützte Optionen brechen beim Configure-Schritt sichtbar ab; FIPS-Validierung ist damit nicht belegt. Die TLS-Provider-Auswahl bleibt unverändert, und der bestehende Linkage-Verifier kontrolliert weiterhin die tatsächlich benutzte TLS-Bibliothek.


### Lesbare Flagblöcke und Unbound-Buildvoraussetzungen

In `.deps/build-flags.conf` stehen die Optionen nun **jeweils untereinander**: Die Schlüsselzeile ist `BUILD_CC_OPT=`, darunter folgt pro eingerückter Zeile genau ein Flag. Der gemeinsame Parser liest die Blöcke ohne `source`/`eval`, lehnt nicht deklarierte Schlüssel und ausführbare Eingaben ab und akzeptiert weiterhin bisherige einzeilige Einstellungen. Die Reihenfolge der Flags bleibt erhalten. Der deklarierte Linker `-fuse-ld=lld` benötigt das Paket `lld`; die Custom-Unbound-CI installiert dieses und das Skript prüft das Vorhandensein von `ld.lld` vor dem Kompilieren. Die veraltete GOST-Engine-Erkennung wird mit `--disable-gost` für OpenSSL 4, AWS-LC und BoringSSL deaktiviert.


### Kurze Kommentare hinter den Build-Flags

Jedes aktive Flag in `.deps/build-flags.conf` hat nun rechts einen kurzen Kommentar mit seiner Wirkung. Der gemeinsame Parser verwirft nur diese Inline-Kommentare und reicht weiterhin ausschließlich die geprüften Flags an die Buildprogramme weiter. Im Testprofil wird `no-deprecated` bewusst nicht mehr aktiviert, weil der verwendete Unbound-Quellstand noch veraltete OpenSSL-ECDSA-APIs prüft. Die veralteten TLS-Protokolle, schwachen Chiffren und der Legacy-Provider bleiben weiterhin deaktiviert. ECDSA für DNSSEC bleibt aktiviert. Sonar-/CI-Prüfungen müssen nach dieser Änderung erneut laufen.


### Unbound-Matrix: OpenSSL 4 privat und dynamisch verlinken

Im isolierten `build_test_unbound.sh`-Matrixlauf hatten die OpenSSL-4-Funktionsprüfungen von Unbound mit `no-shared` mehrere falsch-negative Ergebnisse (`EVP_PKEY_fromdata`, `ECDSA_sign`, `OPENSSL_init_ssl`). Der erfolgreiche `build-custom-unbound.sh`-OpenSSL-Lauf verwendet dagegen dynamische OpenSSL-Bibliotheken. Daher nutzt auch die Matrix nun `shared no-tests --libdir=lib`, weiterhin aus demselben gepinnten OpenSSL-Quellstand und mit denselben Compiler-/Linkerflags und dem TEST-Featureprofil. Ein expliziter C-API-Linktest prüft vor Unbounds `configure`, dass `EVP_PKEY_fromdata`, `ECDSA_sign` und `OPENSSL_init_ssl` vorhanden sind und tatsächlich aus den privaten `libcrypto`-/`libssl`-Bibliotheken geladen werden. Auf fehlende Funktionen oder Systembibliotheks-Fallback wird mit Fehler abgebrochen; es wird weder ECDSA noch DNSSEC abgeschaltet. Bei einem Fehler stellt die CI `config.log` als Diagnoseartefakt bereit.


### Status 0/1 und offizieller Quellabgleich

Die zentrale `.deps/build-flags.conf` ist für diesen nativen Builder die einzige Standardauswahl für Core-Flags, externe Module und Compileroptionen. `1` bedeutet „angefordert“, `0` bedeutet „nicht angefordert“ (bei `--without-*` nicht gleichbedeutend mit „Modul aktiv“). Der Checker `scripts/verify-official-build-flags.py` vergleicht **auch deaktivierte NGINX-Flags** mit `auto/options` aus dem exakt gepinnten offiziellen NGINX-Checkout, prüft die gepinnten Ursprünge der externen Module und lehnt unbekannte Flags sowie `cpp_test` ab. Die NGINX-Compiler-/Linkerflags werden zusätzlich real probekompiliert; OpenSSL-`Configure` prüft sein eigenes Featureprofil. Der tatsächlich übergebene NGINX-Configure-Aufruf steht in `$CI_DIR/nginx-configure-options.txt`; die Statusliste in `$CI_DIR/build-flags-selection.tsv` zeigt **nur die Auswahl**, keinen vorgetäuschten Build-Erfolg.


### Selbsterstellte Go-/Python-Toolchains

`.deps/build-flags.conf` enthält `GO_MODE`/`PYTHON_MODE` mit `system`, `custom` oder `source`. Bei `custom` verweist `GO_CUSTOM_BIN` bzw. `PYTHON_CUSTOM_BIN` auf ein bereits selbst kompiliertes Programm mit absolutem Pfad. Der Builder prüft die Binärdatei und stellt sie nur im Build-Werkzeugpfad bereit. Bei `source` wird die jeweilige **offizielle Quelle** `golang/go` oder `python/cpython` anhand eines verpflichtenden vollständigen Commits aus derselben Konfigurationsdatei geholt und lokal gebaut. Für Go ist `GO_BOOTSTRAP_ROOT` verpflichtend. Kein stiller Rückfall auf Systemprogramme und keine Veränderung von `/usr/bin`. Source-Modi bleiben optional. Die eigene `official-toolchains.yml`-CI baut beide gepinnten Quellen auf Linux/x86-64. Für Go genügen Versionsprüfung und ein kompiliertes und ausgeführtes Smoke-Programm; für Python startet sie mit `--full-tests` die Upstream-Tests. Diese Quellbauten ersetzen weder eine Prüfung aller NGINX-/Unbound-Kombinationen noch eine Go/Python-FIPS-Validierung.


### Tatsächliche Buildoptionen nachweisen

Die Prüfung `scripts/verify-nginx-configure-args.py` liest das erzeugte `nginx -V` und vergleicht die NGINX-Core- und Moduloptionen mit der zentralen 0/1-Auswahl. Der Report `$CI_DIR/nginx-feature-status.tsv` enthält **angefordert** und **in nginx -V nachgewiesen**. Fehlt ein angefordertes Modul oder wird eine abgewählte Option trotzdem übergeben, bricht die Prüfung ab. Diese Prüfung weist die Konfigurationsargumente nach, nicht die Laufzeitfunktion jedes optionalen Drittanbietermoduls.


### Quellvalidierung und Grenzen

Die NGINX-Flags werden bei jeder nativen NGINX-Konfiguration mit den Optionen aus dem exakt durch `.deps/deps.lock` gebundenen offiziellen NGINX-`auto/options` verglichen. Alle ausgewählten Compiler-/Linkerflags werden durch die tatsächlich eingestellten C- und C++-Compiler probiert. Bei OpenSSL bleibt die native `./Configure`-Prüfung aus dem festgelegten offiziellen OpenSSL-Quellstand maßgeblich; eine unbekannte Option darf den Build nicht passieren. Die optionale Go-/Python-Quellkompilierung verwendet feste GitHub-Ursprünge mit zwingendem Commit-SHA. Externe Module sind ebenfalls gepinnt, aber die optionalen, bisher standardmäßig abgeschalteten Erweiterungen sind nicht sämtlich mit aktivierter Einstellung CI-getestet.


### TLS-Dyn mit einer Einstellung aktivieren

Für NGINX 1.31.11 ist `nginx__dynamic_tls_records_1.31.11+.patch` der Standard für `TLS_DYN_PATCH`. Deshalb genügt im 0/1-Katalog die Umstellung von `ENABLE_TLS_DYN_SIZE` auf `1`, ohne den Upstream-Dateinamen zusätzlich festzulegen. Das Patchprofil ist weiterhin optional und hat noch keinen vollständigen mit TLS-Dyn aktivierten Laufzeit-/FIPS-Test.


### Native und OpenResty als getrennte Testprofile

Die CI-Matrix prüft weiterhin zwei getrennte NGINX-Buildprofile: `NGINX_BUILD_PROFILE=native` ohne OpenResty-Patches und `NGINX_BUILD_PROFILE=openresty` mit der gepinnten Patchkette. Diese ausdrückliche CI-Ausnahme überschreibt nur die Patchauswahl; gewöhnliche Builds folgen ausschließlich der zentralen Statusdatei. Der Workflow enthält nun auch die neuen Parser-, Toolchain- und offiziellen Options-Regressionstests.


### Erweiterter vollständiger Schalterkatalog

Aus den Schalterfällen in `auto/options` des **gepinnten offiziellen NGINX 1.31.8** sind zusätzlich 66 bislang fehlende, wertlose `--with-*`-/`--without-*`-Schalter in den zentralen 0/1-Katalog übernommen worden. Sie stehen standardmäßig auf `0` und haben kurze Inline-Kommentare; dadurch verändert das reine Auflisten keinen bestehenden Build. Module, für die weitere Buildabhängigkeiten fehlen, dürfen nicht stillschweigend als erfolgreich gebaut bezeichnet werden. Mail-, `cpp_test`- und inkompatible PCRE-/OpenSSL-Varianten bleiben ausdrücklich gesperrt, auch wenn NGINX die betreffende Schreibweise kennt. Varianten, die zusätzliche Parameter oder `=dynamic` benötigen, werden nicht ohne belastbare Kompatibilitätsprüfung automatisch aktiviert.


### Go und Python nach offizieller Anleitung selbst bauen

- Go (gepinnte Standardquelle `go1.27.5`): `bash scripts/build-go-official.sh`. Folgt [go.dev/doc/install/source](https://go.dev/doc/install/source): offizielles `go.googlesource.com/go`, verifizierter Git-Commit, Bootstrap-Go aus `GO_BOOTSTRAP_ROOT` oder gemäß Anleitung aus dem System-`PATH`, `src/make.bash`, Versionsprüfung und „Hello World“-Smoke-Test. Diesen normalen Build verwendet auch die Go-CI; er erzeugt eine Go-Toolchain für weitere Projekte. Die Binary liegt standardmäßig unter `.build/toolchains/go/source/bin/go`. `--full-tests` ist ein optionaler Zusatz für manuelle vollständige Upstream-Prüfungen mit Gob- und Runtime-Vorläufen. [Profil, Verzeichnisse und Grenzen](build-flags-quellen.de.md) sind gesondert dokumentiert. Die Standardquelle erhält zwei ausdrücklich dokumentierte Korrekturen: den offiziellen Backport für den `decoratemappings`-Test und eine lokale Gob-Optimierung zur Vermeidung zweier temporärer Slice-Header. Patch-, Vorher- und Nachherprüfsummen werden gegen [das Manifest](../.deps/go-source-patches.json) geprüft und in `source-patches.json` sowie im Buildnachweis erfasst. Der gebaute Stand ist damit die offizielle Basis mit diesen ausgewiesenen Änderungen. Installation verbleibt im eigenen Quellverzeichnis.
- Python (gepinnte Standardquelle `v3.15.3`): `bash scripts/build-python-official.sh`. Folgt [docs.python.org/3/using/unix.html](https://docs.python.org/3/using/unix.html): offizielles `python/cpython`, verifizierter Commit, `configure` im separaten Buildverzeichnis, `make` und **`make altinstall`** statt globalem `make install`. Die gebaute und die installierte Binary prüfen Standardmodule einschließlich `_dbm` und `_decimal`, die C-Decimal-Implementierung und persistente ndbm-Schreib-/Leseoperationen. Dafür installiert Ubuntu 26.04 unter anderem `libgdbm-compat-dev` und `libmpdec-dev`. Mit `--full-tests` läuft `-m test -jN -u all --timeout=1200 --fail-env-changed` mit JUnit-Bericht. Die Toolchain-CI aktiviert diese Auswahl und verwendet Xvfb für GUI-Tests. Private Installation unter `.build/toolchains/python/install`.

Beide Skripte erzeugen **erst nach bestandenem Build und allen angeforderten Prüfungen** ein `build-evidence.json`, das Quell-URL, SHA, Testkommando, Testumfang und Prüfergebnis enthält. Die Toolchain-CI bewahrt Build-/Testlogs und Python-Modulberichte auch bei Fehlern auf. CPythons Upstream-Auswahl `-u all` lässt `extralargefile`, `tzdata`, `xpickle` und `wantobjects` ausgeschaltet; [Ressourcenumfang und typische Skips](build-flags-quellen.de.md) sind gesondert dokumentiert. Upstream-bedingte Plattform-, Buildprofil-, Werkzeug- und Ressourcen-Skips bleiben sichtbar; die Host-Suites ersetzen keine Tests aller Ports, Sanitizer-Varianten oder unbegrenzt großer Speicherfälle. Der Modus `source` in `.deps/build-flags.conf` verwendet diese eigenständigen Skripte; `system` bleibt der Standard. Quellbauten sind **nicht automatisch** ein Beweis für erfolgreiches NGINX-Modul- oder FIPS-Verhalten.


### Nachweis pro Flag: offizielle Herkunft, Kompatibilität, tatsächlich gebaut

`python3 scripts/audit-build-flags.py` erstellt ohne Netzzugriff `.build/flag-audit.json` und `.build/flag-audit.tsv`. **Jeder einzelne 0/1-Flag-Eintrag** erhält die Quellen-URL, die Art der Quelle (offizieller NGINX-/OpenSSL-/Compiler-Quellstand, Drittanbieter-Pin oder projektinterne Funktion), eine ausdrücklich begrenzte Quellprüfung, den Kompatibilitätszustand und einen möglichen echten Buildnachweis. Standardmäßig steht bei ausgewählten, noch nicht kompilierten Optionen `not_verified_by_build`; `0` bedeutet `not_requested`. Das ist keine grüne Scheinprüfung. Unter `$CI_DIR/build-flags-audit.json` wird derselbe Report im NGINX-Build zusätzlich nach Abgleich von `auto/options` aus dem gepinnten Checkout, kontrollierter Modul-Revision und tatsächlichen Compiler-/Linker-Probekompilierungen erzeugt. Nach erfolgreichem NGINX-`nginx -V` wird der Report um Nachweise aus `nginx-feature-status.tsv` ergänzt.

Externe Module wie der projektgepinnten `ngx_brotli`-Fork sind **nicht NGINX-Upstream-Core**. Das Quellenfeld verlinkt genau den in `.deps/deps.lock` festgelegten Drittanbieter-Commit und behauptet keine offizielle NGINX-Freigabe. OpenSSL-`Configure` stellt nur die zulässige Konfigurationssyntax fest; nicht jede Kombination ist mit allen Modulen oder im FIPS-Betrieb nachgewiesen. Kompiler-Proben belegen die Flag-Akzeptanz, nicht automatisch die komplette Laufzeit oder Sicherheitszertifizierung.


### Integritätsgebundener NGINX-Buildnachweis

Der NGINX-Nachweis wird jetzt nur dann als Erfolg markiert, wenn **ein tatsächlich vorhandenes Binärfile** über seinen SHA256-Digest gebunden ist, die aktive `.deps/build-flags.conf` zum aufgezeichneten SHA256 passt, der festgelegte NGINX-Ursprung und Commit übereinstimmen und `nginx -V` exakt die beim Configure gespeicherte vollständige Argumentliste meldet. Die Datei `nginx-binary-evidence.json` wird erst nach erfolgreicher `nginx -V`-Prüfung erzeugt. Der Quellen-/Flag-Audit verlangt diese unabhängige Datei zusätzlich zum Status-TSV, bevor er NGINX-Buildnachweise vergibt. Ein isoliertes TSV ohne ELF-Nachweis zeigt lediglich die gemeldete Auswahl, **keinen erfolgreichen Build**. Die erfolgreiche Modulfunktion im laufenden NGINX erfordert weiterhin den gesonderten Runtime-Test.

### OpenSSL-Buildnachweis pro Configure-Option

Der native OpenSSL-Builder legt `openssl-configure-options.txt`, `openssl-tests.log` und `openssl-version.txt` ab. Erst **nach erfolgreichem `./Configure`, `make`, `make test`, Installation und `openssl version -a`** erzeugt `scripts/record-openssl-build-evidence.py` die `openssl-build-evidence.json`, gebunden an den genauen OpenSSL-SHA und den Konfigurations-SHA256. Der Quellen-/Flag-Audit kann daraufhin für die tatsächlich verwendeten `OPENSSL_NGINX_OPTIONS` einen Build-/Testnachweis vergeben. Die abweichenden Unbound-Testprofile erhalten dadurch **keinen** automatischen Erfolgsstatus. Auch die OpenSSL-Tests sind **keine FIPS-CMVP-Zertifizierung**.


### Provenienzprüfung der Go-/Python-Quellbuildnachweise

Die beiden offiziellen Quellbuildskripte hinterlegen bei erfolgreichem Smoke-Test zusätzlich **SHA256 des ausführbaren Ergebnisses und der aktiven `.deps/build-flags.conf`** in `build-evidence.json`. `scripts/audit-build-flags.py` akzeptiert diesen Nachweis nur, wenn die offizielle Quelladresse, der festgelegte Commit, die Konfigurations-Prüfsumme und der tatsächlich vorhandene Binärinhalt übereinstimmen. Bei Änderungen oder abweichender Version wird kein Build-Erfolg ausgewiesen. Der mit `--full-tests` angeforderte Upstream-Host-Testsatz wird nur dann als bestanden ausgewiesen, wenn er tatsächlich ausgeführt wurde.


### Cache-Nachweise und Source-Build-Isolation

Auch beim erneuten Aufruf mit `GO_MODE=source` oder `PYTHON_MODE=source` darf ein vorhandenes Binärfile nur wiederverwendet werden, wenn die offizielle Quelladresse, der festgelegte Commit und die SHA256-Summen der aktiven Flagdatei und des tatsächlich gefundenen Programms zum gespeicherten `build-evidence.json` passen. Die Prüfungen werden **vor** der Aktivierung einer gecachten Toolchain durchgeführt; manipulierte oder unvollständige Caches werden mit einem Fehler abgewiesen. Beim Python-Source-Cache folgt nach erfolgreicher Herkunfts-/Hashprüfung zusätzlich ein tatsächlicher `_dbm`-/`_decimal`-Funktionstest. Ein alter Cache ohne diese Erweiterungen wird zurückgewiesen und muss frisch gebaut werden. Das reine Vorhandensein einer JSON-Datei ist kein Erfolgsnachweis.


### NGINX 1.31.11: Sicherheitsupdate (9. Dezember 2026)

Der gepinnte Release-Tag `release-1.31.11` enthält die Korrekturen aus den
[NGINX-Sicherheitshinweisen](https://nginx.org/en/security_advisories.html).
Das OpenResty-Profil nutzt die passende Patchserie aus einem exakten
OpenResty-Commit, nicht aus einem neuen stabilen OpenResty-Release.

Alle 34 ausgewählten Patches bleiben aktiv. Das
[Override-Manifest](../deps/nginx-patch-overrides.json) bindet notwendige
Kontextanpassungen an beide Quellstände und prüft die SHA256 der Originale
und der Ersatzdateien. Fehlgeschlagene Patches brechen den Build ab.
Anwendbarkeit und ein Minimalbuild ersetzen weder den vollständigen
Native-/OpenResty-Build mit privaten Abhängigkeiten noch die lokale Abnahme.

### Aktivierte NGINX-Optionen für Gunzip, IPv6 und GeoIP

Die zentrale `.deps/build-flags.conf` wählt `--with-http_gunzip_module`,
`--with-http_geoip_module` und `--with-stream_geoip_module` aus.
Der veraltete, wirkungslose Schalter `--with-ipv6` bleibt ausgeschaltet,
damit der Build keine vermeidbare Deprecation-Warnung ausgibt. Das festgelegte
NGINX 1.31.9 erkennt IPv6-Unterstützung automatisch über
[`auto/unix`](https://github.com/nginx/nginx/blob/c2c44702c2fbc572e4cfb0a52331061d7fcaca16/auto/unix);
der Schalter in
[`auto/options`](https://github.com/nginx/nginx/blob/c2c44702c2fbc572e4cfb0a52331061d7fcaca16/auto/options)
gibt lediglich die Warnung aus. Beide
GeoIP-Kernmodule unterstützen mit NGINX >= 1.31.7 MaxMind-DB-Dateien (MMDB)
über `libmaxminddb-dev`, das bereits zu den Build-Abhängigkeiten gehört.
GeoIP2 ist ein separates Modul und bleibt ebenfalls ausgewählt. GeoIP-Regeln
werden erst durch passende `geoip_country`-/`geoip_city`-Direktiven und
aktuelle MMDB-Datenbanken aktiviert; die Buildoptionen allein legen keine
GeoIP-Blocking-Regeln an.

Die Sicherheitsprüfung der Toolchain-Artefakte verwendet jetzt in Producer und
Auditor denselben kanonischen Ordner `$(dirname "$WORKDIR")/toolchain-sources`
statt der nicht normalisierten Schreibweise mit `/../`. Die Prüfungen auf
festgelegte Toolchain-Revisionen, Dateipfade und SHA-256 bleiben erhalten.

### Startdiagnosen der NGINX-Tests

Die Konfigurations- und Laufzeittests wählen mit `-e stderr` bereits beim
Prozessstart ein zugängliches Fehlerlog. NGINX öffnet sein erstes Log vor dem
Einlesen der Testkonfiguration; deren `error_log`-Direktive allein verhindert
deshalb keinen Zugriff auf die root-eigene Installationsdatei. Die normalen
Laufzeitlogs und Fehlerstatus bleiben erhalten. Regressionstests prüfen sowohl
den vermiedenen Standard-Logzugriff als auch weiterhin sichtbare, absichtlich
erzeugte Konfigurationsfehler.

Der Adapter für den festgelegten OpenAppSec-Quellstand entfernt die von Clang
nicht unterstützte Option `-Wno-terminate` und korrigiert drei nur lesend
verwendete Positionszeiger auf `const char *`. Die normalen cereal-/RapidJSON-
Assertions werfen über eine gemeinsame Inline-Hilfsfunktion weiterhin
`RapidJSONException`. Außerhalb von `noexcept` bleiben diese Fehler abfangbar;
innerhalb von `noexcept` greift weiterhin der C++-Terminierungsvertrag. Damit
bleiben auch Größen- und Überlaufprüfungen im Release-Build mit `NDEBUG` aktiv,
ohne bisher abfangbare Fehler in neue Prozessabbrüche umzuwandeln.
Der Adapter prüft alle erwarteten Quellfragmente vor dem Schreiben und legt
seine Änderungen als `openappsec-native-adapter.patch` im CI-Nachweis ab.
