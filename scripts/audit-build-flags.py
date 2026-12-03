#!/usr/bin/env python3
"""Build an honest per-option official-source/compatibility/evidence report.

This report never equates "accepted by configure" with a successful build.
No network calls; optional source checkouts must match deps.lock exactly.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import os
import shlex
import subprocess
import sys
import tempfile

DEFAULT_CXX = "clang++"
FLAGS_PATH = ".deps/build-flags.conf"
LOCK_PATH = ".deps/deps.lock"
REPORT_NAME = "build-flags-audit.json"

NGINX_GROUPS = {"NGINX_BASE_OPTIONS", "NGINX_PATH_OPTIONS"}
OPENSSL_GROUPS = {"OPENSSL_TEST_ENABLE_OPTIONS", "OPENSSL_TEST_DISABLE_OPTIONS",
                  "OPENSSL_UNBOUND_OPTIONS", "OPENSSL_NGINX_OPTIONS"}
COMPILER_GROUPS = {"BUILD_CC_OPT", "NGINX_CC_EXTRA", "BUILD_LD_OPT"}
TOOLCHAINS = {
    "GO": ("https://go.googlesource.com/go", "https://go.dev/doc/install/source"),
    "PYTHON": ("https://github.com/python/cpython.git",
               "https://docs.python.org/3/using/unix.html"),
}
BLOCKED = {
    "--with-cpp_test_module", "--with-openssl", "--with-openssl-opt",
    "--with-mail", "--with-mail_ssl_module", "--with-imap",
    "--with-imap_ssl_module", "--without-pcre", "--without-pcre2",
    "--without-http_upstream_sticky", "--with-md5-asm", "--with-sha1-asm",
}

REQUIREMENTS = {
    "--with-http_ssl_module": ["OpenSSL (private pinned build)"],
    "--with-http_v3_module": ["QUIC-capable OpenSSL", "UDP support"],
    "--with-http_xslt_module": ["libxml2-dev", "libxslt1-dev"],
    "--with-http_image_filter_module": ["libgd-dev"],
    "--with-http_geoip_module": ["MaxMindDB or GeoIP Legacy"],
    "--with-stream_geoip_module": ["MaxMindDB or GeoIP Legacy"],
    "--with-http_perl_module": ["Perl", "libperl-dev"],
    "--with-libatomic": ["libatomic-ops-dev"],
    "--with-pcre": ["pinned PCRE2 source"],
    "--with-zlib": ["pinned zlib sources"],
    "--add-module=objs/lib/lua-nginx-module": ["LuaJIT", "ngx_devel_kit"],
    "--add-module=objs/lib/ModSecurity-nginx": ["ModSecurity"],
    "--add-module=objs/lib/nginx-acme": ["Rust compiler"],
    "--add-module=objs/lib/ngx_http_geoip2_module": ["libmaxminddb-dev"],
    "--add-module=objs/lib/njs/nginx": ["pinned njs source"],
}

def policy_status(flag):
    key = flag.split("=", 1)[0]
    if key in BLOCKED or key.startswith("--without-mail_"):
        return "blocked"
    return "conditional" if key in REQUIREMENTS or flag in REQUIREMENTS else "allowed"


def require(condition, explanation):
    if not condition:
        raise ValueError(explanation)


def groups_and_scalars(path):
    groups = {}
    scalars = {}
    current = None
    for n, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        clean = raw.split("#", 1)[0].strip()
        if not clean:
            continue
        heading = re.fullmatch(r"([A-Z][A-Z0-9_]*)=", clean)
        if heading:
            current = heading.group(1)
            require(current not in groups, f"Duplicate flag group at line {n}")
            groups[current] = []
            continue
        item = re.fullmatch(r"([01])\s+([-A-Za-z0-9_+./=,:@]+)", clean)
        if item:
            require(current is not None, f"Flag without group at line {n}")
            groups[current].append((bool(int(item.group(1))), item.group(2),
                                    raw.partition("#")[2].strip()))
            continue
        scalar = re.fullmatch(r"([A-Z][A-Z0-9_]*)=([A-Za-z0-9_./-]+)", clean)
        if scalar:
            require(scalar.group(1) not in scalars,
                    f"Duplicate scalar at line {n}")
            scalars[scalar.group(1)] = scalar.group(2)
            current = None
            continue
        raise ValueError(f"Unsupported flag configuration syntax at line {n}")
    return groups, scalars


def read_pins(path):
    pins = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        if raw.startswith("git\t"):
            parts = raw.split("\t")
            require(len(parts) >= 5 and parts[3] == "commit", "Bad deps.lock")
            pins[parts[1]] = (parts[2], parts[4])
    require("nginx" in pins and "openssl" in pins, "Missing nginx/OpenSSL pins")
    return pins


def source_checked(directory, pin):
    if directory is None:
        return False
    directory = Path(directory)
    require(directory.is_absolute() and directory.resolve() == directory and
            not directory.is_symlink() and (directory / ".git").is_dir(),
            f"Unsafe or missing pinned source checkout: {directory}")
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"],
                                  cwd=directory, text=True).strip()
    url = subprocess.check_output(["git", "remote", "get-url", "origin"],
                                  cwd=directory, text=True).strip()
    require((url, sha) == pin, f"Checkout origin/revision mismatch: {directory}")
    return True


def read_nginx_evidence(path):
    if path is None:
        return {}
    require(path.is_file(), f"Missing nginx -V verification report: {path}")
    rows = {}
    for line in path.read_text(encoding="utf-8").splitlines()[1:]:
        cells = line.split("\t", 3)
        require(len(cells) == 4, "Bad nginx evidence TSV")
        name, selected, observed, option = cells
        require(selected in ("0", "1") and observed in ("0", "1"),
                "Invalid nginx evidence state")
        rows[(name, option)] = (selected == "1", observed == "1")
    return rows


def read_nginx_binary_evidence(path, config, pin, expected_binary=None):
    """Validate a built ELF's digest and exact configure argv before granting proof."""
    if path is None:
        return None
    require(path.is_file(), f"Missing NGINX binary evidence: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    require(data.get("component") == "nginx" and data.get("result") == "passed",
            "Invalid NGINX evidence result")
    require(data.get("source_url") == pin[0] and data.get("source_commit") == pin[1],
            "NGINX evidence was built from a different pinned source")
    require(data.get("config_sha256") == hashlib.sha256(config.read_bytes()).hexdigest(),
            "NGINX evidence config hash mismatch")
    # The evidence file cannot designate an arbitrary program for execution.
    require(expected_binary is not None,
            "An independently selected NGINX binary is required")
    binary = Path(expected_binary)
    require(binary.is_absolute() and not binary.is_symlink() and
            binary.resolve() == binary and binary.is_file(),
            "Trusted NGINX ELF is missing or unsafe")
    require(data.get("binary_path") == str(binary),
            "NGINX evidence names a different executable than the trusted binary")
    with binary.open("rb") as stream:
        require(stream.read(4) == b"\x7fELF", "NGINX proof requires an ELF executable")
    require(hashlib.sha256(binary.read_bytes()).hexdigest() == data.get("binary_sha256"),
            "NGINX binary digest changed since evidence capture")
    actual = subprocess.run([str(binary), "-V"], check=True, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            timeout=30)
    require("configure arguments:" in actual.stdout, "NGINX -V missing from evidence")
    args = shlex.split(actual.stdout.split("configure arguments:", 1)[1].splitlines()[0])
    require(args == data.get("configure_argv"), "NGINX ELF configure argv mismatch")
    return data


