import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/openresty-pin.py"
URL = "https://github.com/openresty/openresty.git"


class OpenRestyPinTests(unittest.TestCase):
    def test_update_keeps_compact_metadata_and_lock_in_sync(self):
        old, candidate = "a" * 40, "b" * 40
        metadata = {
            "nginx_commit": old,
            "openresty_commit": old,
            "patches": {"example.patch": {"openresty_commit": old}},
        }
        compact_metadata = json.dumps(metadata, separators=(",", ":"))

        def lock_row(pin):
            return f"git\topenresty\t{URL}\tcommit\t{pin}\t# from:commit:{pin}\n".encode()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".deps").mkdir()
            (root / "deps").mkdir()
            lock = root / ".deps/deps.lock"
            digest = root / ".deps/deps.lock.sha256"
            source = root / "deps.conf"
            overrides = root / "deps/nginx-patch-overrides.json"
            lock.write_bytes(lock_row(old))
            digest.write_text(hashlib.sha256(lock_row(old)).hexdigest() + "\n")
            source.write_text(f"openresty {URL} commit:{old}\n")
            overrides.write_text(compact_metadata, encoding="utf-8")

            def pin(*args):
                result = subprocess.run(
                    [sys.executable, SCRIPT, *args], cwd=root,
                    check=True, capture_output=True, text=True,
                )
                return result.stdout.strip()

            self.assertEqual(pin(old), old)
            self.assertEqual(overrides.read_text(encoding="utf-8"), compact_metadata)
            self.assertEqual(pin(candidate), old)
            self.assertEqual(
                json.loads(overrides.read_text(encoding="utf-8")),
                dict(metadata, openresty_commit=candidate),
            )
            self.assertEqual(source.read_text(), f"openresty {URL} commit:{candidate}\n")
            self.assertEqual(lock.read_bytes(), lock_row(candidate))
            self.assertEqual(digest.read_text().strip(), hashlib.sha256(lock_row(candidate)).hexdigest())
            self.assertEqual(pin(), candidate)

    def test_invalid_cli_commit_is_reported_without_changes(self):
        old = "a" * 40
        row = (f"git\topenresty\t{URL}\tcommit\t{old}\t# from:commit:{old}\n").encode()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".deps").mkdir()
            (root / "deps").mkdir()
            lock = root / ".deps/deps.lock"
            digest = root / ".deps/deps.lock.sha256"
            source = root / "deps.conf"
            overrides = root / "deps/nginx-patch-overrides.json"
            lock.write_bytes(row)
            digest.write_text(hashlib.sha256(row).hexdigest() + "\n")
            source.write_text(f"openresty {URL} commit:{old}\n")
            overrides.write_text(json.dumps({"openresty_commit": old}) + "\n")
            files = (lock, digest, source, overrides)
            original = tuple(path.read_bytes() for path in files)

            for candidate in ("", "short", "A" * 40, "g" * 40, "b" * 39, "b" * 41):
                with self.subTest(candidate=candidate):
                    result = subprocess.run(
                        [sys.executable, SCRIPT, candidate], cwd=root,
                        capture_output=True, text=True, timeout=10,
                    )
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn("OpenResty pin: Invalid commit", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
                    self.assertEqual(result.stdout, "")
                    self.assertEqual(tuple(path.read_bytes() for path in files), original)

            extra = subprocess.run(
                [sys.executable, SCRIPT, old, old], cwd=root,
                capture_output=True, text=True, timeout=10,
            )
            self.assertEqual(extra.returncode, 2, extra.stderr)
            self.assertIn("Usage: scripts/openresty-pin.py [SHA40]", extra.stderr)
            self.assertNotIn("Traceback", extra.stderr)
            self.assertEqual(tuple(path.read_bytes() for path in files), original)
