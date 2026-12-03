"""Regression tests for a pinned NGINX 1.31.9 security upgrade."""
import hashlib
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
NGINX_SHA = "c2c44702c2fbc572e4cfb0a52331061d7fcaca16"
OPENRESTY_SHA = "1779c93a7eb5ab5b3c0fc45b9224107db9f3829e"


class NginxReleaseUpgradeTests(unittest.TestCase):
    def test_official_release_lock_and_checksum(self):
        lock = (ROOT / ".deps/deps.lock").read_bytes()
        self.assertEqual(hashlib.sha256(lock).hexdigest(),
                         (ROOT / ".deps/deps.lock.sha256").read_text().strip())
        self.assertIn(
            f"git\tnginx\thttps://github.com/nginx/nginx.git\tcommit\t{NGINX_SHA}\t",
            lock.decode())
        self.assertIn("nginx https://github.com/nginx/nginx.git tag:release-1.31.9",
                      (ROOT / "deps.conf").read_text())

    def test_compression_and_regex_sources_use_shared_lock(self):
        config = (ROOT / "deps.conf").read_text().splitlines()
        lock = (ROOT / ".deps/deps.lock").read_text().splitlines()
        build = (ROOT / "scripts/build-nginx.sh").read_text()
        libraries = (
            ("zlib", "https://github.com/madler/zlib.git", "zlib"),
            ("pcre2", "https://github.com/PCRE2Project/pcre2.git", "pcre"),
        )
        for name, url, directory in libraries:
            with self.subTest(library=name):
                selected = [line.split() for line in config
                            if line.startswith(name + " ")]
                self.assertEqual(len(selected), 1)
                self.assertEqual(selected[0][1], url)
                self.assertTrue(selected[0][2].startswith("tag:"))
                entries = [line.split("\t") for line in lock
                           if line.startswith(f"git\t{name}\t")]
                self.assertEqual(len(entries), 1)
                self.assertEqual(entries[0][2:4], [url, "commit"])
                self.assertRegex(entries[0][4], r"^[a-f0-9]{40}$")
                self.assertEqual(entries[0][5], "# from:" + selected[0][2])
                self.assertIn(f'clone_pinned {name} "$lib/{directory}"', build)
        self.assertNotIn("github.com/madler/zlib/releases/download/", build)

    def test_legacy_openresty_patches_require_exact_pins_and_checks(self):
        build = (ROOT / "scripts/build-nginx.sh").read_text()
        self.assertIn(f'"$(deps_get nginx sha)" == "{NGINX_SHA}"', build)
        self.assertIn(f'"$(deps_get openresty sha)" == "{OPENRESTY_SHA}"', build)
        self.assertIn('patch_version="1.31.8"', build)
        self.assertIn('git -C "$WORKDIR/nginx" apply --recount --check', build)
        self.assertIn('"$key" == "CVE-2026-9256"', build)


    def test_server_header_override_retains_original_branding_patch(self):
        import json
        override = json.loads((ROOT / "deps/nginx-patch-overrides.json").read_text())
        entry = override["patches"]["nginx-1.31.8-server_header.patch"]
        content = (ROOT / entry["replacement"]).read_bytes()
        self.assertEqual(hashlib.sha256(content).hexdigest(), entry["replacement_sha256"])
        self.assertIn(b'#define nginx_version      1031009', content)
        self.assertIn(b'#define NGINX_VERSION      "1.31.9"', content)
        self.assertIn(b'"Server: openresty"', content)

if __name__ == "__main__":
    unittest.main()
