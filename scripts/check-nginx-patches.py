#!/usr/bin/env python3
"""Check and optionally sort the local OpenResty/nginx patch list."""
from __future__ import annotations

import argparse
import json
import os
import re
import urllib.request
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

ALLOWED_NGINX_REPO = "https://github.com/nginx/nginx.git"
CVE_RE = re.compile(r"CVE-\d{4}-\d{4,7}", re.IGNORECASE)
PATCH_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+/-]*(?:\.patch)?")
LOCK_RE = re.compile(
    r"^\s*git\s+nginx\s+(?P<url>\S+)\s+commit\s+(?P<commit>[0-9a-fA-F]{7,40})(?P<rest>.*)$"
)
CONF_RE = re.compile(r"^\s*nginx\s+(?P<url>\S+)(?P<rest>.*)$")
SHA_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")
CATEGORY_ORDER = [
    "SSL / TLS",
    "Resolver / DNS",
    "Proxy",
    "Stream",
    "Security / CVE",
    "Upstream / Balancer",
    "Process / Thread Pool",
    "Core / Nginx",
    "Unknown",
    "Optional / Disabled",
]
CATEGORY_PATTERNS = [
    ("SSL / TLS", re.compile(r"\b(ssl|tls|quic|cert|sess|client_hello)\b|(?:^|[_-])(ssl|tls|quic)(?:[_-]|$)", re.I)),
    ("Resolver / DNS", re.compile(r"\b(resolver|dns|hosts)\b", re.I)),
    ("Stream", re.compile(r"\bstream\b|(?:^|[_-])stream(?:[_-]|$)", re.I)),
    ("Proxy", re.compile(r"\bproxy\b|(?:^|[_-])proxy(?:[_-]|$)", re.I)),
    ("Upstream / Balancer", re.compile(r"\b(upstream|balancer)\b", re.I)),
    ("Process / Thread Pool", re.compile(r"\b(process|thread_pool|proc)(?:\b|[_-])", re.I)),
    ("Core / Nginx", re.compile(r"\b(core|nginx|cycle|pool|hash|log|pcre|win32|http2|error|socket|uri|cache|posted|daemon|reuseport|single_process|init)\b", re.I)),
]
OPTIONAL_HEADER = "# Optional deaktivierte Patches:"
CATEGORY_HEADERS = set(CATEGORY_ORDER) - {"Optional / Disabled"}

SUBGROUPS: dict[str, list[tuple[str, tuple[str, ...]]]] = {
    "SSL / TLS": [
        ("TLS transport / QUIC", ("initialize_quic_transport_id_variable",)),
        ("TLS callbacks / Lua yield", ("proxy_ssl_verify_cb_yield", "quic_ssl_lua_yield", "ssl_cert_cb_yield", "ssl_client_hello_cb_yield", "ssl_sess_cb_yield")),
        ("Stream SSL", ("stream_ssl_preread_no_skip",)),
        ("Upstream SSL cleanup", ("upstream_ssl_session_cleanup",)),
    ],
    "Resolver / DNS": [
        ("Resolver config parsing", ("resolver_conf_parsing",)),
        ("Resolver host handling", ("resolver_hosts", "safe_resolver_ipv6_option")),
    ],
    "Proxy": [
        ("HTTP proxy variables", ("proxy_host_port_vars",)),
    ],
    "Stream": [
        ("Stream balancer", ("stream_balancer_export",)),
        ("Stream proxy routing", ("stream_proxy_get_next_upstream_tries",)),
        ("Stream proxy protocol", ("stream_proxy_protocol_v2",)),
        ("Stream timeout handling", ("stream_proxy_timeout_fields",)),
    ],
    "Security / CVE": [
        ("CVE patches", ("balancer_pool_max_retry",)),
    ],
    "Upstream / Balancer": [
        ("Balancer behavior", ("balancer_status_code",)),
        ("Upstream pipelining / timeouts", ("upstream_pipelining", "upstream_timeout_fields")),
    ],
    "Process / Thread Pool": [
        ("Process lifecycle", ("proc_exit_handler", "single_process_graceful_exit")),
    ],
    "Core / Nginx": [
        ("Cache / daemon lifecycle", ("cache_manager_exit", "daemon_destroy_pool")),
        ("Event loop / posted events", ("delayed_posted_events", "http2_subreq_error_wakeup")),
        ("Init / cycle cleanup", ("init_cycle_pool_release",)),
        ("Error handling / logging", ("intercept_error_log", "log_escape_non_ascii")),
        ("PCRE / regex config", ("pcre_conf_opt",)),
        ("Sockets / file descriptors", ("reuseport_close_unused_fds", "socket_cloexec")),
        ("Safety / overflow", ("hash_overflow",)),
        ("Platform compatibility", ("win32_max_err_str",)),
    ],
}
SUBGROUP_BY_PATCH = {patch: (category, subgroup, index) for category, groups in SUBGROUPS.items() for index, (subgroup, patches) in enumerate(groups) for patch in patches}
SUBGROUP_HEADERS = {subgroup for groups in SUBGROUPS.values() for subgroup, _patches in groups} | {"Other"}


