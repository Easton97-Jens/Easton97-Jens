# Praxisreife-Matrix

Bewertung zum Evidenzschnitt `2026-09-13T16:00Z`. Skala 0–5: 0 = nicht demonstriert/fehlgeschlagen, 1 = kaum Beleg, 2 = begrenzter Beleg mit wesentlichen Lücken, 3 = im engen Laborprofil brauchbar, 4 = wiederholt gute Belege, 5 = starke wiederholte Betriebsbelege. Bei Setup-Aufwand bedeutet 5 geringen Aufwand, 0 sehr hohen Aufwand bzw. ungelösten Setupblocker. Die Gesamt-Praxisreife ist eine qualitative Freigabeentscheidung und ausdrücklich kein Mittelwert. Für jede einzelne Bewertung enthält `28-practical-readiness-matrix.json` einen konkreten Laufbeleg, eine Einschränkung und eine Confidence.

## Reifegradklassen

- **A – praktisch stark validiert:** reproduzierbarer Build, Config und Start; realer Allow-/Blocktraffic; relevante Body-/Response- und Fehlerpfade; Wiederholung und Cleanup; keine kritischen offenen Findings im geprüften Scope.
- **B – praktisch brauchbar mit bekannten Einschränkungen:** reale Runtime und Kernpfade funktionieren, einzelne wichtige Bereiche sind begrenzt oder nicht vollständig validiert.
- **C – experimentell/begrenzt:** realer Traffic ist teilweise möglich; wichtige Kernbereiche fehlen oder sind schwach validiert.
- **D – Build-/Prototype-Zustand:** Build oder Selftests funktionieren, aber ausreichende reale Hostruntime fehlt.
- **E – aktuell nicht praktisch nutzbar:** Build-, Config-, Start- oder grundlegender Runtimepfad scheitert.
- **U – unbekannt:** fehlende Voraussetzungen verhindern eine seriöse Bewertung.

| Integration | Klasse | Buildzuverlässigkeit | Setup-Aufwand | Konfigurationssicherheit | Startzuverlässigkeit | Allow | Block | Request-Body | Response-Verarbeitung | Fehlerverhalten | Fail-safe | Cleanup | Restart/Recovery | Keepalive/State Isolation | Parallelität | Ressourcenstabilität | Observability | Sicherheitsgrenzen | Upgradefähigkeit | Operator-Freundlichkeit | Gesamt-Praxisreife |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Apache native | C | 4 | 2 | 3 | 3 | 3 | 2 | 1 | 0 | 2 | 1 | 4 | 1 | 1 | 1 | 1 | 2 | 3 | 2 | 2 | 2 |
| NGINX native | E | 4 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 1 | 2 | 2 | 1 | 0 |
| HAProxy HTX Overlay | B | 4 | 3 | 4 | 4 | 4 | 4 | 3 | 2 | 2 | 3 | 4 | 1 | 2 | 2 | 2 | 3 | 3 | 3 | 3 | 4 |
| HAProxy SPOE/SPOP | C | 3 | 2 | 2 | 1 | 3 | 3 | 2 | 0 | 2 | 2 | 4 | 1 | 1 | 1 | 1 | 2 | 3 | 2 | 2 | 2 |
| Envoy ext_authz | C | 4 | 3 | 3 | 4 | 3 | 3 | 0 | 2 | 2 | 1 | 4 | 0 | 1 | 0 | 0 | 3 | 3 | 3 | 3 | 2 |
| Envoy ext_proc | B | 4 | 3 | 4 | 4 | 4 | 4 | 4 | 4 | 3 | 3 | 4 | 1 | 3 | 2 | 2 | 4 | 4 | 3 | 3 | 4 |
| Traefik forwardAuth | E | 4 | 3 | 4 | 3 | 0 | 0 | 1 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 2 | 2 | 3 | 2 | 0 |
| Traefik native middleware | B | 4 | 4 | 4 | 4 | 4 | 4 | 3 | 3 | 3 | 3 | 4 | 1 | 4 | 3 | 2 | 4 | 4 | 3 | 4 | 4 |
| lighttpd stock Sidecar | E | 3 | 2 | 1 | 1 | 0 | 0 | 1 | 0 | 1 | 1 | 2 | 0 | 1 | 1 | 1 | 1 | 2 | 2 | 1 | 0 |
| lighttpd patched native | B | 4 | 2 | 4 | 4 | 4 | 4 | 3 | 2 | 3 | 3 | 4 | 1 | 2 | 1 | 3 | 3 | 3 | 2 | 3 | 4 |

## Pfadbegründungen

### Apache native — Klasse C; Gesamt 2/5

