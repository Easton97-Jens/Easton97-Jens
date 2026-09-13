# Security Review: ModSecurity-conector (Parent)

## Scope

Current Parent source, build/test scripts, machine-readable configuration, dependency manifests, and workflows at the fixed revision; Framework is assessed in its own scan.

- Scan mode: repository
- Target kind: git_revision
- Target ID: ModSecurity-conector@e475baabf0787cbc804f176ae998b62156892825
- Revision: e475baabf0787cbc804f176ae998b62156892825
- Inventory strategy: repository
- Included paths: .
- Excluded paths: README\*, docs/\*\*, reports/\*\*, CHANGELOG\*, CONTRIBUTING\*, SECURITY.md, COMPILE_\*, connectors/common/examples/\*\*/\*.md, connectors/\*\*/examples/\*\*/\*.md, modules/ModSecurity-test-Framework/\*\*, .codex/analysis/\*\*, .codex/findings/\*\*, .codex/runs/\*\*
- Runtime or test status: Focused local tests and runtime setup attempts informed source reachability; this artifact records a source-backed standard review, not production runtime certification.
- Artifacts reviewed: C/C++ and Go connector/Common implementation and tests, build, test, lifecycle, runtime, and evidence-producing scripts, machine-readable connector configuration and capability data, dependency/version lock data and GitHub Actions workflows, current run observations and focused source investigations
- Scan context: Read-only analysis of the Parent revision. Do not modify code, tests, dependencies, workflows, capabilities, or Git state. Do not treat repository documentation, prior reports, findings, issue text, commit messages, or historical chats as technical evidence. Report only source-supported security issues; unresolved paths remain follow-up hypotheses.

Limitations and exclusions:
- Documentation, previous analysis/report artifacts, and nested Framework/MRTS source are excluded from this Parent scan.
- Two dataflow questions remain unresolved and prevent complete coverage.
- No production deployment configuration or live production traffic was in scope.
- Excluded README\*: Repository documentation was explicitly excluded as technical evidence.
- Excluded docs/\*\*: Repository documentation was explicitly excluded as technical evidence.
- Excluded reports/\*\*: Generated and historical reports were excluded as technical evidence.
- Excluded CHANGELOG\*: Historical release narrative was excluded as technical evidence.
- Excluded CONTRIBUTING\*: Contributor documentation was excluded as technical evidence.
- Excluded SECURITY.md: Repository policy text was not used as technical evidence for implementation behavior.
- Excluded COMPILE_\*: Repository build documentation was excluded as technical evidence.
- Excluded connectors/common/examples/\*\*/\*.md: Markdown under Common examples was explicitly excluded.
- Excluded connectors/\*\*/examples/\*\*/\*.md: Markdown under connector examples was explicitly excluded.
- Excluded modules/ModSecurity-test-Framework/\*\*: Framework is a separate security scope and is assessed in its own scan.
- Excluded .codex/analysis/\*\*: Prior and current generated analysis artifacts were excluded as technical evidence.
- Excluded .codex/findings/\*\*: Existing findings were excluded as technical evidence.
- Excluded .codex/runs/\*\*: Prior retained run evidence was excluded as technical evidence.
- Excluded modules/ModSecurity-test-Framework/tools/MRTS/\*\*: MRTS is an independently owned read-only external dependency, outside Parent scan scope.

### Scan Summary

| Field | Value |
| --- | --- |
| Scan outcome | completed |
| Reportable findings | 0 |
| Severity mix | none |
| Confidence mix | none |
| Coverage | partial |
| Validation mode | prompt-only standard security scan; offline source review with selected repository-native checks |

Canonical artifacts: `scan-manifest.json`, `findings.json`, and `coverage.json`. This report is a deterministic projection of those files.

## Threat Model

An external HTTP client can supply request targets, headers, and bodies to a host server and connector. The connector and Common runtime translate these into ModSecurity transactions and enforcement actions; local services, build inputs, CI automation, and generated evidence add separate trust boundaries.

### Assets

- Integrity of HTTP response headers and bodies
- Correct allow, deny, redirect, and error behavior for inspected requests
- Isolation and integrity of ModSecurity transactions and rules
- Confidentiality of credentials, private request data, and logs
- Integrity of build artifacts, runtime components, and CI evidence

### Trust Boundaries

- Untrusted client request to host-server parser and connector hooks
- Host-native connector to shared Common SDK/runtime and libmodsecurity
- Connector process to local HTTP, gRPC, or Unix-domain-socket companion services
- Repository-controlled build scripts to pinned external source archives and dependencies
- GitHub workflow permissions, third-party actions, caches, artifacts, and deployment jobs

### Attacker Capabilities

