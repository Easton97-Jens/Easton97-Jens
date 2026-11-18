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
import tempfile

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
    # Avoid arbitrary executable paths supplied through --cc/--cxx.
    allowed = r"(?:/usr/bin/)?(?:clang|clang\+\+|gcc|g\+\+|cc|c\+\+)(?:-[0-9]{1,2})?"
    for driver in (compiler, cpp):
        if re.fullmatch(allowed, str(driver)) is None:
            return False, f"Unapproved compiler executable: {driver}"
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
    candidates = [evidence_dir / f"{component.lower()}-build-evidence.json"]
    candidates.extend(sorted(evidence_dir.glob(
        f"{component.lower()}-{scalar}-*/build-evidence.json")))
    found = [path for path in candidates if path.is_file()]
    if not found:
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
    binary = Path(data.get("binary_path", ""))
    require(binary.is_file() and not binary.is_symlink(),
            "Built toolchain binary missing or is a symlink")
    require(binary.resolve().is_relative_to(path.resolve().parent),
            "Built toolchain binary is outside its source-build evidence directory")
    digest = hashlib.sha256(binary.read_bytes()).hexdigest()
    require(data.get("binary_sha256") == digest,
            "Toolchain binary changed since successful source build")
    require(data.get("result") == "passed" and data.get("smoke_test") == "passed",
            "Toolchain proof lacks a successful smoke test")
    return {"type": "source_build_and_smoke", "result": "passed",
            "path": str(path), "binary_sha256": digest,
            "full_tests": data.get("full_test", "not_run")}


