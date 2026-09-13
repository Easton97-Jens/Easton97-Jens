# FND-RUN-006 — SonarQube SCA entitlement prevents current dependency-risk assessment

- Category `external_dependency`; repository/ownership: SonarQube Cloud / `sonarqube_configuration`; priority P2; severity `not_applicable`; confidence `reproduced`; status `blocked`; release blocker: no; security-relevant: yes (assessment coverage only).
- Observed: authenticated SCA/dependency-risk queries against temporary exact-source copies for both Parent and Framework were unavailable because the current SonarQube connection/plan did not provide the required entitlement. The recorded result is `blocked_external_dependency`, exit 1.
- Expected: a current authorized SCA report or approved independent SBOM/advisory assessment identifies affected components, versions, and dependency paths for both project scopes.
- Impact: current dependency risks remain unassessed by this SCA path. This is not evidence that either project has no vulnerable dependencies and does not establish a vulnerable package.
- Affected scope: SonarQube Cloud SCA entitlement for Parent and Framework project scopes.
- Preconditions/reproduction: use the required authenticated wrapper to invoke dependency-risk/SCA analysis on task-owned exact-revision source copies; the run result was blocked by entitlement for both scopes.
- Evidence: see `evidence.md`; run report `13-sonarqube-quality-state.md` and command evidence `22-test-and-command-evidence.md` record the limitation.
- Root cause: current account/plan entitlement does not expose the SCA capability for these project queries.
- Proposed remediation: obtain authorized entitlement or use an approved independent scanner and retain a version/path-resolved SBOM plus current advisory assessment.
- Acceptance: both Parent and Framework exact revisions have a current SCA report or approved equivalent with component/version/path mapping and documented unresolved advisories; no absence-of-risk claim is based on the prior blocked query.
- Validation/regression: rerun through `/usr/local/bin/sonar-with-env` after entitlement changes, or validate approved independent scanner output against exact revisions and SBOM; confirm results are not empty due to access failure.
- Dependencies/blockers: SCA entitlement or approval for an alternative scanner. Related findings: FND-RUN-007 coverage-measure gap (separate issue). Residual risk: dependency exposure is currently unknown. History: run `20260913T142629Z-e475baa`; no plan or project settings changed.
