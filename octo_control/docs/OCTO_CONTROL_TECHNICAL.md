# octo-control technische Dokumentation

Stand: 2026-05-01. Diese Dokumentation beschreibt den aktuellen Code im Repository
`/usr/local/bin/octo_control`. Grundlage sind die Python-Module unter `octo_control/`, die Tests unter
`tests/`, `pyproject.toml`, `Makefile`, `.flake8`, `.pre-commit-config.yaml`,
`requirements-dev.txt`, `label_overrides.tsv` und vorhandene Markdown-Dateien unter `md_daten/`.

Es wird nicht beschrieben, was ausserhalb des Codes beabsichtigt ist. Wenn ein Zweck oder ein
Betriebsdetail aus dem Code nicht sicher ableitbar ist, ist das als "im Code nicht eindeutig
erkennbar" markiert.

## 1. Überblick

`octo_control` ist ein Python-Programm, das in einem einzelnen Programmlauf Temperaturdaten aus
mehreren Quellen liest, daraus vier Lüfter-Ausgabewerte berechnet und diese per `liquidctl` auf
einen Aquacomputer-OCTO-kompatiblen Controller schreibt. Der Einstieg ist
`octo_control.__main__.main()` in `octo_control/__main__.py`; `python -m octo_control` ruft diese
Funktion über den Modul-Entry-Point auf.

Im Code sichtbare Hardware- und Tool-Bezüge:

- Linux `hwmon`/sysfs: `/sys/class/hwmon`, besonders `w83795`/`w83795adg` und `coretemp`
  (`octo_control/sysfs.py`, `octo_control/cpu.py`).
- Aquacomputer OCTO oder ein durch `liquidctl` steuerbares Gerät: `liquidctl status` und
  `liquidctl set fanN speed ...` (`octo_control/octo.py`).
- `lm-sensors`: CLI-Befehl `sensors` (`octo_control/sensors.py`).
- IPMI/BMC: `ipmitool -c sdr type Temperature`, Fallback `ipmitool sdr type Temperature` und
  Healthcheck `ipmitool mc info` (`octo_control/ipmi.py`, `octo_control/__main__.py`).
- Optionaler akustischer Alarm über `beep` oder Terminal-Bell (`octo_control/safety.py`).
- Optionaler Shutdown über `/sbin/shutdown -h now` (`octo_control/safety.py`,
  `octo_control/__main__.py`).

Das gelöste Problem ist im Code als Steuerkette sichtbar: `SYS_IPMI`, `RAM_MAX`, `CPU_MAX`, `CHIP`
und OCTO-Sensoren werden zu vier Lüftergruppen `FRONT`, `SOCK`, `CHIP` und `REAR` verarbeitet.
Welche konkrete Maschine oder welches konkrete Gehäuse damit betrieben werden soll, ist im Code
nicht eindeutig erkennbar; `label_overrides.tsv` zeigt jedoch einen aktuellen AUTO/USER-Bestand mit
`w83795adg-i2c-0-2f`, `coretemp-isa-0000/0001`, `r8169_*`, `jc42-*`, IPMI-DIMM-Sensoren und
OCTO-Sensoren.

## 2. Ausführungsmodi

Die CLI-Argumente werden in `octo_control/config.py::load_config()` ausgewertet.

### Virtuelle Umgebung / Bootstrap

Beim Import von `octo_control.__main__` wird `bootstrap.ensure_venv(sys.argv[1:])` ausgeführt.
Der Bootstrap erstellt bei Bedarf `.venv`, installiert `requirements.txt`, falls diese Datei
existiert, und re-execed das Programm in `.venv/bin/python`. Wenn `OCTO_CONTROL_VENV_MODE=off`
gesetzt ist, wird dieser Bootstrap übersprungen. Wenn `OCTO_CONTROL_VENV_MODE=require` gesetzt ist
und das Programm nicht aus der Ziel-venv läuft, beendet der Bootstrap den Start mit Hinweis auf den
venv-Python.

### Normaler Betrieb

Ohne Sonderflag führt `main()` genau einen Control-Zyklus aus. Es gibt im aktuellen Code keinen
internen Dauerloop. Ein wiederholter Betrieb muss daher durch einen externen Starter wie systemd,
cron oder ein anderes Scheduling erfolgen; die konkrete Produktions-Unit ist im Repository nicht
vorhanden.

Im normalen Live-Betrieb ist `dryrun=0`; `octo_control/octo.py::apply_outputs()` führt dann
`liquidctl set ...` aus.

### `--dry-run`

`--dry-run` setzt `cfg.dryrun = 1` und `cfg.debug = 1`. In `main()` wird der `CommandRunner` mit
`block_writes=True` angelegt. `CommandRunner.run()` blockiert Schreibbefehle, wenn
`classify_command()` sie als `write` klassifiziert. `apply_outputs()` loggt zusätzlich
`APPLY mode=DRYRUN writes_blocked=1` und gibt die geplanten `liquidctl set`-Befehle nur im Debuglog
aus.

Lesebefehle wie `sensors`, `ipmitool` und `liquidctl status` werden im Dry-Run weiterhin ausgeführt.

### `--debug`

`--debug` setzt `cfg.debug = 1`. `LoggerDE.log_dbg()` schreibt nur, wenn `debug == 1` oder
`log_level == "DEBUG"` ist. `--dry-run` und `--test` aktivieren Debug ebenfalls.

Sehr detailreiche sysfs-vs-sensors-Match-Kandidaten werden nicht durch normales `--debug`
aktiviert. Dafür gibt es die Umgebungsvariable `DEBUG_MATCHING=1`, die in `AppConfig.debug_matching`
landet und in `octo_control/sysfs.py::compare_sysfs_vs_sensors_alltemps()` ausgewertet wird.

### `--audit-only`

`--audit-only` setzt `cfg.audit_only = 1`. In `main()` wird dann kein Control-Zyklus ausgeführt.
Stattdessen läuft `_audit_phase()` und danach `_emit_calls()`. Der Exitcode wird durch
`_audit_exit_code()` bestimmt: ein fehlgeschlagener Audit ergibt Exitcode `3`, sofern vorher kein
anderer Fehlercode gesetzt war.

### `--seed-auto`

`--seed-auto` setzt `cfg.seed_auto = 1`. `LabelOverrides.load(seed_auto=True)` merkt diesen Wunsch,
und `LabelOverrides.rebuild_auto_file(seed_auto=True)` schreibt die AUTO-Sektion von
`label_overrides.tsv` aus den im aktuellen Lauf erkannten Keys neu. Ohne Seed wird die vorhandene
AUTO-Sektion beibehalten; neue Runtime-Keys werden dann nur mit Hinweis geloggt.

### Weitere CLI-Optionen

- `--test`: setzt `test=1` und `debug=1`. Fake-Werte werden nur angewendet, wenn `cfg.test == 1`.
- `--fake=KEY=VAL` und `--fake KEY=VAL`: fügt Einträge zu `cfg.fakes` hinzu. Unterstützte Keys sind
  in `fan_control._apply_fakes()` sichtbar, z. B. `SYS_IPMI`, `RAM_MAX`, `OCTO_S1`, `OCTO_S2`,
  `CPU_MAX`, `DIO`, `FRONT_SRC`, `REAR_SRC`, `CHIP_SRC`, `SOCK_SRC`.
- `--hardware-check`: setzt `hardware_check=1`; `main()` führt `_run_hardware_check()` aus und
  überspringt den Control-Pfad.
- `--with-audit`: setzt `enable_postrun_audit=1`; nach einem Control-Zyklus läuft zusätzlich die
  Audit-Phase.
- `--no-audit`: setzt `enable_postrun_audit=0`.
- `--log=PFAD`: setzt `cfg.log_file`.
- `--log-level=LEVEL`: setzt `cfg.log_level`.
- `--color=always|never|auto`: setzt die Farbausgabe.

## 3. Ablauf des Control-Zyklus

Die Phasenliste steht als `PHASES` in `octo_control/__main__.py`.

### Phase 1: State laden

`state.load_state()` liest `cfg.state_file`, Default `/run/octo-control.state`. Der State enthält
unter anderem `SYS_IPMI`, `RAM_MAX`, `REAR_ON`, `OVER_COUNT`, `PANIC_COUNT`, letzte Ausgabewerte,
Apply-Status und Sensorfault-Shutdown-Felder. Bei stale State (`Alter > STALE_SECS`) werden volatile
Felder verworfen. Safety-kritische Felder `SENSORFAULT_CRITICAL_COUNT`,
`SENSORFAULT_CRITICAL_LAST_TS` und `SHUTDOWN_ARMED` werden vor der Stale-Prüfung geladen und
bleiben laut Tests auch bei stale State erhalten.

### Phase 2: Lock

`FileLock.acquire_nonblocking()` öffnet `cfg.lock_file`, Default `/run/octo-control.lock`, und setzt
`fcntl.LOCK_EX | LOCK_NB`. Bei Lock-Kollision werden die folgenden Phasen nur als `SKIP
reason=lock_collision` geloggt; der Rückgabecode ist `0`. Tests sichern ab, dass in diesem Fall kein
Audit im normalen Control-Modus läuft.

### Phase 2.5: Label Overrides

`LabelOverrides.load()` liest `label_overrides.tsv`, trennt `[AUTO]` und `[USER]`, baut Alias-Mapping
und erstellt Summary-/Hilfetabellen. Während der späteren Sensor-Tabellen werden erkannte Keys als
AUTO-Kandidaten registriert und USER-Overrides angewendet.

### Phase 3: Hot Path (sysfs + liquidctl)

`sysfs.hot_path_read()` entdeckt `/sys/class/hwmon/hwmon*`, wählt einen w83795-Hwmon, liest
`temp*_input` und wertet w83795-0-Grad-Fehler aus. Parallel im selben Hot-Path liest
`octo.read_octo_sensors_1_2_c()` `liquidctl status` und extrahiert OCTO Sensor 1/2.

Danach werden SYSFS-, SYSFS_ALIAS- und OCTO-Labeltabellen ausgegeben.

### Phase 4: Cold Path (sensors + IPMI)

`_refresh_sensors_plain_with_policy()` entscheidet, ob `sensors` aufgerufen wird oder ob der
`sensors_plain`-Cache verwendet wird. Die Entscheidung hängt von Prozessstatus (`pgrep`/`ps`),
Cache-Alter, Hard-Stale, sysfs-Status und sysfs-vs-sensors-Delta ab.

`_refresh_ipmi_dimms_with_policy()` entscheidet analog für den `ipmi_dimms`-Cache, allerdings mit
Soft-Stale, Hard-Stale, Min-Refresh und Failure-Backoff.

Die Raw-Caches werden danach über `LoggerDE.log_raw_block()` ausgegeben, begrenzt durch
`RAW_MAX_LINES` und `RAW_MAX_CHARS`.

### Phase 5: Parsing & Prioritäten

Die Phase verarbeitet:

