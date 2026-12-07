"""Look up the lockfile at each closed pull request's immutable head."""
import json
import os
import re
import subprocess
import sys


def previously_proposed(pages, candidate, read_lock):
    for page in pages:
        for pr in page:
            head = pr["head"]["sha"]
            if not re.fullmatch("[0-9a-f]{40}", head):
                raise ValueError("Invalid closed PR head")
            row, = [line.split("\t") for line in read_lock(head).splitlines()
                    if line.startswith("git\topenresty\t")]
            if row[2:4] != ["https://github.com/openresty/openresty.git", "commit"]:
                raise ValueError("Unexpected OpenResty lock entry")
            if not re.fullmatch("[0-9a-f]{40}", row[4]):
                raise ValueError("Invalid historical OpenResty pin")
            if row[4] == candidate:
                return True
    return False


def read_lock(head):
    endpoint = f"repos/{os.environ['GITHUB_REPOSITORY']}/contents/.deps/deps.lock?ref={head}"
    return subprocess.check_output(
        ["gh", "api", "-H", "Accept: application/vnd.github.raw+json", endpoint], text=True)


if __name__ == "__main__":
    try:
        found = previously_proposed(json.load(sys.stdin), sys.argv[1], read_lock)
    except (ValueError, KeyError, IndexError, TypeError, OSError, subprocess.CalledProcessError) as error:
        print(f"Closed PR pin lookup failed: {error}", file=sys.stderr)
        sys.exit(2)
    sys.exit(0 if found else 1)
