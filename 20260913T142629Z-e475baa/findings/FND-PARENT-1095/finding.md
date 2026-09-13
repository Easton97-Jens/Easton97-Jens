# FND-PARENT-1095 — archive extraction cannot restore source ownership in this sandbox

- Category `tooling`; repository/ownership: host environment / `host_environment`; priority P2; severity `not_applicable`; confidence `reproduced`; status `validated`; release blocker: no; security-relevant: no.
- Observed: standard NGINX and Traefik archive extraction attempts fail when tar restores UID 502/GID 50 (`Cannot change ownership ... Invalid argument`). Extracting the same archive with `--no-same-owner` succeeds unchanged. Expected: pinned archives can be safely extracted within the authorized run root using a documented, integrity-preserving ownership strategy.
- Impact: source builds in restricted environments can stop before compilation despite a valid archive. The control run argues against archive corruption; no product defect is shown.
- Affected files/symbols: external NGINX and Traefik source archives; local extraction invocation/tooling.
- Preconditions/reproduction: use the pinned archive and default ownership-restoring extraction under the restricted run directory; compare with the same archive and `--no-same-owner`. See `evidence.md` and run command evidence.
- Root cause: sandbox cannot apply the archive's recorded owner IDs; exact extraction callsites to remediate should be identified.
- Proposed remediation: use an extraction mode that does not restore unneeded numeric ownership, while retaining path traversal protections, checksums, and expected source-tree verification.
- Acceptance: NGINX and Traefik archives extract reproducibly under the run root; manifest/checksum and post-extraction tree checks pass; no ownership privilege expansion is attempted.
- Validation/regression: repeat both archive extractions, validate archive checksums and source identity, test traversal/symlink rejection, and run downstream source/config builds. Control: same-archive `--no-same-owner` path succeeds.
- Dependencies/blockers: exact extraction callsites and immutable archive evidence. Related findings: none. Residual risk: affects this constrained environment; production-host behavior is not inferred. History: run `20260913T142629Z-e475baa`.
