### 1. Analyse des aktuellen Service

Gesicherte Beobachtungen aus dem (vorherigen) Unit-Stand:

- `ExecStart` zeigte auf `/usr/local/bin/octo-control.sh` mit `--debug` in einer Shell-`while true`-Schleife.
- Diese Datei existiert auf dem Host nicht.
- `Restart=always`, `RestartSec=2`, `Type=simple`.
- Unit war nicht aktiv: `ActiveState=inactive`, `UnitFileState=disabled`.
- Hardening war vorhanden, aber mit widersprüchlicher Doppelsetzung (`ProtectSystem=strict` und später `ProtectSystem=full`).
- Logging ging in `/var/log/octo-control/octo-control.log`.

Abgleich mit Code:

- `octo_control` läuft pro Aufruf als **ein Zyklus** und beendet sich (kein interner Dauerloop), siehe Einstiegspfad in `octo_control/__main__.py`.
- Für Sensorfault-Countdown/Shutdown sind mehrere aufeinanderfolgende Läufe nötig; daher muss systemd zuverlässig wiederholt starten.

---

### 2. Gefundene Probleme

- **Kritisch:** `ExecStart` zeigte auf nicht vorhandenes Script.
- **Kritisch:** Shell-Loop ohne Fehlerabbruch hätte bei fehlendem Script weiter „Ticks“ geloggt, aber keine Regelung ausgeführt.
- **Hoch:** `--debug` im Produktivpfad (unnötige Log-Last/Noise).
- **Mittel:** `RestartSec=2` für eine sicherheitskritische Steuerung eher unnötig aggressiv.
- **Mittel:** Unit war deaktiviert/inaktiv, damit keine Regelzyklen.
- **Niedrig:** doppelte `ProtectSystem`-Zeilen (Konfigurationsdrift).

---

### 3. Risiko-Bewertung

- **Sensorfault-Countdown nie erreicht:** ja, wenn keine echten Zyklen laufen (fehlendes Script/disabled unit).
- **Shutdown nie ausgelöst:** ja, gleicher Grund.
- **Blindflug nicht erkannt:** ja, wenn der Regelzyklus gar nicht läuft.
- **Apply-Recovery greift nicht:** ja, wenn kein Apply-Aufruf stattfindet.
- **Timing-Risiko:** Mit 10s Takt sind 3 kritische Läufe typischerweise nach ~30–45s erreicht (Laufzeit + RestartSec), was zur aktuellen Logik passt.

---

### 4. Empfohlene Änderungen

Ich habe den Service korrigiert und produktionsgerecht gehärtet:

- Direkter Start von `octo_control` über venv-Python statt fehlendem Wrapper.
- `WorkingDirectory=/usr/local/bin/octo_control` gesetzt.
- Debug-Flag entfernt.
- Schleifenlogik auf systemd-Restart umgestellt: ein Zyklus pro Prozesslauf.
- Restart auf konservative 10s gesetzt (`Restart=always`, `RestartSec=10`).
- Hardening beibehalten, Doppelkonflikt entfernt (`ProtectSystem=full` nur einmal).
- `systemd-analyze verify` erfolgreich.
- Backup erstellt: `/etc/systemd/system/octo-control.service.bak.20260405151032`.

Geänderte Datei: `/etc/systemd/system/octo-control.service`

---

### 5. Finale empfohlene Service-Datei

```ini
[Unit]
Description=octo_control fan control (production)
After=local-fs.target
Wants=local-fs.target

[Service]
Type=simple
User=root
Group=root
WorkingDirectory=/usr/local/bin/octo_control

Environment=LANG=C.UTF-8
Environment=LC_ALL=C.UTF-8
Environment=PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

# Ein Regelzyklus pro Prozesslauf; systemd triggert den naechsten Lauf via Restart.
ExecStart=/usr/local/bin/octo_control/.venv/bin/python -m octo_control

Restart=always
RestartSec=10
TimeoutStartSec=60
TimeoutStopSec=20
KillSignal=SIGTERM

StandardOutput=append:/var/log/octo-control/octo-control.log
StandardError=append:/var/log/octo-control/octo-control.log

NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=full
ProtectHome=yes
ProtectHostname=yes
ProtectKernelTunables=yes
ProtectKernelLogs=yes
ProtectControlGroups=yes
ProtectClock=yes
LockPersonality=yes
MemoryDenyWriteExecute=yes
RestrictSUIDSGID=yes
RestrictRealtime=yes
RestrictNamespaces=yes
RemoveIPC=yes
UMask=0077

ReadOnlyPaths=/sys /run/udev
ReadWritePaths=/var/log/octo-control /run

PrivateNetwork=yes
SystemCallArchitectures=native
SystemCallFilter=@system-service @basic-io @file-system @signal
SystemCallErrorNumber=EPERM

DevicePolicy=auto

[Install]
WantedBy=multi-user.target
```

Hinweis für Inbetriebnahme (noch nicht automatisch gestartet):
1. `systemctl daemon-reload`
2. `systemctl enable --now octo-control.service`
3. `systemctl status octo-control.service`

---

### 6. Optional: Timer-Empfehlung

Timer ist möglich (oneshot + `OnUnitActiveSec=10s`) und operativ sauber, aber nicht zwingend besser.

- Vorteil Timer: expliziter Scheduler, klare Trennung zwischen Job und Takt.
- Nachteil Timer: bei Fehlern/Verzögerungen oft weniger „sofortige“ Wiederaufnahme als `Restart=always`.
- Für eure Safety-Ziele ist der jetzt gesetzte Service-Ansatz (ein Zyklus + `Restart=always`) praxistauglich und robust.