def probe_flag(flag, compiler, cpp, linker):
    # CLI inputs only select from literal system compiler commands.
    # Do not forward a CLI-supplied executable path to subprocess.
    drivers = {
        "clang": "clang", DEFAULT_CXX: DEFAULT_CXX,
        "gcc": "gcc", "g++": "g++", "cc": "cc", "c++": "c++",
    }
    selected = (drivers.get(str(compiler)), drivers.get(str(cpp)))
    if any(item is None for item in selected):
        return False, "Compiler must be a supported system driver"
    compiler, cpp = selected
    source = "int main(void) {return 0;}\n"
    with tempfile.TemporaryDirectory() as temp:
        for tool, lang in ((compiler, "c"), (cpp, "c++")):
            args = [tool, "-Werror", "-x", lang, "-", "-o", str(Path(temp) / "test")]
            if not linker:
                args.extend(["-c", flag])
            else:
                args.append(flag)
            try:
                result = subprocess.run(args, input=source, text=True,
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                        timeout=30, check=False)
            except (OSError, subprocess.TimeoutExpired) as exc:
                return False, str(exc)
            if result.returncode:
                return False, result.stderr.strip()[-500:]
    return True, "Compiler- und Linker-Probekompilierung bestanden"


def toolchain_proof(component, scalar, evidence_dir, config_sha256=None):
    if evidence_dir is None:
        return None
    require(re.fullmatch(r"[0-9a-fA-F]{40}", scalar) is not None,
            "Toolchain proof needs a full pinned source SHA")
    candidates = sorted(evidence_dir.glob(
        f"{component.lower()}-{scalar}-*/build-evidence.json"))
    found = [path for path in candidates if path.is_file()]
    # A symlink inside the evidence tree must never redirect file reads
    # outside the trusted toolchain-source build directory.
    require(all(not path.is_symlink() and path.resolve().is_relative_to(
        evidence_dir.resolve()) for path in found),
        "Unsafe toolchain evidence path")
    if not found:
        stale = list(evidence_dir.glob(
            f"{component.lower()}-*/build-evidence.json"))
        require(not stale, "No build evidence matches the selected pinned source")
        return None
    require(len(found) == 1, "Ambiguous toolchain evidence revisions")
    path = found[0]
    data = json.loads(path.read_text(encoding="utf-8"))
    require(data.get("component") == component.lower(), "Wrong toolchain evidence")
    require(data.get("source_commit") == scalar, "Outdated toolchain evidence SHA")
    require(data.get("source_url") == TOOLCHAINS[component][0],
            "Toolchain proof source URL is not official")
    if config_sha256 is not None:
        require(data.get("config_sha256") == config_sha256,
                "Toolchain proof belongs to a different flag configuration")
    # Derive the path from the trusted source-build layout, never from JSON.
    if component == "GO":
        binary = path.parent / "source/bin/go"
    elif component == "PYTHON":
        version = data.get("python_version")
        require(isinstance(version, str) and
                re.fullmatch(r"3\.\d+", version, flags=re.ASCII) is not None,
                "Invalid pinned Python interpreter version")
        binary = path.parent / "install/bin" / f"python{version}"
    else:
        raise ValueError("Unsupported toolchain proof component")
    require(data.get("binary_path") == str(binary),
            "Toolchain evidence path differs from the trusted build layout")
    require(binary.is_file() and not binary.is_symlink(),
            "Built toolchain binary missing or is a symlink")
    require(binary.resolve().is_relative_to(path.resolve().parent),
            "Built toolchain binary is outside its source-build evidence directory")
    digest = hashlib.sha256(binary.read_bytes()).hexdigest()
    require(data.get("binary_sha256") == digest,
            "Toolchain binary changed since successful source build")
    require(data.get("result") == "passed" and data.get("smoke_test") == "passed",
            "Toolchain proof lacks a successful smoke test")
    source_patches = None
    if component == "GO":
        patch_description = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("apply-go-source-patches.py")),
             "--verify", "--source", str(path.parent / "source"), "--commit", scalar],
            check=False, capture_output=True, text=True)
        require(patch_description.returncode == 0,
                "Toolchain Go source verification failed: " + patch_description.stderr.strip())
        source_patches = json.loads(patch_description.stdout)
        require(data.get("source_patches") == source_patches,
                "Toolchain proof differs from the reviewed Go source patches")
    return {"type": "source_build_and_smoke", "result": "passed",
            "path": str(path), "binary_sha256": digest,
            "source_patches": source_patches,
            "full_tests": data.get("full_test", "not_run")}


