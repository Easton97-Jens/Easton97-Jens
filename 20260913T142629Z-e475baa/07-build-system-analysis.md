# Build-System-Analyse

## Aufbau und Output-Isolation

Das Parent-Root-Makefile ist der zentrale Orchestrator. Es exportiert getrennte `BUILD_ROOT`, `SOURCE_ROOT`, `TMP_ROOT`, `LOG_ROOT`, Cache-, Laufzeit- und Evidence-Wurzeln. Der Standard-Outputroot liegt unter `$(TMPDIR)` beziehungsweise `/var/tmp/ModSecurity-conector-verified`; für diesen Lauf wurden stattdessen registrierte Pfade unter `/var/tmp/codex/ModSecurity-conector/runs/general-state/20260913T142629Z-e475baa/` verwendet. Nicht jedes ältere oder connector-lokale Ziel folgt automatisch diesen Variablen; das wurde bei den ersten C-Standards-Aufrufen sichtbar.

Der Root-Makefile bietet mehrere unterschiedliche Prüffamilien: Common-/Adapter-Checks, C-Standard-Checks, Komponentenvorbereitung, Connector-Builds, Konfigurationsprüfung, Start-/Smoke- und Runtime-Smokes, CRS-/MRTS-Matrizen sowie Evidence-/Capability-Governance. „Build“ und „Runtime-Smoke“ sind getrennte Phasen. Zielnamen oder `.PHONY`-Deklarationen allein gelten nicht als Beleg ihrer tatsächlichen Abdeckung.

## Native und sprachspezifische Buildpfade

| Komponente | Buildmechanismus aus aktuellem Buildcode | Wesentliche externe Voraussetzungen / Grenzen |
|---|---|---|
| Common | C-Shell/POSIX-Compiler-Skripte sowie Header-/API-Vertragsziele | libmodsecurity-Headers/-Library für die echte Runtime-Verbindung; ausgewählte Helper-Tests kompilieren mit Host-C-Compiler |
| Apache | `connectors/apache/Makefile.am` plus Autotools-/`apxs`-Modulpfad; Root-Ziele ergänzen Standards-/Lifecycle-Checks | Apache Development Headers/APXS, APR und libmodsecurity; Systemhost oder gepinnter Apache-Quellbuild |
| NGINX | connector-spezifischer Modulbuild mit NGINX-Quellheaders; Root-Ziele provisionieren gepinnte Quellen | NGINX-Quellbaum/Buildumgebung plus libmodsecurity; installiertes Host-NGINX allein liefert nicht notwendigerweise Modul-Buildheaders |
| HAProxy HTX | separater HTX-Overlay-Build gegen gepinnte HAProxy-Quellen; zusätzlich native Harness-/Binding-Targets | passender HAProxy-Quellstand und HTX-Overlay-Patch-/Buildpfad |
| HAProxy SPOE/SPOP | native C-Agenten/Bindings und Response-Companion-Harness | HAProxy SPOE/SPOP-Fähigkeit und gegebenenfalls zweiter Companion-/MRC1-Pfad |
| Envoy ext_authz | eigener C-Authorization-Service plus Envoy-Konfiguration/Host-Harness | Envoy-Runtime und libmodsecurity/Common; eigener Beobachterpfad für Antwortphasen |
| Envoy ext_proc | Go/CGo Buildskripte und eigenes ext_proc-gRPC-Hostziel | Go-Modul-/CGo Toolchain, C-Compiler, libmodsecurity; Host-Protokollunterstützung |
| Traefik forwardAuth | Go/C-Bridge-Kompatibilitätsdienst mit eigenem Konfigurations-/Smokeziel | Go/CGo, libmodsecurity, Traefik-Host für Liveverkehr |
| Traefik native | Go Plugin/Middleware und separate persistente UDS-Engine samt Response-Observer | Go/CGo, libmodsecurity, Unix-Sockets und nativer Traefik-Plugin-Lifecycle |
| lighttpd stock | eigenständiger C-Stock-Sidecar-Build und real-backend-Harness | Stock-lighttpd-Binary/Modulbestand und Sidecar-Protokollintegration |
| lighttpd patched | gepatchter lighttpd-Core-/Host-Build, native Modul-/Lifecycle-Smokes | gepinnte lighttpd-Quelle und sicherer externer Buildroot |

