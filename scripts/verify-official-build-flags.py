#!/usr/bin/env python3
"""Check configured NGINX switches against the exact official pinned source."""
import argparse
import os
from pathlib import Path
import re
import subprocess


def fail(message):
    raise SystemExit("Official option check: " + message)


def read_groups(path):
    groups = {}
    current = None
    for n, raw in enumerate(path.read_text().splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        head = re.fullmatch(r"([A-Z][A-Z0-9_]*)=", line)
        if head:
            current = head.group(1)
            groups[current] = []
            continue
        item = re.fullmatch(r"([01])\s+([-A-Za-z0-9_+./=,:@]+)", line)
        if item:
            if current is None:
                fail(f"{path}:{n}: option without group")
            groups[current].append((int(item.group(1)), item.group(2)))
        elif re.fullmatch(r"[A-Z][A-Z0-9_]*=[A-Za-z0-9_./-]+", line):
            current = None
        else:
            fail(f"{path}:{n}: bad line")
    return groups


def pinned_dependencies(path):
    results = {}
    for line in path.read_text().splitlines():
        values = line.split("\t")
        if len(values) >= 5 and values[0] == "git":
            results[values[1]] = (values[2], values[4])
    return results


def official_flags(options):
    # The case arms are authoritative for the pinned NGINX source checkout.
    return set(re.findall(r"(?m)^\s*(--[-a-z0-9_]+)(?:=[^)]*)?\)", options))


def _check_nginx_option(option, on, valid, seen):
    key = option.split("=", 1)[0]
    if key not in valid:
        fail(f"not in official NGINX auto/options: {option}")
    if key in seen:
        fail(f"duplicate NGINX option: {key}")
    seen.add(key)
    forbidden = {"--with-cpp_test_module", "--with-openssl", "--with-openssl-opt",
                 "--with-mail", "--with-mail_ssl_module", "--with-imap",
                 "--with-imap_ssl_module", "--without-pcre", "--without-pcre2",
                 "--without-http_upstream_sticky", "--with-md5-asm",
                 "--with-sha1-asm"}
    if on and (key in forbidden or key.startswith("--without-mail_")):
        fail(f"not supported by private hardened build: {key}")
    rest = option
    placeholders = ("@PREFIX@", "@NGINX_USER@", "@NGINX_GROUP@", "@CC@",
                    "@LIB_CC_FLAGS@", "@NGINX_CC_FLAGS@", "@NGINX_LD_FLAGS@",
                    "@OPENSSL_NGINX_OPTIONS@")
    for allowed in placeholders:
        rest = rest.replace(allowed, "")
    if "@" in rest:
        fail(f"unrecognized placeholder: {option}")


def _check_module_option(on, flag, deps, root):
    prefix = "--add-module=objs/lib/"
    if not flag.startswith(prefix):
        fail(f"invalid module selection: {flag}")
    path = flag[len(prefix):]
    if not re.fullmatch(r"[A-Za-z0-9_.-]+(?:/nginx)?", path):
        fail(f"unsafe module path: {path}")
    name = "njs" if path == "njs/nginx" else path
    if name not in deps:
        fail(f"module not pinned in deps.lock: {name}")
    if not on:
        return None
    if root is not None and not (root / "objs/lib" / path).is_dir():
        fail(f"required pinned module source missing: {path}")
    return path


def verify_config(groups, valid, deps, root=None):
    for group in ("NGINX_BASE_OPTIONS", "NGINX_PATH_OPTIONS", "NGINX_MODULE_OPTIONS"):
        if group not in groups:
            fail(f"missing {group}")
    seen = set()
    for group in ("NGINX_BASE_OPTIONS", "NGINX_PATH_OPTIONS"):
        for on, option in groups[group]:
            _check_nginx_option(option, on, valid, seen)
    requested = set()
    for on, flag in groups["NGINX_MODULE_OPTIONS"]:
        selected = _check_module_option(on, flag, deps, root)
        if selected is not None:
            requested.add(selected)
    if "lua-nginx-module" in requested and "ngx_devel_kit" not in requested:
        fail("Lua requires ngx_devel_kit")
    return len(seen), len(requested)

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--config", type=Path, required=True)
    p.add_argument("--nginx-source", type=Path, required=True)
    p.add_argument("--lock", type=Path, required=True)
    args = p.parse_args()
    root = Path(__file__).resolve().parents[1]
    if (args.config.resolve() != root / ".deps/build-flags.conf" or
            args.lock.resolve() != root / ".deps/deps.lock"):
        fail("Only checked-in flags and pinned dependency lock are allowed")
    groups = read_groups(root / ".deps/build-flags.conf")
    deps = pinned_dependencies(root / ".deps/deps.lock")
    if "nginx" not in deps:
        fail("nginx pin missing")
    origin, sha = deps["nginx"]
    workdir = os.environ.get("WORKDIR")
    if not workdir:
        fail("Trusted WORKDIR is required")
    checkout = Path(workdir) / "nginx"
    if (args.nginx_source != checkout or
            not checkout.is_absolute() or checkout.is_symlink() or
            checkout.resolve() != checkout or
            not (checkout / ".git").is_dir()):
        fail("Unsafe or absent pinned NGINX checkout")
    # Source directory is cwd, not a possibly hostile Git command-line argument.
    actual_sha = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=checkout, text=True).strip()
    actual_origin = subprocess.check_output(
        ["git", "remote", "get-url", "origin"], cwd=checkout, text=True).strip()
    if actual_sha != sha or actual_origin != origin:
        fail("source checkout differs from pinned official NGINX")
    options_file = checkout / "auto/options"
    if options_file.is_symlink() or not options_file.is_file():
        fail("Pinned auto/options is not a regular file")
    valid = official_flags(options_file.read_text())
    n, m = verify_config(groups, valid, deps, checkout)
    print("Quelle\tCommit\tCore/Pfade\tGewählte Module")
    print(f"{origin}\t{sha}\t{n}\t{m}")


if __name__ == "__main__":
    main()
