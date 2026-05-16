# Sensor-Debugging für IPMI/BMC/sensors

`octo_control` schreibt ein separates Langzeit-Debug-Log nach:

```text
logs/sensor_debug.log
```

Der Verlauf wird zusätzlich in `logs/sensor_debug_state.json` gespeichert. Diese Datei enthält
Baseline-Werte wie die letzte gültige Sensoranzahl, bekannte Temperaturwerte, die letzte
erfolgreiche Poll-Zeit und die Anzahl aufeinanderfolgender Fehler. Beide Dateien dienen nur der
Analyse; es werden keine BMC-Resets oder Recovery-Aktionen ausgelöst.

## Log-Aufbau

Normale Einträge sind JSON-Zeilen. Wichtige `event`-Typen:

- `poll_start`: Start eines Polling-Laufs mit Zeitstempel, PID, Prozess-/RAM-/Load-Daten und
  `overlap_detected`. `overlap_detected=1` bedeutet, dass ein älterer Poll laut
  `sensor_debug.active` noch lief.
- `command`: Ergebnis eines echten Aufrufs wie `sensors` oder `ipmitool -c sdr type Temperature`.
  Enthalten sind Dauer, Exit-Code, stdout-/stderr-Längen, erkannte Sensoren,
  Temperatur-/Lüfteranzahl, Null-/Leerwerte, Parserfehler und Prozesszustand.
- `safety_critical`: `true` nur für `sensors`. IPMI ist immer `false`.
- `shutdown_relevant`: `true` nur bei sicherheitskritischen `sensors`-Fehlern.
- `cache`: Ein Poll hat keinen Hardwarebefehl gestartet, sondern den Cache benutzt. Das Feld
  `cache_used=1` zeigt das explizit.
- `diagnostic_start` / `diagnostic_end`: Bei Fehlern oder stark reduzierter Sensoranzahl werden
  zusätzliche Roh-Dumps gesammelt.
- `raw_begin` / `raw_end`: Begrenzen vollständige Roh-Ausgaben. Dazwischen stehen Blöcke wie
  `RAW_STDOUT_BEGIN raw_id=...` und `RAW_STDOUT_END raw_id=...`.
- `dmesg`: Kernel-Fehlerauszug, falls `dmesg` lesbar ist.
- `stats`: Laufende Statistik mit durchschnittlicher/maximaler Poll-Dauer der letzten Stunde,
  Fehlern pro Stunde, erfolgreichen Polls und leeren Antworten.
- `poll_end`: Ende des Polls mit Gesamtdauer und abschließendem Systemzustand.

Pro Poll werden unter anderem protokolliert:

- Timestamp und Poll-ID
- Dauer des Aufrufs
- ausgeführter Befehl
- stdout-/stderr-/kombinierte Ausgabelänge
- Exit-Code
- erkannte Sensoranzahl
- Anzahl Null-/Leerwerte
- Cache-Nutzung
- RSS/VMS des Prozesses
- freie RAM-Menge (`MemAvailable`)
- CPU-Load 1/5/15
- offene File-Handles des Prozesses und systemweit allokierte File-Handles
- Prozessanzahl und Zombie-Prozesse
- laufende `ipmitool`- und `sensors`-Prozesse

## Roh-Ausgaben

Vollständige Roh-Ausgaben werden nur bei Auffälligkeiten geschrieben, zum Beispiel bei leerer
Antwort, Timeout, Parserfehler, Nullwerten oder reduzierter Sensoranzahl. Wegen der IPMI-Entlastung
werden automatische Diagnose-Dumps standardmäßig auf `sensors` und `dmesg` begrenzt:

```text
sensors
dmesg --ctime --level=err,crit,alert,emerg
```

`ipmitool -c sdr type Temperature` wird maximal alle 600 Sekunden ausgeführt und nur über den
Last-Known-Good-Cache ausgewertet. Zusätzliche IPMI-Rohdumps werden nicht für die
Shutdown-Entscheidung benötigt. Zusätzliche IPMI-Health-Probes wie `ipmitool mc info` werden im
normalen Kontrollpfad nicht mehr ausgeführt.

## Safety-Policy

`sensors` ist sicherheitskritisch:

- `sensors_timeout_secs` bleibt kurz konfigurierbar, typischerweise 2 Sekunden.
- `sensors`-stderr kann weiterhin kritisch sein.
- `sensors`-Timeouts, Hänger oder kritische stderr-Ausgaben können weiterhin den bestehenden
  Failsafe-/Shutdown-Pfad auslösen.

