import importlib.util
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check-nginx-patches.py"
spec = importlib.util.spec_from_file_location("check_nginx_patches", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)


class CheckNginxPatchesTests(unittest.TestCase):
    def test_parse_active_optional_disabled_and_cve_context(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            conf = Path(directory) / "nginx-patches.conf"
            conf.write_text(
                "# Patch group:\n"
                "CVE-2026-3256\n"
                "ssl_fix\n"
                "# disabled_patch\n"
                "# Optional disabled patches:\n"
                "#optional_patch\n",
                encoding="utf-8",
            )
            entries = mod.parse_patch_conf(conf)
        self.assertEqual(
            [(e.name, e.state) for e in entries],
            [("ssl_fix", "active"), ("disabled_patch", "disabled"), ("optional_patch", "optional")],
        )
        self.assertIn("CVE-2026-3256", entries[0].cves)

    def test_categorize_from_name_and_cve(self):
        cve = mod.Entry(name="resolver_fix", line=1, state="active", cves={"CVE-2026-3256"})
        self.assertEqual(mod.categorize(cve), "Security / CVE")
        proxy = mod.Entry(name="proxy_host_port_vars", line=2, state="active")
        self.assertEqual(mod.categorize(proxy), "Proxy")
        disabled = mod.Entry(name="proxy_host_port_vars", line=3, state="disabled")
        self.assertEqual(mod.categorize(disabled), "Optional / Disabled")

    def test_parse_deps_conf_fallback(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "deps.conf").write_text("nginx https://github.com/nginx/nginx.git tag:release-1.31.2\n", encoding="utf-8")
            info = mod.parse_nginx_dep(root)
        self.assertEqual(info.source, "deps.conf")
        self.assertEqual(info.repo, "https://github.com/nginx/nginx.git")
        self.assertEqual(info.commit, "release-1.31.2")
        self.assertEqual(info.ref, "release-1.31.2")


if __name__ == "__main__":
    unittest.main()
