import importlib.util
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


class CheckNginxPatchesTests(unittest.TestCase):
    def test_upstream_directory_is_fetched_once_for_multiple_patch_names(self):
        payload = '[{"name": "nginx-1.31.8-resolver_hosts.patch"}]'
        with patch.object(mod, "fetch_url", return_value=payload) as fetch:
            exists, source = mod.upstream_patch_exists("resolver_hosts", "1.31.8", "test-token")
            missing, missing_source = mod.upstream_patch_exists("missing_patch", "1.31.8", "test-token")
        self.assertTrue(exists)
        self.assertFalse(missing)
        self.assertEqual(source, missing_source)
        fetch.assert_called_once()

    def test_missing_upstream_patch_is_reported_as_missing(self):
        entry = mod.Entry(name="missing_patch", line=1, state="active", raw="missing_patch")
        source = "https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.8?ref=master"
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(mod, "upstream_patch_exists", return_value=(False, source)):
                summary, failures = mod.analyze([entry], Path(directory), "1.31.8", None)
        self.assertEqual(entry.status, "Missing")
        self.assertEqual(summary["missing patches"], 1)
        self.assertEqual(failures, 1)
        report = mod.build_report([entry], mod.NginxInfo(version="1.31.8"), summary, [])
        self.assertIn("## Missing patches", report)
        self.assertIn("| Missing | `missing_patch`", report)

    def test_existing_upstream_patch_is_reported_as_ok(self):
        entry = mod.Entry(name="resolver_hosts", line=1, state="active", raw="resolver_hosts")
        source = "https://api.github.com/repos/openresty/openresty/contents/patches/nginx/1.31.8?ref=master"
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(mod, "upstream_patch_exists", return_value=(True, source)):
                summary, failures = mod.analyze([entry], Path(directory), "1.31.8", None)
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
