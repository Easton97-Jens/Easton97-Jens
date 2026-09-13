# FND-RUN-004 — Framework has four stale prunable worktree registrations

- Category `tooling`; repository/ownership: Framework / `framework`; priority P2; severity `not_applicable`; confidence `reproduced`; status `validated`; release blocker: no; security-relevant: no.
- Observed: read-only `git worktree list --porcelain` reports four external Framework worktree registrations as `prunable`; their registered working directories are absent. The current list names `detectiononly-apache-haproxy-20260826`, `framework-defensive-security-audit-pr`, `merge-pr360-pr115-master`, and `pr344-runtime-input` under the external Framework worktree root.
- Expected: registered worktree metadata corresponds to reachable worktree directories, or an owner-reviewed cleanup removes only verified stale registrations.
- Impact: stale entries complicate repository status and future worktree lifecycle operations; no source-tree corruption or product runtime impact is demonstrated.
- Affected scope: Framework Git worktree metadata and the four external registrations.
- Preconditions/reproduction: run `git worktree list --porcelain` in the Framework checkout; current readback marks all four entries `prunable`.
- Evidence: see `evidence.md`; `03-git-and-submodule-state.md` contains the run's read-only boundary summary.
- Root cause: registrations remain after their external working directories disappeared; the responsible owner and whether commits/work were transferred are not established.
- Proposed remediation: identify the owner and verify branch/commit reachability and any needed work before a separately authorized worktree-prune operation.
- Acceptance: each registration is either shown to have a valid recoverable worktree or removed only after owner confirmation and reachability review; final worktree list has no unexplained prunable registrations.
- Validation/regression: verify exact paths, branch/commit reachability, and clean status before cleanup; after authorized cleanup rerun `git worktree list --porcelain` and verify unrelated registrations are unchanged.
- Dependencies/blockers: owner mapping and reachability review. Related findings: none. Residual risk: stale metadata remains; no cleanup was performed. History: read-only observation in run `20260913T142629Z-e475baa`.
