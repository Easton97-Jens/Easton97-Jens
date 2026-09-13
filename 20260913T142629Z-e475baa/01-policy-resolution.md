# Policy resolution

## Active chain

The execution chain was loaded in this order:

1. system/platform/filesystem constraints and current user prompt;
2. mandatory `goal-driven-execution` and canonical RTK policy/reference;
3. Parent `AGENTS.md`, `.codex/README.md`, context index, structure/inheritance manifests, and task-relevant Parent policies;
4. Framework `AGENTS.md` (no `AGENTS.override.md` exists), Framework README/index/manifests, and all task-relevant Framework-local addenda;
5. Framework MRTS-boundary policy;
6. MRTS `AGENTS.md` (no `AGENTS.override.md` exists), MRTS README/index/manifests, and task-relevant read-only/security/evidence/cleanup addenda;
7. standard `codex-security:security-scan` skill and its scan-prologue, preflight, core-scan, threat-model, and finding-detail references.

The Parent and child inheritance manifests were read completely in bounded chunks. Router records were treated as instruction routing only.

## Binding resolutions

- Current explicit user scope controls the requested outcome and narrower write boundary.
- Permanent writes are confined to this run directory. Temporary task-owned execution data may use only the registered external runtime root after preflight.
- The otherwise canonical finding/backlog/roadmap update obligation cannot expand the explicit user write boundary. Run-local findings will be produced; canonical ingestion remains outside this task.
- The user’s explicit order and strict documentation exclusion override lower-level recommendations to consult product README/docs for orientation.
- Product/source/test/workflow/capability/generated-report files are read-only.
- Framework and MRTS original checkouts are read-only. MRTS remote contact and all MRTS writes remain prohibited.
- No delivery authority exists. Standing delivery policies are disabled by the current `analysis_only`, no-commit/no-push/no-PR/no-merge instructions.
- RTK is mandatory for every shell command. The observed binary is `/root/.local/bin/rtk`, version `0.49.0`.

## Documentation exclusion

Excluded as technical evidence:

- `README*`, `docs/`, `reports/`, `CHANGELOG*`, `CONTRIBUTING*`, `SECURITY.md`, `COMPILE_*`;
- Markdown under `connectors/`, `common/`, and `examples/`;
- existing Change Records, audits, security/runtime/evidence reports, `.codex` analyses, issue/PR descriptions, commit messages, and historical chat/test summaries.

Active `AGENTS*` and `.codex/context` control files were opened only to direct execution. Their technical statements will not support architecture, capability, build, runtime, or quality conclusions. Those conclusions require independent current source/configuration/test/execution evidence.

## Security workflow

The root security trigger applies. A standard repository scan is selected because the request is a broad single-pass current-state audit, not an explicitly requested exhaustive multi-pass Deep scan. Parent and Framework are separate scan/evidence scopes; MRTS is inspected only as a read-only dependency. Security candidates require source-backed reachability, a broken control, impact, counterevidence, and main-agent validation before reportable status.

## RTK checks

- Pre-change canonical reference read: `passed`.
- `rtk --version`: `passed` (`0.49.0`).
- `which rtk` through RTK: `passed` (`/root/.local/bin/rtk`).
- `rtk gain`: `passed`; its missing optional shell hook is not a command-proxy blocker.
- Every subsequent shell command is planned with an `rtk` prefix; validation uses the same proxy.

## Policy limitations

The Framework and MRTS policies contain point-in-time technical statements and product-document routes. Because the user explicitly excludes policy text and repository documentation as technical state evidence, those statements are not adopted; all such facts must be re-established from current technical sources and commands.
