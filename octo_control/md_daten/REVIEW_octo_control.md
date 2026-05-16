## 1. Executive Summary

`octo_control` ist deutlich robuster als zuvor (Audit aus Regelpfad, Apply/State-Konsistenz, read-only Hardware-Check, konservativere IPMI-Strategie). Für einen produktiven Freigabestatus als sicherheitsrelevante Lüftersteuerung sehe ich den Stand jedoch noch **nicht** als ausreichend.

Wichtigste Risiken:
- Die 3-Läufe-Sensorfault-Shutdown-Logik ist an den normalen State-TTL gekoppelt und kann bei Laufpausen/Neustarts ungewollt zurückfallen.
- Bei Blindflug-Situationen (mehrere Sensorquellen ungültig) wird nicht konsequent auf „alle Lüfter 100%“ eskaliert.
- Teilweise fehlgeschlagene `liquidctl set`-Sequenzen können gemischte Hardwarezustände hinterlassen.
- Das System ist effektiv ein One-Shot-Controller und hängt stark von externem Scheduling ab.

Fazit auf Management-Ebene: **testbereit, aber nicht produktionsreif**.

---

## 2. Kritische Analyse

### A. Sensorfault-Logik

Relevanter Code: `octo_control/safety.py`, `octo_control/state.py`, `octo_control/__main__.py`

- Positiv:
  - Eskalation „Sensorfault + kritische Restindikatoren“ ist klar umgesetzt (`sensorfault_critical_count`, Beep, Notlauf, Shutdown bei Lauf 3).
  - Persistenz ist vorhanden (`SENSORFAULT_CRITICAL_COUNT`, `SHUTDOWN_ARMED`).

- Kritisch:
  - `load_state(..., stale_secs)` verwirft den kompletten State bei Alter > `STALE_SECS` (Default 60s). Damit wird auch der Sensorfault-Countdown verworfen.
  - Folge: Bei Scheduler-Jitter, Timer-Aussetzern oder Neustarts ist „3 aufeinanderfolgende Läufe“ nicht deterministisch robust.
  - Die Strategie ist laufbasiert, nicht zeitbasiert. Bei großem Intervall können zwischen Lauf 1 und Lauf 3 mehrere Minuten liegen.

- Bewertung:
  - Funktional korrekt im Idealfall, aber operativ fragil gegenüber realem Scheduling.

### B. Failsafe-Verhalten

Relevanter Code: `octo_control/safety.py`, `octo_control/fan_control.py`

- Positiv:
  - Sensorfault setzt pro Kanal Safe-Werte.
  - Bei harten Restindikatoren wird Notlauf (100%) erzwungen.

- Kritisch:
  - Bei Sensorfault **ohne** harte Restindikatoren bleibt das System auf konfigurierten Safe-Prozenten (z. B. 70/60/80/80), nicht auf globalem 100%-Notlauf.
  - Bei breitem Sensorausfall kann das ein Blindflug mit zu geringer Lüfterleistung sein.
  - Kein separater „Blindflug-Panikmodus“ bei multiplen, gleichzeitig verlorenen Schlüsselquellen.

- Bewertung:
  - Für „einzelne Sensorfehler“ brauchbar, für „mehrfache Ausfälle unter Last“ riskant.

### C. Cache/IPMI

Relevanter Code: `octo_control/__main__.py` (`_refresh_ipmi_dimms_with_policy`, `_ipmi_control_freshness`), `octo_control/ipmi.py`

- Positiv:
  - Soft-/Hard-Stale-Trennung, Backoff und Cache-Reuse schonen BMC/IPMI.
  - Hard-stale-Werte werden nicht blind in die Regelung übernommen.

- Kritisch:
  - Bei invalidem Cache wird innerhalb des Backoff-Fensters bewusst nicht refresht; je nach Lage fehlt dann länger RAM-Telemetrie.
  - Konfigurationsgrenzen sind nicht vollständig gegeneinander abgesichert (z. B. `min_refresh_interval` kann größer als `hard_stale` gesetzt werden).

