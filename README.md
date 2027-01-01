# Repository maintenance checks

## Python version and patch updates

`.python-version` pins the Python interpreter used by the maintenance CI jobs to
Python 3.15.3. The interpreter contract verifies the exact version, executable
identity and `python -m pip` availability after `actions/setup-python`.

The `.github/workflows/update-python-version.yml` workflow checks published stable
Python **3.15.x** releases from the official Python.org API. Scheduled runs use the
workflow on the default branch `t`: they check and validate `main`, but open no pull
request. To get the draft pull request from `automation/update-python-315`, start the
workflow manually and select the branch `main`. The updater excludes prereleases and
other minor versions, rejects downgrades, and does not merge automatically.

The optional CPython source build in `.deps/build-flags.conf` is separately pinned
to the official `v3.15.3` commit. Future maintenance-interpreter patch updates only
change `.python-version`; source-build pins remain explicit reviewable inputs.

## Native NGINX for Ubuntu 26.04

The native build supports a declarative configuration file or interactive prompts.
Its default prefix is /opt/nginx, with private OpenSSL, LuaJIT, ModSecurity and
open-appsec subdirectories. Upstream compilation runs without root privileges;
only staged installation requires sudo.

Read [the native NGINX guide](docs/native-nginx.de.md) and start from
[examples/native-nginx.conf](examples/native-nginx.conf):

~~~bash
cp examples/native-nginx.conf native-nginx.conf
bash scripts/build-nginx.sh --config ./native-nginx.conf deps
bash scripts/build-nginx.sh --config ./native-nginx.conf all
~~~

Alternatively run the build with --interactive after installing its prerequisites.
The HTTP Lua build installs pinned lua-resty-openssl 1.10.0 into `PREFIX/lualib`.
The runtime smoke checks its OpenSSL version, SHA-256 and private-key parsing.
Use `--install-crs all` or `INSTALL_CRS=1` in the native configuration to optionally
install the locked OWASP CRS under `PREFIX/crs` and the matching ModSecurity
starter configuration. On an existing installation, run
`bash scripts/build-nginx.sh --config ./native-nginx.conf crs` without rebuilding.
Existing rules and configuration are preserved. Optionally install the pinned
CrowdSec NGINX Lua bouncer using `--install-crowdsec all` or
`INSTALL_CROWDSEC=1`; run `bash scripts/build-nginx.sh --config ./native-nginx.conf crowdsec`
to install it separately. The bouncer is not activated or registered to a Local API
automatically. The build does not activate a
production NGINX service, enable CRS, or configure CrowdSec or the external
open-appsec agent. The enabled FIPS provider is
checked for actual operation; this does **not** establish CMVP validation of the
custom build or every module.

[Native OpenTelemetry setup](examples/nginx-observability/README.de.md) provides
configuration and systemd templates for sending local NGINX metrics to another
PC over mutual TLS. The configure-otelcol-native.sh helper accepts the same safe
configuration format and interactive input, and renders target-host installation
instructions. It does not install or start services on the machine running it.

The native NGINX CI builds both the unpatched and selected OpenResty-patched
profiles on Ubuntu 26.04, checks final ELF/library properties and FIPS behavior,
then tests local TLS 1.2/1.3, Lua, module loading and stub_status.
This build workflow uses a read-only repository token and retains evidence as
optional short-lived artifacts; it does not push build logs into main or perform
artifact cleanup. The separate cleanup workflow continues to manage retention.

## Custom Unbound TLS providers

`scripts/build-custom-unbound.sh --tls-provider NAME` selects an explicit TLS provider. The default is `aws-lc`. The GitHub build matrix checks OpenSSL, AWS-LC, and BoringSSL separately, including a local DNS-over-TLS query and checks that TLS libraries come from the selected provider's installation.

| Provider | DNS over TLS | DNS over QUIC with pinned Unbound 1.26.2 |
| --- | --- | --- |
| `openssl` | Supported | Supported through the pinned ngtcp2 dependency |
| `aws-lc` | Supported | Disabled: this Unbound version lacks the matching ngtcp2 crypto backend |
| `boringssl` | Supported | Disabled: this Unbound version lacks the matching ngtcp2 crypto backend |
| `mbedtls` | Unsupported; rejected before building | Unsupported |

Unbound 1.26.2 has no native mbedTLS backend. The script rejects that selection explicitly so it cannot silently build against system OpenSSL instead. CI includes a separate check for this rejection.

The BoringSSL build includes the resolver, control tools, host lookup tool, and library. Its `unbound-anchor` utility cannot be built because BoringSSL lacks the required PKCS7 APIs. Use the distribution's `unbound-anchor` utility when bootstrapping the DNSSEC trust anchor.

## Nginx/OpenResty patch check

This repository contains a GitHub Actions workflow at `.github/workflows/check-nginx-patches.yml` that validates the Nginx/OpenResty patch list.

`deps/nginx-patches.conf` is the canonical patch list. The tracked `.deps/nginx-patches.conf` copy is kept in sync only for existing build workflows that still read from `.deps`.

The check runs on demand, weekly, on pull requests, and on pushes to `main` that touch the patch configuration, patch files, dependency metadata, workflow, or checker script.

The checker script is `scripts/check-nginx-patches.py`. By default it:

- reads `deps/nginx-patches.conf` as the canonical source and warns if the tracked `.deps` copy differs;
- distinguishes active entries from commented optional/disabled entries;
- detects CVE IDs from section comments, patch names, and local patch contents;
- detects the pinned NGINX dependency from `deps.lock` or `.deps/deps.lock`, with `deps.conf` used only as a metadata fallback;
- only fetches `src/core/nginx.h` from the allow-listed `https://github.com/nginx/nginx.git` dependency and a strictly validated hex commit SHA;
- derives `NGINX_VERSION` from `src/core/nginx.h` in a local nginx checkout, or from the pinned upstream nginx commit;
- verifies every active patch against the exact NGINX version directory at the OpenResty commit from the same lockfile; local files do not replace upstream verification;
- reports missing, duplicated, optional, disabled, unknown, and categorized patch entries;
- writes a local Markdown report to ignored `patch-report.md` without rewriting `deps/nginx-patches.conf` unless `--write` is passed.

Run it locally with:

```sh
python3 scripts/check-nginx-patches.py --report patch-report.md
```

To verify that the canonical patch list is already sorted exactly as CI expects:

```sh
python3 scripts/check-nginx-patches.py --check-sort --report patch-report.md
```

To sort the canonical patch list and sync the tracked `.deps` copy and its SHA256 when present:

```sh
python3 scripts/check-nginx-patches.py --write --report patch-report.md
```

The sort keeps technical/header comments at the top, keeps CVE groups together, sorts active patches by category and name, and keeps optional/disabled patch entries at the end under `# Optional deaktivierte Patches:`.

`patch-report.md` is intentionally gitignored and should not be committed. In GitHub Actions, it is uploaded as the `nginx-patch-report` artifact. The job fails when active patches are missing, CVE patch entries cannot be recognized, or `deps/nginx-patches.conf` is not sorted. On non-PR failures only, the workflow creates or updates a single open issue titled `Nginx patch check failed`.

## GitHub Actions version check

The workflow `.github/workflows/check-actions-versions.yml` validates external `uses:` entries in `.github/workflows/*.yml` and `.github/workflows/*.yaml`.

The checker script is `scripts/check-github-actions-versions.py`. It ignores local actions (`./...`) and Docker actions (`docker://...`), reports SHA-pinned actions without treating them as outdated, queries GitHub releases first and tags as fallback, and writes an ignored Markdown report to `actions-version-report.md`.

Run it locally with:

```sh
python3 scripts/check-github-actions-versions.py --report actions-version-report.md --allow-outdated
```

Dependabot is configured in `.github/dependabot.yml` to check GitHub Actions weekly with up to 10 open pull requests.

CI reports are written primarily to the GitHub Step Summary so they remain visible even when artifact storage is full. Report artifacts are best-effort only, use one-day retention, and may be skipped by GitHub when artifact quota is exhausted without failing an otherwise successful check.


## Dependency Review availability

GitHub's Dependency Review action requires Dependency Graph support. Private repositories also need GitHub Code Security / GitHub Advanced Security for `actions/dependency-review-action` to run. If those features are unavailable, `.github/workflows/dependency-review.yml` skips the Dependency Review step and writes the reason to the GitHub Step Summary instead of blocking pull requests.

Set the repository variable `ENABLE_DEPENDENCY_REVIEW=true` after enabling GitHub Code Security / GitHub Advanced Security to run Dependency Review in private repositories. Dependabot and the custom `check-actions-versions` workflow are independent of Dependency Review and continue to run when Dependency Review is skipped.

## Artifact cleanup

Most existing workflows perform a repository-wide artifact cleanup before uploading; the native NGINX build is the read-only exception described above. It lists all GitHub Actions artifacts for the repository, groups them by logical artifact name, keeps only the newest artifact in each logical group, and deletes older artifacts to reduce repository-wide artifact storage pressure.

Logical artifact groups ignore generated numeric suffixes that are commonly used for run IDs or attempts. For example, `custom-unbound-openssl-27057922177` and `custom-unbound-openssl-26391112689` are both cleaned as the `custom-unbound-openssl` group, while stable report names such as `nginx-patch-report` and `actions-version-report` stay unchanged.

Immediately before a new upload, the cleanup step deletes any existing artifacts in the same logical group as the artifact that is about to be uploaded. It also removes older artifacts from other logical groups and applies an emergency repository-wide cap that keeps at most the newest 20 artifacts overall.

The workflow `.github/workflows/cleanup-artifacts.yml` remains active as an additional safety net. It runs daily and on demand to inspect all GitHub Actions artifacts, group them by logical name, keep only the newest artifact per logical group, apply the same newest-20 emergency cap, delete older artifacts, and write a cleanup summary to the GitHub Step Summary.

The long-term retention goal is that each logical artifact group keeps only the latest artifact, with no more than the newest 20 artifacts retained overall. Reports, logs, and debug artifacts remain primarily visible in the GitHub Step Summary or checked-in CI files where applicable; their artifact uploads are supplemental, best-effort uploads with one-day retention, `if-no-files-found: warn`, and `continue-on-error: true`. GitHub can recalculate artifact quota with a delay after deletions, so optional report and log uploads may still be skipped when quota is exhausted without failing an otherwise successful workflow.
