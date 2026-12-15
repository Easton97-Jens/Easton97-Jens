#!/usr/bin/env bash
# Render a native OTel Collector setup. This script never installs or starts it.
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"
# Only this repository-owned parser is sourced; user configuration is data.
source "$SCRIPT_DIR/lib/native-config.sh"

usage() {
  cat <<'EOF'
Usage: scripts/configure-otelcol-native.sh [--config FILE] [--interactive]
       [--role sender|gateway] --output-dir DIRECTORY

Renders config.yaml, collector.env, a systemd unit and installation instructions,
including a read-only destination preflight to run on the target host.
Configuration is safe KEY=value data, never shell code. --interactive can also
review/override values from --config. A destination must be new or empty.
No packages, certificates or services are installed or started by this command.
EOF
}

fail() { printf 'Error: %s\n' "$*" >&2; exit 1; }
config_file=""
output_dir=""
role_override=""
interactive=0
while (($#)); do
  case "$1" in
    --config|--output-dir|--role)
      (($# >= 2)) || fail "$1 requires a value"
      case "$1" in
        --config) config_file="$2" ;;
        --output-dir) output_dir="$2" ;;
        --role)
          [[ -n "$2" ]] || fail '--role requires sender or gateway'
          role_override="$2"
          ;;
        *) fail "Unsupported value option: $1" ;;
      esac
      shift 2
      ;;
    --interactive) interactive=1; shift ;;
    --help|-h) usage; exit 0 ;;
    *) fail "Unknown option: $1" ;;
  esac
done
[[ -n "$output_dir" ]] || { usage >&2; fail '--output-dir is required'; }
[[ -n "$config_file" || "$interactive" == 1 ]] || fail 'Use --config FILE or --interactive'
command -v python3 >/dev/null || fail 'python3 is required'
[[ -z "$config_file" ]] || load_native_config "$config_file"
[[ -z "$role_override" ]] || OTEL_ROLE="$role_override"

prompt() {
  local name="$1" description="$2" value
  read -r -p "$description [${!name:-}]: " value || fail 'Input ended'
  [[ -z "$value" ]] || printf -v "$name" '%s' "$value"
}

OTEL_ROLE="${OTEL_ROLE:-}"
if ((interactive)); then
  [[ -t 0 ]] || fail '--interactive requires a terminal'
  prompt OTEL_ROLE 'Rolle: sender (NGINX-PC) oder gateway (Monitoring-PC)'
fi
[[ "$OTEL_ROLE" == sender || "$OTEL_ROLE" == gateway ]] || fail 'OTEL_ROLE must be sender or gateway'

OTELCOL_BIN="${OTELCOL_BIN:-/opt/nginx/otelcol/bin/otelcol-contrib}"
OTEL_CONFIG_DIR="${OTEL_CONFIG_DIR:-/opt/nginx/otelcol/etc}"
OTEL_STATE_DIR="${OTEL_STATE_DIR:-/opt/nginx/otelcol/var}"
OTEL_NGINX_ENDPOINT="${OTEL_NGINX_ENDPOINT:-http://127.0.0.1:8080/stub_status}"
OTEL_PROMETHEUS_LISTEN="${OTEL_PROMETHEUS_LISTEN:-127.0.0.1:9464}"
OTEL_GATEWAY_ENDPOINT="${OTEL_GATEWAY_ENDPOINT:-}"
OTEL_LISTEN_ADDRESS="${OTEL_LISTEN_ADDRESS:-}"
OTEL_SERVER_NAME="${OTEL_SERVER_NAME:-}"
OTEL_INSTANCE_ID="${OTEL_INSTANCE_ID:-}"
if ((interactive)); then
  if [[ "$OTEL_ROLE" == sender ]]; then
    prompt OTEL_GATEWAY_ENDPOINT 'Monitoring-Ziel als DNS-Name:Port oder IP:Port'
    prompt OTEL_SERVER_NAME 'Zertifikatsname, leer = Hostname aus dem Ziel'
    prompt OTEL_INSTANCE_ID 'Eindeutiger, stabiler Name dieses NGINX-Servers'
    prompt OTEL_NGINX_ENDPOINT 'Lokaler NGINX-stub_status-Endpunkt'
  else
    prompt OTEL_LISTEN_ADDRESS 'Eigene Empfangs-IP:Port, keine Wildcard-Adresse'
    prompt OTEL_PROMETHEUS_LISTEN 'Lokale Prometheus-Adresse, nur Loopback'
  fi
  prompt OTELCOL_BIN 'Installationspfad der Collector-Binärdatei'
  prompt OTEL_CONFIG_DIR 'Verzeichnis für Collector-Konfiguration'
  prompt OTEL_STATE_DIR 'Verzeichnis für Collector-Zustand/Versandpuffer'
