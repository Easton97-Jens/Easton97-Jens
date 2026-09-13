# Ressourcenbeobachtungen

## Laufzeitumgebung und lokale Kapazität

Der beobachtete Host ist Ubuntu 26.04.1, Kernel 7.0.0-31, x86_64, 16 logische CPUs, ungefähr 46 GiB RAM und 42 GiB verfügbar, 9 GiB Swap. Die Storage-Feasibility-Vorprüfung bestand mit einem geplanten temporären Budget von 40 GiB. Der private registrierte Run-Root unter `/var/tmp/codex/ModSecurity-conector/runs/general-state/20260913T142629Z-e475baa` wurde mit Modus 0700 angelegt.

Installierte relevante lokale Toolchain umfasst GCC/G++ 15.2, Clang/clang++/clang-tidy 21.1.8, CMake 4.2.3, Ninja 1.13.2, Go 1.27.1, Python 3.14.7 als `/usr/local/bin/python3`, Apache 2.4.66/APXS und libmodsecurity 3.0.14. Repository `.venv` verwendet Python 3.14.4 ohne pytest; Tests wählten deshalb die verfügbare System-Python-Umgebung nach expliziter Prüfung. Runtime-Pins werden separat in `05-toolchain-inventory.md` geführt. Fehlende Hostbinaries/Tools und externe Services sind dort nachgewiesen.

## Gemessene Nutzungsdaten

Für mehrere Connectoren liegen begrenzte Ressourcenproben vor; eine standardisierte CPU/FD/Socket-/Latenzreihe über alle Hosts gibt es nicht. Diese Stichproben sind keine Produktionskapazität.

| Messgröße | Aktueller Beleg | Aussagegrenze | Erforderliche Messung |
|---|---|---|---|
| Hostkapazität | 16 CPU, ca. 46 GiB RAM; 40-GiB temp preflight bestanden | Systemmomentaufnahme, keine Connectorquote | Zielumgebungskapazität separat messen.
| Traefik native | 9.819 s; beobachtete RSS-Summe 141,924 KiB; ein Sample | Kurzsample, keine Peak/Idle- oder Ceiling-Aussage | Wiederholte kontrollierte Last mit CPU, FD, RSS und Tail-Latency.
| lighttpd patched | Zwei Samples: 3.179/3.231 s; Peak RSS 96,688/96,560 KiB | Begrenzte Runs, kein Durchsatzprofil | Kontrollierte Bounded-Load wiederholen.
| HAProxy HTX | 290-MiB-Lane; Peak RSS/FD nicht erhoben | Speichergröße der Versuchslane, kein Prozessverbrauch | Prozess-RSS/FD und Host-Tail-Latency nachmessen.
| Common timeout/cancel | Timeout-/Admission-/Cancellation-Contract bestanden; Envoy ext_proc Cancel gefolgt von erfolgreicher Anfrage | Einzelne lokale Verträge/Runs, kein Tail-Latencyprofil | Ende-zu-Ende-Timer inkl. Host-/Observerpfad.
| Framework Linearität | 1.236 s belastet; isoliert 0.559/0.501/0.556 s; voller Retry 292/292 | Ein Testfall, keine Connectorleistung | Schwellen auf stabiler, dokumentierter CPU-Last beobachten.
| Disk/cache | Komponentenbuilds liegen im externen Runbaum; gesamter Runbaum vor Cleanup etwa 5.9 GiB | Run-Artefakte ≠ Deploymentgröße | Komponenten-/Cachegrößen und Speicherreste separat dokumentieren.
| Durchsatz/Backpressure | Keine gemeinsame RPS-/Concurrency-/Latenzreihe | Keine Aussage zu nachhaltigem Durchsatz/Abwurf | Definierte Clientlast und Abbruchschwelle je gewähltem Pfad.

## Laufzeitmessungen je Integrationspfad

`nicht erhoben` bezeichnet hier eine konkrete Messlücke: die per-path Ergebnisaufzeichnung enthält keinen solchen Zähler. Prozessstopp nach jedem Lauf ist kein Beleg für eine bestimmte Prozessanzahl während des Runs.

