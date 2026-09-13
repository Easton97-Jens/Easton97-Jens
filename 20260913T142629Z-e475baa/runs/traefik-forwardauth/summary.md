# Traefik forwardAuth runtime summary

Traefik 3.7.13 build and configuration passed. Three live smoke attempts each returned 500 on the Allow probe with `protocol_error` in the request-body phase; the companion UDS was absent and the block case was not reached. Source tracing indicates an empty-GET P2 sequencing defect. Finding FND-PARENT-1092.

The registered external evidence root was removed after durable evidence consolidation at `2026-09-13T17:25:51Z`; raw bytes are unavailable. Final global cleanup found no relevant connector process, run-assigned TCP port, or UDS.