def _module_reference(option, enabled, pins, has_nginx, nginx_source):
    prefix = "--add-module=objs/lib/"
    require(option.startswith(prefix), f"Bad external module: {option}")
    suffix = option[len(prefix):]
    # Configuration is treated as data even when checked into the repository.
    # Never let module names become traversal components in checkout paths.
    require(re.fullmatch(r"[A-Za-z0-9_.-]+(?:/nginx)?", suffix) is not None and
            suffix not in {".", ".."} and not suffix.startswith(".."),
            f"Unsafe external module path: {suffix}")
    name = "njs" if suffix == "njs/nginx" else suffix
    require(name in pins, f"Missing pinned module source: {name}")
    url, revision = pins[name]
    src = f"{url.removesuffix('.git')}/tree/{revision}"
    status = "revision_pinned_not_compatibility_proof"
    if has_nginx and enabled:
        relative = "njs" if suffix == "njs/nginx" else suffix
        source_checked(nginx_source / "objs/lib" / relative, pins[name])
        status = "module_checkout_revision_verified"
    return src, src, "pinned_third_party_not_official_nginx", status


def _compiler_reference(option, group):
    if option.startswith("-D_FORTIFY_SOURCE"):
        return ("https://sourceware.org/glibc/manual/latest/html_node/Source-Fortification.html",
                "https://clang.llvm.org/docs/ClangCommandLineReference.html",
                "official_glibc_and_compiler_docs", "documentation_reference")
    if group == "BUILD_LD_OPT":
        return ("https://sourceware.org/binutils/docs/ld/Options.html",
                "https://lld.llvm.org/",
                "official_compiler_and_linker_docs", "documentation_reference")
    return ("https://clang.llvm.org/docs/ClangCommandLineReference.html",
            "https://gcc.gnu.org/onlinedocs/gcc/Option-Summary.html",
            "official_compiler_docs", "documentation_reference")


