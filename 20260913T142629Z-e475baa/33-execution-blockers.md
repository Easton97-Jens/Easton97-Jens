# Ausführungsblocker und Versuchleiter

Dieser Bericht konsolidiert technische Hindernisse, die konkrete Folgeschritte stoppen. Ein Versuch gilt nur für die Stufe als blockiert, an der das Hindernis beobachtet wurde. Die folgenden Detailkarten enthalten Komponenten-, Versuch-, Fehler-, Ursache-, Alternative-, Prerequisite- und Ownershipangaben; sie übertragen eine Blockade nicht auf unversuchte Stufen.

| Thema | Versuch | Ergebnis | Einstufung | Was noch getan werden kann |
|---|---|---|---|---|
| Standard-Ausgabepfad Apache C17 | erste native Make-Prüfung mit Root-Default | Ausgabepfad `/var/tmp/ModSecurity-conector-verified` lag außerhalb der erlaubten schreibbaren Bereiche; Abbruch vor sauberer Testausführung. | `blocked_permissions` für genau diesen Aufruf | Korrigierter Aufruf mit externem registriertem `APACHE_C_STANDARDS_OUT` lief; die korrigierte Ausführung als Evidenz verwenden.
| NGINX Configload | Gepinnter Host-/Modulbuild und kurzer Root-/Sourceauflösungsversuch | Config-Load vor Configtest/Start: chown auf die unterstützten Worker-User www-data, daemon und nobody lieferte jeweils EINVAL. | `failed` durch autorisierte Dateisystem-/Ownergrenze; Start nicht erreicht | FND-PARENT-1099; Worker-Ownership in unterstütztem Ausführungsumfeld lösen und Config-/Trafficversuch wiederholen.
| Vollständige Runtime-Provisionierung | erster Versuch | Durch Operator/Agent beendet, Exit 130 während stiller Aktivität; kein technischer Provisionerfehler daraus ableiten. | Versuch abgebrochen; zweiter Versuch maßgeblich | Zweites Ergebnis mit konkreten Komponentenausgaben heranziehen.
| Vollständige Runtime-Provisionierung | Wiederholung | Target-spezifische Apache/NGINX/HAProxy-Provisionierung wurde anschließend erfolgreich abgeschlossen. | `passed` für Komponentenbereitstellung | Einzelne Connectorstufen sind in Matrix 25 und Per-Path-Runs bewertet.
| Common suite | Contract-/C17-/Timeout-/Cleanupziele mit externen Roots | Exit 0. | `passed` | Ergebnis als Komponentenbeleg verwenden; keine Host-Laufzeit daraus ableiten.
| Apache C17 + Cleanup | korrigierte externe Output-Roots und Hostlauf | Exit 0 für C17/Cleanup; Modul, Config, Start und drei Basis-Smokes bestanden; volle Phase scheiterte bei 413/AP_FILTER_ERROR. | Teilweise bestanden; FND-PARENT-1098 | Intervention-/Proxy-Prefetch-Folgefehler korrigieren; Phasen-/Recoverylauf wiederholen.
| Framework API Contract ohne `.git` | gefiltertes lokales Spiegelverzeichnis | Zwei Assertions scheiterten, weil `git rev-parse HEAD` in diesem temporären Spiegel nicht möglich war. | `blocked_environment` durch unvollständige Versuchskopie | Echten temporären Git-Klon verwenden; dort 20/20 API-Verträge bestanden.
| Framework Security Contract | erster voller Lauf bei paralleler Systemlast plus isolierte Wiederholung | Erstlauf 291/292 durch 1.236-s Timinggrenze; vollständiger Retry 292/292 bestanden; drei isolierte Wiederholungen bestanden. | Initiallauf fehlgeschlagen, Retry bestanden | Timingempfindlichkeit in Performance-CI beobachten; kein reproduzierbarer Fehler im finalen Retry.
| Sonar Dependency-Risiken | autorisierter Wrapperzugang | Sonar-Projekt/Revision erreichbar, SCA-Funktion wegen Plan-/Entitlementgrenze nicht verfügbar. | `blocked_external_dependency` | Berechtigte Sonar-Funktion oder geeignete, autorisierte unabhängige Scannerroute.
| Coverage Measures | Sonar measures-Readback | Coverage-Maße/Overall-Coveragefelder fehlten; das ist nicht der Zahlenwert null. | `blocked_missing_evidence` für Coveragebewertung | Scannerreports/Abdeckung importieren und Measurebezug prüfen.