fi

OTEL_CA_FILE="${OTEL_CA_FILE:-$OTEL_CONFIG_DIR/tls/ca.crt}"
if [[ "$OTEL_ROLE" == sender ]]; then
  OTEL_CERT_FILE="${OTEL_CERT_FILE:-$OTEL_CONFIG_DIR/tls/client.crt}"
  OTEL_KEY_FILE="${OTEL_KEY_FILE:-$OTEL_CONFIG_DIR/tls/client.key}"
else
  OTEL_CERT_FILE="${OTEL_CERT_FILE:-$OTEL_CONFIG_DIR/tls/server.crt}"
  OTEL_KEY_FILE="${OTEL_KEY_FILE:-$OTEL_CONFIG_DIR/tls/server.key}"
fi
if ((interactive)); then
  prompt OTEL_CA_FILE 'CA-Zertifikat zur Prüfung der Gegenstelle'
  prompt OTEL_CERT_FILE 'Eigenes TLS-Zertifikat'
  prompt OTEL_KEY_FILE 'Eigener privater TLS-Schlüssel'
fi
export OTEL_ROLE OTELCOL_BIN OTEL_CONFIG_DIR OTEL_STATE_DIR
export OTEL_NGINX_ENDPOINT OTEL_PROMETHEUS_LISTEN OTEL_GATEWAY_ENDPOINT
export OTEL_LISTEN_ADDRESS OTEL_SERVER_NAME OTEL_INSTANCE_ID
export OTEL_CA_FILE OTEL_CERT_FILE OTEL_KEY_FILE

python3 - "$REPO_ROOT" "$output_dir" <<'PY'
import ipaddress
import json
import os
from pathlib import Path
import re
import shlex
import sys
from urllib.parse import urlsplit

repo, output = Path(sys.argv[1]), Path(sys.argv[2])
keys = (
    'OTEL_ROLE', 'OTELCOL_BIN', 'OTEL_CONFIG_DIR', 'OTEL_STATE_DIR',
    'OTEL_NGINX_ENDPOINT', 'OTEL_PROMETHEUS_LISTEN', 'OTEL_GATEWAY_ENDPOINT',
    'OTEL_LISTEN_ADDRESS', 'OTEL_SERVER_NAME', 'OTEL_INSTANCE_ID',
    'OTEL_CA_FILE', 'OTEL_CERT_FILE', 'OTEL_KEY_FILE',
)
values = {key: os.environ.get(key, '') for key in keys}

def fail(message):
    raise SystemExit('Error: ' + message)

def hostport(value, key, bind=False, loopback=False):
    try:
        u = urlsplit('//' + value)
        if not u.hostname or not u.port or u.path or u.query or u.fragment or u.username or u.password:
            raise ValueError()
        host = u.hostname
        if u.port < 1024:
            fail(key + ' must use an unprivileged port (1024–65535)')
        if '%' in host or not re.fullmatch(r'[A-Za-z0-9_.:-]+', host):
            raise ValueError()
        if host.endswith('.invalid') or host.upper().startswith('REPLACE'):
            fail(key + ' still contains a placeholder')
        if bind:
            address = ipaddress.ip_address(host)
            if address.is_unspecified or address.is_multicast:
                fail(key + ' requires one concrete unicast address, not a wildcard')
            if loopback and not address.is_loopback:
                fail(key + ' must stay on loopback')
        return host
    except ValueError:
        fail(key + ' must be host:port, or [IPv6]:port; bind addresses must be IPs')

