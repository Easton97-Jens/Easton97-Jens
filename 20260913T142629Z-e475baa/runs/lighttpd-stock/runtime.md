# Runtime

Source inspection showed `stock_sidecar.c` does not populate `request.client.address` and `request.server.address`; Common rejects transaction begin. Allow probe returned 502. Finding FND-PARENT-1091. Backend restart/recovery was not reached.