## Pfadweise Versuchleiter und Status

| Pfad | Erreichte Stufe | Konkreter Fehler oder verbleibender Schritt |
|---|---|---|
| Apache native | Build, Config, Start und 3 Basissmokes. | Markerblock 413/AP_FILTER_ERROR; P4 case output containment; FND-PARENT-1098.
| NGINX native | Host/Modulbuild und kurze Source-/Rootauflösung. | Config-Load vor Configtest/Start; chown zu www-data, daemon und nobody jeweils EINVAL; FND-PARENT-1099.
| HAProxy HTX | 3 Host-/Trafficruns. | P4 log-only; kein Responsepayload, live correlation/follow-up fehlt.
| HAProxy SPOE/SPOP | Selftests und 51/54 Sweep. | Drei Response/P3 Fälle beim Start mangels Companion-Bridge abgewiesen.
| Envoy ext_authz | Build, Config, zwei native Allow/Block-Runs sowie getrennte Supplemental Allow/Block/P3/P4-Prüfung. | Kurzer direkter UDS-Pfad beseitigte Startblocker; nativer optionaler P3 gab reproduzierbar 200 statt erwartetem 403, während angepasste Supplemental-P3 403 ergab. URI-Äquivalenz und Response-Body-Enforcement bleiben offen.
| Envoy ext_proc | Build, Config, 3 Runtime-Runs. | Zielumgebungslast und Tail-Latency fehlen.
| Traefik forwardAuth | Build, Config, 3 Smokeversuche. | Alle Allow-Probes 500 wegen leeren Body/P2-Sequenz; FND-PARENT-1092.
| Traefik native | Build, Config, 3 Trafficruns, Ressourcenprobe. | Engine binary vor Hash entfernt; Restart/rollback nicht getestet.
| lighttpd stock | Build, 33 Contractfälle, realer Probe. | 14 Contract failures/Allow 502 wegen fehlender Adresse-Metadaten; FND-PARENT-1091.
| lighttpd patched | Build, Config, baseline/3 CRS/2 resource runs. | Engine-On overlay erforderlich; Restart/reload und Outputcontainment offen.

## Vollständige Blocker-Datensätze

`locally_solvable` beschreibt, ob ein nächster technischer Schritt im Repository/der lokalen Testumgebung möglich erscheint. `user_decision` nennt nur konkrete Produkt- oder Risikoentscheidungen, die über Diagnose hinausgehen. Besitzer sind vorgeschlagene Folgebesitzer; dieses Dokument weist keine Arbeit außerhalb der Analyse zu.

### FND-PARENT-1091 — lighttpd stock Sidecar

