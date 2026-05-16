from __future__ import annotations

import fcntl
import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(slots=True)
class FileLock:
    path: Path
    fd: int | None = None

    def acquire_nonblocking(self) -> bool:
        flags = os.O_WRONLY | os.O_CREAT
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.fd = os.open(self.path, flags, 0o600)
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = None
            return False

    def release(self) -> None:
        if self.fd is None:
            return
        try:
            fcntl.flock(self.fd, fcntl.LOCK_UN)
        except OSError:
            pass
        try:
            os.close(self.fd)
        except OSError:
            pass
        self.fd = None
