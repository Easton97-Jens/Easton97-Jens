"""Offline regression checks for the patch checker's locked source boundary."""

import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "check_nginx_patches_pins", ROOT / "scripts/check-nginx-patches.py"
)
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)

NGINX_SHA = "140aa942711868a8daeb95810bc9a81f272ada72"
OPENRESTY_SHA = "1779c93a7eb5ab5b3c0fc45b9224107db9f3829e"
NGINX_HEADER_URL = (
    f"https://raw.githubusercontent.com/nginx/nginx/{NGINX_SHA}/src/core/nginx.h"
)
PATCH_DIRECTORY_URL = (
    "https://api.github.com/repos/openresty/openresty/contents/"
    f"patches/nginx/1.31.8?ref={OPENRESTY_SHA}"
)


class PatchSourcePinTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="patch-check-pins-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "deps").mkdir()
        (self.root / "deps/nginx-patches.conf").write_text(
            "resolver_hosts\n", encoding="utf-8"
        )
        self.write_lock()
        mod.upstream_patch_directory.cache_clear()
        self.addCleanup(mod.upstream_patch_directory.cache_clear)

    def write_lock(self, openresty_sha=OPENRESTY_SHA, openresty_repo=None):
        repo = openresty_repo or "https://github.com/openresty/openresty.git"
        (self.root / "deps.lock").write_text(
            f"git nginx https://github.com/nginx/nginx.git commit {NGINX_SHA}\n"
            f"git openresty {repo} commit {openresty_sha}\n",
            encoding="utf-8",
        )

    @staticmethod
    def listing(version="1.31.8"):
        filename = f"nginx-{version}-resolver_hosts.patch"
        return [{
            "name": filename,
            "path": f"patches/nginx/{version}/{filename}",
            "type": "file",
        }]

    def run_main(self, listing=None, upstream_error=None, args=None):
        requests = []
        payload = self.listing() if listing is None else listing

        def fetch(url, token=None, timeout=20):
            requests.append(url)
            if url == NGINX_HEADER_URL:
                return '#define NGINX_VERSION "1.31.8"\n'
            if url.startswith("https://api.github.com/repos/openresty/openresty/"):
                if upstream_error:
                    raise upstream_error
                return json.dumps(payload)
            self.fail(f"Unexpected network request: {url}")

        with patch.object(mod.Path, "cwd", return_value=self.root), \
                patch.object(mod, "fetch_url", side_effect=fetch), \
                patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": ""}), \
                contextlib.redirect_stdout(io.StringIO()):
            status = mod.main(args or [])
        report = (self.root / "patch-report.md").read_text(encoding="utf-8")
        return status, report, requests

    def test_active_patch_uses_the_full_locked_openresty_commit(self):
        status, report, requests = self.run_main()
        self.assertEqual(status, 0)
        self.assertIn(PATCH_DIRECTORY_URL, requests)
        self.assertFalse(any("ref=master" in url for url in requests))
        self.assertIn(OPENRESTY_SHA, report)
        self.assertIn("| OK | `resolver_hosts`", report)

    def test_network_failure_is_fatal_for_an_active_unverified_patch(self):
        status, report, _ = self.run_main(upstream_error=OSError("fixture offline"))
        self.assertEqual(status, 1)
        self.assertIn("| Unknown | `resolver_hosts`", report)
        self.assertIn("fixture offline", report)

    def test_wrong_version_filename_cannot_satisfy_the_active_patch(self):
        status, report, _ = self.run_main(listing=self.listing("1.29.2"))
        self.assertEqual(status, 1)
        self.assertIn("| Missing | `resolver_hosts`", report)

    def test_unrelated_local_version_cannot_hide_a_missing_upstream_patch(self):
        path = self.root / "old/patches/nginx/1.29.2/nginx-1.29.2-resolver_hosts.patch"
        path.parent.mkdir(parents=True)
        path.write_text("old patch\n", encoding="utf-8")
        status, report, _ = self.run_main(listing=[])
        self.assertEqual(status, 1)
        self.assertIn("| Missing | `resolver_hosts`", report)

    def test_local_patch_cannot_bypass_the_locked_remote_source_check(self):
        path = self.root / "openresty/patches/nginx/1.31.8/nginx-1.31.8-resolver_hosts.patch"
        path.parent.mkdir(parents=True)
        path.write_text("unverified local content\n", encoding="utf-8")
        status, report, _ = self.run_main(upstream_error=OSError("fixture offline"))
        self.assertEqual(status, 1)
        self.assertIn("| Unknown | `resolver_hosts`", report)

    def test_missing_openresty_lock_is_fatal_without_requesting_master(self):
        (self.root / "deps.lock").write_text(
            f"git nginx https://github.com/nginx/nginx.git commit {NGINX_SHA}\n",
            encoding="utf-8",
        )
        status, report, requests = self.run_main()
        self.assertEqual(status, 1)
        self.assertIn("| Unknown | `resolver_hosts`", report)
        self.assertFalse(any("api.github.com" in url for url in requests))

    def test_legacy_lock_is_used_when_it_is_the_selected_nginx_lock(self):
        (self.root / ".deps").mkdir()
        (self.root / "deps.lock").rename(self.root / ".deps/deps.lock")
        status, report, requests = self.run_main()
        self.assertEqual(status, 0)
        self.assertIn(PATCH_DIRECTORY_URL, requests)
        self.assertIn("Lock source: `.deps/deps.lock`", report)

    def test_openresty_is_not_taken_from_a_different_lock_than_nginx(self):
        (self.root / ".deps").mkdir()
        (self.root / ".deps/deps.lock").write_text(
            (self.root / "deps.lock").read_text(encoding="utf-8"), encoding="utf-8"
        )
        (self.root / "deps.lock").write_text(
            f"git nginx https://github.com/nginx/nginx.git commit {NGINX_SHA}\n",
            encoding="utf-8",
        )
        status, report, requests = self.run_main()
        self.assertEqual(status, 1)
        self.assertIn("| Unknown | `resolver_hosts`", report)
        self.assertFalse(any("api.github.com" in url for url in requests))

    def test_malformed_upstream_response_is_fatal_and_reported(self):
        status, report, _ = self.run_main(listing={"message": "unexpected response"})
        self.assertEqual(status, 1)
        self.assertIn("| Unknown | `resolver_hosts`", report)
        self.assertIn("expected a GitHub directory listing", report)

    def test_foreign_openresty_repository_is_rejected(self):
        self.write_lock(openresty_repo="https://example.invalid/openresty.git")
        status, report, requests = self.run_main()
        self.assertEqual(status, 1)
        self.assertIn("unsupported openresty repo URL", report)
        self.assertFalse(any("api.github.com" in url for url in requests))

    def test_duplicate_openresty_lock_records_are_rejected_before_directory_fetch(self):
        lock = self.root / "deps.lock"
        duplicate = f"git openresty https://github.com/openresty/openresty.git commit {OPENRESTY_SHA}\n"
        lock.write_text(lock.read_text(encoding="utf-8") + duplicate, encoding="utf-8")
        status, report, requests = self.run_main()
        self.assertEqual(status, 1)
        self.assertIn("duplicate openresty dependency", report)
        self.assertFalse(any("api.github.com" in url for url in requests))

    def test_malformed_openresty_lock_records_are_rejected_before_directory_fetch(self):
        for record in (
            "git openresty https://github.com/openresty/openresty.git commit",
            f"git openresty https://github.com/openresty/openresty.git branch {OPENRESTY_SHA}",
            f"git openresty https://github.com/openresty/openresty.git commit {OPENRESTY_SHA} extra",
        ):
            with self.subTest(record=record):
                (self.root / "deps.lock").write_text(
                    f"git nginx https://github.com/nginx/nginx.git commit {NGINX_SHA}\n{record}\n",
                    encoding="utf-8",
                )
                status, report, requests = self.run_main()
                self.assertEqual(status, 1)
                self.assertIn("invalid openresty lock record", report)
                self.assertFalse(any("api.github.com" in url for url in requests))

    def test_short_or_malformed_openresty_pin_is_rejected(self):
        for commit in (OPENRESTY_SHA[:8], "master", OPENRESTY_SHA + "bad"):
            with self.subTest(commit=commit):
                self.write_lock(openresty_sha=commit)
                status, report, requests = self.run_main()
                self.assertEqual(status, 1)
                self.assertIn("invalid openresty commit SHA", report)
                self.assertFalse(any("api.github.com" in url for url in requests))

    def test_stale_local_header_cannot_override_the_pinned_nginx_version(self):
        header = self.root / "old-nginx/src/core/nginx.h"
        header.parent.mkdir(parents=True)
        header.write_text('#define NGINX_VERSION "1.29.2"\n', encoding="utf-8")
        status, report, requests = self.run_main()
        self.assertEqual(status, 0)
        self.assertIn(NGINX_HEADER_URL, requests)
        self.assertIn(PATCH_DIRECTORY_URL, requests)
        self.assertIn("erkannte NGINX_VERSION: `1.31.8`", report)

    def test_disabled_only_config_can_still_be_sorted_without_network(self):
        (self.root / "deps/nginx-patches.conf").write_text(
            "# Optional deaktivierte Patches:\n#resolver_hosts\n", encoding="utf-8"
        )
        (self.root / "deps.lock").unlink()
        status, report, requests = self.run_main(args=["--write", "--check-sort"])
        self.assertEqual(status, 0)
        self.assertEqual(requests, [])
        self.assertIn("| Optional | `resolver_hosts`", report)


if __name__ == "__main__":
    unittest.main()