@dataclass
class Entry:
    name: str
    line: int
    state: str
    raw: str
    comment: str = ""
    context: list[str] = field(default_factory=list)
    cves: set[str] = field(default_factory=set)
    source: str = ""
    status: str = ""
    category: str = "Unknown"


@dataclass
class ParsedConfig:
    path: Path
    header: list[str]
    entries: list[Entry]


@dataclass
class NginxInfo:
    source: str = "not found"
    repo: str = "unknown"
    commit: str = "unknown"
    ref: str = "unknown"
    version: str = "unknown"
    version_source: str = "unknown"
    error: str = ""


def normalize_patch_name(token: str) -> str:
    token = token.strip().strip('"\'')
    token = Path(token).name
    if token.endswith(".patch"):
        token = token[:-6]
    match = re.match(r"nginx-[0-9][0-9.]*-(.+)$", token)
    return match.group(1) if match else token


def extract_cves(text: str) -> set[str]:
    return {match.upper() for match in CVE_RE.findall(text or "")}


def is_patch_token(text: str) -> bool:
    return bool(PATCH_TOKEN_RE.fullmatch(text.strip()))


def parse_patch_conf(path: Path) -> ParsedConfig:
    if not path.exists():
        raise FileNotFoundError(f"patch config not found: {path}")
    header: list[str] = []
    entries: list[Entry] = []
    context: list[str] = []
    pending_cves: set[str] = set()
    optional_context = False
    seen_entry_or_cve = False
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        stripped = raw.strip()
        if not stripped:
            if not seen_entry_or_cve:
                header.append(raw)
            continue
        is_comment = stripped.startswith("#")
        body = stripped[1:].strip() if is_comment else stripped
        cves = extract_cves(body)
        if is_comment and body in CATEGORY_HEADERS | SUBGROUP_HEADERS:
            seen_entry_or_cve = True
            pending_cves = set()
            optional_context = False
            context = []
            continue
        if cves and (is_comment or not is_patch_token(body)):
            seen_entry_or_cve = True
            pending_cves = cves
            optional_context = False
            context = [body]
            continue
        if is_comment and not is_patch_token(body) and ("optional" in body.lower() or "deaktiv" in body.lower() or "disabled" in body.lower()):
            seen_entry_or_cve = True
            pending_cves = set()
            optional_context = True
            context = []
            continue
        if is_comment and not seen_entry_or_cve:
            header.append(raw)
            continue
        token = body.split()[0] if body else ""
        if is_comment and not is_patch_token(body) and not re.match(r"^[A-Za-z0-9_.+/-]+\s+#", body):
            if not seen_entry_or_cve:
                header.append(raw)
            else:
                pending_cves = set()
                optional_context = False
                context = [body]
            continue
        if not is_patch_token(token):
            if not seen_entry_or_cve:
                header.append(raw)
            else:
                context.append(body)
            continue
        seen_entry_or_cve = True
        name = normalize_patch_name(token)
        state = "active"
        if is_comment:
            state = "optional" if optional_context else "disabled"
        entries.append(
            Entry(
                name=name,
                line=lineno,
                state=state,
                raw=raw,
                comment=body[len(token):].strip(),
                context=context.copy(),
                cves=set(pending_cves) | extract_cves(body) | extract_cves(name),
            )
        )
        pending_cves = set()
    return ParsedConfig(path=path, header=header, entries=entries)


