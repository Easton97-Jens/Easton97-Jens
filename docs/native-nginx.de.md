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

Die Schritte sind `deps`, `clone`, `rust`, `luajit`, `openssl`, `modsecurity`,
`patches`, `configure`, `build`, `install`, `lua`, `openappsec`, `verify` und
`manifest`; `all` führt den Build einschließlich Installation und Prüfung aus.
**`deps` ist kein Bestandteil von `all`** und muss bei noch fehlenden Paketen zuvor
ausgeführt werden. Dieselbe Konfigurationsdatei bei Einzelschritten jeweils erneut
übergeben. Das Skript startet oder lädt NGINX nicht automatisch neu und richtet
keinen externen WAF-Agenten ein.
Das Einrichten von Betriebssystempaketen und die Installation unter `/opt`
benötigen Administratorrechte. Die eigentlichen Compilerläufe gehören in den
unprivilegierten Arbeitsbereich. Vor einem Update eine bestehende Installation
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
setzt `-U_FORTIFY_SOURCE`. Diese upstream vorgesehene Ausnahme bleibt erhalten.
Ein Fortify-Flag im äußeren Make-Aufruf beweist daher gerade für
LuaJIT keine aktive Fortify-Instrumentierung.

Die Lockdatei fixiert konkrete Quellstände. Ein Pin sichert die Wiederholbarkeit
der Auswahl; Sicherheitsupdates erfordern trotzdem eine bewusste Aktualisierung,
Kompatibilitätsprüfung und erneute Abnahme. Ein erfolgreicher Download oder Build
belegt nicht die Fehlerfreiheit eines Drittmoduls.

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
[NGINX-Quellstand](https://github.com/nginx/nginx/tree/140aa942711868a8daeb95810bc9a81f272ada72)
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
benutzen. Die eigene OpenSSL-Installation macht beispielsweise die System-`libcurl`
von ModSecurity nicht automatisch zum Bestandteil desselben Providers oder
Validierungsbereichs. Auf Updates müssen eigene und systemverwaltete Abhängigkeiten
getrennt geprüft werden.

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

ModSecurity braucht neben Engine und NGINX-Connector eine passende Konfiguration
und Regeln, häufig das OWASP Core Rule Set. `SecRuleEngine DetectionOnly` protokolliert
Treffer, ohne die üblichen blockierenden Regelaktionen anzuwenden. Ein bewusst
aktivierter Blocking-Betrieb verlangt getestete Regeln und Ausnahmen, insbesondere
für Webhooks, Uploads und WebSockets. Die vorhandene separate ModSecurity- und
CrowdSec-Einrichtung wird durch den Build nicht ersetzt. Quellen:
[ModSecurity-Referenz](https://github.com/owasp-modsecurity/ModSecurity/wiki/Reference-Manual-%28v3.x%29#secruleengine)
und [CRS-Installation](https://coreruleset.org/docs/1-getting-started/1-1-crs-installation/).

Lua unterstützt den ausgewählten Erweiterungspfad, richtet aber keinen Bouncer,
keine LAPI-Verbindung und keine Entscheidungen von CrowdSec ein. Das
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
