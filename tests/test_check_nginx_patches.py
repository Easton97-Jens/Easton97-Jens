import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check-nginx-patches.py"
spec = importlib.util.spec_from_file_location("check_nginx_patches", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)


class CheckNginxPatchesTests(unittest.TestCase):
    def test_parse_active_optional_disabled_and_cve_context(self):
        with tempfile.TemporaryDirectory() as directory:
            conf = Path(directory) / "nginx-patches.conf"
            conf.write_text(
                "# patch command stays header\n\n"
                "CVE-2026-3256\n"
                "ssl_fix\n"
                "# disabled_patch\n"
                "# Optional disabled patches:\n"
                "#optional_patch\n",
                encoding="utf-8",
            )
            parsed = mod.parse_patch_conf(conf)
        self.assertEqual(parsed.header, ["# patch command stays header", ""])
        self.assertEqual(
            [(entry.name, entry.state) for entry in parsed.entries],
            [("ssl_fix", "active"), ("disabled_patch", "disabled"), ("optional_patch", "optional")],
        )
        self.assertIn("CVE-2026-3256", parsed.entries[0].cves)

    def test_categorize_from_name_and_cve(self):
        cve = mod.Entry(name="resolver_fix", line=1, state="active", raw="resolver_fix", cves={"CVE-2026-3256"})
        self.assertEqual(mod.categorize(cve), "Security / CVE")
        proxy = mod.Entry(name="proxy_host_port_vars", line=2, state="active", raw="proxy_host_port_vars")
        self.assertEqual(mod.categorize(proxy), "Proxy")
        disabled = mod.Entry(name="proxy_host_port_vars", line=3, state="disabled", raw="#proxy_host_port_vars")
        self.assertEqual(mod.categorize(disabled), "Optional / Disabled")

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
        info = mod.validate_nginx_source(
            mod.NginxInfo(repo=mod.ALLOWED_NGINX_REPO, commit="not-a-sha", source="deps.lock")
        )
        self.assertIn("invalid nginx commit SHA", info.error)

    def test_parse_nginx_version(self):
        self.assertEqual(mod.parse_nginx_version('#define NGINX_VERSION "1.31.2"\n'), "1.31.2")
        self.assertEqual(mod.parse_nginx_version("#define nginx_version 1031002\n"), "1.31.2")

    def test_render_sorted_config_keeps_cve_group_and_optional_at_end(self):
        with tempfile.TemporaryDirectory() as directory:
            conf = Path(directory) / "nginx-patches.conf"
            conf.write_text(
                "# header\n\nresolver_hosts\nCVE-2026-3256\nssl_fix\n# Proxy section:\n#disabled_patch\nproxy_fix\n",
                encoding="utf-8",
            )
            rendered = mod.render_sorted_config(mod.parse_patch_conf(conf))
        self.assertLess(rendered.index("CVE-2026-3256"), rendered.index("ssl_fix"))
        self.assertLess(rendered.index("ssl_fix"), rendered.index("proxy_fix"))
        self.assertIn("# Optional deaktivierte Patches:\n#disabled_patch\n", rendered)


if __name__ == "__main__":
    unittest.main()