- **component:** Parent `connectors/lighttpd/`, stock-sidecar profile.
- **check:** 33 Sidecar-Vertragsfälle und echter Stock-Host-Allow-Smoke.
- **first/additional attempts:** Build bestand; Contract suite 14/33 fehlgeschlagen, überwiegend 502; erster realer Allow-Probe ebenfalls 502. Wiederholung nach Korrektur wurde nicht ausgeführt.
- **exact error:** Common transaction begin lehnt fehlende `request.client.address` und `request.server.address` ab; Hostantwort 502. `sidecar_exchange_request` übergibt beide Adressfelder leer.
- **root-cause class/cause:** Reproduzierbarer Adapter-Vertragsfehler; Quellbeleg lokalisiert das fehlende Client-/Serverendpoint-Mapping in `stock_sidecar.c::sidecar_exchange_request`. Die 14 fehlgeschlagenen Fälle wurden nicht einzeln auf zusätzliche Ursachen aufgeteilt.
- **files/functions:** `connectors/lighttpd/stock_sidecar.c::sidecar_exchange_request`; Common endpoint metadata validation.
- **versions:** Lighttpd 1.4.85; Parent HEAD `e475baabf0787cbc804f176ae998b62156892825`.
- **alternatives:** Gültige Endpointmetadaten aus akzeptierter Proxy-/Socketquelle abbilden; alternativ dokumentieren, wenn Stock-Sidecarprofil bestimmte Felder nicht sicher liefern kann. Fehlende Metadaten weiter sicher ablehnen.
- **why stop:** Ohne gültige Transaktionsmetadaten erreicht der Request keine belastbare Engineentscheidung; Traffic-/Recoverytests würden den fehlerhaften Pfad nicht sinnvoll abnehmen.
- **prerequisite:** Alle 14 Failurefälle auf mögliche Zusatzursachen klassifizieren und die zulässige Vertrauensquelle der Adressen festlegen.
- **locally_solvable:** Ja, Mapping und Tests sind lokal prüfbar.
- **user_decision:** Keine Architekturentscheidung nötig, sofern die vorhandene Sidecarvertrauensgrenze eindeutig bleibt; falls neue Header-/Proxyvertrauensquelle nötig ist, Produktowner muss diese Trustgrenze auswählen.
- **owner/follow-up:** Parent lighttpd adapter owner; Map valid client/server addresses, then rerun all 33 tests plus real backend Allow/Block, backend failure, follow-up and restart.
- **confidence:** Reproduced symptom and source-confirmed missing metadata as the immediate cause; incomplete classification of all suite failures.

### FND-PARENT-1092 — Traefik forwardAuth empty-body P2 sequence

- **component:** Parent Traefik forwardAuth adapter and Common HTTP authorization runtime.
- **check:** Pinned build/config plus three repeated live forwardAuth smokes.
- **first/additional attempts:** Build/config passed; all 3/3 Allow probes returned HTTP 500. Empty-GET source trace examined; no post-fix attempt.
- **exact error:** Common reports `protocol_error` in `request_body`; companion UDS absent and block case not reached. Delegated exit code 1 for smoke.
- **root-cause class/cause:** Reproduced runtime defect; precise root cause remains unproven. Source trace suggests append starts P2 only for non-empty data while enabled empty-body finish omits the matching Common begin/complete lifecycle.
- **files/functions:** `connectors/traefik/`; `connectors/common/http_authorization_service.c`; `connectors/common/msconnector_runtime.c`; request-body P2 begin/append/finish sequence and Traefik forwardAuth adapter.
- **versions:** Traefik 3.7.13; Parent HEAD `e475baabf0787cbc804f176ae998b62156892825`.
- **alternatives:** Correct lifecycle pairing for zero-length body without bypassing protocol validation; test both empty and bounded non-empty input. Do not treat a missing body as permission to skip transaction completion.
- **why stop:** No valid request completed; all repeats show same phase error and authorization result is unusable.
- **prerequisite:** Targeted causal reproduction comparing empty and non-empty buffered P2; record service socket and request correlation.
- **locally_solvable:** Yes; adapter/Common lifecycle and live harness are available locally.
- **user_decision:** None for technical repair; product owner decides separately if this integration can be omitted from a release.
- **owner/follow-up:** Parent Traefik/Common runtime owner; add zero-length regression test, repeat build/config/three live allow-block runs, timeout/follow-up controls; close only after pass.
- **confidence:** High that failure reproduces; medium on proposed lifecycle cause; exact causal fix awaits targeted reproduction.

### FND-PARENT-1093 — Expat moving release resolution

