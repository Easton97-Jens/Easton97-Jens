import importlib.util
import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check-nginx-patches.py"
spec = importlib.util.spec_from_file_location("check_nginx_patches", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)
OPENRESTY_SHA = "1779c93a7eb5ab5b3c0fc45b9224107db9f3829e"


class CheckNginxPatchesTests(unittest.TestCase):
    def setUp(self):
        mod.upstream_patch_directory.cache_clear()

    def create_symlink(self, link, target):
        try:
            link.symlink_to(target)
        except OSError as exc:
            self.skipTest(f"symlinks unavailable: {exc}")

    def test_patch_names_reject_paths_instead_of_stripping_them(self):
        for name in ("../resolver_hosts.patch", "nested/resolver_hosts.patch", "/tmp/resolver_hosts.patch", r"C:\temp\resolver_hosts.patch"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                mod.normalize_patch_name(name)

    def test_active_patch_config_rejects_traversal_entry(self):
        with tempfile.TemporaryDirectory() as directory:
            conf = Path(directory) / "nginx-patches.conf"
            conf.write_text("../resolver_hosts.patch\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                mod.parse_patch_conf(conf)

    def test_repository_path_rejects_parent_and_absolute_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for requested in ("../outside.md", root / "inside.md", r"C:\outside.md", r"..\outside.md"):
                with self.subTest(requested=requested), self.assertRaises(ValueError):
                    mod.repository_path(root, requested)
            self.assertEqual(mod.repository_path(root, "reports/check.md"), root.resolve() / "reports/check.md")

    def test_runner_summary_is_allowed_only_inside_runner_temp(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "repo"
            runner_temp = Path(directory) / "runner-temp"
            runner_temp.mkdir()
            summary = runner_temp / "step_summary_test"
            environment = {"GITHUB_ACTIONS": "true", "RUNNER_TEMP": str(runner_temp), "GITHUB_STEP_SUMMARY": str(summary)}
            with patch.dict(os.environ, environment):
                self.assertEqual(mod.resolve_step_summary(root), summary.resolve())
                os.environ["GITHUB_STEP_SUMMARY"] = str(Path(directory) / "outside.md")
                with self.assertRaises(ValueError):
                    mod.resolve_step_summary(root)

    def test_local_summary_cannot_escape_repository(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"GITHUB_ACTIONS": "false", "GITHUB_STEP_SUMMARY": "../outside.md"}):
                with self.assertRaises(ValueError):
                    mod.resolve_step_summary(Path(directory))

    def test_nginx_config_fallback_parses_whitespace_without_regex_backtracking(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "deps.conf").write_text("  nginx\t https://github.com/nginx/nginx.git  tag:release-1.31.8\n", encoding="utf-8")
            info = mod.parse_nginx_dep(root)
        self.assertEqual(info.repo, mod.ALLOWED_NGINX_REPO)
        self.assertEqual(info.ref, "release-1.31.8")
        self.assertIn("pinned commit SHA", info.error)

    def test_normalize_versioned_patch_basename(self):
        self.assertEqual(mod.normalize_patch_name("nginx-1.31.8-resolver_hosts.patch"), "resolver_hosts")

    def test_main_rejects_report_escape_before_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "repo"
            root.mkdir()
            outside = Path(directory) / "outside.md"
            outside.write_text("unchanged", encoding="utf-8")
            with patch.object(mod.Path, "cwd", return_value=root):
                with self.assertRaises(ValueError):
                    mod.main(["--report", "../outside.md", "--write"])
            self.assertEqual(outside.read_text(encoding="utf-8"), "unchanged")

    def test_main_rejects_absolute_patch_config(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            conf = root / "config.conf"
            conf.write_text("# Optional deaktivierte Patches:\n#resolver_hosts\n", encoding="utf-8")
            with patch.object(mod.Path, "cwd", return_value=root):
                with self.assertRaises(ValueError):
                    mod.main(["--patch-conf", str(conf), "--write"])

    def test_report_symlink_cannot_overwrite_outside_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "repo"
            root.mkdir()
            outside = Path(directory) / "outside.md"
            outside.write_text("unchanged", encoding="utf-8")
            self.create_symlink(root / "report.md", outside)
            with patch.object(mod.Path, "cwd", return_value=root):
                with self.assertRaises(ValueError):
                    mod.main(["--report", "report.md", "--write"])
            self.assertEqual(outside.read_text(encoding="utf-8"), "unchanged")

    def test_legacy_config_symlink_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "repo"
            (root / "deps").mkdir(parents=True)
            (root / ".deps").mkdir()
            (root / "deps/nginx-patches.conf").write_text("resolver_hosts\n", encoding="utf-8")
            outside = Path(directory) / "outside.conf"
            outside.write_text("unchanged", encoding="utf-8")
            self.create_symlink(root / ".deps/nginx-patches.conf", outside)
            with self.assertRaises(ValueError):
                mod.resolve_patch_config(root, Path("deps/nginx-patches.conf"))

    def test_local_patch_symlink_cannot_read_outside_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "repo"
            root.mkdir()
            outside = Path(directory) / "outside.patch"
            outside.write_text("outside content", encoding="utf-8")
            self.create_symlink(root / "resolver_hosts.patch", outside)
            with self.assertRaises(ValueError):
                mod.find_local_patch("resolver_hosts", root, "1.31.8")

    def test_local_nginx_header_symlink_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "repo"
            (root / "src/core").mkdir(parents=True)
            outside = Path(directory) / "outside.h"
            outside.write_text('#define NGINX_VERSION "1.31.8"\n', encoding="utf-8")
            self.create_symlink(root / "src/core/nginx.h", outside)
            with self.assertRaises(ValueError):
                mod.find_nginx_h(root)

    def test_upstream_directory_is_fetched_once_for_multiple_patch_names(self):
        payload = '[{"name": "nginx-1.31.8-resolver_hosts.patch", "type": "file", "path": "patches/nginx/1.31.8/nginx-1.31.8-resolver_hosts.patch"}]'
        with patch.object(mod, "fetch_url", return_value=payload) as fetch:
            exists, source = mod.upstream_patch_exists("resolver_hosts", "1.31.8", "test-token", OPENRESTY_SHA)
            missing, missing_source = mod.upstream_patch_exists("missing_patch", "1.31.8", "test-token", OPENRESTY_SHA)
        self.assertTrue(exists)
        self.assertFalse(missing)
        self.assertEqual(source, missing_source)
        fetch.assert_called_once()

    def test_non_ascii_version_digits_are_rejected_before_fetch(self):
        for version in ("１.３１.８", "١.٣١.٨", "1.٣١.8", "1.31.８"):
            with self.subTest(version=version):
                with patch.object(mod, "fetch_url") as fetch:
                    exists, source = mod.upstream_patch_exists(
                        "resolver_hosts", version, None, OPENRESTY_SHA,
                    )
                self.assertFalse(exists)
                self.assertIn("invalid nginx version", source)
                fetch.assert_not_called()

    def test_missing_upstream_patch_is_reported_as_missing(self):
        entry = mod.Entry(name="missing_patch", line=1, state="active", raw="missing_patch")
        source = f"https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.8?ref={OPENRESTY_SHA}"
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(mod, "upstream_patch_exists", return_value=(False, source)):
                summary, failures = mod.analyze([entry], Path(directory), "1.31.8", None, mod.OpenRestyInfo(commit=OPENRESTY_SHA))
        self.assertEqual(entry.status, "Missing")
        self.assertEqual(summary["missing patches"], 1)
        self.assertEqual(failures, 1)
        report = mod.build_report([entry], mod.NginxInfo(version="1.31.8"), summary, [])
        self.assertIn("## Missing patches", report)
        self.assertIn("| Missing | `missing_patch`", report)

    def test_existing_upstream_patch_is_reported_as_ok(self):
        entry = mod.Entry(name="resolver_hosts", line=1, state="active", raw="resolver_hosts")
        source = f"https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.8?ref={OPENRESTY_SHA}"
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(mod, "upstream_patch_exists", return_value=(True, source)):
                summary, failures = mod.analyze([entry], Path(directory), "1.31.8", None, mod.OpenRestyInfo(commit=OPENRESTY_SHA))
        self.assertEqual(entry.status, "OK")
        self.assertEqual(summary["missing patches"], 0)
        self.assertEqual(failures, 0)

    def test_parse_active_optional_disabled_and_cve_context(self):
        with tempfile.TemporaryDirectory() as directory:
            conf = Path(directory) / "nginx-patches.conf"
            conf.write_text(
                "# patch command stays header\n\n"
                "# CVE-2026-3256\n"
                "ssl_fix\n"
                "resolver_hosts\n"
                "# disabled_patch\n"
                "# Optional deaktivierte Patches:\n"
                "#optional_patch\n",
                encoding="utf-8",
            )
            parsed = mod.parse_patch_conf(conf)
        self.assertEqual(parsed.header, ["# patch command stays header", ""])
        self.assertEqual(
            [(entry.name, entry.state) for entry in parsed.entries],
            [("ssl_fix", "active"), ("resolver_hosts", "active"), ("disabled_patch", "disabled"), ("optional_patch", "optional")],
        )
        self.assertIn("CVE-2026-3256", parsed.entries[0].cves)
        self.assertEqual(parsed.entries[1].cves, set())
        self.assertEqual(parsed.entries[-1].cves, set())

    def test_cve_context_uses_security_category_for_sorted_sections(self):
        entry = mod.Entry(name="ssl_fix", line=1, state="active", raw="ssl_fix", cves={"CVE-2026-3256"})
        self.assertEqual(mod.categorize(entry), "Security / CVE")
        proxy = mod.Entry(name="proxy_host_port_vars", line=2, state="active", raw="proxy_host_port_vars")
        self.assertEqual(mod.categorize(proxy), "Proxy")
        disabled = mod.Entry(name="proxy_host_port_vars", line=3, state="disabled", raw="#proxy_host_port_vars", cves={"CVE-2026-3256"})
        self.assertEqual(mod.categorize(disabled), "Optional / Disabled")

    def test_optional_header_resets_cve_context(self):
        with tempfile.TemporaryDirectory() as directory:
            conf = Path(directory) / "nginx-patches.conf"
            conf.write_text("# CVE-2026-3256\nssl_fix\n# Optional deaktivierte Patches:\n#optional_patch\n", encoding="utf-8")
            entries = mod.parse_patch_conf(conf).entries
        self.assertIn("CVE-2026-3256", entries[0].cves)
        self.assertEqual(entries[1].cves, set())

    def test_header_comment_is_not_repeated_as_patch_comment(self):
        with tempfile.TemporaryDirectory() as directory:
            conf = Path(directory) / "nginx-patches.conf"
            conf.write_text('# patch -p1 <"$WORKDIR/example.patch"\n\nresolver_hosts\n', encoding="utf-8")
            parsed = mod.parse_patch_conf(conf)
            summary = {"active patches": 1, "optional/disabled patches": 0, "CVE patches": 0, "missing patches": 0, "unknown categories": 0, "duplicate entries": 0}
            report = mod.build_report(parsed.entries, mod.NginxInfo(version="1.31.2"), summary, [])
        self.assertEqual(parsed.entries[0].comment, "")
        self.assertEqual(report.count("patch -p1"), 0)

    def test_parse_deps_lock_allows_nginx_url_and_sha(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "deps.lock").write_text(
                "git nginx https://github.com/nginx/nginx.git commit 2fd01ed47a1fd2965754c83f53b33a789d0e07f1 # from:tag:release-1.31.2\n",
                encoding="utf-8",
            )
            info = mod.parse_nginx_dep(root)
        self.assertEqual(info.repo, mod.ALLOWED_NGINX_REPO)
        self.assertEqual(info.commit, "2fd01ed47a1fd2965754c83f53b33a789d0e07f1")
        self.assertEqual(info.ref, "tag:release-1.31.2")
        self.assertEqual(info.error, "")

    def test_parse_deps_lock_rejects_foreign_nginx_url(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "deps.lock").write_text(
                "git nginx https://example.invalid/nginx.git commit 2fd01ed47a1fd2965754c83f53b33a789d0e07f1 # from:tag:release-1.31.2\n",
                encoding="utf-8",
            )
            info = mod.parse_nginx_dep(root)
        self.assertIn("unsupported nginx repo URL", info.error)

    def test_invalid_commit_sha_is_not_accepted(self):
        info = mod.validate_nginx_source(mod.NginxInfo(repo=mod.ALLOWED_NGINX_REPO, commit="not-a-sha", source="deps.lock"))
        self.assertIn("invalid nginx commit SHA", info.error)

    def test_parse_nginx_version(self):
        self.assertEqual(mod.parse_nginx_version('#define NGINX_VERSION "1.31.2"\n'), "1.31.2")
        self.assertEqual(mod.parse_nginx_version("#define nginx_version 1031002\n"), "1.31.2")

    def test_render_sorted_config_keeps_cve_near_patch_and_optional_at_end(self):
        with tempfile.TemporaryDirectory() as directory:
            conf = Path(directory) / "nginx-patches.conf"
            conf.write_text("# header\n\nresolver_hosts\n# CVE-2026-3256\nssl_fix\n# Proxy section:\n#disabled_patch\nproxy_fix\n", encoding="utf-8")
            rendered = mod.render_sorted_config(mod.parse_patch_conf(conf))
        self.assertIn("# Security / CVE\n# CVE-2026-3256\nssl_fix", rendered)
        self.assertIn("# Resolver / DNS\n# Resolver host handling\nresolver_hosts", rendered)
        self.assertIn("# Optional deaktivierte Patches:\n#disabled_patch\n", rendered)

    def test_patch_report_is_gitignored(self):
        gitignore = (Path(__file__).resolve().parents[1] / ".gitignore").read_text(encoding="utf-8")
        self.assertRegex(gitignore, r"(?m)^patch-report\.md$")

    def test_render_sorted_config_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            conf = Path(directory) / "nginx-patches.conf"
            conf.write_text("resolver_hosts\nproxy_fix\n# Optional deaktivierte Patches:\n#disabled_patch\n", encoding="utf-8")
            first = mod.render_sorted_config(mod.parse_patch_conf(conf))
            conf.write_text(first, encoding="utf-8")
            second = mod.render_sorted_config(mod.parse_patch_conf(conf))
        self.assertEqual(first, second)

    def test_inline_explanations_are_entries_before_context_header_detection(self):
        with tempfile.TemporaryDirectory() as directory:
            conf = Path(directory) / "nginx-patches.conf"
            conf.write_text(
                "# Hinweise zu dieser Datei\n\n"
                "#obsolete_patch # optional deaktiviert: CVE-2026-9256 bereits behoben\n"
                "resolver_hosts # bleibt aktiv; andere Features sind optional\n"
                "opaque_extension # keine weitere Auswahl nötig\n",
                encoding="utf-8",
            )
            parsed = mod.parse_patch_conf(conf)
        self.assertEqual(parsed.header, ["# Hinweise zu dieser Datei", ""])
        self.assertEqual(
            [(entry.name, entry.state) for entry in parsed.entries],
            [("obsolete_patch", "disabled"), ("resolver_hosts", "active"), ("opaque_extension", "active")],
        )
        self.assertEqual(parsed.entries[0].cves, {"CVE-2026-9256"})
        self.assertEqual(parsed.entries[1].cves, set())
        self.assertEqual(parsed.entries[2].cves, set())
        self.assertEqual(parsed.entries[0].comment,
                         "# optional deaktiviert: CVE-2026-9256 bereits behoben")

    def test_two_sorts_preserve_inline_comments_and_active_selection_in_all_categories(self):
        with tempfile.TemporaryDirectory() as directory:
            conf = Path(directory) / "nginx-patches.conf"
            conf.write_text(
                "opaque_extension # nur bei Bedarf; # bleibt wörtlich erhalten\n"
                "resolver_hosts # berücksichtigt lokale Namen; optional ist nur die Auswahl\n"
                "#legacy_fix # deaktiviert wegen CVE-2026-9256; bereits behoben\n",
                encoding="utf-8",
            )
            before = mod.parse_patch_conf(conf)
            expected = {entry.name: (entry.state == "active", entry.comment, entry.cves)
                        for entry in before.entries}
            first = mod.render_sorted_config(before)
            conf.write_text(first, encoding="utf-8")
            after = mod.parse_patch_conf(conf)
            second = mod.render_sorted_config(after)
        self.assertEqual(first, second)
        self.assertEqual(
            {entry.name: (entry.state == "active", entry.comment, entry.cves) for entry in after.entries},
            expected,
        )
        self.assertIn("# Unknown\nopaque_extension # nur bei Bedarf; # bleibt wörtlich erhalten", first)
        self.assertIn("resolver_hosts # berücksichtigt lokale Namen; optional ist nur die Auswahl", first)
        self.assertIn("#legacy_fix # deaktiviert wegen CVE-2026-9256; bereits behoben", first)

    def test_disabled_cve_name_with_inline_reason_is_not_a_cve_heading(self):
        with tempfile.TemporaryDirectory() as directory:
            conf = Path(directory) / "nginx-patches.conf"
            conf.write_text(
                "#CVE-2026-9256 # nicht mehr nötig; deaktiviert, da bereits behoben\n"
                "CVE-2026-3256 # bleibt aktiv\n"
                "resolver_hosts # unveränderte Auswahl\n",
                encoding="utf-8",
            )
            first = mod.render_sorted_config(mod.parse_patch_conf(conf))
            conf.write_text(first, encoding="utf-8")
            parsed = mod.parse_patch_conf(conf)
            second = mod.render_sorted_config(parsed)
        self.assertEqual(first, second)
        by_name = {entry.name: entry for entry in parsed.entries}
        self.assertNotEqual(by_name["CVE-2026-9256"].state, "active")
        self.assertEqual(by_name["CVE-2026-9256"].cves, {"CVE-2026-9256"})
        self.assertEqual(by_name["CVE-2026-3256"].state, "active")
        self.assertEqual(by_name["resolver_hosts"].state, "active")
        self.assertEqual(by_name["resolver_hosts"].cves, set())
        self.assertIn("#CVE-2026-9256 # nicht mehr nötig; deaktiviert, da bereits behoben", first)

    def test_write_preserves_inline_comments_in_both_lists_and_checksum_on_repeated_sort(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "deps").mkdir()
            (root / ".deps").mkdir()
            canonical = root / "deps/nginx-patches.conf"
            mirror = root / ".deps/nginx-patches.conf"
            checksum = root / ".deps/nginx-patches.conf.sha256"
            canonical.write_text(
                "opaque_extension # eigene Auswahl\n"
                "resolver_hosts # berücksichtigt lokale Namen\n"
                "#CVE-2026-9256 # optional deaktiviert: bereits behoben\n",
                encoding="utf-8",
            )
            mirror.write_text("stale mirror\n", encoding="utf-8")
            info = mod.NginxInfo(version="1.31.8", commit="1" * 40)
            openresty = mod.OpenRestyInfo(commit=OPENRESTY_SHA)
            with (
                patch.object(mod.Path, "cwd", return_value=root),
                patch.object(mod, "resolve_step_summary", return_value=None),
                patch.object(mod, "detect_nginx_version", return_value=info),
                patch.object(mod, "parse_openresty_dep", return_value=openresty),
                patch.object(mod, "upstream_patch_exists", return_value=(True, "pinned test directory")),
                patch.object(mod, "fetch_url", side_effect=AssertionError("Network access is forbidden")),
            ):
                self.assertEqual(mod.main(["--write", "--check-sort"]), 0)
                first = canonical.read_bytes()
                self.assertEqual(mod.main(["--write", "--check-sort"]), 0)
            self.assertEqual(canonical.read_bytes(), first)
            self.assertEqual(mirror.read_bytes(), first)
            self.assertEqual(checksum.read_text(encoding="utf-8"),
                             hashlib.sha256(first).hexdigest() + "  .deps/nginx-patches.conf\n")
            self.assertIn(b"#CVE-2026-9256 # optional deaktiviert: bereits behoben", first)
            self.assertIn(b"opaque_extension # eigene Auswahl", first)
            self.assertEqual(
                {entry.name for entry in mod.parse_patch_conf(canonical).entries if entry.state == "active"},
                {"opaque_extension", "resolver_hosts"},
            )

    def test_category_headings_are_rendered_and_not_counted_as_patches(self):
        with tempfile.TemporaryDirectory() as directory:
            conf = Path(directory) / "nginx-patches.conf"
            conf.write_text("# SSL / TLS\nssl_cert_cb_yield\n# Resolver / DNS\nresolver_hosts\n", encoding="utf-8")
            parsed = mod.parse_patch_conf(conf)
            rendered = mod.render_sorted_config(parsed)
        self.assertEqual([entry.name for entry in parsed.entries], ["ssl_cert_cb_yield", "resolver_hosts"])
        self.assertIn("# SSL / TLS\n# TLS callbacks / Lua yield\nssl_cert_cb_yield", rendered)
        self.assertIn("# Resolver / DNS\n# Resolver host handling\nresolver_hosts", rendered)

    def test_commented_cve_is_recognized_as_cve_context(self):
        with tempfile.TemporaryDirectory() as directory:
            conf = Path(directory) / "nginx-patches.conf"
            conf.write_text("# CVE-2026-9256\nbalancer_pool_max_retry\n", encoding="utf-8")
            entries = mod.parse_patch_conf(conf).entries
        self.assertEqual(entries[0].cves, {"CVE-2026-9256"})

    def test_uncommented_cve_is_active_patch_entry(self):
        with tempfile.TemporaryDirectory() as directory:
            conf = Path(directory) / "nginx-patches.conf"
            conf.write_text("CVE-2026-9256\nbalancer_pool_max_retry\n", encoding="utf-8")
            parsed = mod.parse_patch_conf(conf)
            rendered = mod.render_sorted_config(parsed)
        self.assertEqual(
            [(entry.name, entry.state, entry.cves) for entry in parsed.entries],
            [("CVE-2026-9256", "active", {"CVE-2026-9256"}), ("balancer_pool_max_retry", "active", set())],
        )
        self.assertIn("# Security / CVE\nCVE-2026-9256", rendered)
        self.assertIn("# Upstream / Balancer\n# Other\nbalancer_pool_max_retry", rendered)

    def test_write_syncs_legacy_patch_config_copy(self):
        old_cwd = Path.cwd()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "deps").mkdir()
            (root / ".deps").mkdir()
            (root / "deps/nginx-patches.conf").write_text("# Optional deaktivierte Patches:\n#resolver_hosts\n", encoding="utf-8")
            (root / ".deps/nginx-patches.conf").write_text("stale\n", encoding="utf-8")
            try:
                os.chdir(root)
                self.assertEqual(mod.main(["--write"]), 0)
            finally:
                os.chdir(old_cwd)
            self.assertEqual((root / "deps/nginx-patches.conf").read_text(encoding="utf-8"), (root / ".deps/nginx-patches.conf").read_text(encoding="utf-8"))
            digest = hashlib.sha256((root / ".deps/nginx-patches.conf").read_bytes()).hexdigest()
            self.assertEqual(
                (root / ".deps/nginx-patches.conf.sha256").read_text(encoding="utf-8"),
                f"{digest}  .deps/nginx-patches.conf\n",
            )

    def checksum_fixture(self, root):
        (root / "deps").mkdir()
        (root / ".deps").mkdir()
        canonical = root / "deps/nginx-patches.conf"
        legacy = root / ".deps/nginx-patches.conf"
        canonical.write_text("# Optional deaktivierte Patches:\n#zeta\n#alpha\n", encoding="utf-8")
        legacy.write_text("old mirror\n", encoding="utf-8")
        return canonical, legacy, root / ".deps/nginx-patches.conf.sha256"

    def test_write_replaces_stale_mirror_checksum_with_exact_written_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            canonical, legacy, checksum = self.checksum_fixture(root)
            checksum.write_text("0" * 64 + "  .deps/nginx-patches.conf\n", encoding="utf-8")
            with patch.object(mod.Path, "cwd", return_value=root):
                self.assertEqual(mod.main(["--write", "--check-sort"]), 0)
            self.assertEqual(canonical.read_bytes(), legacy.read_bytes())
            self.assertEqual(
                checksum.read_text(encoding="utf-8"),
                hashlib.sha256(legacy.read_bytes()).hexdigest() + "  .deps/nginx-patches.conf\n",
            )

    def test_checksum_symlink_is_rejected_before_any_patch_list_changes(self):
        for inside in (False, True):
            with self.subTest(inside=inside), tempfile.TemporaryDirectory() as directory:
                parent = Path(directory)
                root = parent / "repo"
                root.mkdir()
                canonical, legacy, checksum = self.checksum_fixture(root)
                target = (root if inside else parent) / "preserve-checksum-target"
                target.write_text("untouched\n", encoding="utf-8")
                self.create_symlink(checksum, target)
                before = (canonical.read_bytes(), legacy.read_bytes(), target.read_bytes())
                with patch.object(mod.Path, "cwd", return_value=root):
                    with self.assertRaises(ValueError):
                        mod.main(["--write"])
                self.assertEqual(before, (canonical.read_bytes(), legacy.read_bytes(), target.read_bytes()))

    def test_checksum_directory_is_rejected_before_any_patch_list_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            canonical, legacy, checksum = self.checksum_fixture(root)
            checksum.mkdir()
            before = (canonical.read_bytes(), legacy.read_bytes())
            with patch.object(mod.Path, "cwd", return_value=root):
                with self.assertRaises(ValueError):
                    mod.main(["--write"])
            self.assertEqual(before, (canonical.read_bytes(), legacy.read_bytes()))

    def test_check_sort_detects_missing_subgroup_headings(self):
        old_cwd = Path.cwd()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "deps").mkdir()
            (root / "deps/nginx-patches.conf").write_text("# Resolver / DNS\nresolver_hosts\n", encoding="utf-8")
            (root / "resolver_hosts.patch").write_text("patch content\n", encoding="utf-8")
            try:
                os.chdir(root)
                self.assertEqual(mod.main(["--check-sort", "--report", "report.md"]), 1)
            finally:
                os.chdir(old_cwd)

    def test_report_contains_category_and_subgroup_columns(self):
        entry = mod.Entry(name="resolver_hosts", line=1, state="active", raw="resolver_hosts", status="OK", category="Resolver / DNS")
        report = mod.build_report([entry], mod.NginxInfo(version="1.31.2"), {"active patches": 1, "optional/disabled patches": 0, "CVE patches": 0, "missing patches": 0, "unknown categories": 0, "duplicate entries": 0}, [])
        self.assertIn("| Status | Patchname | Kategorie | Untergruppe | CVE-ID | Kommentar |", report)
        self.assertIn("| OK | `resolver_hosts` | Resolver / DNS | Resolver host handling | - | - |", report)


if __name__ == "__main__":
    unittest.main()