- `sensors`-Labeltabelle über `parse_sensors_label_records()`.
- IPMI-Tabelle über `parse_ipmi_temp_records()`.
- DIMM-Auswertung über `process_dimm_data()` und `dimm_health_check()`.
- `RAM_MAX` aus IPMI-DIMM-Maximum, nur wenn IPMI-Control nicht hard-stale ist.
- `SYS_IPMI` über `_choose_sys_priority()`: sysfs, dann IPMI, dann sensors.
- `CHIP` über `_choose_chip_source()`: sysfs, dann sensors.
- `CPU_MAX` später über `compute_cpu_values()`.

Nach der Prioritätsentscheidung läuft die ausführliche sysfs-vs-sensors-Diagnose
`compare_sysfs_vs_sensors_alltemps()`.

### Phase 6: Healthchecks

`_emit_sysfs_health()` liest live `temp1_input` und `temp5_input` aus der ausgewählten sysfs-Basis.
Wenn `sysfs_res.sysfs_invalid == 1`, wird `HEALTH sysfs=INVALID reason=...` geloggt. Andernfalls
wird bei lesbaren Werten `HEALTH sysfs=OK temp1=... temp5=...` ausgegeben.

Der BMC-Healthcheck `ipmitool mc info` wird nur ausgeführt, wenn `sensors_refreshed == 1`; sonst
steht im Log `HEALTH bmc=SKIP reason=no_refresh`.

### Phase Delta Analysis

`_emit_delta_table()` bekommt explizite Paare. Echte WARN/ERR-Bewertung erfolgt für:

- `SYSFS_SYS vs IPMI_SYS`
- `SYSFS_SYS vs SENS_SYS`
- `SYSFS_CHIP vs SENS_CHIP`

Weitere Paare wie `CHIP vs SYSFS_SYS`, `OCTO1 vs SYSFS_SYS`, `RAM_MAX vs SYSFS_SYS` und ähnliche
werden mit Modus `"context"` übergeben. Kontextzeilen werden als `CONTEXT` geloggt und nicht zu
`ERR`, auch bei grossen Unterschieden.

### Phase 7: Lüfterentscheidung & Apply

`compute_fan_outputs()` erzeugt eine `FanDecision`. Danach greifen:

- `apply_sensor_failures()`
- `evaluate_critical_and_shutdown()`
- Detail-Logs über `_emit_fan_detail_logs()`
- `apply_outputs()` für `liquidctl set ...`
- Laufzeitwächter `_apply_cycle_runtime_guards()`
- Persistenz über `_persist_apply_outcome()`

Wenn `enable_postrun_audit == 1`, folgt danach die Audit-Phase. Sonst wird `AUDIT skipped
mode=control enable_postrun_audit=0` geloggt.

### Audit-Phase

Die Audit-Phase läuft im `--audit-only`-Modus oder nach dem Control-Zyklus bei `--with-audit` bzw.
`ENABLE_POSTRUN_AUDIT=1`. Sie ruft `postrun_checks.run_post_run_checks()` auf.

## 4. Sensorquellen

### sysfs / hwmon

Code: `octo_control/sysfs.py`.

Verwendete Pfade:

- `/sys/class/hwmon/hwmon*/name`
- `/sys/class/hwmon/hwmon*/device/name`
- `/sys/class/hwmon/hwmon*/temp*_input`
- `/sys/class/hwmon/hwmon*/device/temp*_input`
- optional `tempN_label`

`_discover_hwmons()` loggt pro hwmon Name, Device-Name und Anzahl der Temp-Dateien. `_select_base()`
bevorzugt die Hwmon-Root, wenn dort `temp*_input` liegt, sonst `device`, sonst Root ohne
Temperaturdateien. `_read_all_temps_for_base()` liest `temp*_input`, wandelt Milligrad Celsius mit
`to_celsius_from_milli()` in Celsius-Strings und zählt Fehler.

Aus `temp1_input`, `temp5_input`, `temp7_input`, `temp8_input` entstehen Rollen:

- `temp1_input`: `CHIPSET`
- `temp5_input`: `SYS`
- `temp7_input`, `temp8_input`: `PECI_HINT`
- sonst `UNKNOWN`

Für CPU-Werte wird sysfs separat in `cpu.read_coretemp_hwmon_maxima_sysfs()` gelesen: alle
`hwmon*` mit `name == "coretemp"` werden nach `temp*_input` durchsucht, pro Hwmon wird das Maximum
genommen, dann nach Temperatur sortiert.

Cache/TTL: sysfs selbst wird nicht als Cachedatei gespeichert. Sysfs wird im Hot-Path jedes Mal
gelesen.

Fehlerverhalten:

- Nicht lesbare Dateien erzeugen `error="read_failed"`.
- Nicht numerische Inhalte erzeugen `error="not_numeric"`.
- Unplausible Werte werden nicht als Steuerwerte verwendet, weil `is_plausible_temp_c()` -10 bis
  120 Grad Celsius fordert.
- w83795-Nullwerte haben eine zusätzliche Fehlerlogik, siehe Abschnitt 6.

### liquidctl / OCTO

Code: `octo_control/octo.py`.

Gelesen wird:

```text
liquidctl status
```

`read_octo_sensors_1_2_c()` sucht Zeilen, die `cfg.octo_sensor1_label` bzw.
`cfg.octo_sensor2_label` enthalten. Defaults sind `Sensor 1` und `Sensor 2`. Aus der gefundenen
Zeile wird die letzte Temperatur vor `°C` extrahiert. Plausible Werte werden zu `octo1_ci` und
`octo2_ci` gerundet.

Cache/TTL: kein Cache im Code. `liquidctl status` läuft im Hot-Path jedes Mal.

Fehlerverhalten:

- Rückgabecode ungleich 0 loggt einen Fehler und liefert `octo_ok=0`.
- Wenn keine Temperatur aus Sensor 1/2 extrahiert werden kann, wird ein Parsing-Fehler geloggt.

### lm-sensors

Code: `octo_control/sensors.py`, Policy in `octo_control/__main__.py`.

Gelesen wird:

```text
sensors
```

Der Output wird als `sensors_plain` in `CacheManager` gespeichert. `refresh_sensors_plain_cache()`
verwendet `stdout`, wenn vorhanden. Wenn `stderr` vorhanden ist, wird es geloggt und als RAW-Block
ausgegeben. Kritische stderr-Fälle sind:

- Text enthält `Can't read`
- Text enthält `ERROR:`
- oder stderr ist vorhanden und stdout ist leer

Wenn `SENSORS_STDERR_IS_CRITICAL=1` und kein nutzbarer stdout vorhanden ist, wird
`SensorsCriticalStderrError` geworfen. `_handle_sensors_critical_stderr()` bricht den Zyklus ab,
beeped einmal und kann optional Shutdown auslösen.

Parsing:

- `parse_sensors_label_records()` erzeugt Labeltabellen-Records mit Keys
  `SENSORS:<section>|<adapter>|<field>`.
- `build_sensors_plain_records()` extrahiert `tempN`-Zeilen für Vergleich und Fallback.
- `parse_cpu_cores_from_sensors_plain()` extrahiert `Core N` aus `coretemp-isa-*`.
- `parse_temp_from_sensors_plain(raw, want, hint)` sucht `temp<want>` bevorzugt in einem Chip oder
  Adapter, der den Hint enthält.

Cache/TTL:

- Cachedatei: `CACHE_DIR/sensors_plain.cache`.
- Datenformat: Header `ts=`, `ok=`, `ttl=`, `meta_*`, danach Payload zwischen
  `data<<'__CACHE_EOF__'` und `__CACHE_EOF__`.
- `SENSORS_REFRESH_MIN_INTERVAL_SECS` verhindert zu häufige Refreshes.
- `SENSORS_PLAIN_HARD_STALE_SECS` erzwingt Refresh bei Hard-Stale.
- Bei Timeout oder nicht nutzbarem Refresh bleibt ein vorheriger valider Cache erhalten.

### IPMI / ipmitool SDR

Code: `octo_control/ipmi.py`, Policy in `octo_control/__main__.py`.

Primärbefehl:

```text
ipmitool -c sdr type Temperature
```

Fallback:

```text
ipmitool sdr type Temperature
```

`parse_ipmi_temp_records()` kann CSV-Output und pipe-separierten Output parsen. Valid sind
Temperaturwerte, wenn Status `ok` ist und der Reading-Text dem Muster `<Zahl> degrees C` entspricht.

Systemtemperatur:

- Ein Record ist Systemtemperatur, wenn der normalisierte Feldname in
  `{systemtemp, systemtemperature, systemp}` liegt.

DIMM-Temperaturen:

- Ein Record ist DIMM, wenn das Feld mit `P<Ziffer>-DIMM` beginnt.
- `parse_dimm_max_from_ipmi_cache()` liefert das Maximum der validen DIMM-Werte.
- `parse_dimms_list_from_ipmi_cache()` liefert pro DIMM entweder Temperatur oder `NA`.

Cache/TTL:

- Cachedatei: `CACHE_DIR/ipmi_dimms.cache`.
- `IPMI_SOFT_STALE_SECS`: unterhalb davon wird Cache als frisch behandelt.
- Zwischen Soft- und Hard-Stale wird Cache bevorzugt weiterverwendet.
- `IPMI_HARD_STALE_SECS`: ab diesem Alter wird Refresh versucht.
- `IPMI_MIN_REFRESH_INTERVAL_SECS`: Guard gegen zu häufige Refreshes.
- `IPMI_FAILURE_BACKOFF_SECS`: invalider Cache wird innerhalb des Backoff-Fensters nicht erneut
  refreshed.
- In `--dry-run` erzwingt die Policy einen IPMI-Refresh.

Fehlerverhalten:

- Wenn Primärlauf nicht brauchbar ist, wird der Fallback versucht.
- Wenn Refresh fehlschlägt, aber vorher ein valider Cache existierte, kann die Policy den alten
  Cache weiterverwenden.
- Hard-stale IPMI-Werte werden in Phase 5 für die Regelung verworfen.

## 5. Prioritäts- und Fallback-Logik

### SYS

Code: `octo_control/__main__.py::_choose_sys_priority()`.

Reihenfolge:

1. sysfs `temp5_input`, wenn `sysfs_res.sys_ci >= 0` und sysfs nicht invalid ist.
2. IPMI-Systemtemperatur, wenn IPMI-Control erlaubt ist.
3. sensors `SYS` aus Labeltabelle oder `temp5` aus dem w83795-sensors-Hint.
4. `-1`, Quelle `none`.

Wenn sysfs wegen w83795-Zero-Fault invalid ist, wird sysfs bewusst auf `-1` gesetzt und die
Begründung enthält `sysfs ungueltig (<reason>)`.

### CHIP

Code: `octo_control/__main__.py::_choose_chip_source()`.

Reihenfolge:

