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
