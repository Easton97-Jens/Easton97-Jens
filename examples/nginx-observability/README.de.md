# NGINX-Metriken mit OpenTelemetry an einen zweiten PC senden

Der native Collector auf dem NGINX-Rechner liest ausschließlich den lokalen
`stub_status`-Endpunkt. Er sendet die Messwerte per OTLP/gRPC mit gegenseitiger
Zertifikatsprüfung an einen zweiten Collector auf dem Monitoring-PC. Dort liest
Prometheus den lokalen Exporter; Grafana verwendet die vorhandene Prometheus-Datenquelle.
Beide Collector-Installationen funktionieren ohne Docker. Die folgenden
Installationsbefehle sind für Linux x86-64 mit systemd vorgesehen.

| Verbindung | Bindung bzw. Schutz |
| --- | --- |
| NGINX → lokaler Collector | HTTP auf `127.0.0.1:8080`, kein externer Statusport |
| Sender → Monitoring-PC | OTLP/gRPC, üblicherweise TCP 4317, TLS 1.3 mit Client- und Serverzertifikat |
| Gateway → Prometheus | HTTP auf `127.0.0.1:9464`, auf demselben Monitoring-PC |
| Prometheus → Grafana | Bereits vorhandene Datenquelle und Zugriffsregeln |

