# Execution contract — general repository state

## Identity and classification

- Run ID: `20260913T142629Z-e475baa`
- Created (UTC): `2026-09-13T14:26:29Z`
- Task classification: `non_trivial`
- Operating mode: `analysis_only`
- Current completion state: `complete`; the focused NGINX and Envoy retries, durable reconciliation, exact temporary-root removal, and repository-boundary checks are finished. The technical outcome remains `partial` because several connector paths retain concrete failures or evidence gaps.
- Feasibility: `feasible_now`; the supported NGINX identity and direct short-root layouts passed source and filesystem preflight; see `04-feasibility.md`

## Goal

Produce a fresh, source- and execution-backed assessment of the current Parent, Framework, and MRTS state, including architecture, build/test systems, Common SDK/Runtime, all six connectors and ten named integration paths, CI, SonarQube Cloud, security, supply chain, evidence truthfulness, real local build/start/traffic/lifecycle behavior, operator experience, practical readiness, blockers, and a prioritized roadmap.

The analysis must maximize current technical evidence without changing product source, tests, workflows, capability data, Git state, or either Gitlink.

## Exact user request

The five supplied prompt attachments form one cumulative request. Two copies of the final execution extension were byte-identical (`sha256:8473e3208eea6019748283662604d54f95dd90b2d487a3803b3bb53b342afc60`) and are treated once. The binding request is:

1. Create a new collision-free run under `.codex/analysis/general-state/<RUN_ID>/`.
2. Perform a deep general repository assessment from current technical sources and fresh execution only.
3. Exclude repository documentation, earlier analyses/reports, Change Records, issue/PR descriptions, commit messages, and historical test summaries as technical evidence.
4. Inventory Parent, Framework, MRTS, remotes, Gitlinks, worktrees, tools, source, build systems, tests, dependencies, CI, and evidence generators.
5. Analyze Common SDK/Runtime and Apache, NGINX, HAProxy, Envoy, Traefik, and lighttpd, keeping the ten required integration paths separate.
6. Attempt repository-native build, configuration, real-host start, readiness, Allow, rule-based Block, body/response, error, recovery, restart/reload, bounded-load, state-isolation, and cleanup checks whenever safe and technically applicable.
7. Apply the mandatory attempt ladder before classifying any unperformed check; classify root causes precisely and continue independent checks after failures.
8. Perform a broad read-only security scan, supply-chain review, CI/remote-CI readback, and SonarQube Cloud readback when accessible.
9. Produce all requested numbered Markdown/JSON/JSONL/TSV artifacts, connector run evidence, findings, matrices, blocker report, and final prompt reconciliation.
10. Perform no delivery and no product remediation.
11. Do not emit the generic non-execution status selected in the user's response annotation in any report or matrix; classify every such case with a concrete blocker, `not_applicable`, `failed`, or an explicit evidence-gap explanation instead.

## Required deliverables

The run must contain substantive versions of:

- `00-execution-contract.md` through `24-final-report.md`;
- `25-build-runtime-matrix.md` and `26-build-runtime-matrix.json`;
- `27-practical-readiness-matrix.md` and `28-practical-readiness-matrix.json`;
- `29-operator-experience.md`, `30-failure-and-recovery-matrix.md`, `31-resource-observations.md`, `32-pilot-readiness.md`, and `33-execution-blockers.md`;
- `34-not-run-justification.md` only if the final reconciliation still contains a blanket non-execution disposition;
- `status.json`, `coverage-ledger.jsonl`, `command-log.tsv`, and `cleanup-manifest.json`;
- per-integration evidence under `runs/` for the ten required paths, only where substantive evidence exists;
- run-local finding packets with source/runtime evidence and explicit confidence/status.

## Requirement inventory

