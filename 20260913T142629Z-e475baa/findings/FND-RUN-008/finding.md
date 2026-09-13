# FND-RUN-008 — Open SonarQube maintainability issues need owner triage

- Category `maintainability`; repository/ownership: Parent and Framework / `cross_repository`; priority P3; severity `not_applicable`; confidence `reproduced`; status `triaged`; release blocker: no; security-relevant: no.
- Observed: the current authenticated Sonar issue readback reported two open Parent-scope issues and one open Framework-scope issue: Parent HAProxy C rule `c:S924` (MAJOR, line 5817) and Framework Python rule `python:S1192` (CRITICAL maintainability label, line 112). Parent also reports the nested Framework S1192, so that same issue appears in both project scopes and is not two distinct source defects.
- Expected: each unique open maintainability issue has a code owner, source-context review, and explicit fix/defer/accepted disposition through the normal workflow.
- Impact: unresolved maintainability findings remain in both project views; severity labels alone do not establish a security vulnerability or exploitability. Scope overlap makes counts non-additive.
- Affected scope: SonarQube issues in Parent HAProxy source and Framework Python source; exact source file and issue key were not retained in this summary.
- Preconditions/reproduction: query OPEN/CONFIRMED issues for both resolved Sonar project keys through the approved wrapper; the run readback returned Parent two and Framework one.
- Evidence: see `evidence.md`; `13-sonarqube-quality-state.md`, `18-code-quality-and-debt.md`, and `22-test-and-command-evidence.md` contain the current readback summary.
- Root cause: issue-specific source context, rule rationale, and owner disposition were not evaluated in this repository-state analysis.
- Proposed remediation: identify exact issue records and source locations, have the relevant owners assess rule applicability and maintainability impact, then fix or document a normal accepted/deferred disposition.
- Acceptance: every unique issue has an owner decision recorded; any fix is verified in Sonar readback, or deferral/risk disposition is explicit; Parent/Framework overlap is deduplicated by issue identity.
- Validation/regression: rerun OPEN/CONFIRMED issue queries for exact project revisions; confirm each unique issue's status and source location; ensure no Sonar severity label is presented as a validated security finding without separate evidence.
- Dependencies/blockers: exact issue keys/files and code owners must be resolved from current Sonar issue details. Related findings: FND-RUN-007 coverage metrics gap. Residual risk: these maintainability issues remain open and untriaged at source level. History: read-only Sonar issue readback in run `20260913T142629Z-e475baa`.