def _option_reference(group, option, enabled, context):
    nginx_pin = context["nginx_pin"]
    openssl_pin = context["openssl_pin"]
    if group in NGINX_GROUPS:
        key = option.split("=", 1)[0]
        valid = context["available"]
        if valid is not None:
            require(key in valid, f"Not in pinned NGINX auto/options: {key}")
        return (f"{nginx_pin[0].removesuffix('.git')}/blob/{nginx_pin[1]}/auto/options",
                "https://nginx.org/en/docs/configure.html",
                "official_nginx",
                "syntax_verified" if valid is not None else "source_referenced")
    if group == "NGINX_MODULE_OPTIONS":
        return _module_reference(option, enabled, context["pins"],
                                 context["has_nginx"], context["nginx_source"])
    if group in OPENSSL_GROUPS:
        base = f"{openssl_pin[0].removesuffix('.git')}/blob/{openssl_pin[1]}"
        return (base + "/Configure", base + "/INSTALL.md", "official_openssl",
                "source_revision_verified" if context["has_openssl"]
                else "source_referenced")
    if group in COMPILER_GROUPS:
        return _compiler_reference(option, group)
    if group == "NGINX_FEATURE_SWITCHES":
        return ("https://github.com/Easton97-Jens/Easton97-Jens/blob/codex/native-nginx-fips-otel-20261116/scripts/build-nginx.sh",
                "https://nginx.org/en/docs/configure.html",
                "project_local_switch_not_nginx_official_flag", "project_implementation")
    raise ValueError(f"Unmapped option group: {group}")


