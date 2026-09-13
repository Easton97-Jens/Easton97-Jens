# Evidence record — FND-PARENT-1093

Run `20260913T142629Z-e475baa`, Parent HEAD `e475baabf0787cbc804f176ae998b62156892825`, Framework revision `d4f7b69dc264852eac74e1439c0887fcb9fbe372`.

Two captured Expat build manifests showed materialized identity drift. Their raw files were removed with the exact registered task root after these hashes and derived fields were retained:

- Initial manifest, generated `2026-09-13T14:46:20Z`: `/var/tmp/codex/ModSecurity-conector/runs/general-state/20260913T142629Z-e475baa/verified/cache-v2/shared/builds/expat/0e5c154b34aeb6c969e736faabc13b3447c44c215a1817a75c99a954dccafb69/manifest.json`; `expected_ref`, `release_tag`, `actual_head` all `92810461043fce37e70079b37ab1f04490a8f039`; SHA-256 `33debc1cae322a5be2a0c97402208d17832a976e98b9d5b5722b72c1156f376c`.
- Later manifest, generated `2026-09-13T15:15:16Z`: `/var/tmp/codex/ModSecurity-conector/runs/general-state/20260913T142629Z-e475baa/verified/cache-v2/shared/builds/expat/d6f01f2b2ca5c0afe862db1614fefeb6397ae6064957494fbc3467acb6db8ebe/manifest.json`; `expected_ref` and `release_tag` are `R_2_8_4`, `actual_head` is `12cf0b1f25f026a022fe728ad8f7e3d017285b80`; SHA-256 `e3602672b9f9c9d25e876c920f53ec6e930d3b1b8734d4c0ca610f1ac720c12c`.

The runtime cache also captured the queried latest-release metadata at `/var/tmp/codex/ModSecurity-conector/runs/general-state/20260913T142629Z-e475baa/verified/cache-v2/shared/git/expat-latest-release.json` (SHA-256 `81c3c26243ecdbb092e81677bf88977b8efda235d5250267c7f47692771258e3`), identifying tag `R_2_8_4`. Framework's `ci/lib/common.sh` separately declares approved `EXPAT_GIT_REF=92810461043fce37e70079b37ab1f04490a8f039`. This demonstrates actual Expat source identity drift in Parent preparation; it does not show malicious upstream behavior. Framework go-ftw/albedo maintenance discovery is separate and manual-review gated. The three raw cache files are no longer available.
