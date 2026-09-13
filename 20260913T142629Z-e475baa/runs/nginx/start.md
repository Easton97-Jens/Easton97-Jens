# Start

Neither attempt reached host startup. The initial attempt stopped at path validation; the short-root/`www-data` retry stopped before config parsing when chown returned `EINVAL`. No NGINX, broker, worker, listener, or socket started. Port 18081 was free after the retry, and the runtime lock was released.
