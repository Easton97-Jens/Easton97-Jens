# Bedrohungsmodell und Sicherheitsprüfflächen

**Stand:** 2026-11-22 UTC · **Parent:** `60a7b74e057769503d6b4cb01b2cc9ba8da875c8` · **Framework:** `e1964415efcd3cda11614ce13b7d34331ee0cf06` · **MRTS:** `ee2174431c4edf97e66afe32558ce8454deb2397`

Diese Quellprüfung ist an den Startsnapshot gebunden. Der spätere externe Merge auf Parent `d21e34eb`/Framework `b4d61912`/MRTS `488e7538` änderte nach geprüftem Revisionsdiff keine der hier untersuchten Connector-Produktquellen; die geänderten CI-/Tooling-/Inheritance-Verträge werden in den Laufberichten separat nachgeprüft.

## Aussage und Evidenzgrenze

Zwei begrenzte, unabhängige Quellpässe untersuchten konkrete Kontrollen in Common und den sechs Connector-Familien. Der erste Pass betrachtete 23 ausgewählte produktive C-/Go-Dateien; der zweite verfolgte P4, Response-Commit und Hostaktionen. Der Berichtsersteller prüfte 21 der zentralen produktiven Quellen erneut einschließlich der unten verlinkten Anker. Alle ausgewählten vollständigen Inhalte bestanden vorher den kanonischen Sonar-Secrets-Scan mit Exit 0. Es wurden keine Produktquellen geändert und durch diese Pässe kein Angriffstraffic erzeugt.

Diese Quellprüfung ergab kein neues validiertes ausnutzbares Sicherheitsfinding. Sie belegt vorhandene Kontrollen und konkrete offene Laufzeitnachweise. Die Aussage ist weder eine vollständige Callgraphprüfung noch eine Abdeckung aller Dateien, Parservarianten, Konfigurationen oder Angreiferpfade. Tatsächliche Builds, Framework-Ausführungen und Host-E2E-Ergebnisse gehören zu den separaten Laufberichten. Der P4-Teil mit dem offenen lighttpd-Kandidaten steht in [05-p4-und-befundkandidaten.md](05-p4-und-befundkandidaten.md).

Die zentrale Invariante lautet: Die tatsächlich weitergeleiteten Request-/Response-Daten müssen derselben WAF-Transaktion und Entscheidung entsprechen. Ungültige Reihenfolgen, fremde IPC-Peers, verlorene Korrelation oder technische Fehler dürfen keine erfolgreiche Allow-Entscheidung vortäuschen.

## Angreifer, Kontrolle und Vertrauensgrenzen

| Angreifer | Kontrollierbare Eingaben / nötiger Zugang | Gefährdete Grenze und erreichbares Ziel |
| --- | --- | --- |
| Nicht authentifizierter externer Client | Request-Target, Header, Body, Framing, Fragmentierung, Timing, Disconnect und Parallelität | Hostparser → Connector → Common/libmodsecurity → Upstream; WAF-Bypass, Desynchronisation oder Ressourcenbindung |
| Authentifizierter Benutzer mit minimalen Rechten | Dieselben HTTP-Eingaben plus zulässige Anwendungsaktionen | Routing-/Identitätsdarstellung und requestübergreifender Zustand; eine Anmeldung macht Eingaben nicht vertrauenswürdig |
| Bösartiges Backend bzw. Upstream | Responseheader, Bodyfragmente, EOS, langsam oder fehlerhaft gelieferte Ausgabe | P3/P4 → Commit → Client; bereits sichtbare Bytes, falsche Intervention oder DoS |
| Fehlerhafter Downstream/Filter/Handler | Buffer-, Writer-, Flush-, Hijack-, Unwrap-, Panic- und Cleanup-Aufrufe im zulässigen Hostpfad | Inspizierte Repräsentation → tatsächliche Hostausgabe; inspect-then-mutate und Verlust der Responsekontrolle |
| Lokaler Prozess anderer UID | Erreichbare Listener, UDS- und Dateipfade | Authorization-/Companion-/Engine-Dienst; Peer- oder Sessionverwechslung |
| Lokaler Prozess derselben UID | Pfade und IPC innerhalb derselben Betriebssystemidentität | Socket-Replacement oder Dienstimitierung; Eigentümermodus allein authentisiert keinen einzelnen Prozess |
| Unprivilegierter Namespace-/Container-Nachbar | Nur tatsächlich geteilte Mounts, Netzwerk- und Identitätsabbildungen | Laufumgebungsabhängige IPC-/Dateigrenzen; ohne aktuelle Namespace-/Mountbelege bleibt Erreichbarkeit offen |
| Niedrigerer Mandanten-/Anwendungsadministrator | Delegierte Host-, Router-, Middleware- oder Regelkonfiguration | Abweichung zwischen erlaubter Konfigurationsautorität und produktiver Sicherheitsautorität; konkrete Delegation muss deploymentbezogen geprüft werden |
| Konfigurations-/Regel-/Build-Input-Kontrolleur | Environment, Regelpfade, Limits, Quellen, Archive und Plugins innerhalb seiner erlaubten Rechte | Deployment-/Supply-Chain-Grenze; Quellen-, ABI-, Pin-, Pfad- und Cacheprüfung sind nötig |
| Koordinierter Timing-Angreifer | Mehrere Requests/Streams, Cancel/Timeout/Retry/Restart-Zeitpunkte | Gemeinsam genutzter Zustand, Cleanup, Queue-/Map-/FD-/Goroutine-Limits und Isolation legitimer Nachbartransaktionen |