- **component:** Parent runtime-component resolver and Framework common preparation.
- **check:** Compare manifests and selected commit from two component preparations.
- **first/additional attempts:** 14:46Z manifest selected expected/ref/head `92810461043fce37e70079b37ab1f04490a8f039`; 15:15Z Apache preparation queried latest metadata and selected `R_2_8_4`, HEAD `12cf0b1f25f026a022fe728ad8f7e3d017285b80`; both commands exit 0.
- **exact error:** No command failure. Observed identity drift and corresponding cache/build identity change.
- **root-cause class/cause:** Reproducibility/supply-chain defect; Parent resolver queries moving latest-release metadata instead of enforcing reviewed immutable ref.
- **files/functions:** `ci/provisioning/components/prepare-runtime-components.py`; `modules/ModSecurity-test-Framework/ci/lib/common.sh`; Parent Expat resolver; `EXPAT_GIT_REF`; run artifacts `verified/cache-v2/shared/builds/expat/*/manifest.json` and `verified/cache-v2/shared/git/expat-latest-release.json`.
- **versions:** Expected commit `92810461043fce37e70079b37ab1f04490a8f039`; later release tag `R_2_8_4`, commit `12cf0b1f25f026a022fe728ad8f7e3d017285b80`; Parent/Framework pins at run time.
- **alternatives:** Enforce approved immutable commit; or use explicit reviewed pin-update flow that changes selected commit and run/cache identity atomically.
- **why stop:** Continuing connector builds against an implicit moving release would make provenance/comparison ambiguous; no exploit or compromised source is alleged.
- **prerequisite:** Identify canonical Parent lock/variable and decide whether latest-release lookup is intentional or accidental.
- **locally_solvable:** Yes, resolver behavior and deterministic fixture tests can be corrected locally.
- **user_decision:** A release/pin update requires dependency-owner review; no version choice is inferred here.
- **owner/follow-up:** Parent provisioning owner with Framework common owner; repeat clean-cache preparations, latest-metadata fixture, immutable-pin and explicit-update tests.
- **confidence:** High; two manifests and latest metadata directly record the selected revision drift.

### FND-PARENT-1094 — Conditional ModSecurity advisory overlap

- **component:** Framework-pinned ModSecurity runtime used by connector builds.
- **check:** Reconcile exact 3.0.16 pin with official GHSA-qrjc-3jpc-3h2g; conditional `t:hexDecode` query crash.
- **first/additional attempts:** Advisory/version review completed; no exploit reproduction performed. Multipart advisory is fixed in 3.0.16; this is distinct from the high `t:hexDecode` report for which no fixed version was listed in the reviewed advisory.
- **exact error:** No local error; exposure is conditional. Exact affected upstream commit range/reachability has not been proved.
- **root-cause class/cause:** Conditional dependency risk; the pinned version may overlap advisory conditions if attacker-reachable rules use `t:hexDecode` as described.
- **files/functions:** `modules/ModSecurity-test-Framework/ci/provisioning/runtime-components.manifest.json`; `runtime-component-lock.json`; pin; `t:hexDecode` transformation/rule reachability.
- **versions:** ModSecurity 3.0.16; exact commit identity must be reconciled from the runtime manifest before applicability is closed.
- **alternatives:** Verify exact affected range; demonstrate relevant rule unreachable; isolate controlled reproduction; upgrade to a fixed reviewed commit when available; or apply a reviewed narrow mitigation preserving valid decoding.
- **why stop:** High-impact applicability is unresolved; speculative source changes or an unsupported “not affected” conclusion would be unsafe.
- **prerequisite:** Exact engine commit, authoritative advisory range, reachable rule inventory, isolated test engine.
- **locally_solvable:** Partly; exact-pin and rule-reachability checks are local, but fixed upstream version/mitigation may depend on external maintainers.
- **user_decision:** If applicability remains unresolved, release owner must explicitly choose remediation or documented risk acceptance before release; this report does not accept risk.
- **owner/follow-up:** Framework dependency/security owner; complete applicability and reachable-rule analysis, then isolated regression plus legitimate hex-decode controls.
- **confidence:** Candidate/conditional; advisory overlap is material, exploitability not demonstrated.

### FND-PARENT-1095 — restricted archive ownership restoration

