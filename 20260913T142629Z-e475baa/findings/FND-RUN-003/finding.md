# FND-RUN-003 — Framework branch protection has no required checks or reviews

- Category `github_governance`; repository/ownership: Framework / `framework`; priority P2; severity `not_applicable`; confidence `confirmed`; status `validated`; release blocker: no; security-relevant: no.
- Observed: read-only ruleset readback for Framework ruleset `19700778` showed zero required status checks and zero required reviews; unresolved review threads are protected. The run reports successful CI jobs at the observed Framework head, but none is required by this ruleset.
- Expected: the policy owner defines required CI checks and independent review requirements appropriate to protected-branch merges, and the ruleset enforces them.
- Impact: merges may proceed without a required CI result or independent approval, weakening the governance assurance even though current observed CI was green.
- Affected scope: Framework GitHub ruleset `19700778`; required-status-check and required-review settings.
- Preconditions/reproduction: read the Framework ruleset configuration; the captured run readback reported 0 required reviews and 0 required status checks.
- Evidence: see `evidence.md`; report `12-ci-delivery-state.md` records ruleset behavior and current CI status.
- Root cause: the ruleset has not configured required checks or a minimum review count; intended policy is not established by this readback.
- Proposed remediation: have the Framework policy owner specify required checks and reviewer requirements, configure only after that decision, then verify the effective ruleset readback.
- Acceptance: approved governance policy is documented; required CI checks and review count match that policy; the effective ruleset readback confirms enforcement without bypass expansion.
- Validation/regression: re-read exact ruleset settings after authorized change; test expected protected-branch merge conditions and confirm required checks/reviews cannot be skipped through ordinary merge flow.
- Dependencies/blockers: current intended review/check policy requires owner confirmation. Related findings: none. Residual risk: current ruleset does not require CI or reviews. History: read-only Framework ruleset observation in run `20260913T142629Z-e475baa`; no remote change made.