def categorize(entry: Entry) -> str:
    haystack = " ".join([entry.name, entry.comment])
    if entry.state != "active":
        return "Optional / Disabled"
    if entry.cves:
        return "Security / CVE"
    for category, pattern in CATEGORY_PATTERNS:
        if pattern.search(haystack) or pattern.search(haystack.replace("_", " ")):
            return category
    return "Unknown"


def subgroup_for(entry: Entry) -> str:
    category, subgroup, _index = SUBGROUP_BY_PATCH.get(entry.name, (entry.category, "Other", 999))
    return subgroup if category == entry.category else "Other"


def subgroup_index(entry: Entry) -> int:
    category, _subgroup, index = SUBGROUP_BY_PATCH.get(entry.name, (entry.category, "Other", 999))
    return index if category == entry.category else 999


def sorted_entries(entries: list[Entry]) -> list[Entry]:
    for entry in entries:
        entry.category = categorize(entry)
    return sorted(entries, key=lambda e: (CATEGORY_ORDER.index(e.category), subgroup_index(e), e.name.lower(), e.line))


def normalized_header_lines(header: list[str]) -> list[str]:
    result: list[str] = []
    for line in header:
        if line.lstrip().startswith("#") and line.lstrip()[1:].startswith("  patch"):
            result.append("#" + line.lstrip()[2:])
        else:
            result.append(line)
    while result and not result[-1].strip():
        result.pop()
    return result


def render_sorted_config(parsed: ParsedConfig) -> str:
    header = normalized_header_lines(parsed.header)
    active = [entry for entry in parsed.entries if entry.state == "active"]
    disabled = [entry for entry in parsed.entries if entry.state != "active"]
    grouped: dict[str, list[Entry]] = {category: [] for category in CATEGORY_ORDER}
    for entry in sorted_entries(active):
        grouped.setdefault(entry.category, []).append(entry)
    lines: list[str] = []
    lines.extend(header)
    if lines:
        lines.append("")
    for category in CATEGORY_ORDER:
        if category in {"Optional / Disabled", "Unknown"}:
            continue
        entries = grouped.get(category, [])
        if not entries:
            continue
        if lines and lines[-1].strip():
            lines.append("")
        lines.append(f"# {category}")
        current_subgroup: str | None = None
        for entry in entries:
            subgroup = subgroup_for(entry)
            if subgroup != current_subgroup:
                if current_subgroup is not None and lines and lines[-1].strip():
                    lines.append("")
                if category == "Security / CVE" and entry.cves:
                    current_subgroup = subgroup
                else:
                    lines.append(f"# {subgroup}")
                    current_subgroup = subgroup
            for cve in sorted(entry.cves):
                if cve != entry.name.upper():
                    lines.append(f"# {cve}")
            lines.append(entry.name)
    unknown_entries = grouped.get("Unknown", [])
    if unknown_entries:
        if lines and lines[-1].strip():
            lines.append("")
        lines.append("# Unknown")
        lines.extend(entry.name for entry in unknown_entries)
    if disabled:
        if lines and lines[-1].strip():
            lines.append("")
        lines.append(OPTIONAL_HEADER)
        for entry in sorted(disabled, key=lambda e: e.name.lower()):
            lines.append(f"#{entry.name}")
    return "\n".join(lines).rstrip() + "\n"


