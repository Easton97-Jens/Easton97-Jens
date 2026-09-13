# lighttpd stock runtime summary

Lighttpd 1.4.85 and sidecar built. Sidecar contract tests had 14 failures among 33, mostly 502; the first real Allow probe also returned 502. Source confirms the stock path omits client/server address metadata required by Common transaction begin. Finding FND-PARENT-1091.

The registered external evidence root was removed after durable evidence consolidation at `2026-09-13T17:25:51Z`; raw bytes are unavailable. Final global cleanup found no relevant connector process, run-assigned TCP port, or UDS.
