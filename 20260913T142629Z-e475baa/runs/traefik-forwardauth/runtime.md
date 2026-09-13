# Runtime

All three attempts returned `protocol_error` in the request-body phase; companion socket was absent. The adapter begins P2 only when body size is positive, while the empty-body finish path does not complete P2. Finding FND-PARENT-1092. Fix the phase sequence and repeat both Allow and Block.