def _nginx_option_evidence(group, option, key, context):
    evidence = context["nginx_evidence"].get((group, option))
    if evidence is None:
        return None, "not_verified_by_build"
    require(evidence[0], "Evidence configuration does not match")
    if not evidence[1]:
        return None, "not_verified_by_build"
    elf = context["nginx_binary_proof"]
    if elf is None:
        return None, "nginx_v_report_without_elf_evidence"
    recorded_argv = elf["configure_argv"]
    if group == "NGINX_PATH_OPTIONS":
        observed = any(arg.split("=", 1)[0] == key for arg in recorded_argv)
    else:
        observed = option in recorded_argv
    require(observed,
            f"NGINX status row cannot invent an absent ELF argument: {option}")
    proof = {
        "type": "verified_nginx_ELF_and_V", "result": "passed",
        "path": str(context["nginx_binary_evidence"]),
        "binary_sha256": elf["binary_sha256"],
        "scope": "actual ELF and configure argv, not runtime module smoke test",
    }
    if os.environ.get("GITHUB_RUN_ID") and os.environ.get("GITHUB_REPOSITORY"):
        proof["ci_url"] = (
            "https://github.com/" + os.environ["GITHUB_REPOSITORY"] +
            "/actions/runs/" + os.environ["GITHUB_RUN_ID"])
    return proof, "selected_present_in_verified_nginx_elf"


def _option_proof(group, option, enabled, key, context):
    if not enabled:
        return None, "not_requested"
    if key in BLOCKED or key.startswith("--without-mail_"):
        return None, "blocked_by_hardening_policy"
    if group in NGINX_GROUPS or group == "NGINX_MODULE_OPTIONS":
        return _nginx_option_evidence(group, option, key, context)
    openssl = context["openssl_proof"]
    if group == "OPENSSL_NGINX_OPTIONS" and openssl is not None:
        if option in openssl.get("configure_options", []):
            return ({
                "type": "openssl_Configure_and_make_test",
                "result": "passed",
                "path": str(context["openssl_evidence"]),
                "scope": "compiled plus tests; not FIPS validation",
            }, "openssl_compiled_and_make_test_passed")
    if group in COMPILER_GROUPS and context["compiler_probe"]:
        ok, message = probe_flag(option, context["cc"], context["cxx"],
                                 group == "BUILD_LD_OPT")
        return ({
            "type": "C_and_CXX_compile", "result": "passed" if ok else "failed",
            "message": message,
        }, "compiler_probe_passed" if ok else "compiler_probe_failed")
    return None, "not_verified_by_build"


def _selected_option_row(group, option, enabled, note, context):
    key = option.split("=", 1)[0]
    src, docs, category, status = _option_reference(group, option, enabled, context)
    policy = policy_status(option)
    if enabled and policy == "blocked":
        raise ValueError(f"Blocked option selected: {option}")
    proof, compatibility = _option_proof(group, option, enabled, key, context)
    return {
        "group": group, "flag": option, "selected": enabled,
        "description": note, "source_type": category,
        "source_url": src, "official_documentation": docs,
        "source_validation": status, "compatibility": compatibility,
        "policy_status": policy,
        "requirements": REQUIREMENTS.get(option, REQUIREMENTS.get(key, [])),
        "successful_build_evidence": proof,
    }


def _toolchain_rows(scalars, toolchain_evidence, config_digest):
    rows = []
    for component, (url, docs) in TOOLCHAINS.items():
        mode = scalars[f"{component}_MODE"]
        sha = scalars[f"{component}_SOURCE_COMMIT"]
        if mode == "system":
            compatibility = "not_requested"
        elif mode == "source":
            compatibility = "requires_source_build"
        else:
            compatibility = "requires_custom_binary"
        proof = None
        if mode == "source":
            proof = toolchain_proof(component, sha, toolchain_evidence, config_digest)
        rows.append({
            "component": component.lower(), "mode": mode,
            "source_url": url, "documentation": docs,
            "pinned_source_commit": sha, "compatibility": compatibility,
            "successful_build_evidence": proof,
        })
    return rows


