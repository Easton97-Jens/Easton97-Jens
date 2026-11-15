# Deep-Security Investigation — Final Report (EN summary)

**Date:** 2026-11-15 · **Scope:** Parent `master` @ `fc45442e` · **Method:** 6 own + 3 delegated discovery passes, static only; no runtime (see limitations).
**Status:** partially complete; no exhaustive-coverage claim; no silent downgrade.

## Headline

- No reproducible, validated exploit and no high-severity finding in the Parent connector scope.
- Five low-severity reportable candidates: CAND-001 (`%u` with `int rule_id`, HAProxy SPOP event JSON), CAND-024 (MSC2 composite UDS without SO_PEERCRED — sibling inconsistency vs response-observer UDS; bounded self-DoS by same-UID process), CAND-025 (composite UDS cleanup without deadline holds admission slot; Envoy processor has fatal channel, Traefik UDS does not), CAND-026 (ForwardAuth `Location` sink without CRLF validation; Go rewrites CR/LF so not independently exploitable), CAND-012/013/014 (upstream PR #377 B1–B3). All statically confirmed, runtime repro deferred; fix proposals in [08-fixes.md](08-fixes.md), unapplied per repo policy (no reachability proof; `$codex-security:fix-finding` unavailable).
- 11 candidates suppressed with counter-evidence; 1 not_applicable (apt pinning observation); 6 deferred with explicit proof gaps (runtime/sanitizers/fuzz/H2/CRS/smuggling).
- Confirmed strengths: MRC1 framing bounds; UDS hardening (SO_PEERCRED, 0700 parent, realpath, no unlink races); event sink (O_NOFOLLOW/0600/ownership); JSON escape/sanitize/redaction; dos guard; fail-closed bridges (Apache/NGINX/HAProxy/Traefik); EOS/subrequest/replace guards; CI supply chain fully SHA-pinned, https-only, no attacker-controlled caches; Python CI free of injection/traversal/deserialization/fail-open.
- Upstream PR owasp-modsecurity/ModSecurity-nginx#377 (Phase 4): correctly implements the Parent model; six improvement points B1–B6 (pre-commit event-log error → 500 instead of 403 + audit loss; `phase4_body_limit` policy divergence; one late event per request; redundant `intervention` field; H2 prompt reset needs host rebuild; no common-runtime layer). See [pr377-phase4-review.md](pr377-phase4-review.md).

## Coverage limits (material)

No build/runtime, no sanitizers/fuzzing, no differential-parser test, no smuggling test, no H2/H3/CRS/soak/race evidence; Framework/MRTS/hosts out of scope; Go pass pending. Full list: [11-limitations.md](11-limitations.md).

## Delivery

No repo change outside `.codex/Analyse/claude/`; artifacts in `/var/tmp/codex/ModSecurity-conector/claude-security-review-20261115/`; no secrets printed; no policy/gate weakened.