Der Source-Pass belegt keine allgemeine Erreichbarkeit eines lokalen Dienstes aus einem Container oder von einer anderen UID. Ebenso ist die Kontrolle eines privilegierten Deploymentinputs nicht automatisch eine unprivilegierte Schwachstelle. Beide Fragen brauchen die konkrete laufende Konfiguration und Rechtevergabe.

## Datenfluss und Kontrollpunkte

```mermaid
flowchart LR
  C[Client / Wire] --> H[Hostparser und Routing]
  H --> A[Connector-Mapping]
  A --> M[Common-Transaktion]
  M --> W[libmodsecurity / Regeln]
  W --> D[Entscheidung]
  D --> X[Hostaktion]
  X --> U[Upstream / Backend]
  U --> R[Response-Hooks P3/P4]
  R --> W
  X --> O[Clientausgabe / Commit]
  M --> E[Begrenzte Events und Cleanup]
```

Das Diagramm beschreibt Kontrollgrenzen, keine für jeden Connector identische zeitliche Reihenfolge. Bei Streaming können Responsebytes bereits vor EOS sichtbar sein. Daher muss jeder relevante Vergleich die Wire-, Host-, Connector-, Common-, Engine-, Backend- und Evidence-Repräsentation an derselben Transaktion beobachten. Ein HTTP-Status allein belegt weder Backendkontakt noch korrekte WAF-Korrelation.

## Profilbezogene Prüfflächen und beobachtete Kontrollen