- Send malformed or adversarial HTTP request targets, headers, and bodies to an exposed server
- Trigger supported connector lifecycle, timeout, cancellation, and parser edge cases through requests
- Influence ModSecurity decisions only where the deployment intentionally permits untrusted rules or configuration; this assumption is not made by default
- Attempt to exploit misconfiguration or compromise in a locally reachable companion service when deployment isolation permits it

### Security Objectives

- Keep client-controlled data from becoming unsafe host response headers or bypassing URI-based policy
- Preserve transaction isolation and fail-closed behavior across errors, cancellation, reload, and restart
- Bound memory, CPU, body buffering, and protocol state under hostile traffic
- Keep credentials and sensitive request data out of unauthorized interfaces, logs, and evidence
- Maintain provenance and least privilege for dependencies, CI workflows, and runtime artifacts

### Assumptions

- Only current source and configuration at the specified revision are assessed; deployment-specific isolation is unknown.
- A source pattern becomes a finding only when attacker control, reachability, violated control, and security impact are supported.
- Unresolved Apache redirect and Envoy ext_authz URI questions remain follow-up hypotheses, not validated vulnerabilities.

## Findings

### No findings

No reportable findings survived the canonical discovery, validation, and reportability gates.

## Reviewed Surfaces

| Surface | Risk Area | Outcome | Notes |
| --- | --- | --- | --- |
| HTTP request parsing, URI/header/body normalization, and limits | Untrusted protocol input and denial of service | No issue found | Common SDK contracts, parser-facing boundaries, explicit-length body handling, and configured limits were reviewed. No validated vulnerability was established from the examined paths. |
| Common SDK/runtime transaction lifecycle and host-data ownership | Request isolation, memory ownership, cancellation, and cleanup | No issue found | Source mapping and focused helper, SDK, security, memory-safety, flow, timeout, and adapter contract suites informed the review. |
| Apache, NGINX, HAProxy, and lighttpd native connector boundaries | Host response actions and connector-specific trust boundaries | Needs follow-up | No validated vulnerability was established. Apache copies an intervention redirect URL into Location; whether untrusted request data can reach that URL and whether Apache serialization blocks CR/LF injection needs a focused source-to-wire trace. Source anchors: connectors/apache/src/mod_security3.c:393-450 and the parallel NGINX redirect handling. |
| Envoy ext_authz callback URI and protected-request URI equivalence | Authorization decision bound to the correct request target | Needs follow-up | The smoke configuration sets path_prefix /auth for the authorization service. The reviewed evidence does not establish whether Common evaluates that callback URI or receives the protected request URI through another trusted field. Validate the effective path using the pinned Envoy profile and a URI-specific rule before classifying impact. Source anchor: connectors/envoy/config/envoy-ext-authz-smoke.yaml.in:50. |
| Envoy ext_proc, Traefik forwardAuth/native, and HAProxy SPOE companion paths | Companion services, IPC, response-phase observation, and fail behavior | No issue found | Source mapping covered the distinct adapter and companion-service paths. No additional source-validated vulnerability was identified in the available review evidence. |
| Unix sockets, local service access, subprocesses, and lifecycle cleanup | Local trust boundaries and resource cleanup | No issue found | Local IPC and lifecycle controls were reviewed at source level; production deployment isolation remains unknown. |
| Build scripts, pinned dependencies, supply chain, and GitHub Actions permissions | Build-time code execution and CI credential/permission exposure | No issue found | Pinned identities, workflow permissions, action references, and selected workflow checks were reviewed. This disposition does not claim upstream source safety or cover excluded documentation. |

## Open Questions And Follow Up

- Can a client-controlled request field influence intervention.url in the Apache adapter, and does the exact Apache host version reject CR/LF before emitting Location?
  - Follow-up prompt: Trace the ModSecurity redirect value from rule input through the connector and validate client-visible header serialization in the pinned Apache runtime.
- Does Envoy ext_authz submit the protected request URI to the authorization service despite the configured /auth path prefix, and which URI does the Common runtime evaluate?
  - Follow-up prompt: Run a source-backed or pinned-runtime URI-specific rule case and correlate the original route URI with the authorization-service request URI.
- The intervention URL reaches Apache's Location assignment, but current evidence does not prove attacker control from request input or establish the final wire-level header behavior. Trace the value origin and test the exact pinned Apache serialization path.
  - Follow-up prompt: Review deferred unit apache-redirect-crlf-propagation and close its stated proof gap. Paths: connectors/apache/src/mod_security3.c, connectors/nginx/src. Surfaces: native-connectors.
- The configured /auth callback prefix is not yet tied to the URI evaluated by Common. Observe the effective authorization-service request and enforce a path-specific rule to establish whether policy applies to the protected request target.
  - Follow-up prompt: Review deferred unit envoy-ext-authz-path-prefix-equivalence and close its stated proof gap. Paths: connectors/envoy/config/envoy-ext-authz-smoke.yaml.in, connectors/envoy. Surfaces: envoy-ext-authz-uri-identity.