def _nginx_flag_source(nginx_source, nginx_pin):
    if not source_checked(nginx_source, nginx_pin):
        return None
    options_file = nginx_source / "auto/options"
    require(options_file.is_file() and not options_file.is_symlink(),
            "Unsafe NGINX auto/options file")
    options = options_file.read_text(encoding="utf-8")
    return set(re.findall(r"(?m)^\s*(--[-a-z0-9_]+)(?:=[^)]*)?\)", options))


def _recorded_openssl_proof(openssl_evidence, openssl_pin, config_digest):
    if openssl_evidence is None:
        return None
    require(openssl_evidence.is_file(), "Missing OpenSSL build evidence")
    proof = json.loads(openssl_evidence.read_text())
    require(proof.get("source_commit") == openssl_pin[1],
            "OpenSSL evidence revision does not match pinned source")
    require(proof.get("config_sha256") == config_digest,
            "OpenSSL evidence does not match current flag configuration")
    require(proof.get("result") == "passed" and proof.get("make_test") == "passed",
            "OpenSSL Configure/make-test evidence incomplete")
    return proof


def build_report(config, lock, nginx_source=None, openssl_source=None,
                 nginx_status=None, compiler_probe=False, cc="clang",
                 cxx=DEFAULT_CXX, toolchain_evidence=None, openssl_evidence=None,
                 nginx_binary_evidence=None, nginx_binary=None):
    groups, scalars = groups_and_scalars(config)
    required = (NGINX_GROUPS | OPENSSL_GROUPS | COMPILER_GROUPS |
                {"NGINX_MODULE_OPTIONS", "NGINX_FEATURE_SWITCHES"})
    require(required.issubset(groups), "Missing option groups")
    require(all(f"{name}_MODE" in scalars and f"{name}_SOURCE_COMMIT" in scalars
                for name in TOOLCHAINS), "Missing Go/Python source configuration")
    pins = read_pins(lock)
    nginx_pin, openssl_pin = pins["nginx"], pins["openssl"]
    available = _nginx_flag_source(nginx_source, nginx_pin)
    has_openssl = source_checked(openssl_source, openssl_pin)
    nginx_evidence = read_nginx_evidence(nginx_status)
    nginx_binary_proof = read_nginx_binary_evidence(
        nginx_binary_evidence, config, nginx_pin, nginx_binary)
    require(nginx_binary_proof is None or nginx_status is not None,
            "NGINX ELF evidence requires matching option-status TSV")
    config_digest = hashlib.sha256(config.read_bytes()).hexdigest()
    openssl_proof = _recorded_openssl_proof(
        openssl_evidence, openssl_pin, config_digest)
    context = {
        "nginx_pin": nginx_pin, "openssl_pin": openssl_pin,
        "pins": pins, "nginx_source": nginx_source,
        "has_nginx": available is not None, "has_openssl": has_openssl,
        "available": available, "nginx_evidence": nginx_evidence,
        "nginx_binary_proof": nginx_binary_proof,
        "nginx_binary_evidence": nginx_binary_evidence,
        "openssl_proof": openssl_proof, "openssl_evidence": openssl_evidence,
        "compiler_probe": compiler_probe, "cc": cc, "cxx": cxx,
    }
    options = [
        _selected_option_row(group, option, enabled, note, context)
        for group, entries in groups.items()
        for enabled, option, note in entries
    ]
    toolchains = _toolchain_rows(scalars, toolchain_evidence, config_digest)
    summary = Counter(row["compatibility"] for row in options)
    summary["total_options"] = len(options)
    summary["selected_options"] = sum(row["selected"] for row in options)
    summary["with_successful_evidence"] = sum(
        row["successful_build_evidence"] is not None and
        row["successful_build_evidence"]["result"] == "passed" for row in options)
    return {
        "format_version": 1, "generated_utc": datetime.now(timezone.utc).isoformat(),
        "configuration": str(config), "config_sha256": config_digest,
        "nginx_pin": {"url": nginx_pin[0], "sha": nginx_pin[1]},
        "openssl_pin": {"url": openssl_pin[0], "sha": openssl_pin[1]},
        "report_semantics": (
            "A source link or accepted flag is NOT proof of successful compilation. "
            "A disabled option has no build evidence. Compiler probes prove flags "
            "are accepted, not runtime or security validation."),
        "summary": dict(summary), "options": options, "toolchains": toolchains,
    }

