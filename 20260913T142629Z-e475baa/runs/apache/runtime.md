# Runtime

Three minimal runs returned Allow 200 and Deny 403. The full marker-block request returned 413 instead of expected 403; Apache logged `AP_FILTER_ERROR` and mod_proxy body-prefetch failure. P4 execution was stopped by output-root containment before the case ran. FND-PARENT-1098 tracks the defect and the separate containment gap.
