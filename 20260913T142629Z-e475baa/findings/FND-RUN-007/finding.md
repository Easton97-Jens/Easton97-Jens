# FND-RUN-007 — SonarQube has no overall coverage measures for either project

- Category `evidence_gap`; repository/ownership: Parent and Framework / `sonarqube_configuration`; priority P2; severity `not_applicable`; confidence `reproduced`; status `validated`; release blocker: no; security-relevant: no.
- Observed: exact-revision SonarQube measure readbacks contained no overall coverage, line-coverage, or branch-coverage values for either Parent (`e475baabf0787cbc804f176ae998b62156892825`) or Framework (`d4f7b69dc264852eac74e1439c0887fcb9fbe372`), although both quality gates were `OK`.
- Expected: relevant test/coverage reports are imported into each correctly scoped Sonar project and the resulting measures are traceable to those reports.
- Impact: aggregate test coverage is not measurable from these analyses; missing measures cannot support a zero-coverage or adequate-coverage claim. Parent analysis also includes the nested Framework tree, so project scopes overlap.
- Affected scope: SonarQube project analysis/coverage import for Parent and Framework.
- Preconditions/reproduction: query measures for both exact analyzed revisions; coverage, line coverage, and branch coverage fields are absent.
- Evidence: see `evidence.md`; reports `13-sonarqube-quality-state.md`, `18-code-quality-and-debt.md`, and `22-test-and-command-evidence.md` record the exact revisions and missing measures.
- Root cause: no coverage measures were present in the current project analyses; whether reports were not generated, not imported, or excluded by analysis scope is not established.
- Proposed remediation: define disjoint or explicitly overlapping project scopes, configure relevant coverage report generation/import, and verify the imported measures against source reports.
- Acceptance: both projects expose current numeric overall/line/branch measures or an explicitly scoped justified non-applicability; imported values match retained coverage reports and project boundaries are documented.
- Validation/regression: rerun the analysis on exact revisions with coverage reports; inspect measures and report paths; verify Parent/Framework overlap is understood and no missing metric is interpreted as zero.
- Dependencies/blockers: determine report generation/import pipeline and project-scope policy. Related findings: FND-RUN-006 SCA entitlement gap is separate. Residual risk: coverage remains unmeasured. History: read-only Sonar measure readback in run `20260913T142629Z-e475baa`.