| Pfad | Prozesszahl | RSS | FD | Sockets / Ports | Runtime-Dateien | Log-/Eventwachstum | Stabilität und Fehlerzahl |
|---|---|---|---|---|---|---|---|
| Apache native | nicht erhoben; Hostprozesse danach gestoppt | nicht erhoben | nicht erhoben | Listener danach abgebaut; Zähler während Lauf fehlt | `/var/tmp/codex/ModSecurity-conector/runs/general-state/20260913T142629Z-e475baa/apache-exec` | Audit-/Errorbelege vorhanden; Bytes/Events nicht gezählt | 3 Basissmokes pass; 1 Vollphasenfall 413 statt 403; P4 nicht ausgeführt nach containment stop |
| NGINX native | kein Prozess gestartet | kein Hostprozess-RSS | keine Hostprozess-FD | kein Listener/Socket blieb; kein Request | `.../nginx-exec/build/nginx-harness/ModSecurity-conector-nginx-runtime-0` | chown-EINVAL für www-data, daemon und nobody; Logbytes nicht gezählt | Source/kurzer Root aufgelöst; Config-Load vor Configtest/Start gescheitert; kein Traffic |
| HAProxy HTX | Prozessanzahl während Runs nicht erhoben; alle Prozesse danach gestoppt | nicht erhoben | nicht erhoben | final 56 Ports frei, keine UDS; während Lauf keine Zählung | `.../haproxy-exec/build/htx/pinned-runtime{,-repeat-2,-repeat-3}` | Laufresultate vorhanden; payload bewusst nicht erfasst; Logbytes unbekannt | 3/3 Smoke-Runs pass; keine fehlerhafte Wiederholung gemeldet |
| HAProxy SPOE/SPOP | Laufzeitprozesszahl nicht erhoben; finale Prozessprüfung leer | nicht erhoben | nicht erhoben | final 56 Ports frei, keine UDS | `.../haproxy-exec` (lane etwa 290 MiB) | 54 Ergebnisbeobachtungen, 51 pass/3 Capability-Rejects; Logbytes nicht gezählt | 51/54; die drei Ablehnungen sind Capabilitygrenze, kein Laufzeitcrash |
| Envoy ext_authz | native und Supplemental Läufe gestartet; Prozessanzahl während Lauf nicht erhoben; danach keine Prozesse verblieben | RSS nicht erhoben | FD nicht erhoben | direkte 77/79-B-UDS-Pfade; abschließend keine Socketreste | `.../envoy-exec` und kurze task-lokale Runtime-Roots | native sowie Supplemental Events beobachtet; Eventbytes nicht gezählt | zwei native Allow/Block-Runs; native P3-Abweichung 200 reproduziert; Supplemental Allow/Block/P3/P4 bestanden; Cleanup ohne Prozess-/Socketreste |
| Envoy ext_proc | Prozesszahl nicht erhoben; Dienste danach gestoppt | nicht erhoben | nicht erhoben | temporäre gRPC/UDS Endpunkte; finale Stückzahl fehlt | `.../envoy-exec/runtime/ext-proc-run-{2,3,4}` | Status-/Upstreamkorrelation vorhanden; Bytes/Events nicht gezählt | 3 korrigierte Runs pass; eine anfängliche Fixtureabweichung nach CRS-Korrektur nicht reproduziert |
| Traefik forwardAuth | Prozesszahl nicht erhoben; Stackcleanup im parent cleanup record | nicht erhoben | nicht erhoben | Companion UDS fehlte; sonst Socketzahl nicht notiert | `.../traefik-exec` | 3 Errorergebnisse; Logbytes/Eventrate nicht gezählt | 3/3 Allow-Smokes HTTP500; Blockpfad nicht erreicht |
| Traefik native | Prozesszahl nicht erhoben; alle Prozesse gestoppt | 141,924 KiB beobachtete RSS-Summe in 9.819-s Sample; kein Peak/Per-process-Wert | nicht erhoben | privates kurzes UDS-Verzeichnis; danach bereinigt; Socketanzahl nicht erfasst | `.../traefik-exec`; native Enginebinary vor Hash entfernt | 3 Resultsets/5 Upstreamhits; Log-/Eventbytes nicht gezählt | 3 Traffic-Runs pass; 1 Ressourcensample pass; keine Wiederanlaufmessung |
| lighttpd stock | Prozesszahl nicht erhoben; cleanup disposition im parent manifest | nicht erhoben | nicht erhoben | Listener-/Upstream-Socketzahl nicht erhoben | `.../lighttpd-exec/build/lighttpd-connector` | 502-/Contractlogs vorhanden; Bytes/Events nicht gezählt | 14/33 Contractfälle failed; reale Allowprobe 502 |
| lighttpd patched | Prozesszahl nicht erhoben; Hostprozess danach gestoppt | Peak RSS 96,688 und 96,560 KiB aus zwei Läufen | nicht erhoben | Listener-/UDS count nicht erhoben | `.../lighttpd-exec/build/lighttpd-core-patched` und externe `.../runs/lighttpd/lighttpd-crs-on-*` | Allow/Block/Bypass-Resultate; Logbytes/Events nicht gezählt | 3 CRS-Runs pass; 2 Ressourcenläufe 3.179/3.231 s; Reload/Restart nicht getestet |

Die abgekürzten Pfade `...` beziehen sich auf den vollständigen registrierten Root `/var/tmp/codex/ModSecurity-conector/runs/general-state/20260913T142629Z-e475baa/`. Nur Traefik native und lighttpd patched haben RSS-Samples; daraus keine Vergleiche mit nicht gemessenen Pfaden ableiten.

## Verbrauch und Sicherheit

Build-/Testausgaben wurden überwiegend extern abgelegt, aber eine Profilregistry-Kompilierung schrieb vier task-erzeugte Dateien in den Parent-Checkout. Exakte Pfade und Cleanup-Disposition stehen in `23-cleanup-report.md`. Runtimeproben erfassten den Status, jedoch keine einheitliche Belastungsserie.
