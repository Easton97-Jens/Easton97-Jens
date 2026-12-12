"""Regression tests for the pinned NGINX release and legacy OpenResty patch support."""
import hashlib
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
CURRENT_NGINX_VERSION = "1.31.11"
CURRENT_NGINX_SHA = "e9b917e3736f8088f5e950cd118a9767760cb3b4"
LEGACY_NGINX_SHA = "c2c44702c2fbc572e4cfb0a52331061d7fcaca16"
LEGACY_OPENRESTY_SHA = "1779c93a7eb5ab5b3c0fc45b9224107db9f3829e"


class NginxReleaseUpgradeTests(unittest.TestCase):
    def test_official_release_lock_and_checksum(self):
        lock = (ROOT / ".deps/deps.lock").read_bytes()
        self.assertEqual(hashlib.sha256(lock).hexdigest(),
                         (ROOT / ".deps/deps.lock.sha256").read_text().strip())
        tag = f"tag:release-{CURRENT_NGINX_VERSION}"
        url = "https://github.com/nginx/nginx.git"
        self.assertIn(
            f"git\tnginx\t{url}\tcommit\t{CURRENT_NGINX_SHA}\t# from:{tag}",
            lock.decode().splitlines())
        self.assertIn(f"nginx {url} {tag}",
                      (ROOT / "deps.conf").read_text().splitlines())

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
        self.assertIn(f'"$(deps_get nginx sha)" == "{LEGACY_NGINX_SHA}"', build)
        self.assertIn(f'"$(deps_get openresty sha)" == "{LEGACY_OPENRESTY_SHA}"', build)
        self.assertIn('patch_version="1.31.8"', build)
        self.assertIn('git -C "$WORKDIR/nginx" apply --recount --check', build)
        self.assertIn('"$key" == "CVE-2026-9256"', build)


    def test_server_header_patch_selection_and_branding(self):
        import json
        manifest = json.loads((ROOT / "deps/nginx-patch-overrides.json").read_text())
        name = "nginx-1.31.9-server_header.patch"
        self.assertNotIn(name, manifest["patches"])
        for policy in ("deps/nginx-patches.conf", ".deps/nginx-patches.conf"):
            keys = [line.partition("#")[0].strip() for line in (ROOT / policy).read_text().splitlines()]
            self.assertEqual(keys.count("server_header"), 1)
        # Offline reference for the official 1.31.9 patch. The compatibility
        # job additionally checks the actual selected patch and compiled binary.
        reference = ROOT / "patches/nginx/1.31.9/nginx-1.31.8-server_header.patch"
        self.assertEqual(hashlib.sha256(reference.read_bytes()).hexdigest(),
                         "992856230da187fbdd7cb679d70534e59fc03c54c670d357557086b8b548c1f5")
        patch = reference.read_text()
        self.assertIn('+#define NGINX_VER          "openresty/" NGINX_VERSION ".unknown"', patch)
        self.assertIn('+static u_char ngx_http_server_string[] = "Server: openresty" CRLF;', patch)

if __name__ == "__main__":
    unittest.main()