1. sysfs `temp1_input`, wenn `chip_ci >= 0` und sysfs nicht invalid ist.
2. sensors `temp1` aus dem w83795-sensors-Hint.
3. `-1`, Quelle `none`.

### CPU_MAX

Code: `octo_control/cpu.py::compute_cpu_values()`.

Reihenfolge:

1. sysfs `coretemp`: pro `hwmon*` mit `name == "coretemp"` wird das Maximum aller plausiblen
   `temp*_input` gesucht.
2. Fallback `sensors_plain` über `coretemp-isa-0000` und `coretemp-isa-0001`, wenn sysfs keinen
   Wert liefert.
3. Wenn auch der Fallback keinen positiven Wert liefert, wird ein Fehler geloggt und ein Error-Beep
   ausgelöst.

### RAM_MAX

Code: `octo_control/dimm.py::process_dimm_data()` und
`octo_control/ipmi.py::parse_dimm_max_from_ipmi_cache()`.

`RAM_MAX` kommt aus dem Maximum valider IPMI-DIMM-Records. Im Control-Pfad wird der Wert nur
verwendet, wenn der IPMI-Cache `ok=1` ist und `_ipmi_control_freshness()` nicht `HARD_STALE`
zurückgibt.

### Stale Cache

`sensors_plain`:

- Junge valide Caches unter `SENSORS_REFRESH_MIN_INTERVAL_SECS` werden verwendet.
- Hard-stale Cache ab `SENSORS_PLAIN_HARD_STALE_SECS` wird refreshed.
- Bei grosser sysfs-vs-sensors-Abweichung über `SENSORS_SYSFS_MAX_DELTA_C` wird refreshed.
- Wenn sysfs fehlt oder invalid ist, wird refreshed.
- Wenn ein `sensors`-Prozess bereits läuft und kein valider Cache existiert, bricht der Zyklus mit
  Code `1` ab.

`ipmi_dimms`:

- Fresh/soft-stale Cache wird verwendet.
- Hard-stale triggert Refresh.
- Invalider Cache innerhalb `IPMI_FAILURE_BACKOFF_SECS` wird nicht refreshed.
- Refresh-Fehler kann zu `REFRESH_FAIL_REUSE` führen, wenn vorher valider Cache existierte.

## 6. w83795adg Handling

### Auswahl des hwmon

Code: `octo_control/sysfs.py::_select_w83795_hwmon()`.

Auswahl:

1. `SYSFS_W83795_HWMON_OVERRIDE`, wenn gesetzt und nutzbar. Zeigt der Override auf `device`, wird
   der Parent-Hwmon gewählt.
2. Regex-Match `w83795|w83795adg` gegen `hwmon/name` oder `device/name`.
3. Fallback: bester Kandidat nach `_score_candidate()`, bewertet unter anderem vorhandene
   `temp1_input`, `temp5_input`, Anzahl Temperaturen und Hwmon-Index.

Welche physische Bedeutung alle w83795-Kanäle ausserhalb der hart kodierten Rollen haben, ist im
Code nicht eindeutig erkennbar.

### Bedeutung von temp1/temp5/temp7/temp8

Im Code:

- sysfs `temp1_input`: `CHIPSET`, Defaultname `PCH`.
- sysfs `temp5_input`: `SYS`, Defaultname `SYS`.
- sysfs `temp7_input`, `temp8_input`: `PECI_HINT`, Defaultname `PECI`.
- sensors `w83795... temp1`: `CHIPSET`, Defaultname `PCH`.
- sensors `w83795... temp5`: `SYS`, Defaultname `SYS`.
- sensors `w83795... temp7/temp8`: `PECI_HINT`, Defaultname `PECI`.

### 0-Grad-Fault Detection

Relevante Felder sind in `_W83795_ZERO_FAULT_FIELDS` definiert:

```text
temp1_input, temp5_input, temp7_input, temp8_input
```

Ein 0.0-Grad-Wert auf einem dieser Felder ist verdächtig, wenn er nicht allowlisted ist.
`SysfsZeroFaultResult.invalid` wird `1`, wenn mindestens zwei unterschiedliche verdächtige Felder
gefunden wurden.

Verhalten:

- Ein einzelner nicht allowlisteter 0-Grad-Wert wird nicht in `res.w_t` aufgenommen.
- Ein einzelner nicht allowlisteter 0-Grad-Wert loggt `SYSFS_ZERO_SUSPICIOUS`, invalidiert aber die
  gesamte sysfs-Quelle nicht.
- Zwei oder mehr nicht allowlistete relevante 0-Grad-Felder loggen `SYSFS_INVALID
  reason=zero_values_w83795adg` und invalidieren sysfs für CHIP/SYS-Steuerwerte.
- `HEALTH sysfs=INVALID reason=zero_values_w83795adg ...` wird ausgegeben, nicht
  `HEALTH sysfs=OK temp1=0 temp5=0`.

### `SYSFS_W83795_ZERO_ALLOWLIST`

Config: `AppConfig.sysfs_w83795_zero_allowlist`, ENV `SYSFS_W83795_ZERO_ALLOWLIST`.

Format: kommagetrennte Tokens.

- Canonical Keys: `SYSFS:hwmon13:temp7_input`
- Feldnamen: `temp7_input`

Canonical Keys werden zuerst geprüft. Feldnamen sind eine Convenience-Fallback-Regel und gelten
über Hwmon-Instanzen hinweg.

### Fallback-Verhalten

Wenn sysfs invalid ist, setzt der Control-Pfad `sys_sysfs = -1` und `sysfs_chip_i = -1`. Danach
greifen die normalen Prioritäten: SYS fällt auf IPMI oder sensors zurück; CHIP fällt auf
w83795-sensors `temp1` zurück, wenn plausibel.

## 7. Label Override System

Code: `octo_control/labels.py` und Labeltabellen-Erzeugung in `octo_control/__main__.py`.

### Datei-Format

`label_overrides.tsv` besteht aus:

- Kommentar-Header.
- `[AUTO]`-Sektion.
- TSV-Header `KEY SOURCE UNIQUE_ID DEFAULT_NAME_DE ROLE NOTE`.
- `[USER]`-Sektion mit gleichem TSV-Header.

Zusätzlich akzeptiert der Parser in `[USER]` Kurzformen:

```text
temp1_input=Mein PCH
temp1_input ROLE=CHIPSET
temp1_input DEFAULT_NAME_DE=Mein PCH ROLE=CHIPSET
```

Tab-separierte USER-Zeilen können Quelle, Unique-ID, Namen, Rolle und Note direkt setzen.

### USER vs AUTO

- AUTO wird aus erkannten Runtime-Keys aufgebaut und dient als Referenz.
- USER überschreibt Name und/oder Rolle, wenn der USER-Key zum canonical Key oder zu einem
  eindeutigen Alias passt.
- `LabelOverrides.rebuild_auto_file()` schreibt AUTO und USER zurück. Ohne `--seed-auto` wird eine
  vorhandene AUTO-Sektion nicht automatisch um neue Runtime-Keys ergänzt.

### Canonical SYSFS Keys

Canonical SYSFS Keys haben die Form:

```text
SYSFS:hwmon13:temp1_input
```

Diese Keys werden in `_emit_sysfs_label_table()` aus ausgewähltem Hwmon und Feld erzeugt. Sie sind
für kritische Entscheidungen eindeutig, weil sie den konkreten Hwmon enthalten.

### Ambiguous Aliases

Kurzalias-Beispiele:

```text
temp1_input
SYSFS:temp1_input
```

`_build_sysfs_alias_map()` prüft für Felder der ausgewählten w83795-Quelle, ob genau ein sysfs-Pfad
im gesamten `/sys/class/hwmon` existiert und ob dieser Pfad zur ausgewählten Quelle gehört. Wenn ein
Alias auf mehrere Pfade passt, wird er als ambiguous registriert und nicht zu `alias_rows` und nicht
zu `aliases_by_field` hinzugefügt.

Eine Warnung `SYSFS Alias nicht eindeutig ...` wird nur ausgegeben, wenn der USER-Bereich tatsächlich
einen ambiguous Alias enthält. Dann enthält die Warnung einen Hinweis wie:

```text
hint="use canonical key SYSFS:hwmon13:temp1_input"
```

Wenn der USER-Bereich den canonical Key `SYSFS:hwmon13:temp1_input` verwendet, wird kein
Ambiguity-Warnlog erzeugt und der Override wird angewendet. Tests sichern diese Fälle ab.

Warum `temp1_input` problematisch ist: Das Feld kann in mehreren hwmon-Instanzen existieren. Ohne
Hwmon-Anteil kann der Code nicht eindeutig entscheiden, welcher sysfs-Sensor gemeint ist.

## 8. Lüftersteuerung

Code: `octo_control/fan_control.py::compute_fan_outputs`,
`octo_control/safety.py::apply_sensor_failures`,
`octo_control/safety.py::evaluate_critical_and_shutdown` und
`octo_control/octo.py::apply_outputs`.

### Gesamt-Ablauf der Lüfterentscheidung

Die eigentliche Kurvenentscheidung wird in
`octo_control/fan_control.py::compute_fan_outputs()` berechnet. `main()` baut dafür ein
`ControlInputs`-Objekt mit bereits priorisierten oder vorher berechneten Werten:

| Eingabe | Herkunft im Hauptpfad | Verwendung in der Lüfterentscheidung |
|---|---|---|
| `SYS_IPMI` | Ergebnis von `_choose_sys_priority()`: sysfs `temp5_input`, sonst IPMI System Temp, sonst sensors `SYS`/`temp5` | Teil von `FRONT_SRC` und `REAR_SRC` |
| `RAM_MAX` | Maximum valider IPMI-DIMM-Temperaturen aus `process_dimm_data()`; hard-stale IPMI wird verworfen | Teil von `FRONT_SRC` und `REAR_SRC` |
| `CPU_MAX` | `compute_cpu_values()`: bevorzugt sysfs `coretemp`, fallback `sensors_plain` | direkte Quelle fuer `SOCK` |
| `CHIP` | Ergebnis von `_choose_chip_source()`: sysfs `temp1_input`, sonst w83795-sensors `temp1` | direkte Quelle fuer `CHIP`; ausserdem Boost-Quelle |
| `OCTO_S1` | `read_octo_sensors_1_2_c()` aus `liquidctl status` | nicht in der normalen Kurve, aber in der Chip-Domain-Safety |
| `OCTO_S2` | `read_octo_sensors_1_2_c()` aus `liquidctl status` | Teil von `FRONT_SRC` und `REAR_SRC` |
| `DIO` | Im aktuellen `main()` wird `dio = chip_src` gesetzt | in der Chip-Domain-Safety; eine separate DIO-Quelle ist im Hauptpfad nicht eindeutig erkennbar |
| `state.rear_on` | `MainState`, geladen aus `STATE` | speichert, ob REAR-Hysterese aktiv ist |
| `state.chipset_last` | `MainState`, geladen aus `STATE` | letzter gesetzter CHIP/Fan4-Prozentwert fuer Hysterese/Hold |
| `state.chipset_last_ts` | `MainState`, geladen aus `STATE` | Zeitpunkt der letzten CHIP-Wert-Aenderung |