def resolve_patch_config(root: Path, requested: Path) -> tuple[Path, list[str]]:
    canonical = requested if requested.is_absolute() else root / requested
    legacy = root / ".deps/nginx-patches.conf"
    warnings: list[str] = []
    if not canonical.exists():
        raise FileNotFoundError(f"canonical patch config not found: {canonical.relative_to(root)}")
    if legacy.exists():
        if canonical.read_text(encoding="utf-8") != legacy.read_text(encoding="utf-8"):
            warnings.append(".deps/nginx-patches.conf differs from canonical deps/nginx-patches.conf; run --write to sync both files")
        else:
            warnings.append("deps/nginx-patches.conf is canonical; .deps/nginx-patches.conf is kept in sync for existing build workflows")
    return canonical, warnings


def fetch_url(url: str, token: str | None = None, timeout: int = 20) -> str:
    headers = {"User-Agent": "nginx-patch-check", "Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8", errors="replace")


@lru_cache(maxsize=8)
def upstream_patch_directory(version: str, token: str | None) -> tuple[frozenset[str], str]:
    url = f"https://api.github.com/repos/openresty/openresty/contents/patches/nginx/{version}?ref=master"
    try:
        payload = json.loads(fetch_url(url, token=token))
    except (OSError, TimeoutError, json.JSONDecodeError) as exc:
        return frozenset(), f"upstream check failed: {exc}"
    names = frozenset(normalize_patch_name(item.get("name", "")) for item in payload if item.get("name", "").endswith(".patch"))
    return names, url


def upstream_patch_exists(name: str, version: str, token: str | None) -> tuple[bool, str]:
    if version == "unknown":
        return False, "upstream skipped: unknown nginx version"
    safe_version = re.sub(r"[^0-9.]", "", version)
    if safe_version != version:
        return False, f"upstream skipped: unsafe nginx version {version!r}"
    names, url = upstream_patch_directory(safe_version, token)
    return name in names, url


def validate_nginx_source(info: NginxInfo) -> NginxInfo:
    if info.repo != ALLOWED_NGINX_REPO:
        info.error = f"unsupported nginx repo URL: {info.repo}"
        return info
    if not SHA_RE.fullmatch(info.commit):
        info.error = f"invalid nginx commit SHA: {info.commit}"
        return info
    return info


def parse_nginx_dep(root: Path) -> NginxInfo:
    for dep_file in (root / "deps.lock", root / ".deps/deps.lock"):
        if dep_file.exists():
            for line in dep_file.read_text(encoding="utf-8").splitlines():
                match = LOCK_RE.match(line.replace("\t", " "))
                if match:
                    ref = re.search(r"from:(\S+)", match.group("rest"))
                    info = NginxInfo(
                        source=str(dep_file.relative_to(root)),
                        repo=match.group("url"),
                        commit=match.group("commit"),
                        ref=ref.group(1) if ref else "unknown",
                    )
                    return validate_nginx_source(info)
    conf = root / "deps.conf"
    if conf.exists():
        for line in conf.read_text(encoding="utf-8").splitlines():
            match = CONF_RE.match(line)
            if match:
                ref = re.search(r"(?:tag|branch):([^\s]+)", match.group("rest"))
                return NginxInfo(
                    source="deps.conf",
                    repo=match.group("url"),
                    commit="unknown",
                    ref=ref.group(1) if ref else "unknown",
                    error="deps.lock not found; cannot safely derive nginx.h from a pinned commit SHA",
                )
    return NginxInfo(error="nginx dependency not found")


def find_nginx_h(root: Path) -> Path | None:
    for path in root.rglob("src/core/nginx.h"):
        if ".git" not in path.parts:
            return path
    return None


def parse_nginx_version(header_text: str) -> str:
    version_match = re.search(r'#define\s+NGINX_VERSION\s+"([^"]+)"', header_text)
    if version_match:
        return version_match.group(1)
    numeric_match = re.search(r"#define\s+nginx_version\s+(\d+)", header_text)
    if numeric_match:
        value = int(numeric_match.group(1))
        return f"{value // 1_000_000}.{value % 1_000_000 // 1_000}.{value % 1_000}"
    return "unknown"


