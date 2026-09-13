# HAProxy HTX runtime summary

HAProxy 3.2.23 HTX overlay against ModSecurity 3.0.16 built and ran three times; each build/smoke returned exit 0. Each run allowed 200, blocked 403, exercised P1 as 403/429, P2/P3 as 403, and P4 log-only as 200. Response payload was not recorded; all processes stopped. No follow-up-after-error or live response-correlation test was run. Production readiness was not demonstrated.

The registered external evidence root was removed after durable evidence consolidation at `2026-09-13T17:25:51Z`; raw bytes are unavailable. Final global cleanup found no relevant connector process, run-assigned TCP port, or UDS.