| ID | Requirement | Scope | Acceptance evidence | Status |
| --- | --- | --- | --- | --- |
| R01 | New immutable-by-convention run directory | Parent `.codex/analysis/general-state/` | unique path and collision check | satisfied |
| R02 | Documentation excluded as technical evidence | all repositories | source ledger and final methodology | erfüllt; Ausschlussregel und zulässige Primärquellen sind dokumentiert |
| R03 | Parent Git/repository inventory | Parent | `02`, `03`, command evidence | satisfied |
| R04 | Framework Git/repository inventory | Framework read-only | `02`, `03`, command evidence | satisfied |
| R05 | MRTS Git/repository inventory | MRTS read-only | `02`, `03`, command evidence | satisfied |
| R06 | Further repository/provenance inventory | external/task-local sources | repository revision matrix | erfüllt; Runtime-Komponenten und Provenienz sind separat erfasst |
| R07 | Feasibility gate | whole task and work items | `04-feasibility.md` | satisfied |
| R08 | Toolchain inventory | local host | `05-toolchain-inventory.md` | erfüllt; tatsächliche Build- und Laufzeitwerkzeuge ergänzt |
| R09 | Source/component inventory | Parent/Framework/MRTS | `06-source-and-component-inventory.md` | erfüllt; Inventar und Laufzeitidentitäten sind in der Gesamtsynthese abgeglichen |
| R10 | Build-system analysis and real attempts | Common plus all integrations | `07`, `25`, per-run evidence | Buildversuche für alle verlangten Pfade belegt; HAProxy HTX und SPOE/SPOP sind abschließend klassifiziert |
| R11 | Test-system analysis and executions | Parent/Framework/MRTS | `08`, `22`, command evidence | Parent und Framework frisch geprüft; MRTS-Ausführung bleibt aufgrund der Read-only-Grenze ausgeschlossen |
| R12 | Common SDK/Runtime assessment | `common/` and callers | `09`, tests/security evidence | erfüllt; Quellprüfung, relevante Tests und Connector-Verknüpfung sind abgeschlossen |
| R13 | Six connector and ten-path matrix | connectors | `10`, `25`–`28` | Ergebnisse für alle zehn Pfade liegen vor; HAProxy-Schlusslauf ist eingearbeitet |
| R14 | Framework integration assessment | Framework read-only | `11` | Vertragstests abgeschlossen; vollständiger Sicherheitslauf mit 292/292 Tests bestanden |
| R15 | Current CI/delivery assessment | workflow source plus read-only remote state | `12` | Quellprüfung und exakte read-only GitHub-Abfragen abgeschlossen |
| R16 | Current SonarQube Cloud assessment | authorized readback | `13` | Exakte Revisionen gelesen; beide Quality Gates bestehen, Abdeckung fehlt und Maintainability-Issues bleiben offen |
| R17 | Broad security scan | Parent and separate Framework scope; MRTS read-only dependency | `14` plus scan contract artifacts | Standard-Scans abgeschlossen; keine bestätigte Schwachstelle, Abdeckung teilweise und Folgefragen bleiben offen |
| R18 | Supply-chain/advisory assessment | declared/current dependencies | `15` | Quellen- und Versionsprüfung abgeschlossen; SCA-CLI durch Plan-/Verbindungsgrenze blockiert |
| R19 | Runtime readiness | ten integration paths | `16`, `25`, run evidence | Alle zehn Pfade sind build-/runtime-seitig klassifiziert; HTX besteht Live-Smoke plus zwei Wiederholungen, SPOE/SPOP erzielt 51/54 mit drei Antwort-/P3-Grenzen mangels integrierter Companion-Bridge |
| R20 | Evidence truthfulness | generators/writers/status mapping | `17` | erfüllt; Writer-/Statuspfade und sämtliche Laufzeitmatrizen sind abgeglichen |
| R21 | Code quality/debt | current source and actual checks | `18` | erfüllt; Source-, Sonar- und Laufzeitbefunde sind in der Gesamtsynthese zusammengeführt |
| R22 | Stable run-local findings inventory | observed defects/gaps/blockers | `19` and `findings/` | erfüllt; 14 eindeutige Pakete mit EN/DE/JSON/Evidence und Prüfkriterien sind vorhanden |
| R23 | Blockers/risks and attempt ladder | every failed/blocked check | `20`, `33`, per-run attempts | Hauptblocker mit Root-Cause- und Attempt-Evidence einschließlich HAProxy-Antwort-/P3-Grenze erfasst |
| R24 | Prioritized roadmap, no implementation | all findings | `21` | erfüllt; Reihenfolge und Abnahmekriterien sind mit den finalen Laufzeitbefunden abgeglichen |
| R25 | Exact test/command evidence | all executed checks | `22`, `command-log.tsv` | erfüllt; globale und pfadspezifische Ausführungsbelege sind validiert |
| R26 | Cleanup and repository reconciliation | all task-owned paths/processes | `23`, manifest, final Git states | erfüllt; vier registrierte Tempwurzeln entfernt, keine Taskprozesse/-listener, alle drei Repositorygrenzen unverändert |
| R27 | Final report and prompt reconciliation | complete request | `24-final-report.md` | erfüllt; Abschlussbericht und Anforderungsabgleich sind finalisiert |
| R28 | Real Allow and rule-based Block where host starts | ten integration paths | client/host/upstream/rule correlation | Für gestartete Pfade belegt, soweit jeweilige Adapterfunktion dies zulässt; Ausnahmen stehen in Laufzeitmatrix und Einzelbelegen |
| R29 | Bodies, P3/P4, error, timeout, follow-up, cleanup | applicable paths | per-stage evidence or precise status | Für ausführbare Fälle geprüft; Apache 413-Abweichung, Traefik-ForwardAuth-Sequenzfehler und Antwort-Bridge-Grenzen einzeln belegt |
| R30 | Three clean minimal repetitions where proportionate/executable | real host paths | distinct run attempts and stability result | Wiederholungen für ausführbare Basispfade soweit möglich; Ausnahmen sind konkret dokumentiert |
| R31 | Practical profiles, cold start, keepalive/isolation, recovery, bounded load | executable paths | `27`–`32` plus run evidence | Für gestartete Pfade teilweise geprüft; nicht unterstützte oder vor Start blockierte Szenarien sind einzeln begründet |
| R32 | No product/source/test/workflow/capability/report modification | Parent/Framework/MRTS | final scoped status/diff checks | erfüllt; Parent, Framework und MRTS sind clean auf den Ausgangsrevisionen; die vier Buildartefakte wurden gehasht und mit der Taskwurzel entfernt |
| R33 | No commit/push/PR/merge/Gitlink update | all repositories | final Git/readback reconciliation | erfüllt; keine Delivery- oder Gitlink-Aktion, beide Gitlinks stimmen mit den Ausgangsrevisionen überein |
| R34 | Präzise Einzelfall-Disposition nach Versuchsstufen | every relevant check | attempt evidence; bedingter Bericht 34 | Einzelfallgründe statt pauschaler Auslassung dokumentiert; Zusatzbericht entfällt, wenn die Gesamtsynthese keine pauschale Nichtausführung enthält |
| R35 | Explicit “not a production approval” statement | final report | exact statement in `24` | erfüllt; der geforderte Satz steht eigenständig und unverändert im Abschlussbericht |
| R36 | Annotierter generischer Status darf nirgends im Bericht erscheinen | all reports and matrices | final case-insensitive content scan | erfüllt; der vollständige fall-insensitive Abschlussscan nach letzter Inhaltsänderung blieb ohne Treffer |

