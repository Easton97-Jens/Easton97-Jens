#!/usr/bin/env python3
"""Compare actual nginx -V configure flags with requested 0/1 selections."""
import argparse
from pathlib import Path
import shlex
import subprocess
import importlib.util


def actual_argv(binary):
    result = subprocess.run([str(binary), "-V"], check=True,
                            text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    marker = "configure arguments:"
    if marker not in result.stdout:
        raise SystemExit("nginx -V did not report configure arguments")
    args = result.stdout.split(marker, 1)[1].splitlines()[0]
    return shlex.split(args)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--nginx", type=Path, required=True)
    p.add_argument("--config", type=Path, required=True)
    a = p.parse_args()
    source = Path(__file__).with_name("verify-official-build-flags.py")
    spec = importlib.util.spec_from_file_location("official_options", source)
    if spec is None or spec.loader is None:
        raise SystemExit("Cannot load official build-option checker")
    lib = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lib)
    groups = lib.read_groups(a.config)
    actual = set(actual_argv(a.nginx))
    print("Gruppe\tAngefordert\tTatsaechlich-im-nginx-V\tOption")
    mismatches = []
    for name in ("NGINX_BASE_OPTIONS", "NGINX_MODULE_OPTIONS",
                 "NGINX_PATH_OPTIONS"):
        for enabled, option in groups[name]:
            key = option.split("=", 1)[0]
            found = option in actual if name != "NGINX_PATH_OPTIONS" else any(
                arg.split("=", 1)[0] == key for arg in actual)
            if enabled and not found:
                mismatches.append(option)
            if not enabled and found:
                mismatches.append("disabled but present: " + option)
            print(f"{name}\t{enabled}\t{int(found)}\t{option}")
    if mismatches:
        raise SystemExit("NGINX -V did not match selected options: " + ", ".join(mismatches))


if __name__ == "__main__":
    main()
