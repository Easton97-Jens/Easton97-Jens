# Apache native runtime summary

Apache 2.4.68/ModSecurity 3.0.16 module build, configuration and startup passed; three minimal Allow 200/Deny 403 smokes passed. In the full phase suite, a marker-block case returned 413 rather than 403 with `AP_FILTER_ERROR` and mod_proxy body-prefetch failure. A P4 case was stopped before execution by output-root containment. Recovery of the failing filter path remains unverified. Finding FND-PARENT-1098.

The registered external evidence root was removed after durable evidence consolidation at `2026-09-13T17:25:51Z`; raw bytes are unavailable. Final global cleanup found no relevant connector process, run-assigned TCP port, or UDS.
