Der [Draft-PR #414](https://github.com/Easton97-Jens/ModSecurity-conector/pull/414) ist aktualisiert und sauber geliefert. Er bleibt Draft; `I12_COMPLETE=false`.

- PR-/Remote-/lokaler Head: `f7a4a537a892cc4daa07720b7d0109d24d9fd066`
- Zielbranch/#410-Head: `fbf99b6698ca5493254261b88a8696497f6c1850`
- Ausgeführte Produktquelle: `57e94983e808bcc4c1ca4f5fcf9745f6dc9d4a38`
- Prüferquelle: `de23f2fa4b490c66f15ac97f2646434351f05c5e`
- Evidence-Commit: `87df6e4be024e880f51c1a5a03e9339969601f87`
- Maintainability-Refactor: `9da751f2b3fc3e5cd9d799aa7b29d46bb0e29dac`
- Status: `CLEAN`, 22 Checks erfolgreich, 2 erwartete NGINX-Preflight-Skips, keine Fehler oder offenen Checks
- Sonar: Quality Gate bestanden, 0 neue/akzeptierte Issues, 0 Hotspots, 0,0 % neue Duplikation

Verifikation:

- Apache-I12: 400 Tests, Exit 0, 3 dokumentierte Skips
- Native Duplicate-Header-Semantik: 13 Tests, Exit 0
- Capture-Registry: 155 Objekte/10 Profile, Exit 0
- Capture-Suite: 57 Tests, Exit 0
- Oracle/Lifecycle/Report: 82 Tests, Exit 0
- Fokussierte Prüfer-/Mutationstests: 93 Tests, Exit 0, 2 Skips
- Native-/Helper-Regressionen: 67 Tests, Exit 0, 1 Root-DAC-Skip
- Evidence-Prüfer und `git diff --check`: Exit 0
- EN/DE-, Pfad- und Linkprüfung im read-only Framework-Namespace: Exit 0

Alle 155 Fälle wurden tatsächlich ausgeführt und separat erfasst: 141 Host-HTTP-, 10 Config- und 4 Pre-Native-Ausführungen. Vier vollständige Lifecycle-PASS sind qualifiziert:

- `I12::apache-native::NEED-request-empty`
- `I12::apache-native::NEED-request-single-chunk`
- `I12::apache-native::NEED-request-csv`
- `I12::apache-native::NEED-request-eos-once`

Die übrigen 151 bleiben `null`. Von 54 ursprünglichen Oracle-Erwartungen sind 4 gelöst und 50 offen. Duplicate Header bleibt `null`: `one, two` ist für Apache 2.4.66 quellseitig bestätigt, aber die vollständige unabhängige Wire/Core/Mapper/Engine-Kette fehlt.

Bei den physischen Sinkfällen wurden echte `EBADF`- (`errno 9`) und ENOSPC- (`errno 28`) Rückgaben beobachtet. Ungültiger Pfad, `/dev/full` und nicht beschreibbarer Sink erreichten keinen nachgewiesenen APR-Aufruf. Alle Hauptrequests endeten HTTP 500; Folge- und Nachbarrequests erholten sich mit HTTP 200. Die fünf Fälle bleiben mangels unabhängiger Familienfreigabe unqualifiziert. Ein produktiver Apache-Defekt wurde daraus nicht bestätigt.

Die frühere CI-Ursache war ein historischer NGINX-Capture-Anker, der fälschlich über die fortgeschriebene Produktdatei aufgelöst wurde. Der zuständige #410-Commit friert die authentifizierten historischen Bytes verlustfrei ein; nach normaler Integration bestehen Registry, Capture-Suite und `scaffold-lint`.

Evidence:

- [Englischer Bericht](/var/tmp/codex/ModSecurity-conector/worktrees/i12-apache-410-20261015/reports/audits/apache-i12-20261022/README.md)
- [Deutscher Bericht](/var/tmp/codex/ModSecurity-conector/worktrees/i12-apache-410-20261015/reports/audits/apache-i12-20261022/README.de.md)
- [155-Fall-Ledger](/var/tmp/codex/ModSecurity-conector/worktrees/i12-apache-410-20261015/reports/audits/apache-i12-20261022/case-ledger.json)
- [Execution-Index](/var/tmp/codex/ModSecurity-conector/worktrees/i12-apache-410-20261015/reports/audits/apache-i12-20261022/execution-index.json)
- [Evidence-Index](/var/tmp/codex/ModSecurity-conector/worktrees/i12-apache-410-20261015/reports/audits/apache-i12-20261022/evidence-index.json)

Für die ausgeführte defensive Arbeit fehlte keine Freigabe. TAC1/DrayTek Blue begrenzte die Arbeit auf private Build-, Test- und Evidence-Verfahren; offensive Vertiefungen wurden nicht vorgenommen. Die offenen Punkte beruhen auf fehlenden oder widersprüchlichen Nachweisen. Kein Force-Push, Rebase, PR-Merge oder Freigabeanspruch erfolgte.

Erfasste Zielbearbeitungszeit: etwa 6 Stunden 57 Minuten.


Der Draft-PR [#417](https://github.com/Easton97-Jens/ModSecurity-conector/pull/417) ist aktuell.

- Head: `5097924fe12391102ba70a48e39eb21160c95c72`
- Base: `work/pr382-i12-host-evidence-20261011` bei `76672071c3f7665dfde3340bef9e64271d6f6e70`
- Titel und EN/DE-Beschreibung exakt zurückgelesen
- Kein Force-Push, Master-Push oder Merge
- DrayTek Blue/TAC1 eingehalten

| Route | Lifecycle-PASS | Offene Oracles | Qualifizierte Fall-IDs |
|---|---:|---:|---|
| `envoy-ext-proc` | 5/117 | 46 | `NEED-request-eos-once`, `NEED-request-streaming`, `NEED-response-streaming`, `NEED-client-response-bytes`, `NEED-client-exit-signal` |
| `envoy-ext-authz-request` | 1/94 | 39 | `NEED-request-eos-once` |
| `envoy-ext-authz-response-companion` | 1/73 | 33 | `NEED-lease-claim` |

Gesamt: **284 IDs, 7 Lifecycle-PASS, 118/125 offene Original-Oracles**. Von 277 IDs ohne Lifecycle-Abnahme sind acht reine Konfigurations-PASS und 269 unqualifiziert. Erfasst sind 86 Hostmessungen, 37 Retakes und 33 exakte IDs.

Physisch belegt sind unter anderem echte Envoy/libModSecurity-Streams, Request-Chunks `64/31/0-EOS`, Response-Chunks `64/32/0-EOS`, Zielbytes `95/96`, Nachbarbytes `6/7`, je zwei Backendrequests sowie Finish, Free, Eventlog und Cleanup. Authz liefert das vollständige 95-Byte-Sample unter der Hostbuffer-Grenze. Der Companion bindet Lease, P3/P4 und Commit-Reihenfolge.

Strikt unqualifiziert bleiben:

- `I12::envoy-ext-authz-request::NEED-complete-sample`
- `I12::envoy-ext-authz-request::NEED-request-multiple-chunks`
- `I12::envoy-ext-authz-request::NEED-client-response-bytes`
- `I12::envoy-ext-authz-response-companion::NEED-allow`

Grund: Authorization-Trailer sind nicht streamgebunden; der Remote-gRPC-Status bleibt `null`, erfolgreicher Abschluss `false`. Weitere Lücken betreffen unter anderem native Reject-/ProcessPartial-Fälle, Cancellation, fehlende/wiederholte Callbacks, Host-Reject, native Body-Limits, Lease-Ablauf, Observer-Abbruch und P4 Strict.

Validierung:

- Envoy-Suite: **257 PASS, 0 Skips**
- Native/CGo/Go/Race/Vet/Observer: **16/16**
- CI: **24 terminal, 22 erfolgreich, 2 übersprungen, 0 Fehler**
- Beide `envoy-contract`-Jobs erfolgreich
- Sonar und Scaffold: null aktive/akzeptierte Issues, Hotspots, Annotations oder neue Duplikation
- Dokumentation: drei EN/DE-Paare, sechs Dokumente erfolgreich
- Vollständige Bilingual-Prüfung endet weiterhin ausschließlich an 22 fehlenden Zielen des nicht initialisierten Framework-Gitlinks

Berichte und Receipts:

- [Deutscher Bericht](/var/tmp/codex/ModSecurity-conector/worktrees/i12-envoy-410-20261015/reports/testing/i12-envoy-host-evidence-20261015.de.md)
- [Bericht-JSON](/var/tmp/codex/ModSecurity-conector/worktrees/i12-envoy-410-20261015/reports/testing/i12-envoy-host-evidence-20261015.json)
- [257-Test-Receipt](/var/tmp/codex/ModSecurity-conector/runs/i12-envoy-410-20261015/ci/final-envoy-controls-257-sonar-v3.json)
- [Terminaler CI-Readback](/var/tmp/codex/ModSecurity-conector/runs/i12-envoy-410-20261015/ci/pr417-509-checks-poll-13.json)

Zielprotokoll: 8.365.210 Tokens, rund 5 Stunden 8 Minuten.

Der bestehende [Draft-PR #415](https://github.com/Easton97-Jens/ModSecurity-conector/pull/415) ist vollständig aktualisiert.

- Head: `248c615f6426595acfe2778afd304fa185ed8015`
- Target: `work/pr382-i12-host-evidence-20261011` bei `76672071c3f7665dfde3340bef9e64271d6f6e70`
- Status: offen, Draft
- Titel und PR-Body geprüft; keine Platzhalter
- Kein Force-Push, Rebase, Merge oder Master-Eingriff

Die drei Routenteile bleiben getrennt bewertet:

| Route | PASS | Offen | Neu |
| --- | ---: | ---: | ---: |
| Native HTX | **31/112** | 81 | +6 |
| SPOP Request | **20/94** | 74 | +17 |
| Response Companion | **11/72** | 61 | +9 |
| Gesamt | **62/278** | 216 | +32 |

Das ursprüngliche Oracle-Ledger steht bei **65/124 quellgebunden aufgelöst**, 59 offen:

- Native: 31/48, 17 offen
- SPOP: 21/44, 23 offen
- Companion: 13/32, 19 offen

Die exakten offenen IDs und Voraussetzungen stehen im [maschinenlesbaren Ledger](/var/tmp/codex/ModSecurity-conector/worktrees/i12-haproxy-410-20261015/reports/testing/i12-haproxy-415-20261022.json:1). Der Gesamtstatus bleibt korrekt `I12_PARTIAL`.

Die Rohdaten sind im öffentlichen [Evidence-Prerelease](https://github.com/Easton97-Jens/ModSecurity-conector/releases/tag/evidence-i12-haproxy-pr415-20261022-final) abrufbar. Archiv-SHA-256:

`ac9de960803803fafe923da1bc2c87ecb6ce485ac51e5580871c0d22f477fe5b`

Der anonyme Readback bestätigte alle acht Assets, sieben äußere und 979 innere Prüfsummen sowie 974 Objekte mit 1.407 Quellbindungen. Das Archiv enthielt keine unsicheren Einträge.

Validierung:

- 156 fokussierte HAProxy-I12-Tests bestanden
- C17-, HTX-Overlay-, Common- und Wiring-Prüfungen bestanden
- 19 Sinkfehler- und 20 Caller-/Mutationstests bestanden
- GitHub: 22 erfolgreich, 2 bedingt übersprungen, 0 fehlgeschlagen
- SonarCloud: Quality Gate OK, A/A/A, 0,0 % neue Duplikation, 100 % Hotspots geprüft, 0 offene Issues
- Worktree sauber; Branch und Release-Tag zeigen auf denselben geprüften Head

Dokumentation: [DE](/var/tmp/codex/ModSecurity-conector/worktrees/i12-haproxy-410-20261015/docs/pr-415-i12-haproxy-20261022.de.md:1), [EN](/var/tmp/codex/ModSecurity-conector/worktrees/i12-haproxy-410-20261015/docs/pr-415-i12-haproxy-20261022.md:1), [Change Record](/var/tmp/codex/ModSecurity-conector/worktrees/i12-haproxy-410-20261015/reports/audits/change-records/CR-20261022-i12-haproxy-415-evidence.de.md:1).

Aktive Zielbearbeitung: etwa 2 Stunden 50 Minuten.

Der [Draft-PR #412](https://github.com/Easton97-Jens/ModSecurity-conector/pull/412) ist vollständig aktualisiert und prüfbar. Head und Remote stimmen überein; der PR ist `clean` und mergebar. Es gab keinen Force-Push und keinen Merge.

| Stand | SHA |
|---|---|
| Aktueller #382-Head | `c03352ba160675a94bf63125cceaa25367f52c27` |
| Produkt-Qualifikationsbindung | `12cc380c3749fd76c246c05ce479f51446127880` |
| Aktueller #410-Head/Base | `76672071c3f7665dfde3340bef9e64271d6f6e70` |
| Shared-Host-Evidenzbindung | `a62296fb57263f9be18c6ac879e36e0ab2a9935c` |
| Finaler #412-Head | `91ae696258a5ccf8592dae4c3c55a0311a89271d` |
| Evidenz-Quellhead | `31a2c5bc717c08b3a64c7f61b152aae897f5361b` |

| Route | IDs | HTTP-/Parserläufe | Exakte PASS | Unqualifiziert | Offene Oracles |
|---|---:|---:|---:|---:|---:|
| Stock-Sidecar | 153 | 128 | 60 | 92 | 17/51 |
| Patched-Native | 116 | 112 | 72 | 44 | 13/52 |
| Stock-native-Diagnose | 78 | 77 | 36 | 42 | 19/23 |

Ein historischer Stock-PASS liegt außerhalb der aktuellen exakten Auswahl; deshalb ergibt sich dort `92` nicht allein aus `153−60`.

Die getrennten Ledger und EN/DE-Nachweise liegen in [current-evidence.md](/var/tmp/codex/ModSecurity-conector/worktrees/i12-lighttpd-410-20261015/reports/testing/lighttpd-i12-20261015/current-evidence.md:1) und [current-evidence.de.md](/var/tmp/codex/ModSecurity-conector/worktrees/i12-lighttpd-410-20261015/reports/testing/lighttpd-i12-20261015/current-evidence.de.md:1). Der finale Diff gegen #410 umfasst 85 ausschließlich lighttpd-spezifische Pfade.

Das [finale Evidenz-Prerelease](https://github.com/Easton97-Jens/ModSecurity-conector/releases/tag/evidence-i12-lighttpd-pr412-20261022-final) enthält sechs erneut heruntergeladene und geprüfte Assets:

- Archiv: `0790569c37a4f0767dd69c901c5dc2db5597819f2d517c3ba43df8be66e21ad0`
- Manifest: `9dc68be73105af0ef1f17b12dd95f4a587e11d9bcef0d915ec91f5c7f998f0c9`
- 4.962 Objekte, 7.649 physische Pfade, null nicht verfügbare Referenzen
- Checksummen, Standalone-Verifier und eingebettetes/externes Manifest stimmen überein

Die finale Verifikation ist grün:

- GitHub: 24 terminale Checks, 22 erfolgreich, zwei bedingte NGINX-Preflights übersprungen, null Fehler oder offene Checks.
- Beide HAProxy-Jobs und `scaffold-lint` einschließlich des zuvor fehlerhaften Native-Result-Schritts bestehen.
- Sonar: Quality Gate OK, Security A, null Issues, akzeptierte Issues oder Hotspots, neue Duplikation `0/0/0,0 %`.
- Fokussierte lighttpd-Suite: 117 PASS bei 118 Läufen; ein ehrlicher UID-Ownership-Skip wegen `chown(..., 65534) → EINVAL`.
- EN/DE-, Link-, Change-Record- und Diff-Prüfungen bestehen.
- Daybreak-Blue/TAC1-Grenze und sämtliche Isolationseigenschaften blieben erhalten.

Eine vollständige fachliche Connector-Abnahme wird weiterhin nicht behauptet: 178 IDs und 49 ursprüngliche Oracles bleiben offen. Gitleaks war lokal nicht verfügbar; die begrenzte Musterprüfung mit null Befunden wird nicht als Gitleaks-PASS ausgegeben.

Ziel-Lauf: **4.628.151 Tokens**, **3 Std. 0 Min. 25 Sek.**
