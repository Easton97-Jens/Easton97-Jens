#!/usr/bin/env python3
"""Record OpenSSL Configure + make test evidence after BOTH commands succeed.

Running this script alone cannot certify a build: it must be called only after
the staged OpenSSL installation and tests succeed in build-nginx.sh.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re

OPENSSL_EVIDENCE_NAME = "openssl-build-evidence.json"


def _openssl_pin(lock):
    for line in lock.read_text().splitlines():
        fields = line.split("\t")
        if len(fields) >= 5 and fields[:2] == ["git", "openssl"]:
            return fields[2], fields[4]
    raise ValueError("OpenSSL not pinned")


def _selected_nginx_openssl_options(config):
    selected = []
    group = False
    for line in config.read_text().splitlines():
        value = line.split("#", 1)[0].strip()
        if value == "OPENSSL_NGINX_OPTIONS=":
            group = True
            continue
        if group and re.fullmatch(r"[A-Z][A-Z0-9_]*=", value):
            break
        if group:
            found = re.fullmatch(r"1\s+([-A-Za-z0-9_+./=,:@]+)", value)
            if found:
                selected.append(found.group(1))
    return selected


def _check_recorded_openssl_build(version_file, tests_log):
    version = version_file.read_text().splitlines()
    if not version or not re.search(r"OpenSSL 4\.", version[0]):
        raise ValueError("The private OpenSSL version check did not complete")
    if not tests_log.is_file() or tests_log.stat().st_size == 0:
        raise ValueError("Missing OpenSSL make test log")


def _write_evidence(output, record):
    """Use no-follow file-descriptor operations for this fixed evidence filename."""
    if (not output.is_absolute() or output.resolve() != output or
            output.is_symlink()):
        raise ValueError("OpenSSL evidence must use an absolute non-symlink path")
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.parent.resolve() != output.parent:
        raise ValueError("OpenSSL evidence directory must not be a symlink")
    directory = os.open(output.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        name = output.name
        if name != OPENSSL_EVIDENCE_NAME and not re.fullmatch(
                r"[A-Za-z0-9_-]+\.json", name):
            raise ValueError("Unsafe OpenSSL evidence filename")
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW,
                     0o600, dir_fd=directory)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(record, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
    finally:
        os.close(directory)


def write_record(config, lock, options_file, version_file, tests_log, output):
    # Caller already ran Configure and make test with pipefail.
    pin = _openssl_pin(lock)
    options = options_file.read_text().splitlines()
    _check_recorded_openssl_build(version_file, tests_log)
    missing = set(_selected_nginx_openssl_options(config)) - set(options)
    if missing:
        raise ValueError(f"Selected OpenSSL Configure flags absent: {sorted(missing)}")
    record = {
        "component": "openssl", "source_url": pin[0],
        "source_commit": pin[1],
        "config_sha256": hashlib.sha256(config.read_bytes()).hexdigest(),
        "configure_options": options,
        "result": "passed", "make_test": "passed",
        "proof_scope": "Configured and compiled; make test succeeded, not CMVP certification",
        "recorded_at": datetime.now(timezone.utc).isoformat(),
    }
    _write_evidence(output, record)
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
    ci_dir = os.environ.get("CI_DIR")
    if not ci_dir:
        p.error("CI_DIR must be set by the build orchestrator")
    trusted_ci = Path(ci_dir)
    trusted_names = {
        a.options: "openssl-configure-options.txt",
        a.version: "openssl-version.txt",
        a.tests_log: "openssl-tests.log",
        a.output: OPENSSL_EVIDENCE_NAME,
    }
    if (not trusted_ci.is_absolute() or trusted_ci.resolve() != trusted_ci or
            any(path != trusted_ci / name or path.is_symlink()
                for path, name in trusted_names.items())):
        p.error("OpenSSL proof files must be regular files inside trusted CI_DIR")
    # Only use paths derived from CI_DIR after validating every CLI selector.
    config = root / ".deps/build-flags.conf"
    lock = root / ".deps/deps.lock"
    options = trusted_ci / "openssl-configure-options.txt"
    version = trusted_ci / "openssl-version.txt"
    tests_log = trusted_ci / "openssl-tests.log"
    output = trusted_ci / OPENSSL_EVIDENCE_NAME
    try:
        write_record(config, lock, options, version, tests_log, output)
    except (OSError, ValueError) as exc:
        p.error(str(exc))
    print(f"OpenSSL Configure/make-test evidence: {output}")


if __name__ == "__main__":
    main()
