# Repository maintenance checks

## Nginx/OpenResty patch check

This repository contains a GitHub Actions workflow at `.github/workflows/check-nginx-patches.yml` that validates the Nginx/OpenResty patch list.

The check runs on demand, weekly, on pull requests, and on pushes that touch the patch configuration, patch files, dependency metadata, workflow, or checker script.

The checker script is `scripts/check-nginx-patches.py`. By default it:

- reads `deps/nginx-patches.conf` and falls back to `.deps/nginx-patches.conf` when needed;
- distinguishes active entries from commented optional/disabled entries;
- detects CVE IDs from nearby comments, patch names, and local patch contents;
- detects the pinned NGINX dependency from `deps.lock`, or `deps.conf` when no lock file exists;
- derives `NGINX_VERSION` from `src/core/nginx.h` in a local nginx checkout, or from the pinned upstream nginx ref/commit;
- verifies active patches locally first, then against OpenResty's upstream patch directory when no local patch file is present;
- reports missing, duplicated, optional, disabled, unknown, and categorized patch entries;
- writes a Markdown report to `patch-report.md` without rewriting `deps/nginx-patches.conf`.

Run it locally with:

```sh
python3 scripts/check-nginx-patches.py --report patch-report.md
```

The `--write` flag is reserved for an explicit future rewrite/sort mode. The default mode is check-only and never modifies the patch configuration.

In GitHub Actions, `patch-report.md` is uploaded as the `nginx-patch-report` artifact. The job fails when active patches are missing or CVE patch entries cannot be recognized. On non-PR failures, the workflow creates or updates a single open issue titled `Nginx patch check failed`.
