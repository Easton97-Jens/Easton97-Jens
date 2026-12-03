#!/usr/bin/env python3
"""Compare actual nginx -V with requested configure flags and bind evidence to ELF."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
import stat
from pathlib import Path
import shlex
import subprocess


def sha256_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def actual_argv(binary):
    binary = Path(binary)
    # Never execute an arbitrary path presented as --nginx. The caller supplies
    # its validated private installation prefix (defaults to /opt/nginx).
    prefix = Path(os.environ.get("PREFIX", "/opt/nginx"))
    if (not prefix.is_absolute() or prefix.resolve() != prefix or
            binary != prefix / "sbin/nginx" or
            not binary.is_file() or binary.is_symlink() or
            binary.resolve() != binary or not os.access(binary, os.X_OK)):
        raise SystemExit("NGINX verification requires the trusted installed sbin/nginx")
    # The binary and all its ancestors must be root-owned and non-writable
    # by unprivileged users. A forged ELF inside /tmp/sbin is not trustworthy.
    current = binary
    while True:
        info = current.stat()
        if info.st_uid != 0 or stat.S_IMODE(info.st_mode) & 0o022:
            raise SystemExit("NGINX verification refuses an untrusted installation path")
        if current == current.parent:
            break
        current = current.parent
    with binary.open("rb") as stream:
        if stream.read(4) != b"\x7fELF":
            raise SystemExit("NGINX executable is not a regular ELF")
    result = subprocess.run([str(binary), "-V"], check=True, timeout=30,
                            text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    marker = "configure arguments:"
    if marker not in result.stdout:
        raise SystemExit("nginx -V did not report configure arguments")
    args = result.stdout.split(marker, 1)[1].splitlines()[0]
    return shlex.split(args)


def _load_official_groups(config):
    source = Path(__file__).with_name("verify-official-build-flags.py")
    spec = importlib.util.spec_from_file_location("official_options", source)
    if spec is None or spec.loader is None:
        raise SystemExit("Cannot load official build-option checker")
    lib = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lib)
    return lib.read_groups(config)


def _check_expected_args(arguments, expected_args):
    if expected_args is None:
        return
    expected = expected_args.read_text(encoding="utf-8").splitlines()
    if arguments != expected:
        raise SystemExit(
            "nginx -V differs from the complete recorded configure argv; "
            "refusing stale or incorrect build evidence")


def _option_present(name, option, observed, arguments):
    if name == "NGINX_PATH_OPTIONS":
        key = option.split("=", 1)[0]
        return any(arg.split("=", 1)[0] == key for arg in arguments)
    return option in observed


def _check_selected_args(groups, arguments):
    observed = set(arguments)
    mismatches = []
    print("Gruppe\tAngefordert\tTatsaechlich-im-nginx-V\tOption")
    for name in ("NGINX_BASE_OPTIONS", "NGINX_MODULE_OPTIONS", "NGINX_PATH_OPTIONS"):
        for enabled, option in groups[name]:
            found = _option_present(name, option, observed, arguments)
            if bool(enabled) != found:
                mismatches.append(option if enabled else "disabled but present: " + option)
            print(f"{name}\t{enabled}\t{int(found)}\t{option}")
    if mismatches:
        raise SystemExit("nginx -V did not match selected options: " + ", ".join(mismatches))


def verify(config, binary, expected_args=None):
    groups = _load_official_groups(config)
    arguments = actual_argv(binary)
    _check_expected_args(arguments, expected_args)
    _check_selected_args(groups, arguments)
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
    if (not path.is_absolute() or path.is_symlink() or
            path.resolve() != path):
        raise SystemExit("Unsafe NGINX proof output path")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")


def _validate_evidence_arguments(args, parser):
    if args.evidence_output is None:
        return
    if args.lock is None or args.expected_args is None:
        parser.error("--evidence-output requires --lock and --expected-args")
    ci_dir = os.environ.get("CI_DIR")
    if not ci_dir:
        parser.error("CI_DIR must come from the build orchestrator")
    trusted_ci = Path(ci_dir)
    if (not trusted_ci.is_absolute() or trusted_ci.resolve() != trusted_ci or
            args.expected_args != trusted_ci / "nginx-configure-options.txt" or
            args.evidence_output != trusted_ci / "nginx-binary-evidence.json" or
            args.expected_args.is_symlink() or args.evidence_output.is_symlink()):
        parser.error("Evidence must use regular files in the trusted CI_DIR")


def _select_evidence_paths(args):
    if args.evidence_output is None:
        return None, None
    ci = Path(os.environ["CI_DIR"])
    return (ci / "nginx-configure-options.txt",
            ci / "nginx-binary-evidence.json")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--nginx", type=Path, required=True)
    p.add_argument("--config", type=Path, required=True)
    p.add_argument("--lock", type=Path)
    p.add_argument("--expected-args", type=Path)
    p.add_argument("--evidence-output", type=Path)
    a = p.parse_args()
    root = Path(__file__).resolve().parents[1]
    if a.config.resolve() != root / ".deps/build-flags.conf":
        p.error("Only checked-in build-flags.conf is allowed")
    if a.lock is not None and a.lock.resolve() != root / ".deps/deps.lock":
        p.error("Only the pinned deps.lock is allowed")
    _validate_evidence_arguments(a, p)
    # The arguments are only validated selectors. Reconstruct all inputs from
    # the trusted installation and CI directory, not from supplied path strings.
    config = root / ".deps/build-flags.conf"
    binary = Path(os.environ.get("PREFIX", "/opt/nginx")) / "sbin/nginx"
    if a.nginx != binary:
        p.error("--nginx must match the installed NGINX at PREFIX/sbin/nginx")
    expected, output = _select_evidence_paths(a)
    arguments = verify(config, binary, expected)
    if output is not None:
        write_evidence(output, config, binary, root / ".deps/deps.lock", arguments)


if __name__ == "__main__":
    main()