Der Ablauf im Code:

1. `compute_fan_outputs()` kopiert die Eingangswerte in eine neue `FanDecision`.
2. Chip-Boost wird anhand von `chip_src` berechnet (`BOOST1`, `BOOST2`, `BOOST3`).
3. `FRONT_SRC`, `SOCK_SRC`, `REAR_SRC` und `CHIP`-Quelle werden gesetzt.
4. Im Testmodus koennen `--fake`-Werte einzelne Quellen ueberschreiben.
5. Normale Kurven berechnen `front`, `sock`, `chipset`, `rear`.
6. `apply_sensor_failures()` kann diese Werte bei fehlenden Sensoren auf Safe-Werte ueberschreiben.
7. `evaluate_critical_and_shutdown()` kann bei Blindflight, Sensorfault mit kritischen
   Zusatzbedingungen oder anhaltender Uebertemperatur alle vier Gruppen auf 100 Prozent setzen.
8. `apply_outputs()` schreibt die finalen Werte per `liquidctl` oder loggt sie im Dry-Run.

### FRONT-Entscheidung

Code: `octo_control/fan_control.py::compute_fan_outputs`.

`FRONT_SRC` wird mit `_pick_max_valid([SYS_IPMI, RAM_MAX, OCTO_S2])` bestimmt. `_pick_max_valid()`
ignoriert Werte, die `is_temp_ok()` nicht akzeptiert; gueltig sind Integer-Werte `>= 0`.

Rolle der Quellen:

| Quelle | Rolle fuer FRONT |
|---|---|
| `SYS_IPMI` | Systemtemperatur nach Prioritaet sysfs/IPMI/sensors |
| `RAM_MAX` | hoechste valide IPMI-DIMM-Temperatur |
| `OCTO_S2` | zweiter OCTO-Sensor aus `liquidctl status` |

Normale FRONT-Kurve:

| Bedingung auf `FRONT_SRC` | Ergebnis vor Boost/Safety |
|---|---:|
| ungueltig | `FRONT_MIN` |
| `< 50` | `FRONT_MIN` |
| `< 55` | `55` |
| `< 60` | `65` |
| `< 65` | `75` |
| `>= 65` | `100` |

Nach der Kurve kann Chip-Boost `front_boost_min` setzen. Wenn `front_boost_min > front`, wird
`front` auf diesen Mindestwert angehoben. Danach wird noch einmal auf mindestens `FRONT_MIN`
begrenzt.

Bei ungueltigem `FRONT_SRC` setzt die normale Kurve zunaechst `FRONT_MIN`. Danach ueberschreibt
`apply_sensor_failures()` die Gruppe auf `SAFE_FRONT`, weil `is_temp_ok(decision.front_src)` false
ist.

### SOCK-Entscheidung

Code: `octo_control/fan_control.py::compute_fan_outputs`.

`SOCK_SRC` ist direkt `CPU_MAX`. `main()` bezieht `CPU_MAX` aus
`octo_control/cpu.py::compute_cpu_values()`: bevorzugt aus sysfs-`coretemp`, bei fehlendem sysfs-Wert
aus `sensors_plain`. Eine weitere Begruendung, warum genau CPU_MAX die SOCK-Gruppe steuert, ist im
Code nicht enthalten.

Normale SOCK-Kurve:

| Bedingung auf `SOCK_SRC` / `CPU_MAX` | Ergebnis vor Safety |
|---|---:|
| ungueltig | `SOCK_MIN` |
| `< 40` | `SOCK_MIN` |
| `< 50` | `30` |
| `< 60` | `50` |
| `< 70` | `70` |
| `>= 70` | `100` |

Wenn `CPU_MAX` fehlt oder ungueltig ist, setzt die normale Kurve zunaechst `SOCK_MIN`.
`apply_sensor_failures()` ueberschreibt danach auf `SAFE_SOCK`, weil `sock_src` ungueltig ist.

### CHIP-Entscheidung

Code: `octo_control/fan_control.py::compute_fan_outputs`.

Die CHIP-Quelle ist `chip_src`. Sie wird im Hauptpfad durch `_choose_chip_source()` bestimmt:

1. sysfs `temp1_input`, wenn sysfs gueltig ist und einen plausiblen Wert liefert.
2. sensors `temp1` aus dem w83795-sensors-Block, wenn sysfs fehlt oder invalid ist.
3. `-1`, wenn keine plausible Quelle existiert.

Chip-Boost wird vor den Kurven anhand von `chip_src` berechnet:

| Bedingung auf `chip_src` | Wirkung |
|---|---|
| `>= BOOST1` | `rear_boost_min = 70` |
| `>= BOOST2` | `rear_boost_min = 85`, `front_boost_min = 55` |
| `>= BOOST3` | `chip_force_100 = 1`, `rear_boost_min = 100`, `front_boost_min = 70` |

Die Bedingungen stehen als `if`/`elif` im Code. Dadurch gilt immer nur die hoechste passende Stufe.

Normale CHIP-Zielkurve, wenn `chip_force_100 != 1`:

| Bedingung auf `chip_src` | Zielwert |
|---|---:|
| ungueltig | `CHIP_MIN` |
| `< 45` | `CHIP_MIN` |
| `< 55` | `50` |
| `< 65` | `75` |
| `>= 65` | `100` |

Hysterese und Hold:

- Wenn `state.chipset_last <= 0`, initialisiert der Code `state.chipset_last = CHIP_MIN` und
  `state.chipset_last_ts = now_epoch`.
- Bei steigender Zielstufe wird nicht sofort bei der Basisgrenze gewechselt, sondern erst bei
  `Schwelle + CHIP_HYST`:
  - Ziel 50 erst ab `chip_src >= 45 + CHIP_HYST`.
  - Ziel 75 erst ab `chip_src >= 55 + CHIP_HYST`.
  - Ziel 100 erst ab `chip_src >= 65 + CHIP_HYST`.
- Bei fallender Zielstufe muss `age = now_epoch - state.chipset_last_ts` mindestens
  `CHIP_DOWN_HOLD` sein. Erst dann prueft der Code die Rueckschaltschwelle:
  - von 100 herunter nur bei `chip_src <= 65 - CHIP_HYST`.
  - von 75 herunter nur bei `chip_src <= 55 - CHIP_HYST`.
  - von 50 herunter nur bei `chip_src <= 45 - CHIP_HYST`.
- Wenn der neue CHIP-Wert vom gespeicherten `state.chipset_last` abweicht, aktualisiert der Code
  `state.chipset_last` und `state.chipset_last_ts`.

Wenn `chip_force_100 == 1`, setzt der Code `chipset = 100` und aktualisiert
`state.chipset_last` sowie `state.chipset_last_ts` sofort.

`SAFE_CHIP` wird nicht direkt durch ungueltiges `chip_src` allein gesetzt. In
`apply_sensor_failures()` wird `SAFE_CHIP` gesetzt, wenn sowohl `decision.dio` als auch
`decision.octo_s1` ungueltig sind. Im aktuellen Hauptpfad ist `dio = chip_src`; damit haengt die
Chip-Domain-Safety im Hauptpfad von `CHIP` und `OCTO_S1` ab.

### REAR-Entscheidung

Code: `octo_control/fan_control.py::compute_fan_outputs`.

`REAR_SRC` wird wie `FRONT_SRC` mit `_pick_max_valid([SYS_IPMI, RAM_MAX, OCTO_S2])` bestimmt.

Rolle der Quellen:

| Quelle | Rolle fuer REAR |
|---|---|
| `SYS_IPMI` | Systemtemperatur nach Prioritaet sysfs/IPMI/sensors |
| `RAM_MAX` | hoechste valide IPMI-DIMM-Temperatur |
| `OCTO_S2` | zweiter OCTO-Sensor aus `liquidctl status` |

`state.rear_on` ist die Hysterese-Speicherung:

- Wenn `state.rear_on == 0` und `rear_src >= REAR_ON_TH`, setzt der Code `state.rear_on = 1`.
- Wenn `state.rear_on == 1` und `rear_src <= REAR_OFF_TH`, setzt der Code `state.rear_on = 0`.
- `state.rear_on` wird spaeter ueber `save_state()` im Statefile gespeichert.

Wenn `state.rear_on == 0`, ist `rear = 0`, unabhaengig von der normalen aktiven Kurve. Wenn
`state.rear_on == 1`, gilt:

| Bedingung auf `REAR_SRC` | Ergebnis vor Boost/Safety |
|---|---:|
| ungueltig | `REAR_MIN` |
| `< 60` | `40` |
| `< 65` | `50` |
| `< 70` | `70` |
| `>= 70` | `100` |

Danach kann Chip-Boost `rear_boost_min` setzen. Wenn `rear_boost_min > rear`, wird `rear` auf diesen
Mindestwert angehoben.

Bei ungueltigem `REAR_SRC` setzt `apply_sensor_failures()` `rear = SAFE_REAR` und
`state.rear_on = 1`.

### Sensorfault- und Sicherheitslogik

Code: `octo_control/safety.py::apply_sensor_failures` und
`octo_control/safety.py::evaluate_critical_and_shutdown`.

`apply_sensor_failures()` laeuft nach der normalen Kurvenberechnung und kann Werte ueberschreiben:

| Fehlerbedingung | Betroffene Gruppe | Override |
|---|---|---:|
| `front_src` ungueltig | `FRONT` | `SAFE_FRONT` |
| `sock_src` ungueltig | `SOCK` | `SAFE_SOCK` |
| `dio` ungueltig und `octo_s1` ungueltig | `CHIP` | `SAFE_CHIP` |
| `rear_src` ungueltig | `REAR` | `SAFE_REAR`, zusaetzlich `state.rear_on = 1` |

Wenn mindestens eine Gruppe betroffen ist, setzt der Code `decision.sensor_fault = 1`.

`evaluate_critical_and_shutdown()` kann danach alle Gruppen auf 100 Prozent setzen:

- Sensorfault plus kritische Zusatzbedingungen, z. B. `CPU_MAX >= CPU_OVER_C`,
  `CHIP >= CHIP_OVER_C`, `FRONT_SRC >= FRONT_OVER_C`, `RAM_MAX >= RAM_OVER_C`.
- Blindflight, wenn genug Quell-Domains fehlen:
  - `CPU_MAX`
  - Chip-Domain (`CHIP` oder `DIO` oder `OCTO_S1`)
  - SYS/RAM-Domain (`SYS_IPMI` oder `RAM_MAX` oder `OCTO_S2` oder `front_src` oder `rear_src`)
- Kritische Temperaturen ohne Sensorfault ueber `over_count`.
- Control-Cycle-Overrun in `octo_control/__main__.py::_apply_cycle_runtime_guards()`, wenn die
  Laufzeit groesser als `MAX_CYCLE_TIME_CRITICAL` ist.