for key in ('OTELCOL_BIN', 'OTEL_CONFIG_DIR', 'OTEL_STATE_DIR', 'OTEL_CA_FILE', 'OTEL_CERT_FILE', 'OTEL_KEY_FILE'):
    value = values[key]
    if not re.fullmatch(r'/[A-Za-z0-9_./-]+', value) or '..' in Path(value).parts or value == '/':
        fail(key + ' must be an absolute path without spaces, traversal or shell syntax')
    if value != str(Path(value)) or value.startswith('//'):
        fail(key + ' must be canonical, without repeated separators, dot components or trailing slash')
    if value.startswith(('/home/', '/root/', '/run/user/')):
        fail(key + ' is hidden by the service ProtectHome setting; use a system path such as /opt')

state = Path(values['OTEL_STATE_DIR'])
if len(state.parts) < 4:
    fail('OTEL_STATE_DIR must be a dedicated application directory, not a top-level system directory')
if values['OTEL_CONFIG_DIR'] in ('/etc', '/opt', '/var', '/var/lib', '/usr', '/usr/local', '/srv', '/tmp', '/run'):
    fail('OTEL_CONFIG_DIR must be a dedicated application directory')
for key in ('OTELCOL_BIN', 'OTEL_CONFIG_DIR', 'OTEL_CA_FILE', 'OTEL_CERT_FILE', 'OTEL_KEY_FILE'):
    path = Path(values[key])
    if path == state or state in path.parents:
        fail('OTEL_STATE_DIR must not contain executable code, configuration or TLS keys')
managed_files = [Path(values[key]) for key in ('OTELCOL_BIN', 'OTEL_CA_FILE', 'OTEL_CERT_FILE', 'OTEL_KEY_FILE')]
managed_files += [Path(values['OTEL_CONFIG_DIR']) / name for name in ('config.yaml', 'collector.env')]
managed_files.append(Path('/etc/systemd/system/otelcol-contrib.service'))
if len(set(managed_files)) != len(managed_files):
    fail('Executable, configuration, certificate, key and unit files need distinct paths')
for file in managed_files:
    if file in (Path(values['OTEL_CONFIG_DIR']), state):
        fail('An installation file must not also be a configuration or state directory')
    if file in state.parents:
        fail('An installation file must not be used as the state directory parent')
    if any(file in other.parents for other in managed_files if other != file):
        fail('An installation file must not be used as another file parent directory')

if values['OTEL_ROLE'] == 'sender':
    host = hostport(values['OTEL_GATEWAY_ENDPOINT'], 'OTEL_GATEWAY_ENDPOINT')
    values['OTEL_SERVER_NAME'] = values['OTEL_SERVER_NAME'] or host
    if not re.fullmatch(r'[A-Za-z0-9_.:-]+', values['OTEL_SERVER_NAME']):
        fail('OTEL_SERVER_NAME must be a certificate DNS name or IP, without wildcard')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}', values['OTEL_INSTANCE_ID']):
        fail('OTEL_INSTANCE_ID is required; use 1–128 letters, digits, dots, underscores, colons or hyphens')
    try:
        u = urlsplit(values['OTEL_NGINX_ENDPOINT'])
        if u.scheme != 'http' or not u.hostname or u.username or u.password or u.query or u.fragment:
            raise ValueError()
        if u.hostname != 'localhost' and not ipaddress.ip_address(u.hostname).is_loopback:
            raise ValueError()
        if u.port is not None and not 1 <= u.port <= 65535:
            raise ValueError()
        if not re.fullmatch(r'http://[A-Za-z0-9_./:\[\]-]+', values['OTEL_NGINX_ENDPOINT']):
            raise ValueError()
    except ValueError:
        fail('OTEL_NGINX_ENDPOINT must be an HTTP URL on loopback without credentials, query or fragment')
