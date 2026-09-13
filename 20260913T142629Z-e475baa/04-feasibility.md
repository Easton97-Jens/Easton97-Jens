# Feasibility and execution gate

## Decision

`feasible_now`

The requested analysis now has a safe, authorized execution path and the focused NGINX/Envoy retry prerequisites have been resolved. Connector-specific actions remain subject to bounded per-stage re-evaluation.

## Preflight evidence

| Area | Evidence | Result |
| --- | --- | --- |
| Repository ownership | Parent, Framework, and MRTS roots, HEADs, branches, Gitlinks, and clean short status observed separately | `feasible_now` for read-only inspection |
| Durable output | unique run path collision check passed; exact authorized run directory created | `feasible_now` |
| External storage capacity | storage preflight estimated 40 GiB; projected peak 44.104 GiB and 152.455 GiB free afterward | `feasible_now` with temporary-exceed record |
| External storage privacy | configured shared root is mode `0711`; `storage-budget create-run` rejected it | `feasible_after_local_setup` |
| Private runtime root | exact manifest-registered child created as a regular directory owned by root, mode `0700`, and not a symlink | `feasible_now` after local setup |
| CPU/memory | 16 logical CPUs; 46 GiB RAM, approximately 42 GiB available; 9 GiB swap unused at preflight | `feasible_now` for bounded sequential builds/runs |
| Process limits | 524,288 file descriptors and high process limit; core dumps disabled | `feasible_now`, subject to per-run caps |
| Security-scan capability | standard `security_scan` preflight returned `ready`; delegated workers passed | `feasible_now` |
| Multi-agent detail | helper could not identify exact runtime mode/usable-six-slot fact | warning only; configured capacity is not claimed as running workers |
| Network | current CI/Sonar and official-source reads are in user scope; no remote mutation | `feasible_now` for bounded read-only access |
| Git/delivery | no Git-write or delivery authority | `out_of_scope` for branch/commit/push/PR/merge/Gitlink actions |
| Product remediation | explicitly forbidden | `out_of_scope` |

## Work-item gate

| Work item | Owner | Initial status | Required setup / re-evaluation trigger |
| --- | --- | --- | --- |
| Repository/source/static analysis | Parent/Framework; MRTS read-only | `feasible_now` | preserve documentation exclusion and original checkout state |
| Parent security scan | Parent | `feasible_now` | Daybreak advisory when available, then source-backed scan |
| Framework security scan | Framework | `feasible_now` | separate Framework coverage/result; MRTS stays external read-only |
| MRTS static dependency review | MRTS external read-only | `feasible_now` | no remote contact and no application execution in original checkout |
| Common build/tests | Parent | `feasible_after_local_setup` | inspect real targets and force external outputs/caches |
| Framework tests | Framework | `feasible_after_local_setup` | select actual interpreter/requirements without changing Framework/MRTS |
| Apache runtime | Parent plus task-local host/dependencies | `feasible_after_local_setup` | resolve APXS/host/libmodsecurity and external runtime configuration |
| NGINX runtime | Parent plus task-local host/dependencies | `blocked_permissions` after execution preflight | pinned build and short path resolved; ownership transfer to `www-data`, `daemon`, and `nobody` returned `EINVAL` before config parsing |
| HAProxy HTX runtime | Parent plus task-local host source | `feasible_after_local_setup` | resolve exact overlay/patch/source and build capacity |
| HAProxy SPOE/SPOP runtime | Parent plus task-local agent/host | `feasible_after_local_setup` | resolve agent and host dependencies separately |
| Envoy `ext_authz` runtime | Parent plus task-local Envoy/service | `feasible_now` | pinned binaries already exist; two direct private short roots produce 77/79-byte socket paths, below the 108-byte limit |
| Envoy `ext_proc` runtime | Parent plus task-local Envoy/Go/CGO | `feasible_after_local_setup` | resolve Go modules, protobuf/gRPC, libmodsecurity, and Envoy |
| Traefik `forwardAuth` runtime | Parent plus task-local Traefik/service | `feasible_after_local_setup` | resolve exact Traefik/service path |
| Traefik native runtime | Parent plus task-local Traefik/UDS engine | `feasible_after_local_setup` | private short UDS path, plugin staging, matching versions |
| lighttpd stock runtime | Parent plus task-local host | `feasible_after_local_setup` | resolve host/module build and external configuration |
| lighttpd patched runtime | Parent plus task-local source/patch | `feasible_after_local_setup` | resolve exact source, patch hash, ABI identity, external source copy |
| Remote CI/Sonar readback | GitHub/SonarQube Cloud | `feasible_after_local_setup` | validate authentication and current project/check identity |
| Missing tool/source acquisition | external tool/upstream | `feasible_after_local_setup` only when immutable version, official source, checksum/license, size, and task-local containment are proven; otherwise exact blocker | re-evaluate individually before network/write |

