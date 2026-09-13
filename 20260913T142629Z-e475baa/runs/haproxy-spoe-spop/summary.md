# HAProxy SPOE/SPOP runtime summary

The capability sweep recorded 54 observations: 51 passed and three response/P3 cases were rejected at start because `response-companion=none` has no integrated shared-transaction bridge. SPOP malformed NOTIFY/ACK, disconnect and metadata-cleanup selftests passed; binding selftest passed. No live response correlation or follow-up-after-error test was performed. This is a capability boundary separate from HTX results.

The registered external evidence root was removed after durable evidence consolidation at `2026-09-13T17:25:51Z`; raw bytes are unavailable. Final global cleanup found no relevant connector process, run-assigned TCP port, or UDS.
