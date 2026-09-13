# Cleanup

The initial long-socket attempt started no host process. Both short-root runs completed teardown and reported `processes_stopped=yes`; the final inspection found no Envoy, ext_authz service, upstream, or observer processes, listeners, sockets, or PID files under either direct root. Both short roots and the main registered external runtime tree were removed after durable evidence consolidation at `2026-09-13T17:25:51Z`; `test ! -e` passed for both roots. Raw bytes are unavailable. The final global check found no relevant connector process, run-assigned TCP port, or UDS.