def _write_guarded(path, content):
    """Write a fixed leaf name through a no-follow directory handle."""
    require(path.is_absolute() and path.resolve() == path and
            not path.is_symlink() and re.fullmatch(r"[A-Za-z0-9_.-]+", path.name),
            "Refusing an unsafe report output")
    path.parent.mkdir(parents=True, exist_ok=True)
    require(path.parent.resolve() == path.parent and not path.parent.is_symlink(),
            "Refusing a symlinked output directory")
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fd = os.open(path.name, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW,
                     0o600, dir_fd=directory)
        with os.fdopen(fd, "w", encoding="utf-8") as report_file:
            report_file.write(content)
    finally:
        os.close(directory)


def write_outputs(report, output):
    output = Path(output)
    require(output.is_absolute() and output.resolve() == output,
            "Refusing unsafe report path")
    _write_guarded(output, json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    tsv = output.with_suffix(".tsv")
    rows = ["Gruppe\tAngefordert\tKompatibilitaet\tBuildnachweis\tFlag\tOffizielle_Quelle"]
    for entry in report["options"]:
        proof = entry["successful_build_evidence"]
        rows.append("\t".join([
            entry["group"], "1" if entry["selected"] else "0",
            entry["compatibility"], (proof["result"] if proof else "nicht_vorhanden"),
            entry["flag"], entry["source_url"]]))
    _write_guarded(tsv, "\n".join(rows) + "\n")
    return tsv


def _parse_cli(root):
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=root / FLAGS_PATH)
    parser.add_argument("--lock", type=Path, default=root / LOCK_PATH)
    parser.add_argument("--nginx-source", type=Path)
    parser.add_argument("--openssl-source", type=Path)
    parser.add_argument("--nginx-status", type=Path)
    parser.add_argument("--nginx-binary-evidence", type=Path)
    parser.add_argument("--nginx-binary", type=Path)
    parser.add_argument("--toolchain-evidence", type=Path)
    parser.add_argument("--openssl-evidence", type=Path)
    parser.add_argument("--probe-compiler", action="store_true")
    parser.add_argument("--cc", default="clang")
    parser.add_argument("--cxx", default=DEFAULT_CXX)
    parser.add_argument("--output", type=Path, default=root / ".build" / REPORT_NAME)
    return parser, parser.parse_args()


