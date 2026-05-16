from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from octo_control.lock import FileLock


class FileLockTest(unittest.TestCase):
    def test_nonblocking_collision_closes_fd(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            lock_path = Path(tmpdir) / "octo.lock"
            first = FileLock(lock_path)
            second = FileLock(lock_path)

            self.assertTrue(first.acquire_nonblocking())
            self.assertFalse(second.acquire_nonblocking())
            self.assertIsNone(second.fd)

            second.release()
            first.release()


if __name__ == "__main__":
    unittest.main()
