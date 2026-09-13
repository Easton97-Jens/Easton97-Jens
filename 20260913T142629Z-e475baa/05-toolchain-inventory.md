# Host- und Toolchain-Inventar

## Hostressourcen

| Merkmal | Beobachtung |
| --- | --- |
| Betriebssystem | Ubuntu 26.04.1 LTS (`resolute`), Linux `7.0.0-31-generic`, x86_64 |
| CPU | 16 logische CPUs |
| Arbeitsspeicher | ca. 46 GiB gesamt, bei Preflight ca. 42 GiB verfügbar; 9 GiB Swap |
| temporärer Datenträger | ca. 193 GiB frei; 40-GiB-Analysebudget bestand den Storage-Preflight |
| Limits | `nofile` 524288; Prozesslimit hoch; Core-Dumps standardmäßig 0 |

## Compiler, Build und Sprachen

| Werkzeug | Beobachtete Version / Zustand |
| --- | --- |
| RTK | 0.49.0, `/root/.local/bin/rtk` |
| Git | 2.53.0 |
| GNU Make | 4.4.1 |
| GCC / G++ | 15.2.0 |
| Clang / Clang++ / clang-tidy | LLVM 21.1.8 |
| CMake | 4.2.3 |
| Ninja | 1.13.2 |
| Autoconf / Automake / libtoolize | 2.72 / 1.18.1 / 2.5.4 |
| pkg-config | 2.5.1 |
| Go | 1.27.1 (`GOTOOLCHAIN=local`, linux/amd64) |
| Python (Projekt-Pin) | `.python-version` = 3.14.7; `/usr/local/bin/python3` = 3.14.7 |
| Debian-Python | `/usr/bin/python3` = 3.14.4, mit pytest 9.0.2 und PyYAML 6.0.3 |
| bestehende `.venv` | aus Python 3.14.4, ohne pytest; deshalb nicht testbereit |
| ShellCheck / Cppcheck | 0.11.0 / 2.19.0 |
| Valgrind | 3.26.0 |
| zizmor | 1.29.0 |

Die bestehende `.venv` ist ein konkreter lokaler Setup-Mismatch: Das Root-Makefile bevorzugt sie automatisch, während `python -m pytest` dort mit `No module named pytest` scheitert. Frische Analysebefehle überschreiben deshalb `PYTHON=/usr/bin/python3`, deaktivieren Bytecode/pytest-Cache im Checkout und lenken temporäre Caches in den registrierten Run-Root. Das bewertet nicht, ob ein frisch nach Projekt-Pin erzeugtes Environment funktionieren würde.

## Native Bibliotheken und Hosts

| Komponente | Lokal beobachtet | Relevanz |
| --- | --- | --- |
| Apache HTTP Server | 2.4.66; `/usr/sbin/apache2` vorhanden | installierter Host ist grundsätzlich startbar |
| APXS / Apache-Dev | `/usr/bin/apxs`; Paket 2.4.66-2ubuntu2.4 | Modulbuild nach tatsächlichem Source-/Module-Build bestätigt |
| libmodsecurity | 3.0.14; Shared Library und Header/Dev-Paket vorhanden; pkg-config-Name `modsecurity` | Common/native Link grundsätzlich möglich |
| APR / APR-util | Shared Libraries und Dev-Pakete vorhanden | Apache-Connector-Voraussetzung vorhanden |
| NGINX | nicht als Hostpaket/Binary vorhanden | gepinnter Source-/Build-Pfad erforderlich |
| HAProxy | nicht installiert | gepinnter Source-/Build-Pfad erforderlich |
| Envoy | nicht installiert | gepinntes verifiziertes Release-Binary erforderlich |
| Traefik | nicht installiert | gepinntes verifiziertes Release-Archiv erforderlich |
| lighttpd | nicht installiert | gepinnter Source-/Build-Pfad erforderlich |
| OpenSSL | 3.5.5, Distribution-Hardening sichtbar | TLS-Bibliothek vorhanden; kein HTTP/3-Beleg |

`pkg-config --modversion libmodsecurity` scheiterte, während `pkg-config --modversion modsecurity` korrekt `3.0.14` ergab. Harnesses müssen daher ihren tatsächlichen pkg-config-Namen verwenden oder explizite Include-/Lib-Pfade erhalten.

## Diagnose- und Remote-Werkzeuge

Vorhanden sind `curl` 8.18.0 mit HTTP/2 und Unix-Socket-Support, `jq` 1.8.1, `ss`, `lsof`, `gh` 2.46.0, `actionlint` 1.7.12 und `/usr/local/bin/sonar-with-env` (SonarQube CLI 1.7.0). Nicht gefunden wurden unter anderem Docker/Podman, `gdb`, `strace`, `yq`, `semgrep`, `osv-scanner`, systemweites Envoy/Traefik/HAProxy/NGINX/lighttpd und ein HTTP/3-fähiger Clientbeleg.

Alle Sonar-Aufrufe erfolgen ausschließlich über `/usr/local/bin/sonar-with-env`; direkte Credential-Konfiguration wird nicht gelesen oder geschrieben.

## Repository-eigener Readiness-Preflight

`make doctor-quick` wurde früh im Lauf mit vollständig externen Build-/Cache-/Temp-Wurzeln und `/usr/bin/python3` ausgeführt und endete mit Exit 0. Beobachtet wurden:

- Source-Build-Toolchain vorhanden;
- ModSecurity-v3-Source im gewählten frischen Run-Root zu diesem Preflight-Zeitpunkt noch fehlend; spätere zielgerichtete Provisionierung und Builds sind separat nachgewiesen;
- GitHub-Erreichbarkeit vorhanden;
- installierter Apache/APXS/libmodsecurity-Pfad `READY`;
- installierter NGINX-Pfad `BLOCKED`;
- gepinnte Download-/Build-Pfade für die übrigen Hosts vorhanden.

Das ist eine Voraussetzungenprüfung, kein Connector-Build- oder Runtime-Erfolg.

## Temporäre Isolation

Der private Run-Root liegt unter `/var/tmp/codex/ModSecurity-conector/runs/general-state/20260913T142629Z-e475baa` mit Modus `0700`. Build, Quellen, Komponenten-Cache, Go-Modul-/Build-Cache, Python-Cache, Logs, Sockets und Ergebnisse werden explizit darunter umgelenkt. Der gemeinsame Oberpfad hatte Modus `0711` und wurde deshalb nicht als private Ablage akzeptiert oder verändert.