- **component:** Host environment and pinned NGINX/Traefik source archive extraction.
- **check:** Default tar extraction under restricted run root, then same archive with ownership restoration disabled.
- **first/additional attempts:** First extraction failed exit 2 for UID 502/GID 50; same archive with `--no-same-owner` succeeded exit 0; equivalent NGINX/Traefik provisioning retry succeeded.
- **exact error:** `Cannot change ownership to uid 502, gid 50: Invalid argument`; process exit 2.
- **root-cause class/cause:** Environment/tooling incompatibility; sandbox cannot apply numeric archive owners. Exact repository extraction callsites were not localized in the finding evidence.
- **files/functions:** Pinned NGINX and Traefik source archives; local tar extraction invocation; resolver/extraction callsite still to locate.
- **versions:** Run pins NGINX 1.31.5 and Traefik 3.7.13; archive identities in runtime manifests.
- **alternatives:** Safe extraction with `--no-same-owner`, retaining checksum verification, path traversal checks, and source revision verification; alternatively use an environment that supports archive ownership restoration.
- **why stop:** This environmental issue was successfully bypassed for local prep; no need to block target-specific builds, but callsite-safe regression remains useful.
- **prerequisite:** Locate extraction wrapper and ensure safe option does not weaken archive path validation.
- **locally_solvable:** Yes for local provisioning once callsite is found; environment ownership semantics themselves are not changeable within this run.
- **user_decision:** None for the local workaround; any permanent provisioning behavior change should be reviewed by the source-provisioning owner.
- **owner/follow-up:** Parent provisioning owner; add restricted-root extraction regression and unsafe path rejection control.
- **confidence:** High for reproduced error and same-archive workaround; medium for exact integration callsite.

### FND-PARENT-1096 — Envoy ext_authz P3 fixture and URI evidence gap

- **component:** Envoy ext_authz, authz service, private UDS and URI mapping.
- **check:** Start pinned local Envoy/service on a supported short direct UDS root; repeat native Allow/Block and optional P3; separately align task-local supplemental rules to the native endpoints.
- **first/additional attempts:** The initial 147–149-byte socket root could not start. A direct short root with 77/79-byte socket paths then passed config/start and two native Allow 200/Block 403 runs. Native optional stock P3 expected 403 but returned 200 twice due to rule/fixture mismatch. Independent supplemental endpoint-aligned rules passed Allow 200/Block 403/P3 403/P4 safe-log-only 200; all processes/sockets were cleaned.
- **exact error:** Resolved setup error: prior UDS path exceeded 108 bytes. Residual native discrepancy: optional stock P3 returned 200 instead of expected 403; supplemental P3 passed under separate task-local rules. Original-path equivalence remains inconclusive; response-body enforcement was false.
- **root-cause class/cause:** Short-path environment blocker resolved by direct root shortening. The stock P3 result is a rule/fixture mismatch, not evidence of a service or connector defect. URI mapping and response-body semantics remain unvalidated.
- **files/functions:** `connectors/envoy/`; ext_authz smoke/config; UDS path setup; authorization URI mapping and callback route.
- **versions:** Envoy 1.39.1; Parent HEAD `e475baabf0787cbc804f176ae998b62156892825`.
- **alternatives:** Retain a supported short private socket root; correct the native stock P3 fixture against the intended rule while preserving the supplemental run as separate evidence; explicitly correlate protected URI with URI delivered to Common and exercise normal/encoded/query/prefix-boundary requests.
- **why stop:** Core Allow/Block now has repeated local evidence, but the native P3 discrepancy and original-path equivalence are unresolved; the supplemental rules do not establish equivalence of the stock profile.
- **prerequisite:** Stable direct short root, native P3 fixture reconciliation, URI correlation, and an explicit response-body enforcement profile.
- **locally_solvable:** Yes for short path and local URI tests; URI mapping depends on exact supported Envoy config semantics.
- **user_decision:** None for diagnosis; deployment owner selects approved socket location if it changes the runtime filesystem layout.
- **owner/follow-up:** Parent Envoy adapter owner; reconcile the stock P3 rule/fixture, verify URI equivalence and response-body behavior, then test failmode and follow-up after service/observer errors.
- **confidence:** High for repeated native and supplemental statuses and cleanup; low/unknown for original URI equivalence and body enforcement.

### FND-PARENT-1097 — build output escaped external root

