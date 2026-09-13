# lighttpd patched runtime summary

Patched Core/module build, ABI and config checks passed. Baseline returned 200/403; three CRS runs with explicit Engine-On overlay returned Allow 200, Block 403 and Bypass 403. Two resource runs took 3.179/3.231 seconds with peak RSS 96,688/96,560 KiB. Restart/reload remains untested.

The registered external evidence root was removed after durable evidence consolidation at `2026-09-13T17:25:51Z`; raw bytes are unavailable. Final global cleanup found no relevant connector process, run-assigned TCP port, or UDS.