## Scope and ownership

| Repository | Root | Baseline revision | Branch | Task write authority |
| --- | --- | --- | --- | --- |
| Parent | `/root/git/ModSecurity-conector` | `e475baabf0787cbc804f176ae998b62156892825` | `master` | only this run directory |
| Framework | `/root/git/ModSecurity-conector/modules/ModSecurity-test-Framework` | `d4f7b69dc264852eac74e1439c0887fcb9fbe372` | `master` | none; original checkout read-only |
| MRTS | `/root/git/ModSecurity-conector/modules/ModSecurity-test-Framework/tools/MRTS` | `615b13bacbd008562c17408246c41ab27dca3104` | `main` | none; original checkout read-only |

Further sources may be materialized only as task-owned, immutable-identity inputs under the external runtime root after provenance, storage, and feasibility checks.

### Authorized durable write boundary

`/root/git/ModSecurity-conector/.codex/analysis/general-state/20260913T142629Z-e475baa/`

### Authorized temporary write boundary

Planned root: `/var/tmp/codex/ModSecurity-conector/runs/general-state/20260913T142629Z-e475baa/`.

It must be created only after containment, ownership, symlink, capacity, and manifest preflight. Original repository checkouts remain read-only except for the durable run directory above.

## Non-goals and prohibited actions