| Logisches Profil | Quelle und konkrete Kontrolle | Noch erforderliche Ausführung / Proof Gap |
| --- | --- | --- |
| `apache` | Normale interne Redirects mit übernommenem WAF-Kontext werden vor möglichen Quick-Handler-Nebenwirkungen und nochmals vor Handlerausführung verweigert. Subrequests teilen den primären Responsefilter nicht. [mod_security3.c:909](/root/git/ModSecurity-conector/connectors/apache/src/mod_security3.c:909), [1288](/root/git/ModSecurity-conector/connectors/apache/src/mod_security3.c:1288) | ErrorDocument-Ausnahme, Redirect-Ziel ohne Backendkontakt, Bucket-/EOS-Reentry, Keepalive, Clientabbruch und Cleanup |
| `nginx` | Der Responsepfad unterscheidet Bufferarten, verarbeitet Grenzen und separate Kontrollbuffer; P4-Finalisierung und Intervention besitzen eigene Fehlerpfade. [body_filter.c:435](/root/git/ModSecurity-conector/connectors/nginx/src/ngx_http_modsecurity_body_filter.c:435), [570](/root/git/ModSecurity-conector/connectors/nginx/src/ngx_http_modsecurity_body_filter.c:570) | File-/Shadowbuffer, Subrequests, Filterreihenfolge, `NGX_AGAIN`, Clientabbruch, interne Redirects und Commitgrenze |
| `haproxy-htx` | Request/Response werden nach `CF_ISRESP` getrennt; doppeltes Response-EOS führt in den Fehlerpfad. Reset/Retry muss einen frischen Kontext herstellen. [htx_filter.c:2160](/root/git/ModSecurity-conector/connectors/haproxy/htx-overlay/haproxy_modsecurity_htx_filter.c:2160), [2241](/root/git/ModSecurity-conector/connectors/haproxy/htx-overlay/haproxy_modsecurity_htx_filter.c:2241) | DATA-Splits, Appendfehler, echte lokale Reply bzw. Streamabbruch und legitimer Folgerequest |
| `haproxy-spoe-spop` | Längencodierte Request-IDs werden vor C-String-Kopie validiert; der Companion prüft fehlende, doppelte und abgelaufene Handles sowie Generationen. [spop_runtime.c:1376](/root/git/ModSecurity-conector/connectors/haproxy/src/haproxy_spop_diagnostic_runtime.c:1376), [companion_backend.c:249](/root/git/ModSecurity-conector/connectors/haproxy/src/haproxy_spop_response_companion_backend.c:249) | Fragmentierte Frames, falsche Stream-/Frame-ID, Replay, Companionausfall und getrennte Korrelation mit HTX-P3/P4 |
| `envoy-ext-proc` | Doppelte Header und Responseheader vor Requestheadern werden zurückgewiesen. Headerankunft ist noch kein Commit; dieser wird erst nach erfolgreichem Header-CONTINUE-Send geführt. [processor.go:854](/root/git/ModSecurity-conector/connectors/envoy/ext_proc/internal/processor/processor.go:854), [1640](/root/git/ModSecurity-conector/connectors/envoy/ext_proc/internal/processor/processor.go:1640) | Echte Envoy-Modi, Body-/Trailerreihenfolge, Timeout/Cancel während Engine/Sends, Mutation und sichtbare Late-Action-Wirkung |
| `envoy-ext-authz` | Der gemeinsame Authorizationdienst beschränkt seinen unauthentifizierten TCP-Endpunkt auf IPv4-Loopback und verwendet für Responses einen privaten Companiontransport. [http_authorization_service.c:351](/root/git/ModSecurity-conector/common/runtime/http_authorization_service.c:351), [response_companion_transport.c:929](/root/git/ModSecurity-conector/common/runtime/response_companion_transport.c:929) | Observerpflicht, internes Handle vor Backendkontakt entfernt, Headerprovenienz, Fehlerpfade und klassische/Composite-Route getrennt |
| `traefik-native-uds` | Lesbarer Requestbody wird auch bei `Content-Length: 0` geprüft. Der UDS-Pfad besitzt Deadline-/Cancel-Handling; der Server prüft privaten Socketparent und Listeneridentität. [middleware.go:425](/root/git/ModSecurity-conector/connectors/traefik/native_middleware/middleware.go:425), [engine_uds.go:245](/root/git/ModSecurity-conector/connectors/traefik/native_middleware/engine_uds.go:245), [engine_service.c:1887](/root/git/ModSecurity-conector/connectors/traefik/src/traefik_engine_service.c:1887) | Router-/Pfadnormalisierung, `ReadFrom`/Flush/Hijack, Pluginladung, Socket-Replacement, gleiche UID und Clientabbruch |
| `traefik-forwardauth` | Gemeinsame Authorizationgrenzen und privater Responseobserver; späte disruptive Entscheidungen des klassischen Observers werden als log-only aufgezeichnet. [observer.go:736](/root/git/ModSecurity-conector/connectors/traefik/response_observer/observer.go:736) | Trusted-Provenance-Pfad, Middleware-Reihenfolge, Bodytrunkierung, Observerausfall und gesonderte Compositeausführung |
| `lighttpd-stock` | Der begrenzte HTTP/1.1-Sidecar besitzt eigene Framing-/Headerprüfung und schließt Request-P2 vor Upstreamfortsetzung ab. [stock_sidecar.c:340](/root/git/ModSecurity-conector/connectors/lighttpd/stock_sidecar/stock_sidecar.c:340), [1598](/root/git/ModSecurity-conector/connectors/lighttpd/stock_sidecar/stock_sidecar.c:1598) | Wire-/Backendvergleich, CL/TE-Varianten, Spool-/Deadlinegrenzen, Responseframing und der P4-EOS-Kandidat im Folgebericht |
| `lighttpd-patched` | Der P2-Gate verweigert inkompatible Streaming-/Upgrade-/H2-Konfiguration. Responsebereiche müssen zusammenhängend sein und dürfen keine negativen/überlaufenden Offsets oder Nullpointer mit Länge enthalten. [mod_msconnector.c:663](/root/git/ModSecurity-conector/connectors/lighttpd/module/mod_msconnector.c:663), [954](/root/git/ModSecurity-conector/connectors/lighttpd/module/mod_msconnector.c:954) | Passendes Core-/Modul-ABI-Paar, Null-Backendkontakt vor P2-Allow, File-/Memory-Ausgabe und bekannte fehlende Strict-P4-Hostwirkung |

## Gemeinsame Kontrollen und abgegrenzte Verdachtsrichtungen

