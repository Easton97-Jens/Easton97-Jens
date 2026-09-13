# Framework-Integrationszustand

## Eigentums- und Versionsgrenze

Das ModSecurity-Test-Framework ist ein eigenständiges Repository bei Revision `d4f7b69dc264852eac74e1439c0887fcb9fbe372` auf `master`. Das MRTS ist ein separat verschachteltes Repository bei `615b13bacbd008562c17408246c41ab27dca3104` auf `main`. Der Parent-Gitlink und der Framework→MRTS-Gitlink stimmen mit diesen Commits überein. Die Originalcheckouts wurden in dieser Analyse als read-only behandelt; Parent-Framework-Gitlink oder MRTS-Gitlink werden nicht verändert.

## Schnittstellen und Ausführung

Der Parent gibt Connectoridentitäten, Runtime-/Buildpfade und Prüfergebnisse an Framework-Runner weiter. Der Framework-Runner konsumiert Artefakt-/Runtime-Identitäten und korreliert Hostausführung mit Testfallresultaten. Die aktuellen Testverträge legen getrennte Statuswerte `pass`, `fail`, `blocked`, `not_executable` und `skipped` fest; `xfail` wird nicht als Erfolg behandelt. `pass` setzt laut Runnervertrag ein tatsächlich ausgeführtes Liveziel voraus (`live_executed`), nicht lediglich ein vorhandenes Receipt oder statisches Profil.

Identifizierte Framework-Prüffamilien umfassen API-/Contract- und Makefile-Verträge, Protokollclient-Voraussetzungen, CI-Security-Contracts und Runtime-/Matrix-Runner. Die Aggregat-Live-Smoke deckt nur eine Teilmenge der Hosts ab (insbesondere Apache/NGINX und getrennt HAProxy); sie ist keine vollständige zehnpfadige Parent-Matrix. Der Framework-Matrixgenerator schreibt Berichte/Dateien. Entsprechend ist eine Ausführung nur mit kontrolliertem externem Output oder in einer disposable Kopie zulässig.

## Runtime-Pins und Kompatibilität

Der Framework-Lock definiert überprüfbare Runtime-Versionen und Quellhashes, unter anderem für NGINX, HAProxy, Envoy, Traefik, lighttpd, Apache, ModSecurity und CRS. Diese Pins schaffen reproduzierbare Sollidentitäten, aber beweisen keine lokal erfolgreiche Provisionierung. Parent und Framework müssen außerdem dieselben Version-/Hashidentitäten an den Übergabepunkten verwenden; „Binary liegt im Cache“ ist keine ausreichende Gleichheitsprüfung.

## Aktuelle Cross-Repository-Evidenz

- Git-Readback: Framework und MRTS HEADs stimmen mit den Parent-Gitlinks überein; beide externen Originalrepositories waren in der Ausgangsprüfung sauber.
- Framework-Workflow-Readback des Hauptlaufs: erfolgreiche Runs am exakten aktuellen Framework-Head wurden beobachtet (unter anderem Lint, CodeQL, contract-/security-bezogene Jobs). Es gibt im aktuellen Framework-Branchschutz keine als erforderlich ausgewiesenen Statuschecks oder Reviews; diese Governance-Beobachtung ist getrennt von Codequalität und Runtime-Erfolg zu behandeln.
- Keine direkte MRTS-Remoteabfrage und keine MRTS-Originalcheckout-Schreiboperation wurde vorgenommen. MRTS-Orchestrierung blieb bewusst außerhalb dieser ausführbaren Aufgabe: für eine disposable MRTS-Ausführung lag keine Schreibautorisierung vor; der vorhandene MRTS-Checkout wurde read-only behandelt.
- Framework-Tests wurden in einer disposable Kopie ausgeführt: `test-contract-api` 20/20 und `test-makefile-contract` 3/3 bestanden; Protokollclient-Prüfung bestanden. Beim ersten vollständigen CI-Security-Contract-Lauf bestanden 291/292 unter paralleler Last; ein timingabhängiger 1-s-Grenzfall scheiterte. Der isolierte Wiederholungssatz bestand 3/3 und der vollständige Retry 292/292 mit Exit 0. Das erste Ergebnis bleibt als Umgebungs-/Timingbeobachtung dokumentiert, nicht als dauerhaft reproduzierter Produktfehler.

## MRTS-Schnittstelle und Risiko

MRTS kann Cases/Regeln generieren oder Last-/Testorchestrierung ausführen. Der Generatorpfad erlaubt nach Quellbefund eine externe Ausgabe; übergeordnete Infrastrukturziele können jedoch Dateien, Prozesse oder Containerzustand verändern und benötigen disposable Umgebung. Die Returncode-Semantik von `execute_test_set` wurde in dieser Analyse nicht dynamisch geprüft, weil die erforderliche MRTS-Schreibautorisierung für eine disposable Orchestrierung fehlte. Das ist eine dokumentierte Scope-Grenze, kein bestätigter Fehler.

## Bewertung

Die disposable Framework-Tests belegen die genannten lokalen API-, Makefile-, Protokollclient- und CI-Security-Verträge für den geprüften Framework-HEAD. Sie belegen weder eine vollständige Runtime-Matrix noch MRTS-Orchestrierungsverhalten. Eine MRTS-Returncodeprobe wurde aufgrund der Scope-Disposition nicht ausgeführt. Cross-Repository-Kompatibilität ist nur für jene tatsächlichen Läufe belegt, bei denen Runner, Runtime-Artefakt, Connectorprofil und Testfallidentität gemeinsam korreliert wurden.