else:
    hostport(values['OTEL_LISTEN_ADDRESS'], 'OTEL_LISTEN_ADDRESS', bind=True)
    hostport(values['OTEL_PROMETHEUS_LISTEN'], 'OTEL_PROMETHEUS_LISTEN', bind=True, loopback=True)

if output.is_symlink() or (output.exists() and (not output.is_dir() or any(output.iterdir()))):
    fail('--output-dir must be new or empty, and must not be a symlink')
output.mkdir(mode=0o700, parents=True, exist_ok=True)
output_stat = output.stat()
if output_stat.st_uid != os.getuid() or output_stat.st_mode & 0o022:
    fail('--output-dir must belong to the current user and must not be writable by others')
template_dir = repo / 'examples/nginx-observability'
role = values['OTEL_ROLE']
(output / 'config.yaml').write_text((template_dir / f'collector-{role}.yaml').read_text())
relevant = ['OTEL_ROLE', 'OTEL_CA_FILE', 'OTEL_CERT_FILE', 'OTEL_KEY_FILE', 'OTEL_STATE_DIR']
relevant += (['OTEL_GATEWAY_ENDPOINT', 'OTEL_SERVER_NAME', 'OTEL_INSTANCE_ID', 'OTEL_NGINX_ENDPOINT']
             if role == 'sender' else ['OTEL_LISTEN_ADDRESS', 'OTEL_PROMETHEUS_LISTEN'])
(output / 'collector.env').write_text('# Generated systemd EnvironmentFile; no secrets inline.\n' + ''.join(
    f'{key}={json.dumps(values[key])}\n' for key in relevant
))
unit = (template_dir / 'otelcol-contrib.service.in').read_text()
for key in keys:
    unit = unit.replace('@' + key + '@', values[key])
if re.search(r'@[A-Z_]+@', unit):
    fail('Unresolved systemd template token')
(output / 'otelcol-contrib.service').write_text(unit)
preflight = (template_dir / 'preflight-install.sh.in').read_text()
for key in keys:
    preflight = preflight.replace('@' + key + '@', values[key])
if re.search(r'@[A-Z_]+@', preflight):
    fail('Unresolved installation preflight template token')
(output / 'preflight-install.sh').write_text(preflight)
if role == 'gateway':
    prometheus = (template_dir / 'prometheus.yml').read_text().replace(
        '127.0.0.1:9464', values['OTEL_PROMETHEUS_LISTEN'])
    (output / 'prometheus.yml').write_text(prometheus)