Unterschied der drei Ebenen:

| Ebene | Quelle | Wirkung |
|---|---|---|
| Normale Kurve | `compute_fan_outputs()` | temperaturabhaengige Prozentwerte laut Kurventabellen |
| Safe-Wert | `apply_sensor_failures()` | gruppenspezifische feste Safe-Werte aus `SAFE_*` |
| Panic/Notlauf 100 % | `evaluate_critical_and_shutdown()` oder Runtime-Guard | alle Gruppen werden auf 100 % gesetzt |

### Apply-Phase

Code: `octo_control/octo.py::apply_outputs`.

Mapping:

| Logische Gruppe | liquidctl-Fans |
|---|---|
| `FRONT` | `fan1`, `fan2`, `fan3` |
| `SOCK` | `fan7`, `fan8` |
| `CHIP` | `fan4` |
| `REAR` | `fan5`, `fan6` |

Die entstehenden Befehle haben die Form:

```text
liquidctl set fan1 speed <FRONT>
liquidctl set fan2 speed <FRONT>
liquidctl set fan3 speed <FRONT>
liquidctl set fan7 speed <SOCK>
liquidctl set fan8 speed <SOCK>
liquidctl set fan4 speed <CHIP>
liquidctl set fan5 speed <REAR>
liquidctl set fan6 speed <REAR>
```

Im Dry-Run:

- `apply_outputs()` loggt `APPLY mode=DRYRUN writes_blocked=1`.
- Es werden keine Fan-Werte gesendet.
- Die geplanten Befehle werden als Debug-Zeilen geloggt.

Im Live-Modus:

- `apply_outputs()` loggt `APPLY mode=LIVE writes_blocked=0`.
- Jeder Befehl wird ueber den `CommandRunner` ausgefuehrt.
- Bei Erfolg wird `APPLY OK ... commands=8` geloggt.
- Bei mindestens einem Fehler wird `APPLY_FAIL` geloggt und anschliessend ein Recovery-Versuch
  gestartet: `fan1` bis `fan8` werden jeweils auf `speed 100` gesetzt.
- Wenn alle Recovery-Befehle erfolgreich sind, steht im Ergebnis `recovered=True`; Tests sichern
  diesen Fall ab.

### Entscheidungsbeispiele

Die Beispiele verwenden die Default-Konfiguration aus `AppConfig`, sofern nicht anders angegeben.
Nicht genannte Sensoren sind `-1` und damit ungueltig. Die Prozentwerte sind die Werte nach normaler
Kurve; Safety- oder Panic-Overrides werden separat genannt.

#### Beispiel 1: Normalfall

Annahmen aus dem Beispiel:

- `SYS_IPMI=33`
- `RAM_MAX=48`
- `CPU_MAX=32`
- `CHIP=51`
- `OCTO_S2=-1`
- `state.rear_on=0`
- `state.chipset_last=35`
- `CHIP_HYST=3`

| Gruppe | Quelle | Berechnung | Ergebnis |
|---|---:|---|---:|
| `FRONT` | `max(33, 48, -1) = 48` | `< 50` | `FRONT_MIN = 45` |
| `SOCK` | `CPU_MAX = 32` | `< 40` | `SOCK_MIN = 15` |
| `CHIP` | `CHIP = 51` | Ziel 50; Anstieg von 35 erlaubt, weil `51 >= 45 + 3` | `50` |
| `REAR` | `max(33, 48, -1) = 48` | `rear_on` bleibt 0, weil `48 < REAR_ON_TH` | `0` |

#### Beispiel 2: hoher RAM-Wert hebt FRONT und schaltet REAR ein

Annahmen aus dem Beispiel:

- `SYS_IPMI=33`
- `RAM_MAX=62`
- `CPU_MAX=45`
- `CHIP=50`
- `OCTO_S2=-1`
- `state.rear_on=0`
- `state.chipset_last=50`

| Gruppe | Quelle | Berechnung | Ergebnis |
|---|---:|---|---:|
| `FRONT` | `max(33, 62, -1) = 62` | `< 65` | `75` |
| `SOCK` | `CPU_MAX = 45` | `< 50` | `30` |
| `CHIP` | `CHIP = 50` | Ziel 50, bleibt bei letztem Wert 50 | `50` |
| `REAR` | `max(33, 62, -1) = 62` | `rear_on` wird 1, weil `62 >= REAR_ON_TH`; aktive Kurve `< 65` | `50` |

#### Beispiel 3: CHIP steigt/faellt mit Hysterese und Hold

Annahmen aus dem Beispiel:

- `CHIP_MIN=35`
- `CHIP_HYST=3`
- `CHIP_DOWN_HOLD=30`
- keine Boost-Stufe erreicht

| Zustand | `CHIP` | `state.chipset_last` | `age` | Codepfad | Ergebnis |
|---|---:|---:|---:|---|---:|
| steigender Wert unter Hysterese | `46` | `35` | beliebig | Ziel 50, aber `46 < 45 + 3` | `35` |
| steigender Wert ueber Hysterese | `48` | `35` | beliebig | Ziel 50 und `48 >= 45 + 3` | `50` |
| fallender Wert waehrend Hold | `50` | `75` | `10s` | Ziel 50, aber `age < 30s` | `75` |
| fallender Wert nach Hold | `50` | `75` | `35s` | Ziel 50, `age >= 30s` und `50 <= 55 - 3` | `50` |

#### Beispiel 4: fehlender Sensorwert fuehrt zu Safe-Wert

Annahmen aus dem Beispiel:

- `SYS_IPMI=-1`
- `RAM_MAX=-1`
- `OCTO_S2=-1`
- dadurch `FRONT_SRC=-1` und `REAR_SRC=-1`
- `CPU_MAX=-1`
- `CHIP=-1`
- `OCTO_S1=-1`
- `DIO=-1`

Normale Kurve vor Safety:

| Gruppe | Ergebnis vor Safety |
|---|---:|
| `FRONT` | `FRONT_MIN` |
| `SOCK` | `SOCK_MIN` |
| `CHIP` | `CHIP_MIN` |
| `REAR` | je nach `rear_on` zunaechst `0` oder `REAR_MIN` |

Nach `apply_sensor_failures()`:

| Gruppe | Fehlerbedingung | Safe-Ergebnis |
|---|---|---:|
| `FRONT` | `front_src` ungueltig | `SAFE_FRONT` |
| `SOCK` | `sock_src` ungueltig | `SAFE_SOCK` |
| `CHIP` | `dio` und `octo_s1` ungueltig | `SAFE_CHIP` |
| `REAR` | `rear_src` ungueltig | `SAFE_REAR` |

Bei fehlenden Domains kann anschliessend `evaluate_critical_and_shutdown()` Blindflight erkennen und
alle vier Gruppen auf 100 Prozent setzen. Das ist in `tests/test_safety.py` mit
`test_blind_flight_forces_global_notlauf` abgesichert.

## 8.1 Fehler- und Sicherheitsverhalten der Lüfter

Code: `octo_control/fan_control.py::compute_fan_outputs`,
`octo_control/safety.py::apply_sensor_failures`,
`octo_control/safety.py::evaluate_critical_and_shutdown`,
`octo_control/__main__.py::_apply_cycle_runtime_guards`,
`octo_control/sysfs.py::hot_path_read` und `octo_control/octo.py::apply_outputs`.

### Eskalationslogik

Die Fehlerreaktionen laufen im Hauptpfad in dieser Reihenfolge:

| Stufe | Codepfad | Bedingung | Wirkung auf Lüfter |
|---|---|---|---|
| 1. Normalbetrieb | `compute_fan_outputs()` | Eingangswerte werden ueber `is_temp_ok()` akzeptiert und keine Safety-Stufe ueberschreibt danach | Kurvenwerte fuer `FRONT`, `SOCK`, `CHIP`, `REAR` |
| 2. Teilweise Sensorfehler | `apply_sensor_failures()` | mindestens eine gruppenspezifische Fehlerbedingung ist erfuellt | betroffene Gruppe wird auf `SAFE_*` gesetzt; `decision.sensor_fault = 1` |
| 3. Blindflight | `evaluate_critical_and_shutdown()` | Anzahl fehlender Domains aus `_blind_flight_missing_sources()` ist `>= BLINDFLIGHT_MISSING_SOURCES_THRESHOLD` | `_force_notlauf()` setzt alle vier Gruppen auf `100` und `state.rear_on = 1` |
| 4. Sensorfehler plus kritische Temperatur | `evaluate_critical_and_shutdown()` | `decision.sensor_fault == 1` und mindestens ein kritischer Grund ist vorhanden | `_force_notlauf()` setzt alle vier Gruppen auf `100` und `state.rear_on = 1` |
| 5. Wiederholte kritische Fehler | `evaluate_critical_and_shutdown()` | `state.sensorfault_critical_count >= SENSORFAULT_SHUTDOWN_RUNS` bei Sensorfault-Panik oder `state.panic_count >= SHUTDOWN_AFTER_EXTRA + 1` bei Temperatur-Panik ohne Sensorfault | Shutdown-Versuch, wenn `ENABLE_SHUTDOWN=1`; im Dry-Run wird der Shutdown geloggt und unterdrueckt |
| 6. Control-Zyklus zu langsam | `_apply_cycle_runtime_guards()` | Laufzeit `elapsed > MAX_CYCLE_TIME_CRITICAL` | `apply_outputs(..., 100, 100, 100, 100, ...)`; bei erfolgreichem Apply werden alle Decision-Werte auf `100` gesetzt |

Die kritischen Temperaturgruende in `evaluate_critical_and_shutdown()` sind exakt:

| Variable | Bedingung |
|---|---|
| `decision.sock_src` | gueltig und `>= CPU_OVER_C` |
| `decision.chip_src` | gueltig und `>= CHIP_OVER_C` |
| `decision.front_src` | gueltig und `>= FRONT_OVER_C` |
| `decision.ram_max` | gueltig und `>= RAM_OVER_C` |

### SAFE-Werte und Notlauf 100 Prozent

`SAFE_*` und Notlauf 100 Prozent sind getrennte Codepfade:

| Zustand | Ausloeser | Codepfad | Wirkung |
|---|---|---|---|
| Normaler Kurvenwert | gueltige Eingangsquelle und keine spaetere Safety-Ueberschreibung | `compute_fan_outputs()` | Gruppe folgt ihrer Kurve |
| `SAFE_FRONT` | `front_src` ist ungueltig | `apply_sensor_failures()` | nur `FRONT` wird auf `SAFE_FRONT` gesetzt |
| `SAFE_SOCK` | `sock_src` ist ungueltig | `apply_sensor_failures()` | nur `SOCK` wird auf `SAFE_SOCK` gesetzt |
| `SAFE_CHIP` | `dio` und `octo_s1` sind beide ungueltig | `apply_sensor_failures()` | nur `CHIP` wird auf `SAFE_CHIP` gesetzt |
| `SAFE_REAR` | `rear_src` ist ungueltig | `apply_sensor_failures()` | `REAR` wird auf `SAFE_REAR` gesetzt und `state.rear_on = 1` |
| Notlauf 100 Prozent | Blindflight, Sensorfault plus kritischer Grund, wiederholte Uebertemperatur oder kritischer Control-Overrun | `evaluate_critical_and_shutdown()` oder `_apply_cycle_runtime_guards()` | alle Gruppen werden auf `100` gesetzt; bei `_force_notlauf()` auch `state.rear_on = 1` |

