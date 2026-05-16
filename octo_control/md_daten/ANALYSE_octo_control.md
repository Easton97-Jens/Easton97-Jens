# Kurzfassung

- `octo_control` ist eine Python-basierte, one-shot Lüfterregelung für Server-Hardware mit Fokus auf `liquidctl`-Ausgabe, mehreren Temperatursensorquellen (`/sys`, `sensors`, `ipmitool`) und Safety-Mechanismen.
- Die zentrale Steuerung sitzt in [__main__.py](/usr/local/bin/octo_control/octo_control/__main__.py#L761), die Regelkurven in [fan_control.py](/usr/local/bin/octo_control/octo_control/fan_control.py#L111), Notfalllogik in [safety.py](/usr/local/bin/octo_control/octo_control/safety.py#L91).
- Es gibt solide Grundbausteine (Locking, Cache, Zustandsdatei, sichere Subprocess-Wrapper), aber auch klare Risiken: ungenutzte Konfigurationspfade, potenziell veraltete Messwerte, schwere Audit-Phase im Regelzyklus, und mehrere Inkonsistenzen zwischen Konfiguration und tatsächlicher Nutzung.

# Zweck des Projekts

## Gesicherte Beobachtungen aus Code

- Einstieg ist `python -m octo_control`; `ensure_venv()` wird direkt beim Import ausgeführt ([__main__.py](/usr/local/bin/octo_control/octo_control/__main__.py#L9), [bootstrap.py](/usr/local/bin/octo_control/octo_control/bootstrap.py#L150)).
- Ziel ist Temperaturerfassung aus mehreren Quellen und Ableitung von 4 Ausgabekanälen (Front/Sock/Chip/Rear), anschließend Schreiben auf `liquidctl`-Fans 1-8 ([fan_control.py](/usr/local/bin/octo_control/octo_control/fan_control.py#L138), [octo.py](/usr/local/bin/octo_control/octo_control/octo.py#L92)).
- Sensorquellen:
- `sysfs` (`/sys/class/hwmon`, primär w83795 + coretemp) ([sysfs.py](/usr/local/bin/octo_control/octo_control/sysfs.py#L294), [cpu.py](/usr/local/bin/octo_control/octo_control/cpu.py#L20))
- `sensors`-CLI (gecacht) ([sensors.py](/usr/local/bin/octo_control/octo_control/sensors.py#L43))
- `ipmitool sdr type Temperature` (gecacht) ([ipmi.py](/usr/local/bin/octo_control/octo_control/ipmi.py#L40))
- `liquidctl status` für OCTO-Sensor 1/2 ([octo.py](/usr/local/bin/octo_control/octo_control/octo.py#L32))
- Safety-Ziele sind klar implementiert: Safe-Boost bei Sensorausfall, Notlauf 100%, optional Shutdown ([safety.py](/usr/local/bin/octo_control/octo_control/safety.py#L64), [safety.py](/usr/local/bin/octo_control/octo_control/safety.py#L91)).

## Annahmen/Interpretation

- Im Produktionsbetrieb ist das vermutlich als periodischer One-Shot (z. B. systemd timer/cron) gedacht, nicht als permanenter Daemon, weil kein Hauptloop existiert.
- Die Software ist auf ein bestimmtes Hardwareprofil zugeschnitten (Supermicro/Serverboard mit w83795 + IPMI + externem OCTO/liquidctl).

# Architektur und Aufbau

## Gesicherte Beobachtungen aus Code

- Struktur ist flach und modular unter `octo_control/`, keine Unterpakete.
- Kernmodule:
- Orchestrierung: [__main__.py](/usr/local/bin/octo_control/octo_control/__main__.py#L761)
- Konfiguration: [config.py](/usr/local/bin/octo_control/octo_control/config.py#L28)
- Regelung: [fan_control.py](/usr/local/bin/octo_control/octo_control/fan_control.py#L111)
- Safety: [safety.py](/usr/local/bin/octo_control/octo_control/safety.py#L91)
- Hardware-I/O: [sysfs.py](/usr/local/bin/octo_control/octo_control/sysfs.py#L294), [cpu.py](/usr/local/bin/octo_control/octo_control/cpu.py#L56), [sensors.py](/usr/local/bin/octo_control/octo_control/sensors.py#L43), [ipmi.py](/usr/local/bin/octo_control/octo_control/ipmi.py#L40), [octo.py](/usr/local/bin/octo_control/octo_control/octo.py#L32)
- Persistenz: [cache.py](/usr/local/bin/octo_control/octo_control/cache.py#L30), [state.py](/usr/local/bin/octo_control/octo_control/state.py#L27), DIMM-State in [dimm.py](/usr/local/bin/octo_control/octo_control/dimm.py#L96)
- Labeling/Overrides: [labels.py](/usr/local/bin/octo_control/octo_control/labels.py#L111), Datei [label_overrides.tsv](/usr/local/bin/octo_control/label_overrides.tsv)
- Locking/Infra: [lock.py](/usr/local/bin/octo_control/octo_control/lock.py#L10), [utils.py](/usr/local/bin/octo_control/octo_control/utils.py#L236), [logging_de.py](/usr/local/bin/octo_control/octo_control/logging_de.py#L23), [bootstrap.py](/usr/local/bin/octo_control/octo_control/bootstrap.py#L150)
- Post-Run QA/Audit: [postrun_checks.py](/usr/local/bin/octo_control/octo_control/postrun_checks.py#L218)

- Daten- und Kontrollfluss:
- Start: Config laden, umask setzen, Logger/Runner anlegen, State laden.
- Lock: non-blocking Lock auf `/run/octo-control.lock`.
- Hot Path: `sysfs` + `liquidctl status`.
- Kaltpfad (TTL-basiert): `sensors` und IPMI in Cache.
- Parsing/Priorisierung: SYS-Temp-Quelle wählen (`sysfs > ipmi > sensors`).
- CPU/DIMM-Analyse.
- Entscheidung: Fankurven.
- Safety: Sensorfehler, Kritikalität, Notlauf/Shutdown.
- Apply: `liquidctl set ...`.
- State speichern.
- Audit laufen lassen (immer).
- Exitcode bilden.

## Annahmen/Interpretation

- Design ist ein "single-run pipeline" mit starker Log-Transparenz und hohem Fokus auf Diagnose.

# Wichtige Module und Funktionen

## Gesicherte Beobachtungen aus Code

- [__main__.py](/usr/local/bin/octo_control/octo_control/__main__.py#L761) `main()` orchestriert alles phasenweise.
- [config.py](/usr/local/bin/octo_control/octo_control/config.py#L124) `load_config()` mischt ENV + CLI und baut `AppConfig`.
- [fan_control.py](/usr/local/bin/octo_control/octo_control/fan_control.py#L111) `compute_fan_outputs()` implementiert alle Regelkurven + Hysterese + Boost.
- [safety.py](/usr/local/bin/octo_control/octo_control/safety.py#L64) `apply_sensor_failures()` erzwingt Safe-Werte bei ungültigen Quellen.
- [safety.py](/usr/local/bin/octo_control/octo_control/safety.py#L91) `evaluate_critical_and_shutdown()` zählt Übertemperaturen, aktiviert Notlauf, optional Shutdown.
- [octo.py](/usr/local/bin/octo_control/octo_control/octo.py#L92) `apply_outputs()` mappt Logikkanäle auf physische Fans.
- [sysfs.py](/usr/local/bin/octo_control/octo_control/sysfs.py#L294) `hot_path_read()` findet passenden hwmon-Chip und liest `temp*_input`.
- [ipmi.py](/usr/local/bin/octo_control/octo_control/ipmi.py#L40) `refresh_ipmi_dimms_cache()` führt Primär/Fallback-Befehl aus und persistiert Metadaten.
- [sensors.py](/usr/local/bin/octo_control/octo_control/sensors.py#L43) `refresh_sensors_plain_cache()` cached Rohoutput.
- [cpu.py](/usr/local/bin/octo_control/octo_control/cpu.py#L56) `compute_cpu_values()` bevorzugt sysfs/coretemp, fallback `sensors`.
- [dimm.py](/usr/local/bin/octo_control/octo_control/dimm.py#L23) `process_dimm_data()` + [dimm.py](/usr/local/bin/octo_control/octo_control/dimm.py#L96) `dimm_health_check()`.
- [cache.py](/usr/local/bin/octo_control/octo_control/cache.py#L248) `maybe_refresh()` kapselt TTL-/Refresh-Policy.
- [labels.py](/usr/local/bin/octo_control/octo_control/labels.py#L586) `rebuild_auto_file()` regeneriert `label_overrides.tsv`.

# Detaillierte Funktionsweise der Lüftersteuerung

## Gesicherte Beobachtungen aus Code

1. Eingangswerte und Priorität
- `chip_src` kommt primär aus `sysfs temp1_input`.
- `sys_ipmi` wird explizit priorisiert: `sysfs`, sonst `ipmi`, sonst `sensors` ([__main__.py](/usr/local/bin/octo_control/octo_control/__main__.py#L562)).
- `cpu_max` kommt aus `coretemp` sysfs, fallback auf `sensors` ([cpu.py](/usr/local/bin/octo_control/octo_control/cpu.py#L56)).
- `ram_max` kommt aus IPMI-DIMM-Maximum ([ipmi.py](/usr/local/bin/octo_control/octo_control/ipmi.py#L273)).
- OCTO-Sensor 2 geht in Front/Rear-Quelle ein ([fan_control.py](/usr/local/bin/octo_control/octo_control/fan_control.py#L138), [fan_control.py](/usr/local/bin/octo_control/octo_control/fan_control.py#L140)).

2. Kanalzuordnung
- Front-Kanal -> `fan1`, `fan2`, `fan3`.
- Sock-Kanal -> `fan7`, `fan8`.
- Chipset-Kanal -> `fan4`.
- Rear-Kanal -> `fan5`, `fan6`.
- Umsetzung in [octo.py](/usr/local/bin/octo_control/octo_control/octo.py#L92).

3. Kurvenlogik (Defaults aus Config)
- Front (Quelle = max(SYS_IPMI, RAM_MAX, OCTO_S2)):
  `<50 -> FRONT_MIN(45), <55 ->55, <60 ->65, <65 ->75, sonst 100`.
- Sock (Quelle = CPU_MAX):
  `<40 -> SOCK_MIN(15), <50 ->30, <60 ->50, <70 ->70, sonst 100`.
- Chip (Quelle = CHIP_SRC):
  Ziel `<45 -> CHIP_MIN(35), <55 ->50, <65 ->75, sonst 100`, mit Hysterese `CHIP_HYST=3` und Absenk-Haltezeit `CHIP_DOWN_HOLD=30s`.
- Rear (Quelle = max(SYS_IPMI, RAM_MAX, OCTO_S2)):
  Hysterese `REAR_ON_TH=60`, `REAR_OFF_TH=58`; wenn aus -> 0, wenn an -> `<60 40`, `<65 50`, `<70 70`, sonst 100`, mindestens `REAR_MIN=40`.

4. Boost-/Schutzlogik über Chipsatz
- `BOOST1=75`: Rear mindestens 70.
- `BOOST2=78`: Rear mindestens 85, Front mindestens 55.
- `BOOST3=80`: `fan4=100`, Rear=100, Front mindestens 70.

5. Sicherheitsmechanismen
- Bei ungültiger Front-/Sock-/Rear-Quelle: Safe-Werte (`SAFE_FRONT=70`, `SAFE_SOCK=60`, `SAFE_REAR=80`).
- CHIP-Safe wird gesetzt, wenn `dio` und `octo_s1` beide ungültig sind (`SAFE_CHIP=80`).
- Bei Sensorfehlern: `sensor_fault=1`, Shutdown-Pfad wird bewusst nicht ausgeführt.
- Kritisch-Schwellen ohne Sensorfehler:
- `CPU_MAX >= 85`
- `CHIP_SRC >= 85`
- `FRONT_SRC >= 70`
- `RAM_MAX >= 85`
- Über `OVER_LIMIT_COUNT=3` -> Notlauf 100%.
- Nach zusätzlichem Zähler (`SHUTDOWN_AFTER_EXTRA=2`) -> optional `shutdown -h now` bei `ENABLE_SHUTDOWN=1`.

## Annahmen/Interpretation

- Die Regelung priorisiert Stabilität und "nicht zu spät hochdrehen" über feingranulare Effizienz.
- Der Ansatz ist robust gegen einzelne Sensorfehler, aber bei breitem Sensorausfall potenziell riskant.

# Abhängigkeiten und Systemintegration

## Gesicherte Beobachtungen aus Code

- Externe Kommandos:
- `liquidctl status`, `liquidctl set ...` ([octo.py](/usr/local/bin/octo_control/octo_control/octo.py#L32), [octo.py](/usr/local/bin/octo_control/octo_control/octo.py#L92))
- `sensors` ([sensors.py](/usr/local/bin/octo_control/octo_control/sensors.py#L50))
- `ipmitool -c sdr type Temperature` + Fallback ohne `-c` ([ipmi.py](/usr/local/bin/octo_control/octo_control/ipmi.py#L13))
- `ipmitool mc info` Health-Check ([__main__.py](/usr/local/bin/octo_control/octo_control/__main__.py#L926))
- `beep` (optional) ([safety.py](/usr/local/bin/octo_control/octo_control/safety.py#L31))
- `/sbin/shutdown -h now` (optional) ([safety.py](/usr/local/bin/octo_control/octo_control/safety.py#L139))
- Hardware-/Systempfade:
- `/sys/class/hwmon/*` für Temperaturen/Labels
- `/run/*` für state/cache/lock
- default Label-Datei: `/usr/local/bin/octo_control/label_overrides.tsv`
- Prozess-Härtung:
- `safe_run()` erzwingt erlaubte Binary-Pfade und gehärtete ENV (`LANG=C`, `LC_*`) ([utils.py](/usr/local/bin/octo_control/octo_control/utils.py#L236)).
- `CommandRunner` blockiert Schreibbefehle im Dry-Run ([utils.py](/usr/local/bin/octo_control/octo_control/utils.py#L283)).
- Kein expliziter Proxmox-spezifischer Code gefunden.

- Systemvoraussetzungen:
- Linux mit hwmon/sysfs.
- `liquidctl`, `lm-sensors` (`sensors`), `ipmitool`.
- Rechte zum Lesen von `/sys`, Zugriff auf OCTO/USB, ggf. BMC-Zugriff, optional Shutdown-Recht.
- Schreibrechte auf `/run` und auf Label-Datei-Pfad (default unter `/usr/local/bin`).

# Konfiguration und Betrieb

## Gesicherte Beobachtungen aus Code

- Konfiguration erfolgt über ENV + CLI, keine YAML/JSON-Hauptkonfigdatei.
- Wichtige CLI-Flags:
- `--debug`, `--test`, `--dry-run`, `--seed-auto`, `--log=...`, `--log-level=...`, `--color=...`, `--fake=KEY=VAL` ([config.py](/usr/local/bin/octo_control/octo_control/config.py#L193)).
- Wichtige ENV-Klassen:
- Pfade: `STATE`, `CACHE_DIR`, `LOCKFILE`, `LABEL_OVERRIDES_FILE`, `DIMM_STATE_FILE`.
- Timing: `STALE_SECS`, `SENSORS_PLAIN_TTL`, `IPMI_DIMM_TTL`, Timeouts.
- Regelung: `FRONT_MIN`, `SOCK_MIN`, `CHIP_MIN`, `REAR_*`, `BOOST*`, Hysterese.
- Safety: `SAFE_*`, `*_OVER_C`, `OVER_LIMIT_COUNT`, `ENABLE_SHUTDOWN`.
- Logging/Audit: `LOG_*`, `RAW_*`, `AUDIT_*`.
- Caching:
- `sensors_plain.cache` und `ipmi_dimms.cache` mit `ts/ok/ttl/meta_*` + Payload.
- Zustand:
- Hauptzustand in `/run/octo-control.state`.
- DIMM-Historie in `/run/octo-control.dimm_state`.
- Lock:
- Non-blocking File-Lock auf `/run/octo-control.lock`.
- Betriebsartefakte wie `requirements.txt`, `requirements-dev.txt`, systemd-Unit, Crondatei wurden im Repo nicht gefunden.

## Annahmen/Interpretation

- Ohne externen Scheduler läuft das Tool nur einmal.
- `LOOP_SECS` deutet auf geplanten Loop hin, wird aber aktuell nicht verwendet.

# Risiken und Schwachstellen

## Gesicherte Beobachtungen aus Code (priorisiert)

1. Hoch: Audit-Lauf im Regelzyklus kann Aktualität verschlechtern
- Audit läuft immer am Ende, auch bei Lock-Kollision und bei Exceptions ([__main__.py](/usr/local/bin/octo_control/octo_control/__main__.py#L549), [__main__.py](/usr/local/bin/octo_control/octo_control/__main__.py#L796)).
- Audit enthält schwere Toolkette (`bandit`, `ruff`, `flake8`, `pylint`, `mypy`, `pyright`, `safety`) ([postrun_checks.py](/usr/local/bin/octo_control/octo_control/postrun_checks.py#L16)).
- Risiko: lange Laufzeit, häufige Lock-Kollisionen, verzögerte Regelupdates.

2. Hoch: Erfolgs-Logging trotz teilweiser Apply-Fehler
- `apply_outputs()` loggt am Ende immer "Fertig... gesendet", selbst wenn einzelne `liquidctl set` fehlschlagen; nur Rückgabecode signalisiert Fehler ([octo.py](/usr/local/bin/octo_control/octo_control/octo.py#L119)).
- Risiko: irreführende Betriebsbeobachtung.

3. Hoch: State wird auch bei fehlgeschlagenem Apply fortgeschrieben
- Nach `apply_outputs()` werden `state.*` aktualisiert und gespeichert, unabhängig vom `apply_rc` ([__main__.py](/usr/local/bin/octo_control/octo_control/__main__.py#L1007)).
- Risiko: interner Zustand driftet von realer Hardwareausgabe weg.

4. Hoch: Sensorfehler deaktivieren Shutdown-Entscheidung
- Bei `sensor_fault=1` werden `over_count/panic_count` zurückgesetzt und kein kritischer Shutdown-Pfad ausgeführt ([safety.py](/usr/local/bin/octo_control/octo_control/safety.py#L95), [safety.py](/usr/local/bin/octo_control/octo_control/safety.py#L148)).
- Risiko: Bei realem thermischem Problem + Sensorausfall evtl. kein Shutdown.

5. Mittel: Roh-Logging kann ungebremst groß werden
- `log_raw_block()` ignoriert `max_lines/max_chars` explizit ([logging_de.py](/usr/local/bin/octo_control/octo_control/logging_de.py#L224)).
- `liquidctl status` und Cache-Rohdaten werden komplett geloggt.
- Risiko: große Logs, I/O-Last, erschwerte Analyse.

6. Mittel: Konfigurations-/Code-Drift
- `LOOP_SECS`, `AUDIT_AUTO_INSTALL`, `AUDIT_PIP_UPGRADE`, `SYS_DIFF_WARN` sind konfigurierbar, aber in der Logik nicht genutzt.
- `check_sysfs_health_transition()` und `log_sysfs_detail_info()` existieren, werden nicht aufgerufen ([sysfs.py](/usr/local/bin/octo_control/octo_control/sysfs.py#L388), [sysfs.py](/usr/local/bin/octo_control/octo_control/sysfs.py#L406)).
- `hotpath_state_dir`/`octo_state_file` sind konfiguriert, aber praktisch ungenutzt.
- Risiko: falsche Operator-Erwartung, Wartungsaufwand.

7. Mittel: Stale- und TTL-Strategie kann veraltete Werte weiterverwenden
- Cache kann stale aber noch nicht TTL-fällig weiter genutzt werden ([cache.py](/usr/local/bin/octo_control/octo_control/cache.py#L281)).
- Risiko: träge Reaktion auf schnelle Temperaturänderungen.

8. Niedrig: Lock-FD-Leak bei Kollision
- Bei `BlockingIOError` in `acquire_nonblocking()` wird `fd` nicht geschlossen ([lock.py](/usr/local/bin/octo_control/octo_control/lock.py#L21)).
- Risiko gering bei One-Shot, aber formal fehlerhaft.

9. Niedrig-Mittel: Mehrere Parameter/Flags ohne Wirkung
- `allow_sysfs` wird in mehreren Funktionen sofort verworfen (`del allow_sysfs`), `icons_enabled` baut leere Iconsets.
- Risiko: technische Schulden, potenzielle Fehlannahmen im Betrieb.

## Annahmen/Interpretation

- Die größten operativen Risiken liegen nicht im Kurvenalgorithmus selbst, sondern im Betriebsmodell (One-Shot + schwerer Audit + Locking) und in Observability-Inkonsistenzen.

# Verbesserungsvorschläge

- Audit und Regelung trennen: Audit vollständig aus dem Regelpfad auslagern (separater Timer/CI-Job), bei Lock-Kollision keinen Audit starten.
- Apply-Transparenz und Zustandskonsistenz korrigieren: Erfolg nur bei `rc==0` melden; State nur bei erfolgreichem Apply fortschreiben; Teilfehler pro Fan-Kommando strukturiert loggen.
- Sensor-/Fail-Safe-Politik schärfen: für "Sensorfault + gleichzeitig hohe Restindikatoren" klaren Notfallmodus definieren, optional minimalen Hard-Limit-Shutdown auf unabhängiger Quelle.
- Logging begrenzen und strukturieren: `RAW_MAX_LINES/RAW_MAX_CHARS` tatsächlich anwenden, Rohdaten nur in Debugmodus oder sampling-basiert.
- Konfigurationsbereinigung: tote Configs entfernen oder implementieren (`LOOP_SECS`, `AUDIT_*`, `SYS_DIFF_WARN`), ungenutzte Funktionen/States konsolidieren.
- Robustheit Locking/Infra: FD bei Lock-Kollision sauber schließen, Returncodes konsistent semantisieren.
- Testbarkeit erhöhen: Unit-Tests für Kurven/Hysterese/Safety-Zähler, Parser-Tests für IPMI/sensors/liquidctl-Varianten, Fehlerpfadtests.
- Betriebsdokumentation nachziehen: benötigte Pakete, Rechte, Beispiel systemd timer, Dry-Run-Validierung, Alerting.

# Fazit

- `octo_control` ist funktional bereits ein ernstzunehmendes Lüftersteuerungs-Framework mit klaren Sicherheitsintentionen, guter modularer Trennung und brauchbarer Diagnostik.
- Die größten Lücken sind betrieblicher Natur: Zyklusmodell, Audit-Kopplung, einige Status-/Log-Konsistenzprobleme und Konfigurationsdrift.
- Mit wenigen gezielten Änderungen (Regelpfad schlank halten, State/Apply konsistent machen, Sensorfault-Politik schärfen) kann die Lösung deutlich robuster und produktionssicherer werden.

# Knappe Zusammenfassung für Administratoren

- Das Tool liest Server- und DIMM-Temperaturen aus mehreren Quellen und setzt damit OCTO-Lüftergeschwindigkeiten.
- Es hat Safety-Fallbacks und kann im Extremfall herunterfahren.
- Kritisch für den Betrieb: als periodischer One-Shot sauber schedulen, Audit aus dem Regelzyklus entfernen, und Alarmierung auf Apply-Fehler setzen.

# Technische Zusammenfassung für Entwickler

- Architektur ist modular und gut nachvollziehbar; zentrale Pipeline in `main()`, Entscheidung in `compute_fan_outputs()`, Safety in `evaluate_critical_and_shutdown()`.
- Parser-/Cache-/State-Schichten sind vorhanden, aber nicht durch Tests abgesichert.
- Wichtigste technische Schulden: ungenutzte Configpfade, entkoppelter Audit fehlt, fehlende Begrenzung für RAW-Logs, inkonsistente Erfolgssignale bei Fan-Apply.

# Die 3 wichtigsten sofortigen Verbesserungen

1. Audit aus dem Fan-Regelpfad entfernen und separat ausführen.
2. `apply_outputs()`/State-Handling konsistent machen (kein Success-Log und kein State-Commit bei Apply-Fehlern).
3. Sensorfault-Strategie und harte Sicherheitsgrenzen überarbeiten, damit bei Ausfällen kein gefährlicher Blindflug entsteht.