- No defect remediation or product behavior change.
- No changes to product source, ordinary tests, configuration, workflows, capability files, generated reports, dependency manifests, or Gitlinks.
- No global/system installation or uncontrolled download.
- No branch creation/switch, staging, commit, push, PR, merge, auto-merge, force-push, default-branch push, reset, clean, or stash.
- No Framework or MRTS original-checkout writes.
- No capability promotion or production-readiness claim.
- No use of repository documentation or previous reports/analyses as technical state evidence.
- No canonical `.codex/findings/` or `.codex/roadmap/` update: the current user write boundary is narrower and controlling. This prevents canonical deduplication/closure and will be reported as a scope limitation, not silently bypassed.

## Constraints and evidence rules

- Every shell command is prefixed by `rtk`; canonical RTK reference was read completely.
- Only current Git metadata, source, headers, build/test code, machine-readable configuration, workflows, dependency manifests, binaries/readbacks, current executions, current remote CI/Sonar data, and official external primary sources may support technical conclusions.
- Policy/control-plane files direct execution only and are never technical project-state proof.
- Build, config, start, traffic, rule match, host action, client result, upstream result, and finalized evidence remain distinct claims.
- Parent, Framework, MRTS, and each connector integration retain independent evidence.
- Logs and artifacts must be bounded, sanitized, secret-free, and hash-addressed where retained.
- Runtime binds only to loopback or private task-owned UDS paths with bounded timeouts and controlled process groups.

## Assumptions

1. The blank visible IDE request delegates to the supplied attachment texts; all unique attachments are cumulative and binding.
2. The duplicate final attachment is accidental duplication because its SHA-256 is identical.
3. Read-only Git metadata inspection and current remote readback are authorized; no remote mutation is authorized.
4. External network reads are limited to current CI/Sonar and official primary sources/provenance needed by the requested analysis.
5. The existing authoritative checkouts must be preserved exactly; any command with checkout-write side effects must use an external disposable copy or external output roots.

## Open decisions

No material user decision blocks the initial analysis. If a future dependency needs system installation, credentials, an unverified source, unusually large storage, or a write outside the authorized roots, that item becomes `requires_user_decision` or an exact blocker while independent work continues.

## Security assessment

Security relevance: `triggered`.

Affected boundaries include untrusted HTTP input, parsers, headers/bodies, protocol state, native memory/lifetime, Go concurrency, local IPC/UDS, subprocesses/build scripts, file/path handling, remote rules/downloads, logs/evidence, dependencies, CI permissions/caches/artifacts, and failure-mode mapping. The selected workflow is a standard read-only `codex-security:security-scan`, with Parent and Framework recorded separately and MRTS treated as a read-only external dependency.

## Delegation decision

Delegation: `used` after the feasibility/preflight gates.

Reason: the user explicitly requests independent, disjoint read-only analysis of Git/integrity, Common, connector groups, Framework/CI/supply chain, and security. Parallel source review improves coverage; host runtime checks remain sequential until ports, paths, process ownership, and resources are proven disjoint.