- Bewertung:
  - Hardwarefreundlich und konservativ, aber mit Risiko längerer Telemetrie-Lücken.

### D. Apply/State

Relevanter Code: `octo_control/octo.py`, `octo_control/__main__.py` (`_persist_apply_outcome`)

- Positiv:
  - State wird bei Apply-Fehler nicht als erfolgreich fortgeschrieben.
  - Fehler-Logs sind nicht mehr irreführend.

- Kritisch:
  - Bei teilweisem Apply-Fehler gibt es kein unmittelbares „Konsolidieren auf sicheren Zustand“ (z. B. Best-Effort-Notlauf-Write).
  - Ergebnis kann ein gemischter Lüfterzustand auf realer Hardware sein bis zum nächsten Lauf.

- Bewertung:
  - Konsistenz zwischen Software-State und Apply-Erfolg ist verbessert, Hardware-Zwischenzustände bleiben ein Risiko.

### E. Hardware-Risiken

- Kanalzuordnung/Fan-Mapping ist hardwareabhängig; Fehlmapping bleibt ein reales Risiko.
- `ipmitool` und `liquidctl` Verhalten ist auf echter Hardware oft nicht deterministisch (Timeouts, Busy-Zustände, intermittierende Parsergebnisse).
- Shutdown-Kommando kann fehlschlagen (Rechte/Servicezustand), dann läuft das System trotz Eskalation weiter.

**UNSICHER – muss auf echter Hardware getestet werden.**

---

## 3. Konkrete Probleme

### Problem 1: Sensorfault-Countdown wird über globales State-Staleness entwertet
- Beschreibung: Safety-Counter liegt im gleichen State mit TTL-Verfall (`stale_secs`).
- Wann: Laufabstand > `STALE_SECS`, Boot-Verzögerung, Timer-Aussetzer.
- Risiko: Shutdown-Eskalation greift zu spät oder gar nicht.
- Priorität: **kritisch**

### Problem 2: Kein harter Blindflug-Notlauf bei multiplen Sensorverlusten
- Beschreibung: Bei Sensorfault ohne harte Restindikatoren nur kanalweise Safe-Werte, kein globales 100%-Failsafe.
- Wann: Mehrere Sensorquellen fallen gleichzeitig aus, Last steigt trotzdem.
- Risiko: Überhitzung trotz „degraded“ Betrieb.
- Priorität: **kritisch**

### Problem 3: Teil-Apply kann gemischte Lüfterzustände hinterlassen
- Beschreibung: Einzelne `liquidctl set` Kommandos können fehlschlagen, ohne sofortigen Recovery-Write.
- Wann: Transiente USB/BUS-Probleme, Timeout, tool-interne Fehler.
- Risiko: Uneinheitliche Lüfterkurven, thermische Instabilität.
- Priorität: **hoch**

### Problem 4: Laufbasierte Eskalation ohne Laufzeitgarantie
- Beschreibung: Controller ist One-Shot; Intervall wird extern garantiert.
- Wann: Timer/Cron falsch konfiguriert, Systemlast, Scheduler-Jitter.
- Risiko: Notfallreaktion zeitlich zu langsam.
- Priorität: **hoch**

### Problem 5: Längere RAM-Telemetrie-Lücken durch Backoff
- Beschreibung: Invalider IPMI-Cache + Backoff kann RAM-Daten länger ausblenden.
- Wann: BMC instabil, Parser-Fehler, kurze Störphase mit anschließender Ruhe.
- Risiko: Blindspot bei RAM-bezogener Regelung/Kritikalität.
- Priorität: **mittel**

### Problem 6: Audit-„grün“ ist teilweise policy-getrieben
- Beschreibung: Lint/Static-Audit wird über konfigurationsseitige Reduktion (z. B. breite pylint-Deaktivierungen) beruhigt.
- Wann: Immer.
- Risiko: Audit-Signalqualität sinkt für Architektur-/Wartungsprobleme.
- Priorität: **niedrig**

