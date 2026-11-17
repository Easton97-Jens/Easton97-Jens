#!/usr/bin/env python3
"""Compare actual nginx -V with requested configure flags and bind evidence to ELF."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import shlex
import subprocess


def sha256_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def actual_argv(binary):
    result = subprocess.run([str(binary), "-V"], check=True,
                            text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    marker = "configure arguments:"
    if marker not in result.stdout:
        raise SystemExit("nginx -V did not report configure arguments")
    args = result.stdout.split(marker, 1)[1].splitlines()[0]
    return shlex.split(args)


def verify(config, binary, expected_args=None):
    source = Path(__file__).with_name("verify-official-build-flags.py")
    spec = importlib.util.spec_from_file_location("official_options", source)
    if spec is None or spec.loader is None:
        raise SystemExit("Cannot load official build-option checker")
    lib = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lib)
    groups = lib.read_groups(config)
    arguments = actual_argv(binary)
    observed = set(arguments)
    if expected_args is not None:
        expected = expected_args.read_text(encoding="utf-8").splitlines()
        if arguments != expected:
            raise SystemExit(
                "nginx -V differs from the complete recorded configure argv; "
                "refusing stale or incorrect build evidence")
    print("Gruppe\tAngefordert\tTatsaechlich-im-nginx-V\tOption")
    mismatches = []
    for name in ("NGINX_BASE_OPTIONS", "NGINX_MODULE_OPTIONS", "NGINX_PATH_OPTIONS"):
        for enabled, option in groups[name]:
            key = option.split("=", 1)[0]
            found = option in observed if name != "NGINX_PATH_OPTIONS" else any(
                arg.split("=", 1)[0] == key for arg in arguments)
            if enabled and not found:
                mismatches.append(option)
            if not enabled and found:
                mismatches.append("disabled but present: " + option)
            print(f"{name}\t{enabled}\t{int(found)}\t{option}")
    if mismatches:
        raise SystemExit("nginx -V did not match selected options: " + ", ".join(mismatches))
    return arguments


def write_evidence(path, config, binary, lock, arguments):
    pin = None
    for line in lock.read_text(encoding="utf-8").splitlines():
        parts = line.split("\t")
        if len(parts) >= 5 and parts[:2] == ["git", "nginx"] and parts[3] == "commit":
            pin = (parts[2], parts[4])
            break
    if pin is None:
        raise SystemExit("NGINX source is not pinned in deps.lock")
    if not binary.is_file() or binary.is_symlink():
        raise SystemExit("NGINX binary must be a real file for evidence")
    with binary.open("rb") as stream:
        if stream.read(4) != b"\x7fELF":
            raise SystemExit("NGINX build evidence requires an ELF binary")
    evidence = {
        "component": "nginx",
        "result": "passed",
        "source_url": pin[0],
        "source_commit": pin[1],
        "config_sha256": sha256_file(config),
        "binary_path": str(binary.resolve()),
        "binary_sha256": sha256_file(binary),
        "configure_argv": arguments,
        "proof_scope": "nginx -V argument identity after ELF build and prior runtime verification",
        "recorded_at": datetime.now(timezone.utc).isoformat(),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--nginx", type=Path, required=True)
    p.add_argument("--config", type=Path, required=True)
    p.add_argument("--lock", type=Path)
    p.add_argument("--expected-args", type=Path)
    p.add_argument("--evidence-output", type=Path)
    a = p.parse_args()
    if a.evidence_output is not None and (a.lock is None or a.expected_args is None):
        p.error("--evidence-output requires --lock and --expected-args")
    args = verify(a.config, a.nginx, a.expected_args)
    if a.evidence_output is not None:
        write_evidence(a.evidence_output, a.config, a.nginx, a.lock, args)


if __name__ == "__main__":
    main()