## Gepinnte Quellen und Komponentenverwaltung

Framework-Locks binden Runtime-Versionen/Hashes; die Parent-Komponentenvorbereitung kann diese unter explizitem Download-/Build-Opt-in extern bereitstellen. `runtime-components-inventory` ist eine Bestandsprüfung, während `prepare-runtime-components` Beschaffung/Builds auslösen kann. Der erste stille Provisionierungsversuch wurde beendet, bevor die Artefakte publiziert waren; er ist deshalb kein technischer Buildfehler. Zielbezogene Wiederholungen erzeugten anschließend die Runtime-Artefakte für Apache, NGINX, Envoy, Traefik und lighttpd. Die NGINX-Archivextraktion scheiterte zunächst an Eigentümerübernahme (`tar` Exit 2) und gelang mit `--no-same-owner` (Exit 0). Expat wurde zuerst aus einem gepinnten Manifest und später zusätzlich aus dem beweglichen „latest release“-Resolver gebaut; der geänderte Commit und Cache-Namensraum sind ein Reproduzierbarkeitsbefund (FND-PARENT-1093).

## Frische ausgeführte Build-/Check-Evidenz

- Common/SDK-Vertrags-, Security-, Memory-Safety-, Flow-Integrity-, HTTP-Authorization-Service-Timeout-, Adapter- und Directive-Parity-Suite: **passed**, Exit 0; tatsächliche Befehlszeile ist im Root-Command-Log geführt.
- Erste Connector-C17-Prüfung: Apache Common-Adoption bestanden; anschließend Exit 2, weil das Apache-Standardskript hartcodierten Standardoutput `/var/tmp/ModSecurity-conector-verified/...` trotz gesetztem externem Buildroot verwendete und der Pfad in diesem Environment nicht beschreibbar war. Das ist ein Outputroot-/Environment-Fehler der Prüfung, kein Compilerbefund. Mit `APACHE_C_STANDARDS_OUT` und externem Root bestanden die Apache-C17- und Cleanup-Prüfungen.
- Apache 2.4.68 samt Modul, NGINX 1.31.5 samt Modul, Envoy 1.39.1 ext_proc, Traefik 3.7.13 native/forwardAuth sowie lighttpd 1.4.85 stock/patched wurden in ihren zielbezogenen Build- bzw. Konfigurationspfaden erfolgreich vorbereitet. Dies belegt die jeweiligen Buildstufen, nicht einen durchgängigen Hoststart; Live-Unterschiede und Blockierungen stehen in `10-connector-state-matrix.md`.
- HAProxy HTX-Helper-Vertrag: 18 Tests bestanden. Für SPOE/SPOP meldet die bisherige Sweep-Auswertung 51 von 54 Beobachtungen bestanden; drei Response/P3-Fälle werden vom Profil ohne integrierte gemeinsame Transaktionsbrücke abgewiesen. Der finale Build-/Smoke-Receipt wird im HAProxy-Runtime-Bericht separat zusammengeführt.
- `make runtime-components-inventory` und `make doctor-quick`: beide **passed**, Exit 0; Aussagen begrenzen sich auf Diagnose/Inventar.

## Bewertung der Buildgrenzen

Buildbarkeit bleibt pro Integrationspfad von Listenerstart und Verkehr getrennt. Die Go/CGo- und nativen Buildresultate sind mit ihren jeweiligen Config- und Laufzeitgrenzen in der Matrix angegeben. Ein erfolgreiches Build- oder Self-Test-Executable beweist keinen erfolgreichen Hostlistener. Buildroots und Caches wurden im registrierten externen Run-Root geführt.