def build_report(config, lock, nginx_source=None, openssl_source=None,
                 nginx_status=None, compiler_probe=False, cc="clang",
                 cxx="clang++", toolchain_evidence=None, openssl_evidence=None,
                 nginx_binary_evidence=None, nginx_binary=None):
    groups, scalars = groups_and_scalars(config)
    required_groups = (NGINX_GROUPS | OPENSSL_GROUPS | COMPILER_GROUPS |
                       {"NGINX_MODULE_OPTIONS", "NGINX_FEATURE_SWITCHES"})
    require(required_groups.issubset(groups), "Missing option groups")
    require(all(f"{component}_MODE" in scalars and
                f"{component}_SOURCE_COMMIT" in scalars for component in TOOLCHAINS),
            "Missing Go/Python source configuration")
    pins = read_pins(lock)
    nginx_pin, openssl_pin = pins["nginx"], pins["openssl"]
    has_nginx = source_checked(nginx_source, nginx_pin)
    has_openssl = source_checked(openssl_source, openssl_pin)
    available = None
    if has_nginx:
        text = (nginx_source / "auto/options").read_text(encoding="utf-8")
        available = set(re.findall(r"(?m)^\s*(--[-a-z0-9_]+)(?:=[^)]*)?\)", text))
    nginx_evidence = read_nginx_evidence(nginx_status)
    nginx_binary_proof = read_nginx_binary_evidence(
        nginx_binary_evidence, config, nginx_pin, nginx_binary)
    require(nginx_binary_proof is None or nginx_status is not None,
            "NGINX ELF evidence requires matching option-status TSV")
    config_digest = hashlib.sha256(config.read_bytes()).hexdigest()
    openssl_proof = None
    if openssl_evidence is not None:
        require(openssl_evidence.is_file(), "Missing OpenSSL build evidence")
        openssl_proof = json.loads(openssl_evidence.read_text())
        require(openssl_proof.get("source_commit") == openssl_pin[1],
                "OpenSSL evidence revision does not match pinned source")
        require(openssl_proof.get("config_sha256") == config_digest,
                "OpenSSL evidence does not match current flag configuration")
        require(openssl_proof.get("result") == "passed" and
                openssl_proof.get("make_test") == "passed",
                "OpenSSL Configure/make-test evidence incomplete")
    options = []
    for group, items in groups.items():
        for enabled, option, note in items:
            key = option.split("=", 1)[0]
            if group in NGINX_GROUPS:
                src = f"{nginx_pin[0].removesuffix('.git')}/blob/{nginx_pin[1]}/auto/options"
                docs = "https://nginx.org/en/docs/configure.html"
                category = "official_nginx"
                status = "syntax_verified" if available is not None else "source_referenced"
                if available is not None:
                    require(key in available, f"Not in pinned NGINX auto/options: {key}")
            elif group == "NGINX_MODULE_OPTIONS":
                prefix = "--add-module=objs/lib/"
                require(option.startswith(prefix), f"Bad external module: {option}")
                name = option[len(prefix):]
                name = "njs" if name == "njs/nginx" else name
                require(name in pins, f"Missing pinned module source: {name}")
                url, revision = pins[name]
                src = f"{url.removesuffix('.git')}/tree/{revision}"
                docs = src
                category = "pinned_third_party_not_official_nginx"
                status = "revision_pinned_not_compatibility_proof"
                if has_nginx and enabled:
                    suffix = option[len(prefix):]
                    local_path = nginx_source / "objs/lib" / (
                        "njs" if suffix == "njs/nginx" else suffix)
                    source_checked(local_path, pins[name])
                    status = "module_checkout_revision_verified"
            elif group in OPENSSL_GROUPS:
                src = f"{openssl_pin[0].removesuffix('.git')}/blob/{openssl_pin[1]}/Configure"
                docs = f"{openssl_pin[0].removesuffix('.git')}/blob/{openssl_pin[1]}/INSTALL.md"
                category = "official_openssl"
                status = "source_revision_verified" if has_openssl else "source_referenced"
            elif group in COMPILER_GROUPS:
                if option.startswith("-D_FORTIFY_SOURCE"):
                    src = "https://sourceware.org/glibc/manual/latest/html_node/Source-Fortification.html"
                    docs = "https://clang.llvm.org/docs/ClangCommandLineReference.html"
                    category = "official_glibc_and_compiler_docs"
                elif group == "BUILD_LD_OPT":
                    src = "https://sourceware.org/binutils/docs/ld/Options.html"
                    docs = "https://lld.llvm.org/"
                    category = "official_compiler_and_linker_docs"
                else:
                    src = "https://clang.llvm.org/docs/ClangCommandLineReference.html"
                    docs = "https://gcc.gnu.org/onlinedocs/gcc/Option-Summary.html"
                    category = "official_compiler_docs"
                status = "documentation_reference"
            elif group == "NGINX_FEATURE_SWITCHES":
                src = "https://github.com/Easton97-Jens/Easton97-Jens/blob/codex/native-nginx-fips-otel-20261116/scripts/build-nginx.sh"
                docs = "https://nginx.org/en/docs/configure.html"
                category = "project_local_switch_not_nginx_official_flag"
                status = "project_implementation"
            else:
                raise ValueError(f"Unmapped option group: {group}")

            policy = policy_status(option)
            if enabled and policy == "blocked":
                raise ValueError(f"Blocked option selected: {option}")
            proof = None
            compatibility = "not_verified_by_build"
            if not enabled:
                compatibility = "not_requested"
            elif (key in BLOCKED or key.startswith("--without-mail_")):
                compatibility = "blocked_by_hardening_policy"
            elif group in NGINX_GROUPS or group == "NGINX_MODULE_OPTIONS":
                evidence = nginx_evidence.get((group, option))
                if evidence is not None:
                    require(evidence[0] == enabled, "Evidence configuration does not match")
                    if evidence[1] and nginx_binary_proof is None:
                        compatibility = "nginx_v_report_without_elf_evidence"
                    elif evidence[1] and nginx_binary_proof is not None:
                        recorded_argv = nginx_binary_proof["configure_argv"]
                        observed = (option in recorded_argv
                                    if group != "NGINX_PATH_OPTIONS" else
                                    any(arg.split("=", 1)[0] == key
                                        for arg in recorded_argv))
                        require(observed,
                                f"NGINX status row cannot invent an absent ELF argument: {option}")
                        proof = {"type": "verified_nginx_ELF_and_V", "result": "passed",
                                 "path": str(nginx_binary_evidence),
                                 "binary_sha256": nginx_binary_proof["binary_sha256"],
                                 "scope": "actual ELF and configure argv, not runtime module smoke test"}
                        if os.environ.get("GITHUB_RUN_ID") and os.environ.get("GITHUB_REPOSITORY"):
                            proof["ci_url"] = (
                                "https://github.com/" + os.environ["GITHUB_REPOSITORY"] +
                                "/actions/runs/" + os.environ["GITHUB_RUN_ID"])
                        compatibility = "selected_present_in_verified_nginx_elf"
            elif group == "OPENSSL_NGINX_OPTIONS" and openssl_proof is not None:
                if option in openssl_proof.get("configure_options", []):
                    proof = {"type": "openssl_Configure_and_make_test",
                             "result": "passed", "path": str(openssl_evidence),
                             "scope": "compiled plus tests; not FIPS validation"}
                    compatibility = "openssl_compiled_and_make_test_passed"
            elif group in COMPILER_GROUPS and compiler_probe:
                ok, message = probe_flag(option, cc, cxx, group == "BUILD_LD_OPT")
                compatibility = "compiler_probe_passed" if ok else "compiler_probe_failed"
                proof = {"type": "C_and_CXX_compile", "result": "passed" if ok else "failed",
                         "message": message}
            options.append({
                "group": group, "flag": option, "selected": enabled,
                "description": note, "source_type": category,
                "source_url": src, "official_documentation": docs,
                "source_validation": status, "compatibility": compatibility,
                "policy_status": policy,
                "requirements": REQUIREMENTS.get(option,
                              REQUIREMENTS.get(key, [])),
                "successful_build_evidence": proof
            })

    toolchains = []
    for component, (url, docs) in TOOLCHAINS.items():
        mode = scalars[f"{component}_MODE"]
        sha = scalars[f"{component}_SOURCE_COMMIT"]
        toolchains.append({
            "component": component.lower(), "mode": mode,
            "source_url": url, "documentation": docs,
            "pinned_source_commit": sha,
            "compatibility": "not_requested" if mode == "system"
                             else "requires_source_build" if mode == "source"
                             else "requires_custom_binary",
            "successful_build_evidence": (
                toolchain_proof(component, sha, toolchain_evidence, config_digest)
                if mode == "source" else None)
        })
    summary = Counter(row["compatibility"] for row in options)
    summary["total_options"] = len(options)
    summary["selected_options"] = sum(x["selected"] for x in options)
    summary["with_successful_evidence"] = sum(
        x["successful_build_evidence"] is not None and
        x["successful_build_evidence"]["result"] == "passed" for x in options)
    return {
        "format_version": 1, "generated_utc": datetime.now(timezone.utc).isoformat(),
        "configuration": str(config), "config_sha256": config_digest,
        "nginx_pin": {"url": nginx_pin[0], "sha": nginx_pin[1]},
        "openssl_pin": {"url": openssl_pin[0], "sha": openssl_pin[1]},
        "report_semantics": (
            "A source link or accepted flag is NOT proof of successful compilation. "
            "A disabled option has no build evidence. Compiler probes prove flags "
            "are accepted, not runtime or security validation."),
        "summary": dict(summary), "options": options, "toolchains": toolchains
    }