q = shlex.quote
cfg, data, binary = (values[k] for k in ('OTEL_CONFIG_DIR', 'OTEL_STATE_DIR', 'OTELCOL_BIN'))
tls_dirs = sorted({str(Path(values[k]).parent) for k in ('OTEL_CA_FILE', 'OTEL_CERT_FILE', 'OTEL_KEY_FILE')})
commands = [
    ': "${OTEL_EXTRACTED_BINARY:?Pfad zur zuvor per SHA256 geprüften Collector-Datei setzen}"',
    ': "${OTEL_CA_SOURCE:?Pfad zum CA-Zertifikat setzen}"',
    ': "${OTEL_CERT_SOURCE:?Pfad zum eigenen signierten Zertifikat setzen}"',
    ': "${OTEL_KEY_SOURCE:?Pfad zum eigenen privaten Schlüssel setzen}"',
    'sudo bash ./preflight-install.sh',
    'getent group otelcol >/dev/null || sudo groupadd --system otelcol',
    'id -u otelcol >/dev/null 2>&1 || sudo useradd --system --gid otelcol --no-create-home '
        + '--home-dir ' + q(data) + ' --shell /usr/sbin/nologin otelcol',
    'if [ ! -d ' + q(str(Path(binary).parent)) + ' ]; then sudo install -d -o root -g root -m 0755 '
        + q(str(Path(binary).parent)) + '; fi',
    *['if [ ! -d ' + q(p) + ' ]; then sudo install -d -o root -g otelcol -m 0750 ' + q(p) + '; fi'
      for p in sorted({cfg, *tls_dirs})],
    'sudo install -d -o otelcol -g otelcol -m 0700 ' + q(data),
    'sudo install -o root -g root -m 0755 "$OTEL_EXTRACTED_BINARY" ' + q(binary),
    'sudo install -o root -g otelcol -m 0640 config.yaml ' + q(cfg + '/config.yaml'),
    'sudo install -o root -g otelcol -m 0640 collector.env ' + q(cfg + '/collector.env'),
    'sudo install -o root -g otelcol -m 0640 "$OTEL_CA_SOURCE" ' + q(values['OTEL_CA_FILE']),
    'sudo install -o root -g otelcol -m 0640 "$OTEL_CERT_SOURCE" ' + q(values['OTEL_CERT_FILE']),
    'sudo install -o root -g otelcol -m 0640 "$OTEL_KEY_SOURCE" ' + q(values['OTEL_KEY_FILE']),
    'sudo install -o root -g root -m 0644 otelcol-contrib.service /etc/systemd/system/otelcol-contrib.service',
    'sudo systemd-analyze verify /etc/systemd/system/otelcol-contrib.service',
    'sudo systemctl daemon-reload',
    'sudo systemctl enable --now otelcol-contrib',
    'sudo systemctl status --no-pager otelcol-contrib',
    'sudo journalctl -u otelcol-contrib -n 50 --no-pager',
]
install_block = '\n'.join(['(', '  set -e', *['  ' + command for command in commands], ')'])
instructions = f'''# Installation: {role}

Diese Dateien wurden nur erzeugt. Auf dem Zielrechner aus diesem Verzeichnis
arbeiten. Binary zunächst wie in `examples/nginx-observability/README.de.md`
beschrieben herunterladen und prüfen; CA, Zertifikat und Schlüssel bereitstellen.
Die vier `OTEL_*_SOURCE`/`OTEL_EXTRACTED_BINARY`-Shellvariablen auf diese Dateien setzen.
Alle übergeordneten Verzeichnisse müssen für den Benutzer `otelcol` durchquerbar sein.
Vorhandene Code-/Konfigurations-/TLS-Verzeichnisse behalten ihre Eigentümer und
Modi; falls der Dienst sie nicht lesen kann, passende gezielte Leserechte einrichten.
Der erste Befehl prüft auf dem Zielhost Symlinks, Eigentümer und Schreibrechte,
ohne etwas zu ändern. Bei einem Fehler erst die konkrete Ursache prüfen; keine
pauschalen rekursiven Eigentümerwechsel an vorhandenen Verzeichnissen durchführen.

Bei bestehender Installation zuerst Konfiguration und Unit sichern. Die folgenden
Befehle ersetzen die Collector-Konfiguration dieser Rolle. Bei einem bereits laufenden
Dienst danach `sudo systemctl restart otelcol-contrib` ausführen; `enable --now`
startet einen bereits laufenden Dienst nicht neu.
Den Block als Ganzes verwenden: Seine Subshell beendet die Installation beim
ersten Fehler, insbesondere nach einem fehlgeschlagenen Zielpfad-Check.

```bash
{install_block}
```

`ExecStartPre` prüft Lesbarkeit der TLS-Dateien und die Collector-Konfiguration
unter dem Dienstbenutzer. Unpassende Zertifikate, fehlende Ziele und nicht belegbare
Empfangsadressen müssen vor Inbetriebnahme korrigiert werden. Eine erfolgreiche
Syntaxprüfung ersetzt den mTLS- und Metriktest nicht. Nur der Zustandspfad `{data}`
ist für `otelcol` beschreibbar; Code, Konfiguration und TLS-Schlüssel bleiben root-eigen.
'''
(output / 'INSTALL.de.md').write_text(instructions)
for file in output.iterdir():
    file.chmod(0o600)
print(f'Rendered {role} setup: {output.resolve()}')
print('No installation or service change performed. Follow INSTALL.de.md on the target host.')
PY
