# Phase 3/4 — Threat Model (Repository-weit + Connector-spezifisch)

## Angreifermodelle (Vorgabe) → Parent-relevante Bewertung

| Angreifer | Zugangsweg | Rechte | Kontrollierbare Eingaben | Vertrauensgrenze | Erreichbare Auswirkung (Parent-Sicht) | Bewertung |
|---|---|---|---|---|---|---|
| Nicht-auth. externer HTTP-Client | Host-Request | keine | Header/Body/URI/TE/CL | Host→Connector | Entscheidungsumgehung nur über Engine/Host; Connector liefert Daten + Aktion | Cross-cutting (Engine/Host); Connector-Invariante: geprüfte Bytes = weitergeleitete Bytes |
| Authentifizierter Minimalbenutzer | Request + ggf. Konfiguration | niedrig | Body/Header, ggf. Regel-Parameter | Regel-Datei | Regel-Entfernung/Target-Änderung nur über Engine-Semantik | Engine-Owner |
| Bösartiger Upstream/Backend | Response-Daten | niedrig | Response Header/Body/Status | Connector-Ingest | P3/P4-Feeding, falsche Entscheidung | Response-Companion-Protokoll validiert (Magic/Länge/Text) |
| Kompromittierter/fehlerhafter Downstream | Connector→Host-Aktion | variabel | Host-Antwort | Host-Action | Falsch ausgeführte Aktion | Fail-Closed-Brücken geprüft |
| Bösartiger lokaler Prozess, andere UID | UDS/Dateien | lokal | Socket-Pfade, Frames | UDS-Grenze | Fremd-UID-Verbindung, Socket-Replacement | SO_PEERCRED + Parent-0700 + realpath + device/inode bestätigt |
| Bösartiger lokaler Prozess, gleiche UID | UDS/Temp/IPC | lokal | Pfade, Frames, Race | UDS/Temp | Socket-Replace, Race bind/readiness, Temp-Datei | Guards bestätigt (unlink-Verzicht, 0600, O_NOFOLLOW); Same-UID-Rest als dokumentierte Grenze |
| Unprivilegierter Container/Nachbar | Namespace | niedrig | Netz/Pfade | Host-Isolation | außerhalb Parent | not_applicable |
| Bösartiger Admin niedrigerer Ebene | Konfiguration | mittel | Werte, Env | Operator | Fail-open-Injection | Fail-Closed-Validierung geprüft |
| Kontrolle über Konfiguration/Env/generierte Laufzeitkonfig | Konfig | mittel | Direktiven, Env | Build/Startup | ungültige Defaults, Injection | Parser-Guards, Pin-Verträge geprüft |
| Kontrolle über externe Regeldateien/Plugins/Archive/Imports | Regelpfade | mittel | Rule-Bytes | Engine-Load | Engine-Kompromittierung | Regel-Load-Pfade/Hashes: Pin-Verträge, aber Runtime-Validierung offen |
| Abbruch/Pausierung/Fragmentierung/Wiederholung | Transport | niedrig | Frames, EOS, Deadlines | IPC | Zustand, Leaks, DoS | Timeouts, EOS-Guards, Deadline-Prüfungen geprüft |
| Koordinierte parallele Requests/Streams | alle | niedrig | Timing | Threading/Prozess | Races, Limits, Counter | Mutex/Deadline/Registry geprüft; Race-Tests offen |
| Parser-Differential Host↔Connector↔Engine | Wire | hoch | Kodierungen, CL/TE, Duplikate | alle Parser | Desync/Bypass | Differential-Analyse offen (Proof Gap) |

## Connector-spezifische Invarianten (Threat Model)

1. **Datenidentität:** Die Bytes, die libmodsecurity sieht, müssen mit den weitergeleiteten identisch sein (außer dokumentierter Host-Transformation). Mutation nach Prüfung ist nur über dokumentierte Phase-4-Wege erlaubt.
2. **Entscheidungstreue:** Match ≠ Block; angeforderter 403 ≠ sichtbarer 403; Disconnect ≠ Strict-Abort. Jedes Event führt Interventionskette separat.
3. **Fail-Closed:** Connector-/Engine-/Protokollfehler dürfen nicht als Allow interpretiert werden.
4. **Limit-Hoheit:** Body-Limits gehören der Engine; Connector darf keine Ersatzdefaults oder Präfix-Trunkierung injizieren.
5. **IPC-Vertraulichkeit:** UDS nur gleiche UID/GID, 0700-Parent, keine CR/LF in Pfaden, kein unlink auf bestehenden Pfaden.
6. **Evidence-Integrität:** Event/JSONL muss verlustfrei, NUL-terminiert, größenbeschränkt und redaktionsfähig sein.
7. **Keine Secret-Lecks:** Keine Credentials/Bodies in Logs/Events/Evidence.

## Profil-Spezifika

- **apache:** Subrequest/ErrorDocument/Redirect-Isolation, Pool-Lifetime, Brigade-Setaside, Filterreihenfolge, P4 nach Commit.
- **nginx:** Phasen, interne Redirects, `r->main`-Isolation, Chain/Buffer-Lifetime, Body-Spooling, H2/H3-Übersetzung (nur mit Runtime-Evidence).
- **haproxy-htx / haproxy-spoe-spop:** HTX-Blockordnung, Analyzer-Bits, Local Reply, Multiplexing; SPOE/SPOP Frame-State-Maschine, ACK-Semantik, Session-Exhaustion.
- **envoy-ext-proc / envoy-ext-authz:** Processing Modes, `mode_override`, Failure-Mode-Allow, Mutation/CL, Cancellation/Retry, Cross-Stream-Leakage.
- **traefik-native-uds / traefik-forwardauth:** Pfadnormalisierung, Forwarded-Header-Identität, ResponseWriter-Wrapper, UDS-Races, Plugin-Staging.
- **lighttpd-patched / lighttpd-stock:** ABI-Guard, Chunkqueue/Entity-Ranges, File/sendfile/mmap, Core/Modul-Kombination, Stock-Sidecar-Trennung.

## Invarianten-Prüfergebnis (statisch)

I1–I5, I7: Guards an allen geprüften Stellen bestätigt (Transport, Pfad, Peer-Cred, Fail-Closed-Brücken, Dos-Guard, Redaction/Escape). I6: ein Kandidat (CAND-001) betrifft die rule_id-Darstellung in Event-JSON → Evidence-Integrität, niedrig.
