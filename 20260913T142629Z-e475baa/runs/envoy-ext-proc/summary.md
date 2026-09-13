# Envoy ext_proc runtime summary

Envoy/Go-CGo build, tests and configuration passed. Three corrected runtime runs demonstrated Allow/stream 200, P1/P2/P3 403, body limit 413 without upstream, P3 redirect 302, P4 safe/log-only 200, cancellation followed by a successful request, and process cleanup. Initial P1 miss came from an unsuitable CRS fixture; corrected rules passed.

The registered external evidence root was removed after durable evidence consolidation at `2026-09-13T17:25:51Z`; raw bytes are unavailable. Final global cleanup found no relevant connector process, run-assigned TCP port, or UDS.