def detect_nginx_version(root: Path, info: NginxInfo) -> NginxInfo:
    local_header = find_nginx_h(root)
    if local_header:
        info.version = parse_nginx_version(local_header.read_text(encoding="utf-8", errors="replace"))
        info.version_source = str(local_header.relative_to(root))
        return info
    if info.error:
        info.version_source = info.error
        return info
    safe = validate_nginx_source(info)
    if safe.error:
        safe.version_source = safe.error
        return safe
    url = f"https://raw.githubusercontent.com/nginx/nginx/{safe.commit}/src/core/nginx.h"
    try:
        safe.version = parse_nginx_version(fetch_url(url, timeout=20))
        safe.version_source = url
    except (OSError, TimeoutError) as exc:
        safe.version_source = f"failed to fetch nginx.h from allowed upstream: {exc}"
    return safe


def find_local_patch(name: str, root: Path) -> Path | None:
    for path in root.rglob("*.patch"):
        if ".git" in path.parts:
            continue
        if normalize_patch_name(path.name) == name:
            return path
    return None


def markdown_escape(value: str) -> str:
    return (value or "").replace("|", "\\|").replace("\n", " ")


def table_for(entries: list[Entry], include_source: bool = False) -> list[str]:
    headers = ["Status", "Patchname", "Kategorie", "Untergruppe", "CVE-ID"]
    if include_source:
        headers.append("Quelle / Fundort")
    headers.append("Kommentar")
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * len(headers)) + " |"]
    for entry in entries:
        comment = entry.comment if entry.comment else "-"
        values = [entry.status, f"`{markdown_escape(entry.name)}`", entry.category, subgroup_for(entry), ", ".join(sorted(entry.cves)) or "-"]
        if include_source:
            values.append(markdown_escape(entry.source))
        values.append(markdown_escape(comment))
        lines.append("| " + " | ".join(values) + " |")
    return lines


def build_report(entries: list[Entry], info: NginxInfo, summary: dict[str, int], warnings: list[str]) -> str:
    rows = sorted_entries(entries)
    active = [entry for entry in rows if entry.state == "active"]
    optional = [entry for entry in rows if entry.state != "active"]
    missing = [entry for entry in rows if entry.status == "Missing"]
    lines = [
        "# Nginx/OpenResty Patch Check Report", "",
        "Dieser Report wird automatisch erzeugt und dient nur zur Kontrolle.", "",
        "## NGINX-Version", "",
        f"- NGINX repo: `{info.repo}`",
        f"- NGINX commit: `{info.commit}`",
        f"- NGINX ref/from: `{info.ref}`",
        f"- erkannte NGINX_VERSION: `{info.version}`",
        f"- Quelle: `{info.source}`",
        f"- Version source: `{info.version_source}`",
    ]
    if info.error:
        lines.append(f"- Dependency warning: `{info.error}`")
    if warnings:
        lines.extend(["", "## Warnings", ""])
        lines.extend(f"- {warning}" for warning in warnings)
    lines.extend(["", "## Summary", ""])
    lines.extend(f"- {key}: `{value}`" for key, value in summary.items())
    lines.extend(["", "## Active patches", ""])
    lines.extend(table_for(active))
    lines.extend(["", "## Optional/disabled patches", ""])
    lines.extend(table_for(optional))
    if missing:
        lines.extend(["", "## Missing patches", ""])
        lines.extend(table_for(missing, include_source=True))
    return "\n".join(lines) + "\n"