- **component:** Parent Apache/profile-registry build output and checkout storage boundary.
- **check:** Inspect Parent status and exact path/stat/hash of task-created outputs after runtime component preparation.
- **first/additional attempts:** Four outputs appeared: `connectors/.libs/profile_registry.o`, `connectors/profile_registry.lo`, `connectors/profile_registry.o`, `connectors/profile_registry.slo`. Exact objects were moved to task-owned quarantine; Parent then clean. No corrected build regression has run.
- **exact error:** No compiler failure; successful build wrote objects into authoritative checkout despite external output root.
- **root-cause class/cause:** Output-root propagation defect or missing Make-target propagation; exact variable/target path not yet localized.
- **files/functions:** `connectors/profile_registry.c` build target and its object/libtool outputs; relevant component preparation/build invocation; inspect compiler command captured by run evidence.
- **versions:** Parent HEAD `e475baabf0787cbc804f176ae998b62156892825`; Apache runtime preparation in run `20260913T142629Z-e475baa`.
- **alternatives:** Correct output-root propagation to the registered external root; as a defensive measure, preflight expected build paths and assert checkout remains unchanged before/after build.
- **why stop:** The artifacts were quarantined and checkout integrity restored, but cause has not been fixed; another build risks recurrence.
- **prerequisite:** Inspect producing compiler command and Make variable propagation; register a clean external build root.
- **locally_solvable:** Yes; build command/output routing is local.
- **user_decision:** None for diagnosis/regression; changing shared build output conventions should be reviewed by build owner.
- **owner/follow-up:** Parent build/provisioning owner; add negative wrong-root guard and positive external-root test, compare tracked state/gitlinks.
- **confidence:** Confirmed checkout pollution and quarantine; moderate on likely root cause until invocation propagation is traced.

### FND-PARENT-1098 — Apache body intervention status and P4 containment

- **component:** Parent Apache native connector, request-body filter path, proxy prefetch, and separate P4 runner output root.
- **check:** Apache full-profile `deny_request_body_marker_403`; independently, P4 case path containment.
- **first/additional attempts:** Build/config/start passed; 3 minimal Allow 200/Deny 403 smokes passed. Full suite returned marker case 413 instead of 403; P1/P3 cases passed. P4 case stopped before execution on output-root containment. No recovery repeat.
- **exact error:** Apache `AP_FILTER_ERROR=-102`; proxy logs `AH01095: prefetch request body failed`; client gets 413 and no expected audit record. P4 runner's output root mismatches containment policy.
- **root-cause class/cause:** Reproduced runtime behavior with incomplete causal trace: connector calls `ap_die(403,r)` then returns terminal filter error; mod_proxy prefetch converts failure to 413. Trigger for terminal filter error/rule interaction not isolated. Separate harness path-isolation defect for P4.
- **files/functions:** `connectors/apache2/src/msc_filters.c`; Apache body inspection/intervention path; mod_proxy prefetch handling; `apache-exec/runs/apache/apache-full-lifecycle-20260913T1531Z/host-runtime/apache-runtime/deny_request_body_marker_403/result.json`.
- **versions:** Apache httpd 2.4.68; ModSecurity 3.0.16; Parent HEAD `e475baabf0787cbc804f176ae998b62156892825`.
- **alternatives:** Trace `AP_FILTER_ERROR` origin and reconcile status mapping while preserving body limits and safe rejection; independently correct P4 runner root to registered external storage.
- **why stop:** Full-profile block is observably wrong and audit evidence absent; P4 was never exercised. Do not claim complete phase coverage.
- **prerequisite:** Source-level trigger trace, exact P4 containment correction, rerun with output isolation verified.
- **locally_solvable:** Yes; connector and harness are local, but behavior must be checked against Apache filter contract.
- **user_decision:** None for technical diagnosis; any deviation from fail-safe body rejection requires security owner review.
- **owner/follow-up:** Parent Apache adapter/build-harness owners; regress marker response/audit, P1/P3 controls, oversize/malformed inputs, P4, follow-up and restart.
- **confidence:** High for 413/AP_FILTER_ERROR/P4 containment observations; medium for proxy conversion path; low on initial filter-error trigger.

### FND-PARENT-1099 — NGINX worker ownership blocked by authorized filesystem

