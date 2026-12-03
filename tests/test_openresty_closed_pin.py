import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/openresty-closed-pin.py"


class ClosedPinTests(unittest.TestCase):
    def test_closed_pr_uses_head_lock_even_after_body_edit(self):
        head, candidate = "a" * 40, "b" * 40
        pages = [[{"head": {"sha": head}, "body": "Vergleichslink entfernt"}]]
        with tempfile.TemporaryDirectory() as tmp:
            gh = Path(tmp) / "gh"
            gh.write_text('#!/bin/sh\n[ "$4" = "repos/example/repo/contents/.deps/deps.lock?ref='
                          + head + '" ] || exit 7\nprintf "%s\\n" "$ROW"\n')
            gh.chmod(0o755)
            env = dict(os.environ, PATH=tmp + ":" + os.environ["PATH"], GITHUB_REPOSITORY="example/repo")
            for pin, expected in [(candidate, 0), ("c" * 40, 1), ("invalid", 2)]:
                with self.subTest(pin=pin):
                    env["ROW"] = f"git\topenresty\thttps://github.com/openresty/openresty.git\tcommit\t{pin}"
                    result = subprocess.run([sys.executable, SCRIPT, candidate], input=json.dumps(pages),
                                            text=True, capture_output=True, env=env)
                    self.assertEqual(result.returncode, expected, result.stderr)
