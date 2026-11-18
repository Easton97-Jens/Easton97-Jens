#!/usr/bin/env python3
"""Record OpenSSL Configure + make test evidence after BOTH commands succeed.

Running this script alone cannot certify a build: it must be called only after
the staged OpenSSL installation and tests succeed in build-nginx.sh.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re


def write_record(config, lock, options_file, version_file, tests_log, output):
    # The configure command has already run with pipefail and "make test" succeeded.
    pins = {}
    for line in lock.read_text().splitlines():
        fields = line.split("\t")
        if len(fields) >= 5 and fields[0] == "git" and fields[1] == "openssl":
            pins["openssl"] = (fields[2], fields[4])
    if "openssl" not in pins:
        raise ValueError("OpenSSL not pinned")
    options = options_file.read_text().splitlines()
    version = version_file.read_text().splitlines()
    if not version or not re.search(r"OpenSSL 4\.", version[0]):
        raise ValueError("The private OpenSSL version check did not complete")
    if not tests_log.is_file() or tests_log.stat().st_size == 0:
        raise ValueError("Missing OpenSSL make test log")
    # Exact selected flags are present among the actual executed Configure args.
    selected = []
    group = False
    for line in config.read_text().splitlines():
        val = line.split("#", 1)[0].strip()
        if val == "OPENSSL_NGINX_OPTIONS=":
            group = True
            continue
        if group and re.fullmatch(r"[A-Z][A-Z0-9_]*=", val):
            break
        if group:
            found = re.fullmatch(r"1\s+([-A-Za-z0-9_+./=,:@]+)", val)
            if found:
                selected.append(found.group(1))
    missing = set(selected) - set(options)
    if missing:
        raise ValueError(f"Selected OpenSSL Configure flags absent: {sorted(missing)}")
    record = {
        "component": "openssl", "source_url": pins["openssl"][0],
        "source_commit": pins["openssl"][1],
        "config_sha256": hashlib.sha256(config.read_bytes()).hexdigest(),
        "configure_options": options,
        "result": "passed", "make_test": "passed",
        "proof_scope": "Configured and compiled; make test succeeded, not CMVP certification",
        "recorded_at": datetime.now(timezone.utc).isoformat(),
    }
    if output.is_symlink():
        raise ValueError("OpenSSL evidence must not replace a symlink")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
    return record


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--config", type=Path, required=True)
    p.add_argument("--lock", type=Path, required=True)
    p.add_argument("--options", type=Path, required=True)
    p.add_argument("--version", type=Path, required=True)
    p.add_argument("--tests-log", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    root = Path(__file__).resolve().parents[1]
    if (a.config.resolve() != root / ".deps/build-flags.conf" or
            a.lock.resolve() != root / ".deps/deps.lock"):
        p.error("Only checked-in build flags and deps.lock may be used")
    if (a.options.name != "openssl-configure-options.txt" or
            a.version.name != "openssl-version.txt" or
            a.tests_log.name != "openssl-tests.log" or
            a.output.name != "openssl-build-evidence.json" or
            len({a.options.parent, a.version.parent,
                 a.tests_log.parent, a.output.parent}) != 1):
        p.error("OpenSSL evidence must use fixed filenames in one CI directory")
    try:
        write_record(a.config, a.lock, a.options, a.version, a.tests_log, a.output)
    except (OSError, ValueError) as exc:
        p.error(str(exc))
    print(f"OpenSSL Configure/make-test evidence: {a.output}")


if __name__ == "__main__":
    main()