IPMI ist nicht sicherheitskritisch:

- IPMI wird nur als Zusatzdatenquelle für DIMM-/RAM-Temperaturen genutzt.
- IPMI-Systemtemperaturen werden nicht mehr als Systemtemperaturquelle für die Safety-Entscheidung
  verwendet.
- IPMI-Fehler, leere Antworten, Timeouts, Nullwerte und reduzierte DIMM-Sensoranzahlen führen nur zu
  `stale=true` beziehungsweise Cache-Wiederverwendung.
- IPMI-Fehler lösen niemals Shutdown aus.
- Alte gültige DIMM-Werte werden bei IPMI-Fehlern nicht überschrieben.

`sensors` und IPMI werden über einen globalen Sensor-Hardware-Lock serialisiert. Wenn `sensors`
fällig ist oder bereits läuft, wird IPMI in diesem Poll verschoben.

## Typische Fehlerbilder

Leere Antwort:

- `stdout_len=0`
- `sensor_count=0`
- `issues` enthält `empty_output`

Null- oder Leerwerte:

- `null_empty_count` steigt
- `issues` enthält `null_or_empty_values`
- Rohdump zeigt Werte wie `0`, `0.0`, `na`, `n/a`, `No Reading`

Stark reduzierte Sensoranzahl:

- `sensor_count` liegt deutlich unter `last_valid_sensor_count` oder `max_valid_sensor_count`
- `issues` enthält `reduced_sensor_count`
- In `sensor_debug_state.json` steht die vorherige gültige Baseline

Parserfehler:

- Ausgabe ist nicht leer, aber `sensor_count=0`
- `issues` enthält `parsing_error`
- Rohdump zeigt oft geändertes Ausgabeformat oder Fehlermeldungen im stdout

Fehlende Temperaturwerte:

- `temperature_count=0`
- `issues` enthält `missing_temperature_values`

Fehlende Lüfterwerte:

- Früher wurden Lüfter erkannt, aktuell `fan_count=0`
- `issues` enthält `missing_fan_values`

## BMC hängt erkennen

Ein BMC/IPMI-Hänger ist wahrscheinlich, wenn mehrere Polls nacheinander Folgendes zeigen:

- `source="ipmi_sdr_temperature"` hat `timeout`, `empty_output` oder `nonzero_exit`
- `IPMI_CONTROL` meldet `stale=true`
- `sensors` liefert weiterhin Werte, während IPMI ausfällt
- `consecutive_errors` für `ipmi_sdr_temperature` steigt über mehrere Polls
- `last_success_ts` für IPMI bleibt alt, während neue Polls weiterlaufen

Das ist kein Shutdown-Grund. Der Effekt ist nur, dass RAM-/DIMM-Werte aus dem Cache als stale
markiert bleiben.

## ipmitool hängt erkennen

Ein hängendes `ipmitool` zeigt sich durch:

- `cmd` beginnt mit `ipmitool`
- `duration_sec` nahe am konfigurierten IPMI-Timeout
- `exit_code=124`
- `ipmitool_process_count` ist größer als erwartet oder steigt über mehrere Polls
- `poll_start` meldet `overlap_detected=1` oder der normale Programmlock meldet Kollisionen

Wenn `ipmitool_process_count` nach einem Timeout dauerhaft größer 0 bleibt, ist das ein Hinweis
auf stecken gebliebene Prozesse oder blockierende Kernel-/BMC-Kommunikation.
Auch dann bleibt `shutdown_relevant=false`.

## sensors hängt erkennen

Ein hängendes `sensors` zeigt sich durch:

- `cmd="sensors"`
- `duration_sec` nahe am konfigurierten `SENSORS_TIMEOUT_SECS`
- `exit_code=124`
- `sensors_process_count` ist größer als 0, obwohl kein aktiver Poll laufen sollte
- Sensor-Policy meldet `SKIP_ALREADY_RUNNING`
- Cache-Events häufen sich, während `last_success_ts` für `sensors` alt bleibt

Wenn `sensors` leer wird, aber IPMI noch Werte liefert, liegt der Fehler eher im lokalen
lm-sensors/sysfs/I2C-Pfad. Wenn `sensors`, `ipmitool sdr` und `ipmitool sensor list` gleichzeitig
leer werden oder Timeouts liefern, ist ein gemeinsamer BMC-/Bus-/Kernelpfad wahrscheinlicher.
