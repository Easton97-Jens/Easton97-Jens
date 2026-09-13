# Runtime

Three runs passed: Allow/stream 200; P1/P2/P3 403; body limit 413 with zero upstream forwards; P3 redirect 302; P4 safe/log-only 200. Cancellation was observed and a follow-up request passed. The first P1 probe used an unsuitable CRS fixture and is superseded by the corrected successful runs.