Die Defaultwerte aus `AppConfig` sind `SAFE_FRONT=70`, `SAFE_SOCK=60`, `SAFE_CHIP=80` und
`SAFE_REAR=80`. Sie koennen ueber die gleichnamigen Umgebungsvariablen gesetzt werden.

### Verhalten bei fehlenden Sensoren

`apply_sensor_failures()` prueft die bereits berechnete `FanDecision`:

| Gruppe | Fehlerbedingung im Code | Ergebnis |
|---|---|---|
| `FRONT` | `not is_temp_ok(decision.front_src)` | `decision.front = SAFE_FRONT`, `decision.front_fault = 1` |
| `SOCK` | `not is_temp_ok(decision.sock_src)` | `decision.sock = SAFE_SOCK`, `decision.sock_fault = 1` |
| `CHIP` | `not is_temp_ok(decision.dio)` und `not is_temp_ok(decision.octo_s1)` | `decision.chipset = SAFE_CHIP`, `decision.chip_fault = 1` |
| `REAR` | `not is_temp_ok(decision.rear_src)` | `decision.rear = SAFE_REAR`, `decision.rear_fault = 1`, `state.rear_on = 1` |

Wenn mindestens eines der Fault-Flags gesetzt ist, setzt der Code `decision.sensor_fault = 1`.
Ohne kritische Zusatzbedingungen erhoeht dieser Zustand keinen Shutdown-Counter; vorhandene
`over_count`, `panic_count` und `sensorfault_critical_count` werden schrittweise um
`SENSORFAULT_DECAY_STEP` abgebaut.

### Blindflight-Erkennung

Die Blindflight-Pruefung steht in `octo_control/safety.py::_blind_flight_missing_sources()`.
Sie liefert eine Liste fehlender Domains:

| Domain | Fehlt, wenn |
|---|---|
| `CPU_MAX` | `decision.sock_src` ungueltig ist |
| `CHIP_DOMAIN` | `decision.chip_src`, `decision.dio` und `decision.octo_s1` alle ungueltig sind |
| `SYS_RAM_DOMAIN` | `decision.sys_ipmi`, `decision.ram_max`, `decision.octo_s2`, `decision.front_src` und `decision.rear_src` alle ungueltig sind |

Blindflight ist aktiv, wenn:

```text
len(missing_sources) >= BLINDFLIGHT_MISSING_SOURCES_THRESHOLD
```

`BLINDFLIGHT_MISSING_SOURCES_THRESHOLD` hat den Default `3` und wird in `load_config()` auf den
Bereich `1..3` begrenzt. Bei Blindflight setzt `evaluate_critical_and_shutdown()`:

- `decision.sensor_fault = 1`, falls es noch nicht gesetzt war.
- Log `PANIC_MODE reason=BLIND_FLIGHT sources_missing=...`.
- `_force_notlauf(decision, state)`, also `FRONT=SOCK=CHIP=REAR=100` und `state.rear_on=1`.
- Einen Sensorfault-kritischen Lauf, weil `BLIND_FLIGHT(...)` zu `panic_reasons` hinzugefuegt wird.

### w83795 sysfs INVALID Verhalten

Die w83795-Nullwertpruefung betrifft die Felder:

```text
temp1_input, temp5_input, temp7_input, temp8_input
```

Ein nicht allowlisteter `0.0`-Wert auf einem dieser Felder wird als `SYSFS_ZERO_SUSPICIOUS`
geloggt und nicht als valider sysfs-Wert in `res.w_t` uebernommen. Die gesamte sysfs-Quelle wird
erst invalid, wenn mindestens zwei unterschiedliche nicht allowlistete relevante Felder `0.0`
liefern. Dann setzt `hot_path_read()` `sysfs_invalid=1`, `sysfs_invalid_reason` auf
`zero_values_w83795adg` und loggt `SYSFS_INVALID reason=zero_values_w83795adg ...`.

Dieses `SYSFS_INVALID` ist im Code kein direkter Notlauf und kein direkter Shutdown-Ausloeser. Im
Hauptpfad wird sysfs dadurch aus der Prioritaet entfernt:

| Regelwert | Verhalten bei `sysfs_invalid_reason` |
|---|---|
| `SYS_IPMI` | `sys_sysfs = -1`; `_choose_sys_priority()` faellt auf IPMI und danach sensors zurueck |
| `CHIP` | `sysfs_chip_i = -1`; `_choose_chip_source()` faellt auf w83795-sensors `temp1` zurueck |

Ein Safe-Wert oder Notlauf entsteht danach nur, wenn durch den Fallback keine gueltigen
Regelquellen mehr vorhanden sind und die spaeteren Safety-Pruefungen ausloesen.

### REAR-Sonderverhalten

`REAR` ist die einzige Gruppe, die im normalen Kurvenpfad bewusst `0` Prozent sein kann. In
`compute_fan_outputs()` gilt:

- Wenn `state.rear_on == 0`, bleibt `rear = 0`, solange `rear_src < REAR_ON_TH`.
- Wenn `rear_src >= REAR_ON_TH`, setzt der Code `state.rear_on = 1`.
- Wenn `state.rear_on == 1` und `rear_src <= REAR_OFF_TH`, setzt der Code `state.rear_on = 0`.
- Nur bei aktivem `state.rear_on == 1` wird die REAR-Kurve mit `40`, `50`, `70` oder `100` Prozent
  verwendet.

Bei Fehlern wird REAR zwangsweise aktiviert:

| Fehlerpfad | Wirkung auf REAR |
|---|---|
| `apply_sensor_failures()` mit ungueltigem `rear_src` | `decision.rear = SAFE_REAR` und `state.rear_on = 1` |
| `_force_notlauf()` bei Blindflight oder Sensorfault-Panik | `decision.rear = 100` und `state.rear_on = 1` |
| `_apply_cycle_runtime_guards()` bei kritischem Overrun | `apply_outputs(..., rear=100, ...)`; bei Erfolg `decision.rear = 100` |

### Apply-Fehler bei `liquidctl`

`octo_control/octo.py::apply_outputs()` erzeugt zuerst die acht normalen Schreibbefehle:

```text
fan1..fan3 -> FRONT
fan7..fan8 -> SOCK
fan4      -> CHIP
fan5..fan6 -> REAR
```

Im Live-Modus fuehrt der Code alle acht Befehle aus und sammelt fehlgeschlagene Befehle. Wenn
mindestens ein Schreibbefehl fehlschlaegt:

1. `APPLY_FAIL failed=<n>/8 first_rc=<rc> cmds=...` wird geloggt.
2. Danach startet `APPLY_RECOVERY fallback=FULL_SPEED action=START`.
3. Der Recovery-Pfad fuehrt fuer `fan1` bis `fan8` jeweils `liquidctl set fanN speed 100` aus.
4. Wenn alle acht Recovery-Befehle erfolgreich sind, wird `APPLY_RECOVERY ... status=OK` geloggt
   und `ApplyResult.recovered=True` gesetzt.
5. Wenn Recovery-Befehle fehlschlagen, wird `APPLY_RECOVERY ... status=FAIL` mit der Liste der
   fehlgeschlagenen Recovery-Befehle geloggt.

Auch bei erfolgreicher Recovery gibt `apply_outputs()` fuer den urspruenglichen Apply-Fehler
`ApplyResult.ok=False` zurueck. Der Persistenzpfad speichert dadurch keinen neuen erfolgreichen
Output-Satz als normale Apply-Ausgabe.

## 9. Delta-Analyse

### Tabellen-Delta

`_emit_delta_table()` bewertet normale Compare-Paare mit:

- `INFO/OK`, wenn `abs(delta) <= 3`
- `WARN`, wenn `abs(delta) <= 10`
- `ERR`, wenn `abs(delta) > 10`

Diese Grenzwerte sind in `_delta_severity()` hart kodiert. Die Config-Felder `DELTA_OK_C` und
`DELTA_WARN_C` existieren, werden in dieser Funktion aber nicht verwendet.

Kontextpaare werden als `CONTEXT` geloggt und nicht als WARN/ERR bewertet.

### sysfs-vs-sensors Matching

Code: `octo_control/sysfs.py::compare_sysfs_vs_sensors_alltemps()` und
`octo_control/sensors.py::pick_chip_for_hwmon()`.

Verglichen werden nur sysfs-Hwmons mit passenden `sensors`-Sektionen. Die Zuordnung erfolgt über
normalisierte Chip-Identität:

- `r8169_0_500:00` und `r8169_0_500:00-mdio-0` normalisieren beide auf `r8169_0_500:00`.
- Gleiches ist für `600`, `700`, `800` getestet.
- `w83795adg` wird nur mit w83795-sensors-Sektionen verglichen.
- Es gibt keinen generischen Fallback, der fremde sysfs-Geräte auf w83795 `temp1` mappt.
- Wenn kein passender sensors-Abschnitt existiert, wird im Debuglog
  `sysfs vs sensors: no matching sensors section ...` ausgegeben und der Vergleich übersprungen.

Das optionale Kandidatenlog `sysfs vs sensors match candidates ...` erscheint nur mit
`DEBUG_MATCHING=1`.

## 10. Sicherheitsmechanismen

### Lockfile

`FileLock` schützt vor parallelen Läufen. Bei Kollision wird kein Apply ausgeführt.

### Statefile

`save_state()` schreibt atomar über `.tmp` und `replace()`. Bei erfolgreichem Apply werden neue
Ausgabewerte und `SYS_IPMI`/`RAM_MAX` gespeichert. Bei Apply-Fehlern werden die neuen
Ausgabewerte nicht committed; stattdessen werden `LAST_APPLY_OK`, `LAST_APPLY_RC` und
`LAST_APPLY_RECOVERED` gesetzt.

### Stale State

Wenn `TS` fehlt, ungültig ist oder älter als `STALE_SECS`, werden volatile Felder ignoriert. Die
Sensorfault-Shutdown-Felder bleiben erhalten.

### Sensorfehler

`apply_sensor_failures()` setzt sichere Werte:

- FRONT: `SAFE_FRONT`, wenn `front_src` ungültig.
- SOCK: `SAFE_SOCK`, wenn `sock_src` ungültig.
- CHIP: `SAFE_CHIP`, wenn `dio` und `octo_s1` ungültig.
- REAR: `SAFE_REAR` und `rear_on=1`, wenn `rear_src` ungültig.