Only the main agent writes shared run artifacts or decides findings/completion. Subagents receive read-only scopes, RTK requirements, documentation exclusion, repository boundaries, and no network/package/service/Git-write authority unless a later narrowly authorized task record says otherwise.

## Milestones and plan

1. Resolve Parent, Framework, MRTS, RTK, security, storage, evidence, and completion policies; record exclusions and conflicts.
2. Capture fresh repository/Git/submodule/remote/worktree integrity and external-storage preflight.
3. Complete the formal feasibility gate and toolchain inventory.
4. Map source/components, actual architecture, trust boundaries, build/test systems, Framework interfaces, CI, supply chain, and evidence writers.
5. Run Common and Framework baselines from external output/cache roots.
6. Resolve and attempt each integration sequentially: Apache, NGINX, HAProxy HTX, HAProxy SPOE/SPOP, Envoy `ext_authz`, Envoy `ext_proc`, Traefik `forwardAuth`, Traefik native, lighttpd stock, lighttpd patched.
7. For each successful stage, continue through config, start, readiness, Allow, Block, applicable P2/P3/P4, errors, follow-up, recovery, bounded stability, and cleanup; use the attempt ladder for setup failures.
8. Complete the standard security scan, static/hardening checks, supply-chain/advisory review, remote CI, and Sonar readbacks.
9. Reconcile findings, build/runtime/practical matrices, evidence truth, risks, and roadmap; explain each unperformed check with its concrete boundary or evidence gap.
10. Stop all task processes, clean only registered temporary data, verify all repositories/Gitlinks, run RTK verification, finalize hashes/status, and write the final report/prompt reconciliation.

## Validation plan

- Initial and final Parent/Framework/MRTS HEAD, branch, status, submodule/Gitlink, diff, lock, worktree, stash, and remote checks.
- Control-plane inheritance validator as execution-policy evidence only.
- Repository-native syntax/build/unit/contract/integration/runtime commands selected from actual Makefiles/scripts/tests.
- Explicit C17/C++17 normal build evidence, separate hardening/sanitizer/static-analysis dimensions where technically applicable.
- Go commands from actual modules with `GOTOOLCHAIN=local`, external Go caches, and manifest immutability checks.
- Python commands through the explicitly selected repository environment with bytecode/cache output kept outside checkouts.
- Current GitHub Actions/branch metadata and SonarQube Cloud readback without writes.
- Standard Codex Security canonical JSON/report validation.
- Final JSON/JSONL/TSV syntax, cross-artifact consistency, hash inventory, secret-candidate scan, scoped diff check, and prompt-by-prompt reconciliation.

## Observable acceptance criteria

1. Every required report/matrix has substantive current evidence or a precise evidence-backed blocker.
2. Every one of the ten integration paths has stage-by-stage status and at least one real build attempt when safe/meaningful.
3. Every successfully built path receives a config/start attempt; every successfully started path receives real local traffic attempts.
4. Allow/Block and applicable body/response/error/cleanup paths are executed or precisely classified after the attempt ladder.
5. Buildability, startability, runtime behavior, practical readiness, and production readiness are never conflated.
6. Current security, CI, Sonar, dependency, toolchain, and supply-chain limitations are explicit.
7. Parent, Framework, MRTS, Gitlinks, and original external repositories end unchanged; no task process/socket/listener remains.
8. No prohibited source, Git, delivery, global install, or documentation-evidence action occurs.
9. All task-owned temporary paths have a final retained/removed/blocked disposition.
10. `24-final-report.md` reconciles every prompt requirement and contains: `Diese Analyse ist keine Produktionsfreigabe.`

## Delivery authorization

- Delivery state: `delivery_not_applicable`
- Commit: not authorized
- Push: not authorized
- Pull request: not authorized
- Merge/auto-merge: not authorized
- Gitlink updates: not authorized

## Completion status model

