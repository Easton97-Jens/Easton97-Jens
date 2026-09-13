# Start

The original long-root attempt was blocked before service startup by its 147–149-byte UDS path. Both direct short-root attempts started Envoy, ext_authz service, upstream, and response-observer successfully. The native-rule run and supplemental-rule run each reported `processes_stopped=yes`; the final process/listener/socket inspection was clean. The supplemental response-rule input was private to `e-e475-b` and mode `0600`.