Der C-Companiontransport verlangt einen canonicalen, aktuellen UID-eigenen privaten Socketparent mit sicheren Vorfahren. Beim Accept werden UID/GID per `SO_PEERCRED` geprüft; vor Cleanup-Unlink müssen Sockettyp, Eigentümer, Device und Inode zur gespeicherten Listeneridentität passen. Ein fremd ersetztes Socketobjekt darf nicht einfach entfernt werden. [response_companion_transport.c:209](/root/git/ModSecurity-conector/common/runtime/response_companion_transport.c:209), [929](/root/git/ModSecurity-conector/common/runtime/response_companion_transport.c:929), [1062](/root/git/ModSecurity-conector/common/runtime/response_companion_transport.c:1062)

Der Authorizationdienst lehnt doppelte `Host`- und profilspezifische sicherheitsrelevante Original-URI-Header ab. Die betrachtete Runtime-/Handoff-Verarbeitung erfolgt unter `service->runtime_lock`; deshalb ist die zunächst vermutete Companion-Lazy-Init-Race über diesen Aufrufpfad nicht belegt. Andere Aufrufer brauchen ihre eigene Synchronisationsprüfung. [http_authorization_service.c:799](/root/git/ModSecurity-conector/common/runtime/http_authorization_service.c:799), [1405](/root/git/ModSecurity-conector/common/runtime/http_authorization_service.c:1405)

Composite-Claims prüfen Session, Phase, TTL und Single-use; Token werden canonical decodiert und per HMAC verglichen. `Sweep` wartet nicht hinter einer gesperrten laufenden Native-Operation, sondern prüft andere Einträge weiter. Das ist ein Source-Gegenbeleg gegen einfache Replay-/Sessionwechsel- und globale Sweep-Blockadeannahmen. [coordinator.go:636](/root/git/ModSecurity-conector/connectors/envoy/ext_proc/internal/composite/coordinator.go:636), [1323](/root/git/ModSecurity-conector/connectors/envoy/ext_proc/internal/composite/coordinator.go:1323), [1519](/root/git/ModSecurity-conector/connectors/envoy/ext_proc/internal/composite/coordinator.go:1519)

Beim nativen Traefik-Client prüft `safeUnixSocketPath` syntaktische Pfadbedingungen. Der betrachtete Clientpfad liefert keinen eigenen Peer-Credentials-Nachweis; die Server- und Verzeichnisgrenzen müssen daher mit der tatsächlichen Deploymentidentität bewertet werden. Ein Prozess derselben UID bleibt eine konkrete Vertrauensgrenze. Für eine neue Schwachstellenbehauptung fehlen hier ein realer unprivilegierter Einstieg, eine regelkonforme Deploymentkonfiguration und der erfolgreiche Allow-/Payload-Nachweis. [middleware.go:213](/root/git/ModSecurity-conector/connectors/traefik/native_middleware/middleware.go:213), [engine_uds.go:65](/root/git/ModSecurity-conector/connectors/traefik/native_middleware/engine_uds.go:65)

`Unwrap()` und `Hijack()` sind ebenfalls Grenzen der inspizierbaren HTTP-Semantik. Beliebige nachgelagerte Anwendungshandler können nicht ohne weitere Deploymentannahme als isolierte feindliche Sicherheitsdomäne gelten. Ein externer HTTP-Eingang, der diese APIs erreicht und damit eine zugesagte Kontrolle bricht, wurde in diesen Source-Pässen nicht belegt.

## Abgleich mit der Vorlage und noch offene Testdimensionen

Die Vorlage fordert mehr als die hier kontrollierten Stellen: vollständige Normalisierungsdifferenzen, Request-Smuggling/Queue-Poisoning, Transformationen, Zustandstransitionen, Ressourcenerschöpfung, Race-/Cancel-/Restart-Verhalten, Memory Safety, Logging- und Konfigurationsinjektion sowie Supply Chain. Für jeden Bereich braucht der zentrale Coverage-Ledger einen konkreten Testselektor oder eine offene Lücke. Die hier genannten Source-Kontrollen dürfen diese Zieltests nicht pauschal schließen.

Insbesondere bleiben transportabhängige H2/H3-Nachweise, Namespace-/Same-UID-Angriffe, echte Fault Injection, bounded DoS, vollständige Parserdifferentiale und Source-/ABI-/Runtimebindung ohne ihren jeweiligen Laufbeleg offen. Dieser Teilbericht enthält keine eigene Advisoryrecherche, keine vollständige Framework-/MRTS-Sicherheitsprüfung und keine Produktionsfreigabe.

**Diese Analyse ist keine Produktionsfreigabe.**
