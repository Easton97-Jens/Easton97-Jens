"""Read or replace only the explicitly pinned OpenResty revision."""
import hashlib
import json
import re
import sys
from pathlib import Path

URL = "https://github.com/openresty/openresty.git"
LOCK = Path(".deps/deps.lock")
HASH = Path(".deps/deps.lock.sha256")
SOURCE = Path("deps.conf")
META = Path("deps/nginx-patch-overrides.json")


def update(candidate=None):
    lock = LOCK.read_bytes()
    if hashlib.sha256(lock).hexdigest() != HASH.read_text().strip():
        raise ValueError("deps.lock checksum mismatch")
    rows = [line for line in lock.decode().splitlines() if line.startswith("git\topenresty\t")]
    row, = rows
    old = row.split("\t")[4]
    def lockrow(sha):
        return f"git\topenresty\t{URL}\tcommit\t{sha}\t# from:commit:{sha}"
    source = SOURCE.read_text()
    declaration = f"openresty {URL} commit:{old}"
    metadata = META.read_text()
    if (not re.fullmatch("[0-9a-f]{40}", old) or row != lockrow(old)
            or [s for s in source.splitlines() if s.split()[:1] == ["openresty"]] != [declaration]
            or json.loads(metadata)["openresty_commit"] != old):
        raise ValueError("OpenResty pin sources disagree")
    if candidate is None:
        return old
    if not re.fullmatch("[0-9a-f]{40}", candidate):
        raise ValueError("Invalid commit")
    new_lock = lock.replace(row.encode(), lockrow(candidate).encode())
    SOURCE.write_text(source.replace(declaration, f"openresty {URL} commit:{candidate}"))
    META.write_text(metadata.replace(f'"openresty_commit": "{old}"', f'"openresty_commit": "{candidate}"'))
    LOCK.write_bytes(new_lock)
    HASH.write_text(hashlib.sha256(new_lock).hexdigest() + "\n")
    return old


if __name__ == "__main__":
    print(update(*sys.argv[1:]))