def write_outputs(report, output):
    # Refuse redirection of audit files through existing symlinks.
    require(not output.is_symlink() and not output.with_suffix(".tsv").is_symlink(),
            "Refusing to write a symlinked audit report")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                      encoding="utf-8")
    tsv = output.with_suffix(".tsv")
    rows = ["Gruppe\tAngefordert\tKompatibilitaet\tBuildnachweis\tFlag\tOffizielle_Quelle"]
    for entry in report["options"]:
        proof = entry["successful_build_evidence"]
        rows.append("\t".join([
            entry["group"], "1" if entry["selected"] else "0",
            entry["compatibility"], (proof["result"] if proof else "nicht_vorhanden"),
            entry["flag"], entry["source_url"]]))
    tsv.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return tsv


def main():
    p = argparse.ArgumentParser()
    root = Path(__file__).resolve().parents[1]
    p.add_argument("--config", type=Path, default=root / ".deps/build-flags.conf")
    p.add_argument("--lock", type=Path, default=root / ".deps/deps.lock")
    p.add_argument("--nginx-source", type=Path)
    p.add_argument("--openssl-source", type=Path)
    p.add_argument("--nginx-status", type=Path)
    p.add_argument("--nginx-binary-evidence", type=Path)
    p.add_argument("--nginx-binary", type=Path)
    p.add_argument("--toolchain-evidence", type=Path)
    p.add_argument("--openssl-evidence", type=Path)
    p.add_argument("--probe-compiler", action="store_true")
    p.add_argument("--cc", default="clang")
    p.add_argument("--cxx", default="clang++")
    p.add_argument("--output", type=Path, default=root / ".build/flag-audit.json")
    args = p.parse_args()
    try:
        require(args.config.resolve() == root / ".deps/build-flags.conf" and
                args.lock.resolve() == root / ".deps/deps.lock",
                "Only checked-in build flags and dependency pins are accepted")
        if args.nginx_source is not None:
            require(args.nginx_source.name == "nginx" and
                    args.nginx_source.is_absolute() and
                    args.nginx_source.resolve() == args.nginx_source,
                    "Unsafe NGINX source checkout")
            require(args.output.parent == args.nginx_source.parent / "ci",
                    "Audit output must be inside the selected NGINX build CI directory")
        else:
            safe_output = args.output.is_relative_to(root / ".build")
            runner_temp = os.environ.get("RUNNER_TEMP")
            if runner_temp:
                safe_output |= args.output.is_relative_to(Path(runner_temp).resolve())
            require(safe_output, "Standalone audit output is outside an allowed build directory")
        require(args.nginx_binary_evidence is None or args.nginx_binary is not None,
                "NGINX ELF evidence requires an independent --nginx-binary")
        data = build_report(args.config, args.lock, args.nginx_source,
                            args.openssl_source, args.nginx_status,
                            args.probe_compiler, args.cc, args.cxx,
                            args.toolchain_evidence, args.openssl_evidence,
                            args.nginx_binary_evidence, args.nginx_binary)
        tsv = write_outputs(data, args.output)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        p.error(str(exc))
    print("Flag audit: " + str(args.output))
    print("TSV: " + str(tsv))
    print("Selected: " + str(data["summary"]["selected_options"]))
    print("Build proofs: " + str(data["summary"]["with_successful_evidence"]))
    print("An option without evidence is not certified as build-compatible.")


if __name__ == "__main__":
    main()