- **component:** Parent NGINX runtime test harness path validation.
- **check:** After successful host/module build, resolve a shorter private root and retry config preparation with the explicitly allowed supported NGINX worker users.
- **first/additional attempts:** Original harness/validator owner conflict remained unresolved by its first setup. Follow-up short-root/component resolution succeeded, then `chown` for `www-data`, `daemon`, and `nobody` each returned EINVAL in the authorized filesystem. No configtest, host start, process, listener or request followed; binary hashes were unchanged.
- **exact error:** Filesystem operation `chown` to each of the three supported non-root users failed with EINVAL before configtest/start.
- **root-cause class/cause:** Environment permission/filesystem limitation on worker ownership setup. The shortened path solved source/root resolution but did not enable ownership changes; no NGINX runtime defect is inferred.
- **files/functions:** `connectors/nginx/`; `validate-nginx-harness-paths.py`; `runtime_path_utils`; worker-state and server-log path validation.
- **versions:** NGINX 1.31.5 and connector module from pinned run source; Parent HEAD `e475baabf0787cbc804f176ae998b62156892825`.
- **alternatives:** Run the harness where its supported worker-owner setup is permitted, or use an existing explicitly supported execution mode that does not bypass validation. Do not run the network-facing worker as root solely to satisfy the validator.
- **why stop:** Config preparation cannot complete while ownership changes fail; no host process or network request was started.
- **prerequisite:** Authorized filesystem/runtime that permits the harness's required worker ownership setup while preserving path, symlink, mode and ACL checks.
- **locally_solvable:** Yes, test harness and validator are local.
- **user_decision:** None for a narrow consistency fix; any relaxation of path-security policy requires explicit security-owner review.
- **owner/follow-up:** Parent NGINX harness/runtime owner; repeat configtest/start/Allow/Block/reload only in an authorized environment where a supported non-root worker can be set, then retain negative wrong-owner/symlink/escaped-path/ACL controls.
- **confidence:** High for EINVAL across the three attempted supported users and for the absence of process/traffic; no connector runtime behavior inferred.

### Sonar SCA entitlement and coverage evidence gaps

- **component:** Parent and Framework SonarQube analyses; CI coverage reporting.
- **check:** Sonar Dependency-Risks API/CLI attempt and measures readback on exact scanned revisions.
- **first/additional attempts:** Authorized wrapper reached both projects; SCA CLI/API attempt exited 1 because current plan/entitlement lacks the feature. Coverage measures were absent in readback. Standard Sonar quality gates and security scans were separately completed.
- **exact error:** SCA capability unavailable under current plan; overall coverage/line/branch measures absent (not measured as zero).
- **root-cause class/cause:** External entitlement limitation for SCA; missing scanner coverage input/measure configuration for coverage.
- **files/functions:** Sonar project keys `Easton97-Jens_ModSecurity-conector` and `Easton97-Jens_ModSecurity-test-Framework`; scanner/coverage report input configuration. Do not place credentials in config or reports.
- **versions:** Parent exact HEAD `e475baabf0787cbc804f176ae998b62156892825`; Framework exact HEAD `d4f7b69dc264852eac74e1439c0887fcb9fbe372`; Parent analysis 2026-09-13T13:51:06Z, Framework 2026-09-10T15:10:05Z.
- **alternatives:** SCA through authorized Sonar entitlement or approved independent SBOM/advisory workflow; generate/import coverage reports and reconcile measures.
- **why stop:** Repeated API attempts cannot grant missing entitlement; absent metrics cannot be interpreted as zero. Broader security-scan work itself is complete.
- **prerequisite:** Entitlement decision for SCA; scanner configuration and coverage input for metrics.
- **locally_solvable:** Coverage likely yes after test instrumentation/report generation; SCA requires external entitlement or separate authorized tool route.
- **user_decision:** Account owner must choose entitlement/tooling if SCA in Sonar is required; project owner selects coverage scope.
- **owner/follow-up:** Sonar/project owners; separate coverage and SCA work items, not an unfinished standard security scan.
- **confidence:** High for observed capability/measure absence; coverage root cause needs scanner config confirmation.

## Abschlusskriterien pro Blocker

Nach jeder weiteren Versuchsstufe muss `command-log.tsv` genaue Kommandoidentität (ohne Geheimnisse), Exitcode, Pfade/Artefakte und präzise Disposition erhalten. Ein fehlender Hostschritt darf nicht nur mit Abwesenheit des Systempakets begründet werden, solange repository-native Provisionierung, bereits installierte Alternativen oder ein sicherer externer Pinversuch offen sind. Quellen dürfen nicht erfunden oder unbesehen aus Sekundärdokumentation übernommen werden.