Overall outcome is exactly one of `complete`, `partial`, `blocked`, `failed`, or `no_change` as required by the user. `complete` requires all mandatory applicable criteria to be passed or correctly `not_applicable`; any material failure, blocker, or unsupported assertion forces a truthful lesser outcome. `no_change` describes repository mutation only and does not imply absence of findings or production readiness.

## Progress log

- `2026-09-13T14:26:29Z`: unique run ID selected; collision check passed.
- `2026-09-13T14:26:29Z`: mandatory goal-driven, RTK, Parent, Framework, MRTS, security-scan, storage, test, evidence, delivery, and completion instruction chains read.
- `2026-09-13T14:26:29Z`: initial Parent/Framework/MRTS revisions, branches, clean status, Gitlinks, remotes, submodules, and worktrees observed.
- `2026-09-13T14:40:00Z`: security preflight returned `ready`; storage preflight passed for a 40 GiB temporary estimate. The configured shared root failed the privacy check, so the manifest-registered run child was created privately with mode `0700` and the task gate became `feasible_after_local_setup`.
- `2026-09-13T14:38:20Z`: independent Git integrity pass reconciled all three clean boundaries and both Gitlinks; stale Framework worktree registrations remain a hygiene risk hypothesis. Source counts and the host/toolchain inventory were captured without using excluded documentation.
- `2026-09-13T14:38:20Z`: repository-native pinned runtime-component provisioning started with explicit download/build opt-in and all mutable roots confined to the registered temporary run tree.
- `2026-09-13T14:53:32Z`: Common helper/SDK/security/memory/flow/timeout/adaptor/directive suites passed from external output roots. Apache C17 and cleanup checks passed. The broader connector compilation attempt then reached an expected prerequisite boundary at missing NGINX source headers; the already-running pinned provisioner was retained so that this stage can be retried after publication of its verified components.
- `2026-09-13T14:53:32Z`: current GitHub readback bound successful Parent and Framework workflow runs to the exact local revisions. Job-level review distinguishes structure/contract checks from live host execution. Parent branch rules require six named status checks and review-thread resolution but no approving review; Framework branch rules currently expose no required status checks and no approving review requirement.
- `2026-09-13T14:53:32Z`: SonarQube Cloud authentication through `/usr/local/bin/sonar-with-env` passed. The latest Parent and Framework analyses match the exact local revisions and both quality gates pass, while overall coverage measures are absent and open maintainability issues remain. The Parent Sonar project also analyses the nested Framework, so its 702,376-line and duplication totals are not a Parent-only measure.
- `2026-09-13T14:53:32Z`: independent architecture, Common, connector, Framework/MRTS, evidence-truth, and focused redirect reviews were reconciled. The Apache redirect CR/LF asymmetry remains an unresolved hypothesis because request-to-intervention propagation and Apache wire serialization are unproven; it is not promoted to a vulnerability finding.
- `2026-09-13T15:00:00Z`: user clarification accepted: the annotated generic status is forbidden in report output. Each unperformed path must instead receive a precise blocker, applicability decision, failure, or evidence-gap description; a final case-insensitive scan is an acceptance criterion.
- `2026-09-13T16:54:06Z`: focused retry preflight resolved the supported NGINX controls (`NGINX_WORKER_USER=www-data`, matching group) and the Envoy socket derivation. The initially selected top-level `/var/tmp` leaves were absent but the sandbox rejected their creation as read-only. No path was created there. The replacement direct roots `/var/tmp/codex/ModSecurity-conector/n-e475`, `/var/tmp/codex/ModSecurity-conector/e-e475-a`, and `/var/tmp/codex/ModSecurity-conector/e-e475-b` were absent below the authorized root-owned mode-0711 parent, were registered for exact cleanup, and keep the longest derived Envoy socket path below 108 bytes.
- `2026-09-13T17:02:09Z`: NGINX component resolution passed under the short root, but ownership transfer to `www-data`, `daemon`, and `nobody` failed with `EINVAL` before config parsing; no root worker, process, listener, or request was used. Envoy ext_authz started under 77/79-byte UDS paths, passed native Allow/Block twice, reproduced the stock P3 fixture/rule mismatch twice, and passed supplemental Allow/Block/P3/P4-safe evidence with an unchanged runner.
- `2026-09-13T17:25:51Z`: durable reports, matrices, findings, hashes, and command ledgers were reconciled. The exact external run root plus all three short retry roots were removed; absence, process/listener freedom, clean Parent/Framework/MRTS states, original revisions, and matching Gitlinks were observed.