Wenn irgendeine Gruppe betroffen ist, wird `decision.sensor_fault = 1`.

### Panic/Over Counter und Shutdown

`evaluate_critical_and_shutdown()` unterscheidet:

- Sensorfault mit harten Zusatzbedingungen.
- Blindflight durch fehlende Schlüsselquellen.
- Kritische Temperaturen ohne Sensorfault.

Kritische Bedingungen:

- `CPU_MAX >= CPU_OVER_C`
- `CHIP >= CHIP_OVER_C`
- `FRONT_SRC >= FRONT_OVER_C`
- `RAM_MAX >= RAM_OVER_C`

Bei Sensorfault plus kritischen Gründen wird `sensorfault_critical_count` erhöht und Notlauf 100 %
gesetzt. Nach `SENSORFAULT_SHUTDOWN_RUNS` Läufen wird Shutdown ausgelöst, wenn `ENABLE_SHUTDOWN=1`;
bei Dry-Run wird der Shutdown nur geloggt.

Blindflight:

- Fehlendes `CPU_MAX`.
- Fehlende Chip-Domain: `CHIP`, `DIO` und `OCTO_S1` alle ungültig.
- Fehlende SYS/RAM-Domain: `SYS_IPMI`, `RAM_MAX`, `OCTO_S2`, `front_src`, `rear_src` alle ungültig.
- Ab `BLINDFLIGHT_MISSING_SOURCES_THRESHOLD` fehlenden Domains wird `PANIC_MODE
  reason=BLIND_FLIGHT` geloggt und Notlauf 100 % gesetzt.

Kritische Temperaturen ohne Sensorfault erhöhen `over_count`. Ab `OVER_LIMIT_COUNT` wird Notlauf
100 % gesetzt. Ab `panic_count >= SHUTDOWN_AFTER_EXTRA + 1` wird Shutdown versucht, sofern
`ENABLE_SHUTDOWN=1`.

### writes_blocked

`CommandRunner` blockiert Schreibbefehle im Dry-Run. Als Schreibbefehle gelten unter anderem
`liquidctl set`, `shutdown`, `poweroff` und `reboot`.

## 11. Audit und Entwicklungsworkflow

### Audit-only

`postrun_checks.run_post_run_checks()` führt aus:

1. Audit-Venv `.audit_venv` vorbereiten.
2. Tool-Versionen prüfen und bei `AUDIT_AUTO_INSTALL=1` fehlende Tools installieren.
3. `compileall` für das Package.
4. Toolchecks:
   - `bandit`: `python -m bandit -r octo_control -q`
   - `ruff`: `python -m ruff check octo_control`
   - `flake8`: `python -m flake8 octo_control`
   - `pylint`: `python -m pylint octo_control`
   - `mypy`: `python -m mypy octo_control`
   - `pyright`: `python -m pyright octo_control`
   - `safety`: `python -m safety check --ignore 85681 --ignore 79883`

Das Ergebnis ist `AUDIT RESULT PASS` oder `AUDIT RESULT FAIL`.

### Tooling im Repository

- `requirements-dev.txt`: enthält `ruff`.
- `pyproject.toml`: Ruff-Konfiguration, Ruff-Formatter-Konfiguration und Pylint-Message-Control.
- `.flake8`: `max-line-length = 100`, `extend-ignore = E203`, Excludes für lokale Caches/Venvs.
- `.pre-commit-config.yaml`: `ruff-pre-commit` `v0.15.12` mit Hooks `ruff-check` und
  `ruff-format`.
- `Makefile`:
  - `make lint`: `.venv/bin/python -m ruff check .`
  - `make lint-fix`: `.venv/bin/python -m ruff check . --fix`

### Test-Workflow

Die Tests verwenden `unittest`. Der dokumentierte Standardbefehl ist:

```bash
.venv/bin/python -m unittest discover -s tests -q
```

Zusätzlich wird im Projekt wiederholt `compileall` genutzt:

```bash
.venv/bin/python -m compileall -q octo_control tests
```

## 12. Konfiguration

Alle Werte stammen aus `octo_control/config.py::AppConfig` und `load_config()`.