def analyze(entries: list[Entry], root: Path, nginx_version: str, token: str | None) -> tuple[dict[str, int], int]:
    counts: dict[str, int] = {}
    for entry in entries:
        counts[entry.name] = counts.get(entry.name, 0) + 1
    local_patches_exist = any(path for path in root.rglob("*.patch") if ".git" not in path.parts)
    missing_active = 0
    cve_unrecognized = 0
    for entry in entries:
        entry.category = categorize(entry)
        local = find_local_patch(entry.name, root) if local_patches_exist else None
        upstream_missing = False
        if local:
            entry.source = str(local.relative_to(root))
            entry.cves |= extract_cves(local.read_text(encoding="utf-8", errors="replace"))
        elif entry.state == "active":
            exists, source = upstream_patch_exists(entry.name, nginx_version, token)
            entry.source = source
            if not exists and not source.startswith("upstream check failed"):
                upstream_missing = True
                missing_active += 1
        else:
            entry.source = f"disabled in config line {entry.line}"
        if counts[entry.name] > 1:
            entry.status = "Duplicate"
        elif entry.state == "optional":
            entry.status = "Optional"
        elif entry.state == "disabled":
            entry.status = "Disabled"
        elif entry.source.startswith("upstream check failed"):
            entry.status = "Unknown"
        elif upstream_missing:
            entry.status = "Missing"
        else:
            entry.status = "OK"
        if entry.state == "active" and entry.category == "Security / CVE" and not entry.cves:
            cve_unrecognized += 1
    summary = {
        "active patches": sum(1 for entry in entries if entry.state == "active"),
        "optional/disabled patches": sum(1 for entry in entries if entry.state != "active"),
        "CVE patches": sum(1 for entry in entries if entry.cves),
        "missing patches": missing_active,
        "unknown categories": sum(1 for entry in entries if entry.category == "Unknown"),
        "duplicate entries": sum(1 for entry in entries if counts[entry.name] > 1),
    }
    return summary, missing_active + cve_unrecognized


def sync_legacy_if_present(root: Path, rendered: str) -> None:
    legacy = root / ".deps/nginx-patches.conf"
    if legacy.exists():
        legacy.write_text(rendered, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--patch-conf", default="deps/nginx-patches.conf")
    parser.add_argument("--report", default="patch-report.md")
    parser.add_argument("--write", action="store_true", help="sort and rewrite the canonical patch config, syncing .deps copy when present")
    parser.add_argument("--check-sort", action="store_true", help="fail if the patch config is not sorted")
    args = parser.parse_args(argv)

    root = Path.cwd()
    patch_conf, warnings = resolve_patch_config(root, Path(args.patch_conf))
    parsed = parse_patch_conf(patch_conf)
    rendered = render_sorted_config(parsed)
    current_text = patch_conf.read_text(encoding="utf-8")
    sync_fail = int(any("differs from canonical" in warning for warning in warnings))
    sort_fail = 0
    if args.write:
        patch_conf.write_text(rendered, encoding="utf-8")
        sync_legacy_if_present(root, rendered)
        parsed = parse_patch_conf(patch_conf)
        current_text = rendered
        warnings = ["deps/nginx-patches.conf is canonical; .deps/nginx-patches.conf was synced when present"]
        sync_fail = 0
    if args.check_sort and current_text != rendered:
        print("ERROR: deps/nginx-patches.conf is not sorted. Run: python3 scripts/check-nginx-patches.py --write", flush=True)
        sort_fail = 1

    info = detect_nginx_version(root, parse_nginx_dep(root))
    summary, validation_failures = analyze(parsed.entries, root, info.version, os.environ.get("GITHUB_TOKEN"))
    report = build_report(parsed.entries, info, summary, warnings)
    Path(args.report).write_text(report, encoding="utf-8")
    print("Nginx/OpenResty patch check summary")
    for key, value in summary.items():
        print(f"{key}: {value}")
    if warnings:
        for warning in warnings:
            print(f"WARNING: {warning}")
    step_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if step_summary:
        Path(step_summary).write_text(report, encoding="utf-8")
    if sync_fail:
        print("ERROR: .deps/nginx-patches.conf differs from canonical deps/nginx-patches.conf. Run: python3 scripts/check-nginx-patches.py --write", flush=True)
    return 1 if validation_failures or sort_fail or sync_fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