## Final reconciliation

All ten integration paths have stage-specific results and precise boundaries. Required reports, matrices, ledgers, bilingual finding packets, and per-path evidence are present. Parent, Framework, and MRTS are clean on their recorded revisions; Gitlinks match; no task process/listener/socket remains; all four created temporary roots were removed. JSON/JSONL/TSV, path counts, readiness mappings, finding parity, and final report content are validated. The overall task is complete with technical outcome `partial`; unresolved connector failures and evidence gaps remain explicitly reported and are not converted into production approval.

## Execution addendum — NGINX and Envoy focused retries

- Added (UTC): `2026-09-13`
- Exact user request: retry NGINX and Envoy through a different safe setup; a shorter task-owned path is authorized, and NGINX may use another runtime user.
- Goal: determine whether the prior NGINX owner-validator and Envoy ext_authz Unix-socket-length blockers can be removed without changing product source, weakening validation, or leaving privileged processes/resources behind.
- Required deliverables: fresh NGINX and Envoy ext_authz build/config/start/traffic results; precise user/path configuration; Allow/Block and applicable phase/error/follow-up evidence; updated per-path evidence, matrices, findings, cleanup records, and final synthesis.
- Repository scope: Parent source remains read-only; Framework/MRTS originals remain read-only. New mutable state is limited to registered, short, private task-owned paths under the permitted temporary filesystem.
- Non-goals: no product patch, permanent user/account creation, system package installation, validation bypass, broad permission change, delivery, or production claim.
- Security constraints: select the least-privileged supported existing identity; do not run a network-facing service as root merely to satisfy a validator; bind only loopback or private UDS; use mode `0700` task roots; sanitize logs; bound processes/timeouts; verify cleanup. If the harness only works by weakening these controls, record the exact blocker instead.
- Assumptions: the existing pinned NGINX 1.31.5, Envoy 1.39.1, connector modules/services, and ModSecurity 3.0.16 artifacts remain usable until the final temporary-root cleanup.
- Resolved decision: source inspection proves `www-data:www-data` is an existing supported non-root NGINX worker identity. The direct paths and Envoy socket lengths passed preflight without symlink indirection. Actual NGINX ownership transfer then exposed a `blocked_permissions` boundary on the authorized filesystem; Envoy remained executable under the invoking identity.
- Feasibility: Envoy `feasible_now` and executed; NGINX changed from preflight `feasible_now` to `blocked_permissions` after `chown` returned `EINVAL` for all three tested non-root identities.
- Acceptance criteria: each path receives a bounded retry using the supported configuration; every successfully started path receives a real Allow and rule-based Block attempt; applicable P2/P3/P4 and failure/follow-up behavior are either observed or tied to a concrete capability limit; no foreign path or process is modified; all new roots, sockets, ports, and processes are reconciled.
- Plan: inspect source-level harness controls; register and preflight exact short roots; execute NGINX and Envoy independently; stop and inspect each lane; update evidence/findings/matrices; perform the original final cleanup and repository-wide validation.
- Validation: exact commands/exits, binary hashes, process/listener/socket checks, Parent/Framework/MRTS status and Gitlinks, JSON/TSV validation, and the final report-content scan.
- Delivery authorization: unchanged; no commit, push, pull request, merge, Gitlink update, or product remediation.
- Addendum status: `complete`; technical result is partial and fully reconciled.