Beobachtung: Apache 2.4.68/ModSecurity 3.0.16/Modul buildeten; Config und Start-Smoke bestanden; drei Baseline-Runs gaben 200/403; Marker-Block resultierte reproduzierbar in 413 nach AP_FILTER_ERROR und Proxy-Prefetch; P4-Case stoppte an Output-Containment.

Bekannte Einschränkung: FND-PARENT-1098; kein erfolgreicher fehlerfolgender Request, kein P4-Livebeleg; Regel-ID und Upstreamzähler für den Fehlerfall nicht einzeln erfasst.

Die 20 Bewertungen sind nicht gemittelt. Je Kategorie steht im JSON ein Score samt eigenem Beleg, Einschränkung und Confidence; Evidenz: `runs/apache/`.

### NGINX native — Klasse E; Gesamt 0/5

Beobachtung: NGINX 1.31.5 plus Modul baute und Sourceauflösung mit kurzem Runroot gelang. Config-Load scheiterte vor Configtest/Start, weil das autorisierte Dateisystem chown auf die unterstützten Nicht-root-Worker www-data, daemon und nobody jeweils mit EINVAL zurückwies. Es gab keinen NGINX-Prozess, Listener oder Request.

Bekannte Einschränkung: FND-PARENT-1099 bleibt als Umgebungs-/Harnessblocker offen; es gibt keinen Liveverkehr und damit keine Messung von Allow, Block, Phasen, Recovery oder Last. Die Binary-Hashes blieben unverändert.

Die 20 Bewertungen sind nicht gemittelt. Je Kategorie steht im JSON ein Score samt eigenem Beleg, Einschränkung und Confidence; Evidenz: `runs/nginx/`.

### HAProxy HTX Overlay — Klasse B; Gesamt 4/5

Beobachtung: Drei identische Host-Smokes gegen HAProxy 3.2.23 und ModSecurity 3.0.16; 18 Helper-Tests; Allow 200, Block 403, P1 403/429, P2/P3 403; P2-Block ohne Upstream-Forward; P4 log-only 200; Prozesse beendet.

Bekannte Einschränkung: Responsepayload wurde nicht aufgezeichnet; Rule-ID und Gesamt-Upstreamzahl fehlen; kein Follow-up-after-error, Live-Responsekorrelation, RSS/FD oder Restartbeleg.

Die 20 Bewertungen sind nicht gemittelt. Je Kategorie steht im JSON ein Score samt eigenem Beleg, Einschränkung und Confidence; Evidenz: `runs/haproxy-htx/`.

### HAProxy SPOE/SPOP — Klasse C; Gesamt 2/5

Beobachtung: 54 SPOE/SPOP-Beobachtungen: 51 bestanden; Protokoll-/Binding-Selftests decken malformed NOTIFY/ACK, Disconnect und Metadata-Cleanup ab; drei Response/P3-Profile werden mangels Bridge bereits beim Start abgewiesen.

Bekannte Einschränkung: Kein integrierter Response-Companion, keine Live-Response-Korrelation, kein Same-process Fehler-Follow-up; die aggregierte Beobachtung enthält keine Einzelfallcodes/Rule-IDs.

Die 20 Bewertungen sind nicht gemittelt. Je Kategorie steht im JSON ein Score samt eigenem Beleg, Einschränkung und Confidence; Evidenz: `runs/haproxy-spoe-spop/`.

### Envoy ext_authz — Klasse C; Gesamt 2/5

Beobachtung: Envoy 1.39.1 und Service bauen; mit direkten 77/79-Byte-Socketpfaden gelangen Config und Start. Zwei native Läufe lieferten jeweils Allow 200 und Block 403. Im optionalen nativen Stock-P3-Fall wich die erwartete 403-Antwort reproduzierbar zu 200 ab. Separat angepasste task-lokale Regeln an den nativen Endpoints belegten Allow 200, Block 403, P3 403 und P4 safe/log-only 200; diese Supplemental-Ergebnisse ersetzen den Stock-P3-Fehler nicht.

Bekannte Einschränkung: Originalpfad-Äquivalenz bleibt ungeklärt, Response-Body-Enforcement war false, und Recovery, Failmode, Last sowie vollständige Upstreamkorrelation fehlen. Die begrenzten Laufbelege reichen für Klasse C, nicht für Pilotbereitschaft.

Die 20 Bewertungen sind nicht gemittelt. Je Kategorie steht im JSON ein Score samt eigenem Beleg, Einschränkung und Confidence; Evidenz: `runs/envoy-ext-authz/`.

### Envoy ext_proc — Klasse B; Gesamt 4/5

