# Common SDK und Runtime

## API- und Eigentumsmodell

`common/include/msconnector/` definiert connectorneutrale Typen und Verträge. `msconnector_config` enthält überwiegend Werte und Zeiger; die Header sagen explizit, dass Common Zeigerwerte nicht besitzt und Hostadapter Strings für ihren Konfigurationslebenszyklus gültig halten müssen. `msconnector_request` und `msconnector_response` transportieren Hostsichten auf Header und Body als pointer/length-Paare. Daraus folgt eine klare Adapterverantwortung für Gültigkeit, Grenzen und Speicherlebensdauer; die Headerform allein garantiert keine sichere Implementierung.

Die Runtime kapselt ModSecurity Engine, Regeln, Konfiguration, Transaktions-/Phasenvertrag, Bodyfortschritt, Events und Companion-Zustand. In `common/runtime/msconnector_runtime.c` wird eine mutable Runtime-Engine durch einen Operations-Lock geschützt; Transaktionen besitzen getrennte Lebenszyklus-/Flow-Guards. Prozessierung kann P1–P4, Body-Chunks, Terminalentscheidungen und Logging abbilden. Wiederholte oder übersprungene Phasen werden als Vertragsfehler behandelt. Response-Body-Verarbeitung ist abhängig von der konfigurierten Body-Policy; bei deaktiviertem Response-Body wird eine vorhandene Antwortnutzlast nicht stillschweigend geprüft.

## Harte Limits und Defaultverhalten

Die aktuellen Header setzen unter anderem: maximal 256 Header, Headernamen bis 256 Bytes, Einzelwerte bis 8192 Bytes, insgesamt 65536 Headerbytes, standardmäßige Request-/Response-Bodybuffer von 1 MiB, konfigurierbarer Bodyhöchstwert von 10 MiB, Event-JSON bis 16384 Bytes, Transaktions-/Rule-IDs bis 128 Bytes, Lognachrichten bis 1024 Bytes und Pfade bis 4096 Bytes. Die Grenzwerte begrenzen Ressourcen, ersetzen jedoch keine Prüfung im jeweiligen Adapter oder Host.

Die Config- und Body-Policy-Quellen setzen sichere konservative Voreinstellungen: deaktiviertes ModSecurity, Phase-4-Modus `safe`, Request-Body buffering/limitierte Verarbeitung, Response-Body standardmäßig nicht aktiv und Body-Limit-Aktion `reject`. Konfiguration kennt Remote-Rule-Felder, die zugrunde liegende Runtime-/Loader-Policy lehnt nicht autorisierte Remote-Regelauflösung ab. Der genaue wirksame Wert hängt von Adapter-Merge und Profil ab und muss in tatsächlicher Konfiguration geprüft werden.

Late-Intervention-Timeout ist im Common-Konfigurationsobjekt nur ein gespeicherter optionaler Wert; der Kommentar in `config.h` erklärt, dass Common selbst keinen Hosttimer/Cancellation-Primitive besitzt, um ihn zu erzwingen. Enforcement muss daher pro Hostintegration und Cancellationpfad bewertet werden.

## Events, Protokollierung und Ressourcen

Die Runtime schreibt Events über einen privaten Eventdatei-Öffner (No-follow/regular-file/owner/private-mode-Prüfung in gemeinsamem Helfer). Sie serialisiert Ereignisse mit Integritätsverkettung und verhindert, dass bei einem Serializerfehler ein synthetisches Terminalevent die Kette unautorisiert fortschreibt. Request-URI-Logging begrenzt und redigiert Queryanteile gemäß Event-/Redaction-Code; Nachrichten und Regelbegründungen sind eigene Datenflüsse und nicht automatisch durch URI-Redaktion abgedeckt. Dies ist zunächst eine Datenschutz-/Logprüfung, kein bestätigter Datenabfluss.

Die Runtime stellt Engine-/Transaktionsressourcen, Byte-/Headerlimits, Bodyfortschrittszähler, Lifecyclestatus, Fehler-/Blockstatus und Cleanup zusammen. Companion-Transporte führen begrenzte Claim-/TTL-/Kapazitätszustände und dürfen nicht als universeller asynchroner Hook interpretiert werden. Adapter und Host müssen Cancellation, Destruction und Serviceausfall passend weiterreichen.

## Ausgeführte Evidenz

Der Common Suite-Aufruf im Hauptlauf bestand mit Exit 0 und enthielt Helper-/SDK-Vertrag, Security-Vertrag, Memory-Safety-, Flow-Integrity-, HTTP-Authorization-Service-Timeout-, Adapter- und Directive-Parity-Prüfungen. Die tatsächlich ausgeführte Timeout-Smoke meldete `pass`; der Lauf testete lokale Loopback-/Servicepfade, nicht alle Hostadapter oder ein Produktivnetz.

## Einordnung der Liveintegration

Der Common-Lauf bestand; die tatsächlichen Integrationen zeigen zugleich hostabhängige Grenzen. Apache gab bei einem kleinen Markerfall erwartete 403-Intervention als 413 zurück; der Apache-Fehlerlog enthält `AP_FILTER_ERROR`/`mod_proxy`-Prefetch-Fehler. Der Traefik-forwardAuth-Pfad scheiterte bei leerem GET-Body in drei Wiederholungen bereits mit 500 und Phase `protocol_error`; Quelltrace zeigt, dass der P2-Beginn erst für nichtleere Bodydaten angehängt wird. Diese beiden Befunde sind in den run-lokalen Findings und in der Connector-Matrix getrennt festgehalten.

Envoy ext_proc und Traefik native zeigten bei den ausgeführten Fällen korrelierte P1–P4-Entscheidungen, Follow-up-Verkehr und Cleanup. Beim Envoy-ext_authz-Retry entfernten direkte kurze private UDS-Pfade die frühere Socketlängengrenze: Native Konfiguration/Start und Allow-/Blockverkehr bestanden zweimal. Das optionale P3-Profil scheiterte mit der unveränderten Stockregel reproduzierbar an einem erwarteten Responseheader, den der Fixture-Endpunkt nicht ausgibt; separate task-lokale Regeln im Modus 0600 bestanden mit demselben Runner Allow 200, Block 403, P3 403 und P4 safe/log-only 200. Response-Body-Enforcement ist damit nicht belegt, und die URI-Gleichwertigkeit bleibt offen. Bei lighttpd stock scheitert der Sidecar-Vertrag an fehlenden Client-/Server-Adressmetadaten; der gepatchte Pfad bestand nach Aktivierung des CRS-Enforcement drei unabhängige Allow-/Block-Runs. Diese Beobachtungen begründen Integrationsbefunde; aus ihnen allein wird keine zusätzliche Common-Schwachstelle abgeleitet.