---

## 4. Worst-Case-Szenarien

### Szenario 1: Sensor-Ausfall + Temperatur steigt
- Ablauf:
  1. RAM-/Front-/Rear-Quellen fallen aus.
  2. System bleibt im Sensorfault-Safe-Profil, aber ohne globale 100%-Eskalation.
  3. Reale Gehäuse-/RAM-Temperatur steigt schnell unter Last.
- Wirkung: Kritischer thermischer Zustand ohne harte Gegenmaßnahme.
- Bewertung: **UNSICHER – muss auf echter Hardware getestet werden.**

### Szenario 2: IPMI hängt oder liefert inkonsistente Daten
- Ablauf:
  1. IPMI liefert ungültige Daten, Backoff aktiviert.
  2. Über mehrere Läufe fehlen verwertbare RAM-Werte.
  3. Regelung stützt sich primär auf verbleibende Quellen.
- Wirkung: Teilblindflug bei RAM-Thermik; Reaktion hängt stark von Restsensoren ab.
- Bewertung: konservativ, aber nicht narrensicher.

### Szenario 3: Lüfter-Apply schlägt teilweise fehl
- Ablauf:
  1. Einige `liquidctl set`-Kommandos erfolgreich, einige fehlschlagen.
  2. Software-State wird nicht als Erfolg markiert (gut), Hardware aber bleibt gemischt (schlecht).
  3. Bis zum nächsten erfolgreichen Lauf bleibt inkonsistenter Lüfterzustand bestehen.
- Wirkung: Unvorhersehbare Kühlleistung einzelner Zonen.

### Szenario 4: Sensorfault-Shutdown erreicht nie Lauf 3
- Ablauf:
  1. Lauf 1/2 kritisch, dann Laufpause > `STALE_SECS` oder Neustart.
  2. State wird als stale verworfen, Counter zurück auf 0.
  3. Eskalation startet faktisch neu.
- Wirkung: Eskalation verzögert, potenziell trotz persistenter Störung.

---

## 5. Verbesserungen

Nur kleine, zielgerichtete Änderungen:

1. **Safety-Counter von allgemeiner State-TTL entkoppeln**
- `sensorfault_critical_count`/`shutdown_armed` in separatem Safety-State ohne `stale_secs`-Reset führen.

2. **Blindflug-Panikmodus einführen**
- Wenn mehrere Schlüsselquellen gleichzeitig ungültig sind: sofort alle Lüfter 100% (optional zusätzlicher Shutdown-Countdown).

3. **Apply-Recovery bei Teilfehlern**
- Nach Teilfehler sofortiger Best-Effort-Fallback: einheitlicher Notlauf-Write (100%) + klarer „degraded_apply“-State.

4. **Laufzeit-Schutz ergänzen**
- `last_run_ts` prüfen; bei zu langem Intervall kritisch loggen und konservativ regeln.

5. **Konfigurations-Guardrails**
- `ipmi_min_refresh_interval_secs <= ipmi_hard_stale_secs` erzwingen.

---

## 6. Finale Bewertung

Aktueller Status: **testbereit**

Nicht „produktionsreif“, weil für eine sicherheitskritische Lüftersteuerung noch zentrale Schutzlücken bestehen:
- robustes Verhalten bei Scheduler-/Run-Lücken,
- harter Blindflug-Failsafe,
- deterministische Recovery bei Teil-Apply-Fehlern.

Was fehlt noch für produktionsreif:
- Hardwarenahe Stresstests mit echten Ausfallszenarien,
- Abnahme der Shutdown-/Notlauf-Strategie unter realen Intervallen,
- Nachweis, dass Blindflug-Fälle konservativ (thermisch sicher) abgefangen werden.

**UNSICHER – muss auf echter Hardware getestet werden.**
