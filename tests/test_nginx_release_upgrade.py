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

    def test_legacy_openresty_patches_require_exact_pins_and_checks(self):
        build = (ROOT / "scripts/build-nginx.sh").read_text()
        self.assertIn(f'"$(deps_get nginx sha)" == "{NGINX_SHA}"', build)
        self.assertIn(f'"$(deps_get openresty sha)" == "{OPENRESTY_SHA}"', build)
        self.assertIn('patch_version="1.31.8"', build)
        self.assertIn('git -C "$WORKDIR/nginx" apply --recount --check', build)
        self.assertIn('"$key" == "CVE-2026-9256"', build)


if __name__ == "__main__":
    unittest.main()