def _trusted_build_paths(args):
    workdir = os.environ.get("WORKDIR")
    ci_dir = os.environ.get("CI_DIR")
    require(workdir is not None and ci_dir is not None,
            "Build audit requires trusted WORKDIR and CI_DIR")
    workspace = Path(workdir)
    ci = Path(ci_dir)
    require(workspace.is_absolute() and workspace.resolve() == workspace and
            ci.is_absolute() and ci.resolve() == ci,
            "Unsafe build or CI directory")
    checkout = workspace / "nginx"
    require(args.nginx_source == checkout and
            checkout.is_absolute() and checkout.resolve() == checkout,
            "Unsafe NGINX source checkout")
    require(args.openssl_source == workspace / "deps-src/openssl",
            "OpenSSL source path is not the trusted checkout")
    output = ci / REPORT_NAME
    require(args.output == output, "Audit output must match the trusted CI directory")
    selected = (
        (args.openssl_evidence, "openssl-build-evidence.json"),
        (args.nginx_status, "nginx-feature-status.tsv"),
        (args.nginx_binary_evidence, "nginx-binary-evidence.json"),
    )
    for submitted, filename in selected:
        if submitted is not None:
            require(submitted == ci / filename and not submitted.is_symlink(),
                    f"Unsafe or unexpected audit evidence path: {filename}")
    toolchain_root = None
    if args.toolchain_evidence is not None:
        toolchain_root = workspace.parent / "toolchain-sources"
        require(args.toolchain_evidence == toolchain_root and
                toolchain_root.resolve() == toolchain_root,
                "Untrusted toolchain build-evidence directory")
    nginx_binary = None
    if args.nginx_binary_evidence is not None:
        nginx_binary = Path(os.environ["PREFIX"]) / "sbin/nginx"
        require(args.nginx_binary == nginx_binary,
                "NGINX binary must match trusted installed prefix")
    return {
        "checkout": checkout,
        "openssl_checkout": workspace / "deps-src/openssl",
        "status": ci / "nginx-feature-status.tsv" if args.nginx_status else None,
        "binary_evidence": (ci / "nginx-binary-evidence.json"
                            if args.nginx_binary_evidence else None),
        "openssl_evidence": (ci / "openssl-build-evidence.json"
                             if args.openssl_evidence else None),
        "toolchain_evidence": toolchain_root,
        "nginx_binary": nginx_binary,
        "output": output,
    }


def _standalone_output(args, root):
    default = root / ".build" / REPORT_NAME
    runner = os.environ.get("RUNNER_TEMP")
    if args.output == default:
        return default
    require(runner is not None, "Standalone audit output must be in .build or RUNNER_TEMP")
    runner_path = Path(runner)
    require(runner_path.is_absolute() and runner_path.resolve() == runner_path,
            "Untrusted runner temporary directory")
    selected = runner_path / REPORT_NAME
    require(args.output == selected, "Standalone audit output must be .build or RUNNER_TEMP")
    return selected


def _select_paths(args, root):
    require(args.config == root / FLAGS_PATH and args.lock == root / LOCK_PATH,
            "Only checked-in build flags and dependency pins are accepted")
    require(not args.config.is_symlink() and not args.lock.is_symlink(),
            "Build inputs cannot be symlinks")
    require(args.nginx_binary_evidence is None or args.nginx_binary is not None,
            "NGINX ELF evidence requires an independent --nginx-binary")
    paths = {
        "checkout": None,
        "openssl_checkout": None,
        "status": None,
        "binary_evidence": None,
        "openssl_evidence": None,
        "toolchain_evidence": None,
        "nginx_binary": None,
    }
    if args.nginx_source is not None:
        paths.update(_trusted_build_paths(args))
    else:
        paths["output"] = _standalone_output(args, root)
    return paths


def _run_audit(args, root):
    paths = _select_paths(args, root)
    cc = os.environ.get("CC", "clang")
    cxx = os.environ.get("CXX", DEFAULT_CXX)
    require(args.cc == cc and args.cxx == cxx,
            "Compiler options must match the configured build environment")
    data = build_report(root / FLAGS_PATH, root / LOCK_PATH,
                        paths["checkout"], paths["openssl_checkout"],
                        paths["status"], args.probe_compiler, cc, cxx,
                        paths["toolchain_evidence"], paths["openssl_evidence"],
                        paths["binary_evidence"], paths["nginx_binary"])
    output = paths["output"]
    tsv = write_outputs(data, output)
    return data, output, tsv


def main():
    root = Path(__file__).resolve().parents[1]
    parser, args = _parse_cli(root)
    try:
        data, output, tsv = _run_audit(args, root)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    print("Flag audit: " + str(output))
    print("TSV: " + str(tsv))
    print("Selected: " + str(data["summary"]["selected_options"]))
    print("Build proofs: " + str(data["summary"]["with_successful_evidence"]))
    print("An option without evidence is not certified as build-compatible.")


if __name__ == "__main__":
    main()