| Feld | ENV/CLI | Default | Wirkung | Verwendung |
|---|---|---:|---|---|
| `state_file` | `STATE` | `/run/octo-control.state` | Haupt-State-Datei | `main()`, `state.load_state()`, `save_state()` |
| `cache_dir` | `CACHE_DIR` | `/run/octo-control.cache` | Cache-Verzeichnis | `CacheManager` |
| `lock_file` | `LOCKFILE` | `/run/octo-control.lock` | Lock-Datei | `FileLock` |
| `hotpath_state_dir` | `HOTPATH_STATE_DIR` | `/run/octo-control.hotpath` | Konfiguriert, im aktuellen Steuerpfad nicht eindeutig verwendet | keine direkte Nutzung gefunden |
| `sysfs_state_file` | `SYSFS_STATE_FILE` | `/run/octo-control.hotpath/sysfs.state` | Statusdatei für `check_sysfs_health_transition()` | Funktion vorhanden, kein Aufruf im Hauptpfad gefunden |
| `octo_state_file` | `OCTO_STATE_FILE` | `/run/octo-control.hotpath/octo.state` | Konfiguriert | keine direkte Nutzung gefunden |
| `dimm_state_file` | `DIMM_STATE_FILE` | `/run/octo-control.dimm_state` | DIMM-Historie | `dimm_health_check()` |
| `label_overrides_file` | `LABEL_OVERRIDES_FILE` | `/usr/local/bin/octo_control/label_overrides.tsv` | Label-Override-Datei | `LabelOverrides` |
| `stale_secs` | `STALE_SECS` | `60` | State-Stale-Grenze, auch Cache-Hit in `maybe_refresh()` | `load_state()`, `CacheManager` |
| `loop_secs` | `LOOP_SECS` | `10` | Konfiguriert | keine Nutzung im aktuellen Hauptpfad gefunden |
| `max_cycle_time_warn` | `MAX_CYCLE_TIME_WARN` | `10` | Warnschwelle für Laufzeit | `_apply_cycle_runtime_guards()` |
| `max_cycle_time_critical` | `MAX_CYCLE_TIME_CRITICAL` | `20` | Critical-Schwelle, erzwingt Full-Speed-Fallback | `_apply_cycle_runtime_guards()` |
| `sensors_plain_ttl` | `SENSORS_PLAIN_TTL` | `300` | TTL beim Schreiben von `sensors_plain` | `refresh_sensors_plain_cache()` |
| `ipmi_dimm_ttl` | `IPMI_DIMM_TTL` | `300` | TTL beim Schreiben von `ipmi_dimms` | IPMI-Cache |
| `ipmi_soft_stale_secs` | `IPMI_SOFT_STALE_SECS` | `300` | IPMI Soft-Stale-Grenze | `_refresh_ipmi_dimms_with_policy()` |
| `ipmi_hard_stale_secs` | `IPMI_HARD_STALE_SECS` | `900` | IPMI Hard-Stale-Grenze | `_refresh_ipmi_dimms_with_policy()`, `_ipmi_control_freshness()` |
| `ipmi_min_refresh_interval_secs` | `IPMI_MIN_REFRESH_INTERVAL_SECS` | `120` | IPMI Refresh-Guard | `_refresh_ipmi_dimms_with_policy()` |
| `ipmi_failure_backoff_secs` | `IPMI_FAILURE_BACKOFF_SECS` | `600` | Backoff für invaliden IPMI-Cache | `_refresh_ipmi_dimms_with_policy()` |
| `ipmi_timeout_secs` | `IPMI_TIMEOUT_SECS` | `2` | Timeout für IPMI-Kommandos | IPMI Refresh, BMC Healthcheck |
| `sensors_timeout_secs` | `SENSORS_TIMEOUT_SECS` | `2` | Timeout für `sensors`, `liquidctl`, Apply | sensors, octo, apply |
| `sensors_stderr_is_critical` | `SENSORS_STDERR_IS_CRITICAL` | `1` | stderr-only/ERROR von sensors als kritisch behandeln | `refresh_sensors_plain_cache()` |
| `sensors_stderr_triggers_shutdown` | `SENSORS_STDERR_TRIGGERS_SHUTDOWN` | `1` | Kritischer sensors-stderr kann Shutdown auslösen | `_handle_sensors_critical_stderr()` |
| `sensors_refresh_min_interval_secs` | `SENSORS_REFRESH_MIN_INTERVAL_SECS` | `600` | Min-Intervall für sensors Refresh | sensors Policy |
| `sensors_sysfs_compare_enabled` | `SENSORS_SYSFS_COMPARE_ENABLED` | `1` | Delta-basierte sensors Refresh-Policy aktivieren | sensors Policy |
| `sensors_sysfs_max_delta_c` | `SENSORS_SYSFS_MAX_DELTA_C` | `8` | Delta-Grenze für sensors Refresh | sensors Policy |
| `sensors_plain_hard_stale_secs` | `SENSORS_PLAIN_HARD_STALE_SECS` | `3600` | Hard-Stale für sensors Cache | sensors Policy |
| `rear_on_th` | `REAR_ON_TH` | `60` | Rear-Hysterese ein | `compute_fan_outputs()` |
| `rear_off_th` | `REAR_OFF_TH` | `58` | Rear-Hysterese aus | `compute_fan_outputs()` |
| `chip_hyst` | `CHIP_HYST` | `3` | Chip-Hysterese | `compute_fan_outputs()` |
| `chip_down_hold` | `CHIP_DOWN_HOLD` | `30` | Hold-Zeit vor Chip-Absenkung | `compute_fan_outputs()` |
| `front_min` | `FRONT_MIN` | `45` | Minimum Front | `compute_fan_outputs()` |
| `sock_min` | `SOCK_MIN` | `15` | Minimum Sock | `compute_fan_outputs()` |
| `chip_min` | `CHIP_MIN` | `35` | Minimum Chip/Fan4 | `compute_fan_outputs()` |
| `rear_min` | `REAR_MIN` | `40` | Minimum Rear wenn aktiv | `compute_fan_outputs()` |
| `boost1` | `BOOST1` | `75` | Chip-Warnstufe 1 | `compute_fan_outputs()` |
| `boost2` | `BOOST2` | `78` | Chip-Warnstufe 2 | `compute_fan_outputs()` |
| `boost3` | `BOOST3` | `80` | Chip-Schutzstufe | `compute_fan_outputs()` |
| `safe_front` | `SAFE_FRONT` | `70` | Safe-Wert Front bei Sensorfehler | `apply_sensor_failures()` |
| `safe_sock` | `SAFE_SOCK` | `60` | Safe-Wert Sock bei Sensorfehler | `apply_sensor_failures()` |
| `safe_chip` | `SAFE_CHIP` | `80` | Safe-Wert Chip bei Sensorfehler | `apply_sensor_failures()` |
| `safe_rear` | `SAFE_REAR` | `80` | Safe-Wert Rear bei Sensorfehler | `apply_sensor_failures()` |
| `over_limit_count` | `OVER_LIMIT_COUNT` | `3` | Kritische Läufe bis Notlauf | `evaluate_critical_and_shutdown()` |
| `shutdown_after_extra` | `SHUTDOWN_AFTER_EXTRA` | `2` | Zusatzläufe bis Shutdown nach Notlauf | `evaluate_critical_and_shutdown()` |
| `enable_shutdown` | `ENABLE_SHUTDOWN` | `1` | Shutdown erlauben | Safety und sensors-stderr-Failsafe |
| `sensorfault_shutdown_runs` | `SENSORFAULT_SHUTDOWN_RUNS` | `3` | Kritische Sensorfault-Läufe bis Shutdown | `evaluate_critical_and_shutdown()` |
| `sensorfault_decay_step` | `SENSORFAULT_DECAY_STEP` | `1` | Counter-Abbau | `evaluate_critical_and_shutdown()` |
| `sensorfault_reset_after_secs` | `SENSORFAULT_RESET_AFTER_SECS` | `0` | Zeitbasierter Reset; 0 deaktiviert | `evaluate_critical_and_shutdown()` |
| `blindflight_missing_sources_threshold` | `BLINDFLIGHT_MISSING_SOURCES_THRESHOLD` | `3` | Fehlende Domains bis Blindflight | `evaluate_critical_and_shutdown()` |
| `cpu_over_c` | `CPU_OVER_C` | `85` | Kritische CPU-Grenze | `evaluate_critical_and_shutdown()` |
| `chip_over_c` | `CHIP_OVER_C` | `85` | Kritische Chip-Grenze | `evaluate_critical_and_shutdown()` |
| `front_over_c` | `FRONT_OVER_C` | `70` | Kritische Front-Quelle | `evaluate_critical_and_shutdown()` |
| `ram_over_c` | `RAM_OVER_C` | `85` | Kritische RAM-Grenze | `evaluate_critical_and_shutdown()` |
| `enable_beep` | `ENABLE_BEEP` | `1` | Akustischen Alarm erlauben | `do_beep()` |
| `beep_mode` | `BEEP_MODE` | `beep` | `beep`-CLI oder `bell` | `do_beep()` |
| `icons_enabled` | `ICONS_ENABLED` | `1` | Icon-Konfiguration | Logger baut aktuell leere Icons |
| `log_file` | `LOG_FILE`, `--log=` | leer | zusätzliches Logfile | `LoggerDE` |
| `log_level` | `LOG_LEVEL`, `--log-level=` | `INFO` | Log-Level | `LoggerDE` |
| `log_color_mode` | `LOG_COLOR_MODE`, `--color=` | `auto` | Farbausgabe | `LoggerDE` |
| `log_color_file` | `LOG_COLOR_FILE` | `1` | Konfiguriert | `LoggerDE`; File schreibt ohne ANSI |
| `log_max_width` | `LOG_MAX_WIDTH` | `120` | Tabellen-/Logbreite | Logger/Table-Widths teilweise statisch |
| `force_color` | CLI intern | `0` | Farbausgabe erzwingen | `LoggerDE` |
| `raw_max_lines` | `RAW_MAX_LINES` | `120` | RAW-Block Zeilenlimit | `_emit_raw_cache_block()`, OCTO RAW |
| `raw_max_chars` | `RAW_MAX_CHARS` | `32768` | RAW-Block Zeichenlimit | `_emit_raw_cache_block()`, OCTO RAW |
| `delta_ok_c` | `DELTA_OK_C` | `3` | Konfiguriert | keine Nutzung in `_delta_severity()` gefunden |
| `delta_warn_c` | `DELTA_WARN_C` | `10` | Konfiguriert | keine Nutzung in `_delta_severity()` gefunden |
| `audit_auto_install` | `AUDIT_AUTO_INSTALL` | `1` | Audit-Tools automatisch installieren | `postrun_checks` |
| `audit_pip_upgrade` | `AUDIT_PIP_UPGRADE` | `1` | pip install mit `--upgrade` | `postrun_checks` |
| `audit_tool_timeout_secs` | `AUDIT_TOOL_TIMEOUT_SECS` | `120` | Timeout für Audit-Tools | `postrun_checks` |
| `audit_venv_python` | `AUDIT_VENV_PYTHON` | leer | Konfiguriert | in aktuellem `run_post_run_checks()` nicht verwendet |
| `enable_postrun_audit` | `ENABLE_POSTRUN_AUDIT`, `--with-audit`, `--no-audit` | `0` | Audit nach Control-Zyklus | `main()` |
| `audit_only` | `AUDIT_ONLY`, `--audit-only` | `0` | Nur Audit, kein Control | `main()` |
| `debug` | `OCTO_DEBUG`, `DEBUG`, `--debug` | `0` | Debuglogs | Logger und mehrere Detailpfade |
| `debug_matching` | `DEBUG_MATCHING` | `0` | sysfs-vs-sensors Kandidatenlog | `compare_sysfs_vs_sensors_alltemps()` |
| `test` | `TEST`, `--test` | `0` | Fake-Werte aktivieren | `fan_control._apply_fakes()` |
| `dryrun` | `DRYRUN`, `--dry-run` | `0` | Writes blockieren, Debug aktivieren | `main()`, `CommandRunner`, `apply_outputs()` |
| `seed_auto` | `--seed-auto` | `0` | AUTO-Sektion neu seed-en | `LabelOverrides` |
| `hardware_check` | `HARDWARE_CHECK`, `--hardware-check` | `0` | Read-only Hardwarecheck | `main()` |
| `fakes` | `--fake` | `[]` | Testwerte | `fan_control._apply_fakes()` |
| `hwmon_driver_pattern` | `HWMON_DRIVER_PATTERN` | `w83795` | Konfiguriert | keine Nutzung im aktuellen sysfs-Auswahlpfad gefunden |
| `hwmon_device_name_pattern` | `HWMON_DEVICE_NAME_PATTERN` | `w83795` | Konfiguriert | keine Nutzung im aktuellen sysfs-Auswahlpfad gefunden |
| `sysfs_w83795_hwmon_override` | `SYSFS_W83795_HWMON_OVERRIDE` | leer | w83795-Hwmon direkt vorgeben | `_select_w83795_hwmon()` |
| `sysfs_w83795_zero_allowlist` | `SYSFS_W83795_ZERO_ALLOWLIST` | leer | 0-Grad-Ausnahmen für w83795 | `_is_zero_allowlisted()` |
| `sensors_w83795_block_hint` | `SENSORS_W83795_BLOCK_HINT` | leer | Hint für w83795-sensors-Block | `compute_w83795_sensors_hint()` |
| `octo_sensor1_label` | `OCTO_SENSOR1_LABEL` | `Sensor 1` | Labelsuche in `liquidctl status` | `read_octo_sensors_1_2_c()` |
| `octo_sensor2_label` | `OCTO_SENSOR2_LABEL` | `Sensor 2` | Labelsuche in `liquidctl status` | `read_octo_sensors_1_2_c()` |
| `sys_diff_warn` | `SYS_DIFF_WARN` | `3` | Konfiguriert | keine Nutzung im aktuellen Hauptpfad gefunden |
| `sysfs_sensors_diff_warn` | `SYSFS_SENSORS_DIFF_WARN` | `3` | Warnschwelle für sysfs-vs-sensors Vergleich | `compare_sysfs_vs_sensors_alltemps()` |
| `debug_dimm_always` | `DEBUG_DIMM_ALWAYS` | `0` | DIMM-Einzelwerte auch ohne Refresh im Debug ausgeben | `process_dimm_data()` |
| `dimm_alert_high` | `DIMM_ALERT_HIGH` | `85` | DIMM-Warnung hoch | `dimm_health_check()` |
| `dimm_alert_crit` | `DIMM_ALERT_CRIT` | `95` | DIMM-Warnung kritisch | `dimm_health_check()` |
| `dimm_alert_jump` | `DIMM_ALERT_JUMP` | `15` | DIMM-Sprungwarnung | `dimm_health_check()` |
| `dimm_alert_min_ok` | `DIMM_ALERT_MIN_OK` | `1` | Minimum valide DIMM-Sensoren | `dimm_health_check()` |

## 13. Einschränkungen und offene Punkte

Nur aus dem Code erkennbare Punkte:

- Das Programm ist ein One-Shot-Controller. Wie häufig es produktiv gestartet wird, ist im
  Repository nicht eindeutig erkennbar.
- `LOOP_SECS` existiert, wird aber im aktuellen Steuerpfad nicht verwendet.
- `HOTPATH_STATE_DIR`, `OCTO_STATE_FILE`, `HWMON_DRIVER_PATTERN`, `HWMON_DEVICE_NAME_PATTERN`,
  `SYS_DIFF_WARN`, `DELTA_OK_C`, `DELTA_WARN_C` und `AUDIT_VENV_PYTHON` sind sichtbar konfiguriert,
  aber ihre direkte Wirkung im aktuellen Hauptpfad ist nicht eindeutig erkennbar oder nicht
  vorhanden.
- Die physische Bedeutung von OCTO Sensor 1/2 ist im Code nur über Labels sichtbar. `label_overrides.tsv`
  setzt aktuell USER-Rollen `chipsatz` und `system`; ob das der realen Verkabelung entspricht, ist im
  Code nicht eindeutig erkennbar.
- Die physische Zuordnung der Fans 1-8 ist im Code fest auf FRONT/SOCK/CHIP/REAR gemappt. Ob diese
  Zuordnung zur realen Hardware passt, ist im Code nicht eindeutig erkennbar.
- Es gibt keine README im Repository-Root. Es gibt vorhandene Review-Dokumente unter `md_daten/`, die
  teils frühere Zustände beschreiben; diese technische Dokumentation basiert auf dem aktuellen Code.

## 14. Beispiele

### Dry Run

```bash
.venv/bin/python -m octo_control --dry-run --debug
```

Mit sehr ausführlichem Matching-Debug:

```bash
DEBUG_MATCHING=1 .venv/bin/python -m octo_control --dry-run --debug
```

### Debug Run im Live-Modus

```bash
.venv/bin/python -m octo_control --debug
```

### Live Run ohne Debug

```bash
.venv/bin/python -m octo_control
```

### Seed Auto

```bash
.venv/bin/python -m octo_control --seed-auto --dry-run --debug
```

### Audit

```bash
.venv/bin/python -m octo_control --audit-only --debug
```

### Hardwarecheck

```bash
.venv/bin/python -m octo_control --hardware-check --debug
```

### Tests

```bash
.venv/bin/python -m unittest discover -s tests -q
```

### Compileall

```bash
.venv/bin/python -m compileall -q octo_control tests
```

### Ruff

```bash
.venv/bin/python -m ruff check .
.venv/bin/python -m ruff check . --fix
```

### Makefile

```bash
make lint
make lint-fix
```