Beobachtung: Build/Test/Config bestanden; drei korrigierte Live-Runs korrelierten Allow/Stream 200, P1/P2/P3 403, Bodylimit 413 ohne Upstream, P3 Redirect 302, P4 safe/log-only 200 sowie Cancel und erfolgreiche Folgeanfrage; Prozesse beendet.

Bekannte Einschränkung: Exakte Rule-ID/gesamte Upstreamzahl fehlen; keine Restart/Reload-, bounded-load-, Tail-Latency- oder Deployment-Isolationsmessung. Initiale P1-Fixture war ungeeignet und wurde ersetzt.

Die 20 Bewertungen sind nicht gemittelt. Je Kategorie steht im JSON ein Score samt eigenem Beleg, Einschränkung und Confidence; Evidenz: `runs/envoy-ext-proc/`.

### Traefik forwardAuth — Klasse E; Gesamt 0/5

Beobachtung: Traefik 3.7.13 baut und Config akzeptiert; drei Live-Smokes gaben beim Allow HTTP 500/protocol_error in Request-Body-Phase; Source-Trace zeigt beim leeren GET ausgelassene P2-Begin/Complete-Sequenz.

Bekannte Einschränkung: Kein Block, Response-Observer, Regelkorrelation oder erfolgreiche Fehler-Follow-up; Companion-UDS fehlte. Finding FND-PARENT-1092.

Die 20 Bewertungen sind nicht gemittelt. Je Kategorie steht im JSON ein Score samt eigenem Beleg, Einschränkung und Confidence; Evidenz: `runs/traefik-forwardauth/`.

### Traefik native middleware — Klasse B; Gesamt 4/5

Beobachtung: Traefik 3.7.13 Native Build/Tests/vet/Config; drei Hostläufe: Allow 200, Block 403, Altstatus 429, Body/P3-Block 403, P4 safe 200, Keepalive-Follow-up 200; fünf Upstreamhits; Prozesse beendet.

Bekannte Einschränkung: Keine Restart/Rollback-/Failure-Recovery oder produktive Last; 9.819-s RSS-Sample summierte 141,924 KiB, kein Grenzwert; Enginehash nicht verfügbar.

Die 20 Bewertungen sind nicht gemittelt. Je Kategorie steht im JSON ein Score samt eigenem Beleg, Einschränkung und Confidence; Evidenz: `runs/traefik-native/`.

### lighttpd stock Sidecar — Klasse E; Gesamt 0/5

Beobachtung: lighttpd 1.4.85 und Sidecar buildeten; 14/33 Contract-Tests scheiterten, überwiegend 502; echter Allow-Smoke gab 502/exit 77; Source zeigt fehlende Client-/Serveraddress-Metadaten und Common rejection beim Transaction-Begin.

Bekannte Einschränkung: Kein erfolgreicher Allow/Block, keine Phasenentscheidung, keine Recovery; Finding FND-PARENT-1091.

Die 20 Bewertungen sind nicht gemittelt. Je Kategorie steht im JSON ein Score samt eigenem Beleg, Einschränkung und Confidence; Evidenz: `runs/lighttpd-stock/`.

### lighttpd patched native — Klasse B; Gesamt 4/5

Beobachtung: gepatchter Core/Modul/ABI/Config bestanden; Baseline 200/403; CRS zunächst DetectionOnly (SQLi 200), dann mit explizitem Engine-On-Overlay drei Allow 200/Block 403/Bypass 403 Runs; zwei Ressourcenläufe 3.179/3.231 s, Peak RSS 96,688/96,560 KiB; Prozess beendet.

Bekannte Einschränkung: Engine-On-Overlay ist Voraussetzung; P4-/Responsephasen, Restart/Reload, exakte Rule-ID/Upstreamzahl und Outputcontainment offen; No-CRS Vollpfad durch Root-Caller-Sicherheitscheck gestoppt.

Die 20 Bewertungen sind nicht gemittelt. Je Kategorie steht im JSON ein Score samt eigenem Beleg, Einschränkung und Confidence; Evidenz: `runs/lighttpd-patched/`.

## Grenzen der Aussage

Die Einstufung beschreibt ausschließlich die im Run erzeugten lokalen Profile und keine allgemeine Connectorfamilie. Ein erfolgreiches engeres Laufzeitprofil bescheinigt keine produktive Isolation, Hochverfügbarkeit, dauerhafte Laststabilität oder Freigabe echten Nutzverkehrs. Nicht erfasste Einzelwerte bleiben als Lücke markiert. Details und Bewertungsobjekte: `28-practical-readiness-matrix.json`.