Der [NGINX-Receiver](https://github.com/open-telemetry/opentelemetry-collector-contrib/blob/v0.165.0/receiver/nginxreceiver/README.md)
gehört zur **Contrib-Distribution**. Er liefert Verbindungszustände, angenommene und
bearbeitete Verbindungen sowie die Gesamtzahl der Requests. Diese Daten enthalten
keine Latenzverteilung, HTTP-Statuscodes, einzelnen Virtual Hosts oder Stream-Statistiken.
Die [Liste der verfügbaren Metriken](https://github.com/open-telemetry/opentelemetry-collector-contrib/blob/v0.165.0/receiver/nginxreceiver/documentation.md)
beschreibt den Umfang. Das NGINX-Modul
[`ngx_otel`](https://nginx.org/en/docs/ngx_otel_module.html) erzeugt Traces und ist
für diese Metrikübertragung nicht erforderlich.

## 1. Konfiguration interaktiv oder aus einer Datei erzeugen

Im Repository auf einem beliebigen Vorbereitungsrechner ausführen. Der Renderer
benötigt Bash und Python 3. Er installiert nichts und ändert keine laufenden Dienste.
Er fragt keine privaten Schlüssel ab und erwartet keine Zugangsdaten in der Konfiguration.

```bash
bash scripts/configure-otelcol-native.sh --interactive --role sender --output-dir ./otel-sender
bash scripts/configure-otelcol-native.sh --interactive --role gateway --output-dir ./otel-gateway
```

Alternativ die beiden Beispieldateien kopieren und bearbeiten:

```bash
cp examples/nginx-observability/sender.conf ./otel-sender.conf
cp examples/nginx-observability/gateway.conf ./otel-gateway.conf
```

Im Sender `OTEL_GATEWAY_ENDPOINT` mit dem tatsächlichen DNS-Namen oder der IP des
Monitoring-PCs einschließlich Port belegen. `OTEL_INSTANCE_ID` bekommt einen
eindeutigen, langfristig stabilen Namen für diesen NGINX-Server. Im Gateway
`OTEL_LISTEN_ADDRESS` auf eine **eigene konkrete IP-Adresse** des Monitoring-PCs
einschließlich Port setzen. IPv6-Adressen müssen als `[Adresse]:Port` geschrieben
werden. Die Dateien enthalten absichtlich keine fremden Rechneradressen.

```bash
bash scripts/configure-otelcol-native.sh --config ./otel-sender.conf --output-dir ./otel-sender
bash scripts/configure-otelcol-native.sh --config ./otel-gateway.conf --output-dir ./otel-gateway
```

`--config` und `--interactive` können kombiniert werden, um geladene Werte zu
prüfen oder zu ändern. Ein bestehendes, nicht leeres Ausgabeverzeichnis wird nicht
überschrieben. Die Konfigurationsdateien sind `KEY=value`-Daten: keine Shellbefehle,
kein `source`, keine Expansion von `$HOME`, `${PREFIX}` oder `$(...)`.

| Schlüssel | Bedeutung und Standard |
| --- | --- |
| `OTEL_ROLE` | `sender` auf dem NGINX-PC, `gateway` auf dem Monitoring-PC |
| `OTEL_GATEWAY_ENDPOINT` | Sender: tatsächliches Ziel als Host:Port, zwingend erforderlich |
| `OTEL_LISTEN_ADDRESS` | Gateway: tatsächliche lokale Empfangs-IP:Port, zwingend erforderlich; keine Wildcard-Bindung |
| `OTEL_SERVER_NAME` | Sender: erwarteter Name im Serverzertifikat; leer verwendet den Host aus dem Ziel |
| `OTEL_INSTANCE_ID` | Sender: eindeutiger Name der NGINX-Instanz, zwingend erforderlich |
| `OTEL_NGINX_ENDPOINT` | `http://127.0.0.1:8080/stub_status`; der Renderer erlaubt nur Loopback |
| `OTEL_PROMETHEUS_LISTEN` | `127.0.0.1:9464`; der Renderer erlaubt nur Loopback |
| `OTELCOL_BIN` | `/opt/nginx/otelcol/bin/otelcol-contrib` |
| `OTEL_CONFIG_DIR` | `/opt/nginx/otelcol/etc` |
| `OTEL_STATE_DIR` | `/opt/nginx/otelcol/var` |
| `OTEL_CA_FILE` | CA-Datei; standardmäßig `OTEL_CONFIG_DIR/tls/ca.crt` |
| `OTEL_CERT_FILE`, `OTEL_KEY_FILE` | Eigene Client- bzw. Serverdateien unter `OTEL_CONFIG_DIR/tls` |

Ein Ziel per IP mit einem DNS-Zertifikat braucht den zu diesem Zertifikat passenden
`OTEL_SERVER_NAME`. Dieser Name wird geprüft; die Einstellung schaltet die
Zertifikatsprüfung nicht ab. Dafür müssen DNS-Auflösung, Routing und die
Systemzeiten beider Rechner stimmen.

Pro Rolle entstehen `config.yaml`, `collector.env`, `otelcol-contrib.service`,
`preflight-install.sh` und `INSTALL.de.md`; beim Gateway zusätzlich ein zum gewählten Loopback-Port passendes
`prometheus.yml`. Die Unit verwendet `collector.env` als systemd-Umgebung; der
Collector liest die erlaubten Werte über `${env:...}`. Die erzeugte Anleitung
enthält bereits die gewählten Zielpfade. Für einen Rechner ist jeweils **eine**
dieser Rollen vorgesehen; zwei Instanzen auf demselben Rechner benötigen getrennte
Units, Konfigurationen und Zustandspfade.

## 2. Ein konkretes Collector-Release prüfen

Diese Vorlagen verwenden **OpenTelemetry Collector Contrib 0.165.0**. Die
[offizielle Veröffentlichung](https://github.com/open-telemetry/opentelemetry-collector-releases/releases/tag/v0.165.0)
und ihre
[Release-Metadaten](https://api.github.com/repos/open-telemetry/opentelemetry-collector-releases/releases/tags/v0.165.0)
weisen für `otelcol-contrib_0.165.0_linux_amd64.tar.gz` den folgenden SHA256-Wert aus.
Version und Hash gehören zusammen; bei einer Aktualisierung beide prüfen und die
Konfiguration mit der neuen Version validieren.

Auf **beiden** Zielrechnern als normaler Benutzer herunterladen und entpacken:

```bash
OTEL_VERSION=0.165.0
OTEL_ARCHIVE="otelcol-contrib_${OTEL_VERSION}_linux_amd64.tar.gz"
OTEL_DOWNLOAD_DIR="$(mktemp -d)"
curl --fail --location --proto '=https' --proto-redir '=https' --tlsv1.2 \
  --output "$OTEL_DOWNLOAD_DIR/$OTEL_ARCHIVE" \
  "https://github.com/open-telemetry/opentelemetry-collector-releases/releases/download/v${OTEL_VERSION}/${OTEL_ARCHIVE}"
printf '%s  %s\n' \
  'bd6e73d94bf3359ad6fac25529a8ee308adb9b0b8a0e8af034ed3891fbe5aa33' \
  "$OTEL_DOWNLOAD_DIR/$OTEL_ARCHIVE" | sha256sum --check --strict
```

**Nur nach erfolgreicher Prüfsumme** entpacken:

```bash
tar --extract --gzip --file "$OTEL_DOWNLOAD_DIR/$OTEL_ARCHIVE" \
  --directory "$OTEL_DOWNLOAD_DIR" otelcol-contrib
export OTEL_EXTRACTED_BINARY="$OTEL_DOWNLOAD_DIR/otelcol-contrib"
"$OTEL_EXTRACTED_BINARY" --version
```

Der festgehaltene Hash erkennt ein abweichendes Archiv. Er ersetzt keine vom
Release-Ursprung unabhängige Signatur- oder Lieferkettenprüfung. Das Release bietet
zusätzlich Sigstore-Bundles und SBOM-Dateien. Eine bestehende Freigabeprozedur dafür
bleibt sinnvoll. Für andere Architekturen gilt dieser Hash ausdrücklich nicht.

In dieser Version heißt der Exporter
[`otlp_grpc`](https://github.com/open-telemetry/opentelemetry-collector/blob/v0.165.0/exporter/otlpexporter/README.md).
Ältere Installationen mit anders benannten Komponenten sollten nicht ungeprüft
mit diesen Dateien gestartet werden.

## 3. Zertifikate für beide Seiten bereitstellen

Verwende eine eigene, auf diesen Monitoring-Zweck begrenzte CA oder die vorhandene
interne PKI. Der Gateway-Collector braucht ein Serverzertifikat mit passendem
**Subject Alternative Name** und `serverAuth`; der Sender ein eigenes Zertifikat
mit `clientAuth`. Jede Seite erhält die zum Prüfen der Gegenstelle nötige CA-Kette.
Die Vorlagen unterstützen dadurch auch getrennte CAs für Client- und Serverrollen.
Die Einstellung `client_ca_file` verlangt und prüft das Clientzertifikat.
Quelle: [Collector-TLS/mTLS-Konfiguration](https://github.com/open-telemetry/opentelemetry-collector/blob/v0.165.0/config/configtls/README.md).

Eine kleine eigene CA lässt sich mit OpenSSL vorbereiten. Die folgenden Befehle
sind für ein neues, leeres, geschütztes Arbeitsverzeichnis vorgesehen. Der private
CA-Schlüssel bleibt auf dem Administrationsrechner und wird **nicht** auf die
Collector-Rechner kopiert. Das Beispiel fragt eine Passphrase für diesen Schlüssel ab.

```bash
umask 077
openssl req -x509 -newkey rsa:3072 -sha256 -days 3650 \
  -keyout ca.key -out ca.crt -subj '/CN=NGINX monitoring CA' \
  -addext 'basicConstraints=critical,CA:TRUE' \
  -addext 'keyUsage=critical,keyCertSign,cRLSign'
```

Den **Server-Schlüssel auf dem Monitoring-PC** erzeugen. `OTEL_MONITOR_DNS` selbst
auf den später tatsächlich geprüften DNS-Namen setzen; das Skript erfindet keinen Namen.

```bash
: "${OTEL_MONITOR_DNS:?Tatsaechlichen DNS-Namen des Monitoring-PCs setzen}"
umask 077
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out server.key
openssl req -new -key server.key -out server.csr -subj "/CN=$OTEL_MONITOR_DNS"
```

Auf dem NGINX-PC den **Client-Schlüssel** erzeugen:

```bash
: "${OTEL_INSTANCE_ID:?Eindeutigen NGINX-Instanznamen setzen}"
umask 077
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out client.key
openssl req -new -key client.key -out client.csr -subj "/CN=$OTEL_INSTANCE_ID"
```

Nur die beiden CSRs zum CA-Rechner übertragen. Dort `OTEL_MONITOR_DNS` auf denselben
DNS-Namen setzen und die Zertifikate ausstellen:

```bash
: "${OTEL_MONITOR_DNS:?Tatsaechlichen DNS-Namen des Monitoring-PCs setzen}"
printf '%s\n' 'basicConstraints=critical,CA:FALSE' \
  'keyUsage=critical,digitalSignature,keyEncipherment' \
  'extendedKeyUsage=serverAuth' "subjectAltName=DNS:$OTEL_MONITOR_DNS" > server.ext
printf '%s\n' 'basicConstraints=critical,CA:FALSE' \
  'keyUsage=critical,digitalSignature' 'extendedKeyUsage=clientAuth' > client.ext
openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial \
  -out server.crt -days 90 -sha256 -extfile server.ext
openssl x509 -req -in client.csr -CA ca.crt -CAkey ca.key -CAserial ca.srl \
  -out client.crt -days 90 -sha256 -extfile client.ext
openssl verify -CAfile ca.crt -purpose sslserver server.crt
openssl verify -CAfile ca.crt -purpose sslclient client.crt
```

Bei einer reinen IP-Identität muss der SAN `IP:Adresse` enthalten; ein DNS-SAN mit
einer darin eingetragenen IP ist kein Ersatz. Die signierten Zertifikate und die
öffentliche CA-Datei kommen auf die jeweilige Maschine zurück; die privaten
Service-Schlüssel bleiben dort, wo sie erzeugt wurden. Die 90-Tage-Zertifikate
rechtzeitig erneuern und danach den Collector neu starten. Dieses kleine Beispiel
implementiert keine vollständige PKI mit automatischer Erneuerung oder Sperrliste.
Die OpenSSL-Optionen sind unter
[`openssl x509`](https://docs.openssl.org/4.0/man1/openssl-x509/) dokumentiert.

Eine gemeinsame Client-CA bedeutet: Alle mit dieser CA gültig ausgestellten
Clientzertifikate werden vom Gateway als vertrauenswürdig angesehen. Eine dedizierte
CA und eine auf den Sender begrenzte Firewallregel passen zum Zwei-Rechner-Aufbau.
`OTEL_INSTANCE_ID` ist eine Metrikkennung, keine zusätzliche Authentifizierung.

## 4. Lokal NGINX-Status freigeben

`nginx-status.conf` ist ein `server`-Block für den bereits vorhandenen `http {}`-
Kontext. Füge ihn dort ein oder include ihn von dort. Ein Beispiel bei Standardpfad:

```nginx
http {
    # Bestehende Konfiguration bleibt hier erhalten.
    include /opt/nginx/conf/observability/nginx-status.conf;
}
```

Das ist eine Erläuterung des Include-Orts, keine vollständige `nginx.conf`.
Den Fragmentpfad im eigenen Layout auswählen, Syntax prüfen und anschließend den
bereits eingerichteten NGINX-Dienst neu laden:

```bash
sudo /opt/nginx/sbin/nginx -t
curl --fail http://127.0.0.1:8080/stub_status
```

Der [NGINX-Statusbaustein](https://nginx.org/en/docs/http/ngx_http_stub_status_module.html)
ist im Build enthalten. Wenn ein anderer lokaler Dienst bereits Port 8080 benutzt,
den Loopback-Port sowohl im Fragment als auch in `OTEL_NGINX_ENDPOINT` ändern.
WAF- oder Authentifizierungsregeln dürfen diesen lokalen Abruf nicht unbeabsichtigt
blockieren. Keine Router- oder Firewallfreigabe für diesen Port anlegen.

## 5. Collector-Dateien installieren und Dienste starten

Auf jeden Rechner das zu seiner Rolle gehörende erzeugte Verzeichnis übertragen.
`OTEL_EXTRACTED_BINARY` auf die zuvor geprüfte Collector-Datei setzen. Zusätzlich
`OTEL_CA_SOURCE`, `OTEL_CERT_SOURCE` und `OTEL_KEY_SOURCE` auf die bereitgestellten
Dateien setzen. Dann die **genau für diese Pfade erzeugten Befehle in
`INSTALL.de.md`** verwenden.

Die Installationsanleitung beginnt mit einem nur lesenden Zielpfad-Check.
`preflight-install.sh` prüft auf dem tatsächlichen Zielhost, ob Code- und
Konfigurationspfade root-eigen, nicht fremd beschreibbar und frei von Symlinks
sind. Ein bereits vorhandenes privates Zustandverzeichnis darf dem dedizierten
`otelcol` gehören. Ein Fehler erfordert eine Prüfung dieses konkreten Pfads;
die Prüfung nicht umgehen und keine systemweiten Eigentümerwechsel vornehmen.

Die Installation legt einen gesonderten Benutzer `otelcol` an. Binary,
Konfiguration und TLS-Dateien bleiben im Besitz von root; der Dienst darf sie
lesen, aber nicht verändern. Nur sein Zustandspfad ist beschreibbar. Der
systemd-Eintrag liegt unter `/etc/systemd/system`, alle Collector-Dateien liegen
standardmäßig unter `/opt/nginx/otelcol`. Alle Elternverzeichnisse müssen für
`otelcol` durchquerbar sein. Vorhandene Code-, Konfigurations- und TLS-Verzeichnisse
behalten ihre Rechte; bei Bedarf gezielte Leserechte einrichten. Keine pauschalen
rekursiven Eigentümerwechsel an `/opt/nginx` durchführen.

Die Unit prüft vor jedem Start die Lesbarkeit der TLS-Dateien und führt
`otelcol-contrib validate` unter dem Dienstbenutzer aus. Sie begrenzt Schreibrechte,
Capabilities, Adressfamilien und Speicher. Die Optionen beruhen auf
[`systemd.exec`](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html).
`MemoryDenyWriteExecute=yes` gilt hier für diesen Go-Collector; diese Unit ist
keine Vorlage für NGINX mit LuaJIT.

Gateway zuerst starten, danach Sender. Am Gateway nur den gewählten OTLP-Port
vom NGINX-Rechner beziehungsweise dessen tatsächlich sichtbarer Quelladresse
zulassen. Bei Verbindung über das Internet ist ein privates VPN eine mögliche
Transportstrecke; die mTLS-Prüfung bleibt aktiv. Weder Port 8080 noch 9464 extern
freigeben. Es wird kein HTTP-OTLP-Empfänger auf 4318 gestartet.

Die eigentlichen Komponentenkonfigurationen stehen in `collector-sender.yaml`
und `collector-gateway.yaml`. Die Reihenfolge ist bewusst `memory_limiter`, dann
Kennzeichnung der Quelle und `batch`. Der Sender besitzt einen
[persistenten Versandpuffer](https://github.com/open-telemetry/opentelemetry-collector/blob/v0.165.0/exporter/exporterhelper/README.md#persistent-queue)
mit höchstens 10.000 Batches und einer
[Dateispeichergrenze](https://github.com/open-telemetry/opentelemetry-collector-contrib/blob/v0.165.0/extension/storage/filestorage/README.md)
von 256 MiB pro Datenbankdatei. Temporäre Exportfehler werden erneut versucht.
Ein voller Datenträger, ein voller Puffer und permanente Exportfehler können
weiterhin Datenverlust verursachen. Der Gateway-Prometheus-Exporter hält aktuelle
Messwerte im Speicher; er ist keine zweite dauerhafte Zeitreihendatenbank.

## 6. Prometheus und Grafana verbinden

Den Job aus dem **erzeugten** `prometheus.yml` in die vorhandene Prometheus-Konfiguration auf dem
Monitoring-PC übernehmen. Das Beispiel ist eine kleine vollständige Datei, kein
Auftrag zum Überschreiben der bestehenden Konfiguration. Wird der Loopback-Port
des Exporters geändert, das Scrape-Ziel entsprechend anpassen.

```bash
promtool check config /pfad/zur/tatsaechlichen/prometheus.yml
curl --fail http://127.0.0.1:9464/metrics
```

Nach erfolgreicher Prüfung Prometheus mit der vorhandenen Betriebsweise neu laden.
`honor_labels: true` erhält die aus den OTel-Ressourcen erzeugten `job`- und
`instance`-Labels. Jede NGINX-Instanz braucht deshalb eine eigene `OTEL_INSTANCE_ID`.
`send_timestamps: true` im Gateway und `honor_timestamps: true` im Scrape erhalten
die ursprünglichen Messzeitpunkte. Quellen:
[Prometheus-Exporter](https://github.com/open-telemetry/opentelemetry-collector-contrib/blob/v0.165.0/exporter/prometheusexporter/README.md)
und [Prometheus-Scrape-Konfiguration](https://prometheus.io/docs/prometheus/latest/configuration/configuration/).

In Grafana die bestehende Prometheus-Datenquelle verwenden. Die Konfiguration
liefert keine zusätzlichen NGINX-Messwerte an InfluxDB2; dafür wäre eine eigene
bewusst konfigurierte Pipeline erforderlich. Loki ist für Logs und erhält diese
Metriken nicht automatisch.

## 7. Funktionsprüfung und Grenzen

Prüfe zuerst `stub_status` direkt auf dem NGINX-Rechner, anschließend die Journale
beider Collector-Dienste und zuletzt die NGINX-Metriken unter `/metrics` auf dem
Monitoring-PC. Bei einem Request auf eine vorhandene Testseite muss der
Request-Zähler steigen; auch die Statusabfragen selbst zählen als NGINX-Requests.

Ein erfolgreicher Prometheus-Scrape (`up = 1`) beweist nur die Erreichbarkeit des
Gateway-Exporters. Prüfe außerdem, ob NGINX-Zeitreihen aktuell eintreffen. Der
Exporter entfernt seit zwei Minuten nicht aktualisierte Messreihen. Für
Alarmierungen daher sowohl fehlende Reihen als auch das Alter ihrer ursprünglichen
Zeitstempel berücksichtigen; die konkreten Namen und Labels zuerst am eigenen
`/metrics`-Endpunkt prüfen. Ein unterbrochener Sender darf nicht allein durch einen
weiter erreichbaren Gateway-Dienst als gesund erscheinen.

Diese Minimalvorlage deaktiviert die **eigenen** Collector-Metriken über
`service.telemetry.metrics.level: none`; Dienst- und Exportfehler stehen weiterhin
im Journal. Für Pufferfüllstand, verworfene Messpunkte und Collector-Ressourcen kann
später gezielt
[interne Collector-Telemetrie](https://opentelemetry.io/docs/collector/internal-telemetry/)
ergänzt werden. Die NGINX-Metrikpipeline bleibt davon unabhängig.

Zur Abnahme gehört auch ein negativer mTLS-Test: Ein Client ohne gültiges
Clientzertifikat darf am Gateway keine OTLP-Daten einliefern. Ein nicht passender
Servername oder eine fremde CA muss am Sender zur Verbindungsablehnung führen.
Kein `insecure` oder `insecure_skip_verify` zur Fehlerbehebung aktivieren.

Die Vorlagen enthalten keine reale Zieladresse und kein Zertifikat. YAML- und
Renderer-Prüfungen ersetzen daher nicht die Abnahme auf den beiden Zielrechnern.
Der Collector ist ein eigener, von upstream bereitgestellter Go-Build; er verwendet
nicht automatisch das für NGINX gebaute OpenSSL oder dessen FIPS-Provider.

## Logs nach Loki

Für eine neue Loganbindung Grafana Alloy verwenden. Promtail ist seit dem
2. März 2026 am Ende seines Supportzeitraums:
[offizielle Promtail-Dokumentation](https://grafana.com/docs/loki/latest/send-data/promtail/).
Alloys
[`loki.source.file`](https://grafana.com/docs/alloy/latest/reference/components/loki/loki.source.file/)
kann die vorhandenen NGINX-Logdateien lesen und an `loki.write` weitergeben.
Bei diesem NGINX-Layout sind zunächst `/opt/nginx/logs/access.log` und
`/opt/nginx/logs/error.log` zu prüfen; maßgeblich sind die tatsächlichen
`access_log`-/`error_log`-Direktiven.

Alloy braucht Leserechte für diese Dateien und einen persistenten eigenen
Zustandspfad. Für ein entferntes Loki-Ziel dessen echte TLS- und Authentifizierungsdaten
verwenden. Ein vorhandenes, von CrowdSec erwartetes Logformat nicht nebenbei
ersetzen. Stabile Labels wie Dienst und Host sind sinnvoll; einzelne IPs,
Request-IDs und vollständige URLs sollten nicht als unbegrenzt wachsende Loki-Labels
verwendet werden. Quelle:
[Loki-Label-Empfehlungen](https://grafana.com/docs/loki/latest/get-started/labels/bp-labels/).