## Safety constraints

- Original Parent product paths, Framework, and MRTS are read-only.
- Host runs are sequential by default and restricted to loopback/private UDS, bounded timeouts, controlled process groups, selected ports, bounded logs, and post-run cleanup checks.
- No system package, global Python/Go cache, user-site package, or unverified binary may be installed.
- A missing prerequisite triggers the attempt ladder; it receives a concrete execution boundary and is not automatically a product defect.
- A failed build or runtime attempt is diagnosed to a root-cause class and does not terminate independent connector checks.

## Re-evaluation model

Before each substantial build, download, service start, scanner, or connector runtime, record:

1. exact source/version/provenance;
2. external write roots and remaining capacity;
3. actual tools/dependencies and permission state;
4. ports/sockets/process ownership and timeout;
5. legitimate control and negative test;
6. expected evidence and cleanup disposition;
7. updated item status.

Only `feasible_now` or `feasible_after_local_setup` permits that item to proceed. All other statuses remain visible and independent work continues.

## Focused NGINX/Envoy retry re-evaluation

| Check | Evidence | Decision |
| --- | --- | --- |
| NGINX worker identity | Harness exposes `NGINX_WORKER_USER`/`NGINX_WORKER_GROUP`; host account `www-data:www-data` resolves to non-root UID/GID 33 | `feasible_now` |
| NGINX privilege model | Harness requires a root controller and switches the worker through `runuser`; the selected worker is unprivileged and the listener is loopback-only | `feasible_now` |
| NGINX runtime root | `/var/tmp/codex/ModSecurity-conector/n-e475` is direct, root-owned, mode `0700`, and inside the authorized temporary storage boundary | `feasible_now` |
| Envoy runtime roots | `/var/tmp/codex/ModSecurity-conector/e-e475-a` and `e-e475-b` are direct, root-owned, mode `0700`, and independently disposable | `feasible_now` |
| Envoy Unix sockets | derived first-run paths are 77 and 79 bytes; both are below the 108-byte platform guard | `feasible_now` |
| Initial top-level alternatives | `/var/tmp/n-e475` and `/var/tmp/e-e475-{a,b}` were absent, but sandbox creation was rejected read-only before any object existed | `blocked_permissions` for those exact alternatives only; replaced by authorized short paths |
| NGINX worker-path ownership | `prepare_nginx_worker_paths` and two disposable controls returned `EINVAL` for `www-data`, `daemon`, and `nobody`; UID 0 was not used as worker | `blocked_permissions` for NGINX config/start/runtime in this environment |
| Envoy focused execution | native config/start/Allow/Block ran twice; supplemental unchanged-runner P3/P4-safe profile ran once; residual fixture/URI/body gaps are evidence limits rather than setup blockers | `feasible_now`; executed with partial technical result |
| Final cleanup | all four created registered roots were removed after durable evidence capture; the three rejected top-level alternatives never existed | `feasible_now`; completed and absence verified |
