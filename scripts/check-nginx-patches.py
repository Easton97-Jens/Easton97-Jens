#!/usr/bin/env python3
"""Check and optionally sort the local OpenResty/nginx patch list."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import urllib.request
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path, PureWindowsPath

ALLOWED_NGINX_REPO = "https://github.com/nginx/nginx.git"
ALLOWED_OPENRESTY_REPO = "https://github.com/openresty/openresty.git"
UPSTREAM_CHECK_FAILED = "upstream check failed"
CVE_RE = re.compile(r"CVE-\d{4}-\d{4,7}", re.IGNORECASE)
PATCH_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]*")
INLINE_ENTRY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.+-]*[ \t]+#")
LOCK_RE = re.compile(
    r"^\s*git\s+nginx\s+(?P<url>\S+)\s+commit\s+(?P<commit>[0-9a-fA-F]{7,40})(?P<rest>.*)$"
)
SHA_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")
FULL_SHA_RE = re.compile(r"^[0-9a-fA-F]{40}$")
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$", re.ASCII)
CATEGORY_TLS = "SSL / TLS"
CATEGORY_DNS = "Resolver / DNS"
CATEGORY_SECURITY = "Security / CVE"
CATEGORY_UPSTREAM = "Upstream / Balancer"
CATEGORY_PROCESS = "Process / Thread Pool"
CATEGORY_CORE = "Core / Nginx"
CATEGORY_DISABLED = "Optional / Disabled"

CATEGORY_ORDER = [
    CATEGORY_TLS,
    CATEGORY_DNS,
    "Proxy",
    "Stream",
    CATEGORY_SECURITY,
    CATEGORY_UPSTREAM,
    CATEGORY_PROCESS,
    CATEGORY_CORE,
    "Unknown",
    CATEGORY_DISABLED,
]
CATEGORY_PATTERNS = [
    (CATEGORY_TLS, re.compile(r"\b(ssl|tls|quic|cert|sess|client_hello)\b|(?:^|[_-])(ssl|tls|quic)(?:[_-]|$)", re.I)),
    (CATEGORY_DNS, re.compile(r"\b(resolver|dns|hosts)\b", re.I)),
    ("Stream", re.compile(r"\bstream\b|(?:^|[_-])stream(?:[_-]|$)", re.I)),
    ("Proxy", re.compile(r"\bproxy\b|(?:^|[_-])proxy(?:[_-]|$)", re.I)),
    (CATEGORY_UPSTREAM, re.compile(r"\b(upstream|balancer)\b", re.I)),
    (CATEGORY_PROCESS, re.compile(r"\b(process|thread_pool|proc)(?:\b|[_-])", re.I)),
    (CATEGORY_CORE, re.compile(r"\b(core|nginx|cycle|pool|hash|log|pcre|win32|http2|error|socket|uri|cache|posted|daemon|reuseport|single_process|init)\b", re.I)),
]
OPTIONAL_HEADER = "# Optional deaktivierte Patches:"
CATEGORY_HEADERS = set(CATEGORY_ORDER) - {CATEGORY_DISABLED}

SUBGROUPS: dict[str, list[tuple[str, tuple[str, ...]]]] = {
    CATEGORY_TLS: [
        ("TLS transport / QUIC", ("initialize_quic_transport_id_variable",)),
        ("TLS callbacks / Lua yield", ("proxy_ssl_verify_cb_yield", "quic_ssl_lua_yield", "ssl_cert_cb_yield", "ssl_client_hello_cb_yield", "ssl_sess_cb_yield")),
        ("Stream SSL", ("stream_ssl_preread_no_skip",)),
        ("Upstream SSL cleanup", ("upstream_ssl_session_cleanup",)),
    ],
    CATEGORY_DNS: [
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
    CATEGORY_SECURITY: [
        ("CVE patches", ("balancer_pool_max_retry",)),
    ],
    CATEGORY_UPSTREAM: [
        ("Balancer behavior", ("balancer_status_code",)),
        ("Upstream pipelining / timeouts", ("upstream_pipelining", "upstream_timeout_fields")),
    ],
    CATEGORY_PROCESS: [
        ("Process lifecycle", ("proc_exit_handler", "single_process_graceful_exit")),
    ],
    CATEGORY_CORE: [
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


@dataclass
class OpenRestyInfo:
    source: str = "not found"
    repo: str = "unknown"
    commit: str = "unknown"
    error: str = ""


def normalize_patch_name(token: str) -> str:
    token = token.strip().strip('"\'')
    if not PATCH_TOKEN_RE.fullmatch(token):
        raise ValueError(f"invalid patch filename: {token!r}")
    if token.endswith(".patch"):
        token = token[:-6]
    match = re.match(r"nginx-\d[\d.]*-(.+)$", token, re.ASCII)
    return match.group(1) if match else token


def extract_cves(text: str) -> set[str]:
    return {match.upper() for match in CVE_RE.findall(text or "")}


def is_patch_token(text: str) -> bool:
    return bool(PATCH_TOKEN_RE.fullmatch(text.strip()))


@dataclass
class PatchConfigParser:
    header: list[str] = field(default_factory=list)
    entries: list[Entry] = field(default_factory=list)
    context: list[str] = field(default_factory=list)
    pending_cves: set[str] = field(default_factory=set)
    optional_context: bool = False
    seen_entry_or_cve: bool = False

    def reset_context(self, cves: set[str], optional: bool, context: list[str]) -> None:
        self.seen_entry_or_cve = True
        self.pending_cves = cves
        self.optional_context = optional
        self.context = context

    def consume_context_header(self, body: str, is_comment: bool) -> bool:
        cves = extract_cves(body)
        if is_comment and body in CATEGORY_HEADERS | SUBGROUP_HEADERS:
            self.reset_context(set(), False, [])
            return True
        if cves and (is_comment or not is_patch_token(body)):
            self.reset_context(cves, False, [body])
            return True
        optional = any(word in body.lower() for word in ("optional", "deaktiv", "disabled"))
        if is_comment and not is_patch_token(body) and optional:
            self.reset_context(set(), True, [])
            return True
        return False

    def consume_comment(self, raw: str, body: str, is_comment: bool) -> bool:
        if not is_comment:
            return False
        if not self.seen_entry_or_cve:
            self.header.append(raw)
            return True
        inline_comment = re.match(r"^[A-Za-z0-9_.+-]+\s+#", body)
        if not is_patch_token(body) and not inline_comment:
            self.reset_context(set(), False, [body])
            return True
        return False

    def consume_entry(self, raw: str, body: str, lineno: int, is_comment: bool) -> None:
        token = body.split()[0] if body else ""
        if not is_patch_token(token):
            raise ValueError(f"invalid patch filename on line {lineno}: {token!r}")
        self.seen_entry_or_cve = True
        name = normalize_patch_name(token)
        state = "active"
        if is_comment:
            state = "optional" if self.optional_context else "disabled"
        self.entries.append(Entry(
            name=name,
            line=lineno,
            state=state,
            raw=raw,
            comment=body[len(token):].strip(),
            context=self.context.copy(),
            cves=self.pending_cves | extract_cves(body) | extract_cves(name),
        ))
        self.pending_cves = set()

    def consume(self, raw: str, lineno: int) -> None:
        stripped = raw.strip()
        if not stripped:
            if not self.seen_entry_or_cve:
                self.header.append(raw)
            return
        is_comment = stripped.startswith("#")
        body = stripped[1:].strip() if is_comment else stripped
        # A literal inline explanation belongs to this entry, even when it
        # mentions a CVE or words used by the optional-section headings.
        # Recognize disabled entries here too, including before any header.
        if INLINE_ENTRY_RE.match(body):
            self.consume_entry(raw, body, lineno, is_comment)
            return
        if self.consume_context_header(body, is_comment):
            return
        if self.consume_comment(raw, body, is_comment):
            return
        self.consume_entry(raw, body, lineno, is_comment)


def parse_patch_conf(path: Path) -> ParsedConfig:
    if not path.exists():
        raise FileNotFoundError(f"patch config not found: {path}")
    state = PatchConfigParser()
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        state.consume(raw, lineno)
    return ParsedConfig(path=path, header=state.header, entries=state.entries)


def categorize(entry: Entry) -> str:
    haystack = " ".join([entry.name, entry.comment])
    if entry.state != "active":
        return CATEGORY_DISABLED
    if entry.cves:
        return CATEGORY_SECURITY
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


def append_section_break(lines: list[str]) -> None:
    if lines and lines[-1].strip():
        lines.append("")


def render_entry_cves(entry: Entry) -> list[str]:
    return [f"# {cve}" for cve in sorted(entry.cves) if cve != entry.name.upper()]


def render_patch_entry(entry: Entry) -> str:
    prefix = "" if entry.state == "active" else "#"
    comment = entry.comment.strip()
    if comment and not comment.startswith("#"):
        comment = "# " + comment
    return prefix + entry.name + (" " + comment if comment else "")


def render_category(category: str, entries: list[Entry]) -> list[str]:
    lines = [f"# {category}"]
    current_subgroup: str | None = None
    for entry in entries:
        subgroup = subgroup_for(entry)
        if subgroup != current_subgroup:
            if current_subgroup is not None:
                append_section_break(lines)
            if category != CATEGORY_SECURITY or not entry.cves:
                lines.append(f"# {subgroup}")
            current_subgroup = subgroup
        lines.extend(render_entry_cves(entry))
        lines.append(render_patch_entry(entry))
    return lines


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
        if category in {CATEGORY_DISABLED, "Unknown"}:
            continue
        entries = grouped.get(category, [])
        if not entries:
            continue
        append_section_break(lines)
        lines.extend(render_category(category, entries))
    unknown_entries = grouped.get("Unknown", [])
    if unknown_entries:
        append_section_break(lines)
        lines.append("# Unknown")
        lines.extend(render_patch_entry(entry) for entry in unknown_entries)
    if disabled:
        append_section_break(lines)
        lines.append(OPTIONAL_HEADER)
        for entry in sorted(disabled, key=lambda e: e.name.lower()):
            lines.append(render_patch_entry(entry))
    return "\n".join(lines).rstrip() + "\n"


def checked_repository_path(root: Path, path: Path) -> Path:
    resolved_root = root.resolve()
    resolved_path = path.resolve()
    if not resolved_path.is_relative_to(resolved_root):
        raise ValueError(f"path escapes repository: {path}")
    return resolved_path


def repository_path(root: Path, requested: str | Path) -> Path:
    path = Path(requested)
    windows_path = PureWindowsPath(requested)
    if path.anchor or windows_path.anchor or ".." in path.parts or ".." in windows_path.parts:
        raise ValueError(f"expected a repository-relative path without '..': {requested}")
    return checked_repository_path(root, root / path)


def resolve_patch_config(root: Path, requested: Path) -> tuple[Path, list[str]]:
    canonical = repository_path(root, requested)
    legacy = repository_path(root, ".deps/nginx-patches.conf")
    warnings: list[str] = []
    if not canonical.exists():
        raise FileNotFoundError(f"canonical patch config not found: {canonical.relative_to(root.resolve())}")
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
def upstream_patch_directory(version: str, token: str | None, commit: str) -> tuple[frozenset[str], str]:
    if not VERSION_RE.fullmatch(version) or not FULL_SHA_RE.fullmatch(commit):
        return frozenset(), f"{UPSTREAM_CHECK_FAILED}: invalid nginx version or openresty commit SHA"
    directory = f"patches/nginx/{version}"
    url = f"https://api.github.com/repos/openresty/openresty/contents/{directory}?ref={commit}"
    try:
        payload = json.loads(fetch_url(url, token=token))
        if not isinstance(payload, list):
            raise ValueError("expected a GitHub directory listing")
        names = set()
        for item in payload:
            if not isinstance(item, dict):
                raise ValueError("invalid GitHub directory entry")
            name = item.get("name", "")
            if (item.get("type") == "file" and isinstance(name, str)
                    and name.startswith(f"nginx-{version}-") and name.endswith(".patch")
                    and item.get("path") == f"{directory}/{name}"):
                normalize_patch_name(name)
                names.add(name)
    except (OSError, ValueError) as exc:
        return frozenset(), f"{UPSTREAM_CHECK_FAILED}: {exc}"
    return frozenset(names), url


def upstream_patch_exists(name: str, version: str, token: str | None, commit: str) -> tuple[bool, str]:
    normalize_patch_name(name)
    if not VERSION_RE.fullmatch(version):
        return False, f"{UPSTREAM_CHECK_FAILED}: unknown or invalid nginx version {version!r}"
    names, url = upstream_patch_directory(version, token, commit)
    return f"nginx-{version}-{name}.patch" in names, url


def parse_openresty_lock(dep_file: Path, source: str) -> OpenRestyInfo | None:
    records = []
    for line in dep_file.read_text(encoding="utf-8").splitlines():
        fields = line.split("#", 1)[0].split()
        if fields[:2] == ["git", "openresty"]:
            records.append(fields)
    if not records:
        return None
    info = OpenRestyInfo(source=source)
    if len(records) != 1:
        info.error = "duplicate openresty dependency in lock file"
        return info
    fields = records[0]
    if len(fields) != 5 or fields[3] != "commit":
        info.error = "invalid openresty lock record; expected a pinned commit SHA"
        return info
    info.repo, info.commit = fields[2], fields[4]
    if info.repo != ALLOWED_OPENRESTY_REPO:
        info.error = f"unsupported openresty repo URL: {info.repo}"
    elif not FULL_SHA_RE.fullmatch(info.commit):
        info.error = f"invalid openresty commit SHA: {info.commit}; expected 40 hexadecimal characters"
    return info


def parse_openresty_dep(root: Path, nginx_lock_source: str = "") -> OpenRestyInfo:
    # Use the same lock file as NGINX when it was resolved from a lock. Never
    # combine a root lock's NGINX with a different mirror lock's OpenResty.
    lock_names = ("deps.lock", ".deps/deps.lock")
    if nginx_lock_source in lock_names:
        lock_names = (nginx_lock_source,)
    for name in lock_names:
        dep_file = repository_path(root, name)
        if not dep_file.exists():
            continue
        info = parse_openresty_lock(dep_file, name)
        if info is not None:
            return info
    return OpenRestyInfo(error="openresty dependency not found in the selected lock file")


def validate_nginx_source(info: NginxInfo) -> NginxInfo:
    if info.repo != ALLOWED_NGINX_REPO:
        info.error = f"unsupported nginx repo URL: {info.repo}"
        return info
    if not SHA_RE.fullmatch(info.commit):
        info.error = f"invalid nginx commit SHA: {info.commit}"
        return info
    return info


def parse_nginx_lock(root: Path, dep_file: Path) -> NginxInfo | None:
    for line in dep_file.read_text(encoding="utf-8").splitlines():
        match = LOCK_RE.match(line.replace("\t", " "))
        if not match:
            continue
        ref = re.search(r"from:(\S+)", match.group("rest"))
        info = NginxInfo(
            source=str(dep_file.relative_to(root.resolve())),
            repo=match.group("url"),
            commit=match.group("commit"),
            ref=ref.group(1) if ref else "unknown",
        )
        return validate_nginx_source(info)
    return None


def parse_nginx_config(root: Path) -> NginxInfo:
    conf = repository_path(root, "deps.conf")
    if not conf.exists():
        return NginxInfo(error="nginx dependency not found")
    for line in conf.read_text(encoding="utf-8").splitlines():
        fields = line.split(maxsplit=2)
        if len(fields) < 2 or fields[0] != "nginx":
            continue
        rest = fields[2] if len(fields) > 2 else ""
        ref = re.search(r"(?:tag|branch):([^\s]+)", rest)
        return NginxInfo(
            source="deps.conf",
            repo=fields[1],
            commit="unknown",
            ref=ref.group(1) if ref else "unknown",
            error="deps.lock not found; cannot safely derive nginx.h from a pinned commit SHA",
        )
    return NginxInfo(error="nginx dependency not found")


def parse_nginx_dep(root: Path) -> NginxInfo:
    for name in ("deps.lock", ".deps/deps.lock"):
        dep_file = repository_path(root, name)
        if not dep_file.exists():
            continue
        info = parse_nginx_lock(root, dep_file)
        if info is not None:
            return info
    return parse_nginx_config(root)


def find_nginx_h(root: Path) -> Path | None:
    for path in root.rglob("src/core/nginx.h"):
        if ".git" not in path.parts:
            return checked_repository_path(root, path)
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


def detect_nginx_version(info: NginxInfo) -> NginxInfo:
    # An arbitrary local checkout may be stale or use another commit. Derive
    # the directory version from the locked NGINX source instead.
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
    except OSError as exc:
        safe.version_source = f"failed to fetch nginx.h from allowed upstream: {exc}"
    return safe


def find_local_patch(name: str, root: Path, version: str) -> Path | None:
    normalize_patch_name(name)
    for path in root.rglob("*.patch"):
        if ".git" in path.parts:
            continue
        if normalize_patch_name(path.name) == name:
            checked = checked_repository_path(root, path)
            if (VERSION_RE.fullmatch(version)
                    and path.name == f"nginx-{version}-{name}.patch"
                    and path.parent.parts[-3:] == ("patches", "nginx", version)):
                return checked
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


def build_report(entries: list[Entry], info: NginxInfo, summary: dict[str, int], warnings: list[str], openresty: OpenRestyInfo | None = None) -> str:
    rows = sorted_entries(entries)
    active = [entry for entry in rows if entry.state == "active"]
    optional = [entry for entry in rows if entry.state != "active"]
    missing = [entry for entry in rows if entry.status == "Missing"]
    unknown = [entry for entry in rows if entry.state == "active" and entry.source.startswith(UPSTREAM_CHECK_FAILED)]
    lines = [
        "# Nginx/OpenResty Patch Check Report", "",
        "Dieser Report wird automatisch erzeugt und dient nur zur Kontrolle.", "",
        "OK bestätigt die Dateiexistenz im gepinnten OpenResty-Versionsverzeichnis. "
        "Anwendbarkeit, bereits enthaltene Änderungen und CVE-Behebungen werden damit nicht nachgewiesen.", "",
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
    if openresty is not None:
        lines.extend([
            "", "## OpenResty-Quelle", "",
            f"- OpenResty repo: `{openresty.repo}`",
            f"- OpenResty commit: `{openresty.commit}`",
            f"- Lock source: `{openresty.source}`",
            f"- Patch directory: `patches/nginx/{info.version}/`",
        ])
        if openresty.error:
            lines.append(f"- Dependency warning: `{openresty.error}`")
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
    if unknown:
        lines.extend(["", "## Unverified active patches", ""])
        lines.extend(table_for(unknown, include_source=True))
    return "\n".join(lines) + "\n"

def resolve_entry_source(entry: Entry, nginx_version: str, token: str | None, openresty: OpenRestyInfo) -> bool:
    if entry.state != "active":
        entry.source = f"disabled in config line {entry.line}"
        return False
    if openresty.error:
        entry.source = f"{UPSTREAM_CHECK_FAILED}: {openresty.error}"
        return False
    # Local files are not evidence of the locked upstream contents. In
    # particular, an old checkout must not hide a missing patch or an outage.
    upstream_version = nginx_version
    if nginx_version == "1.31.9" and openresty.commit == "1779c93a7eb5ab5b3c0fc45b9224107db9f3829e":
        # Explicit pinned backport compatibility path. Actual applicability to
        # NGINX 1.31.9 is enforced later by git apply --check in build CI.
        upstream_version = "1.31.8"
    exists, entry.source = upstream_patch_exists(
        entry.name, upstream_version, token, openresty.commit)
    return not exists and not entry.source.startswith(UPSTREAM_CHECK_FAILED)


def entry_status(entry: Entry, duplicate: bool, upstream_missing: bool) -> str:
    if duplicate:
        return "Duplicate"
    if entry.state == "optional":
        return "Optional"
    if entry.state == "disabled":
        return "Disabled"
    if entry.source.startswith(UPSTREAM_CHECK_FAILED):
        return "Unknown"
    if upstream_missing:
        return "Missing"
    return "OK"


def analysis_summary(entries: list[Entry], counts: dict[str, int], missing: int) -> dict[str, int]:
    return {
        "active patches": sum(1 for entry in entries if entry.state == "active"),
        "optional/disabled patches": sum(1 for entry in entries if entry.state != "active"),
        "CVE patches": sum(1 for entry in entries if entry.cves),
        "missing patches": missing,
        "unverified active patches": sum(1 for entry in entries if entry.state == "active" and entry.source.startswith(UPSTREAM_CHECK_FAILED)),
        "unknown categories": sum(1 for entry in entries if entry.category == "Unknown"),
        "duplicate entries": sum(1 for entry in entries if counts[entry.name] > 1),
    }


def analyze(entries: list[Entry], root: Path, nginx_version: str, token: str | None, openresty: OpenRestyInfo | None = None) -> tuple[dict[str, int], int]:
    if openresty is None:
        openresty = parse_openresty_dep(root)
    counts: dict[str, int] = {}
    for entry in entries:
        counts[entry.name] = counts.get(entry.name, 0) + 1
    missing_active = 0
    cve_unrecognized = 0
    for entry in entries:
        entry.category = categorize(entry)
        upstream_missing = resolve_entry_source(entry, nginx_version, token, openresty)
        missing_active += int(upstream_missing)
        entry.status = entry_status(entry, counts[entry.name] > 1, upstream_missing)
        if entry.state == "active" and entry.category == CATEGORY_SECURITY and not entry.cves:
            cve_unrecognized += 1
    summary = analysis_summary(entries, counts, missing_active)
    return summary, missing_active + cve_unrecognized + summary["unverified active patches"]


def write_patch_configs(root: Path, canonical: Path, rendered: str) -> None:
    legacy = repository_path(root, ".deps/nginx-patches.conf")
    checksum = None
    if legacy.exists():
        checksum_name = ".deps/nginx-patches.conf.sha256"
        checksum = repository_path(root, checksum_name)
        # Validate the checksum destination before modifying either list.
        # Reject in-repository aliases too: they could overwrite a policy file.
        if (root / checksum_name).is_symlink():
            raise ValueError(f"checksum destination must not be a symlink: {checksum_name}")
        if checksum.exists():
            if not checksum.is_file():
                raise ValueError(f"checksum destination must be a regular file: {checksum_name}")
            if checksum.samefile(canonical) or checksum.samefile(legacy):
                raise ValueError(f"checksum destination aliases a patch config: {checksum_name}")
    canonical.write_text(rendered, encoding="utf-8")
    if checksum is not None:
        legacy.write_text(rendered, encoding="utf-8")
        digest = hashlib.sha256(legacy.read_bytes()).hexdigest()
        checksum.write_text(f"{digest}  .deps/nginx-patches.conf\n", encoding="utf-8")


def resolve_step_summary(root: Path) -> Path | None:
    requested = os.environ.get("GITHUB_STEP_SUMMARY")
    if not requested:
        return None
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return repository_path(root, requested)
    runner_temp = os.environ.get("RUNNER_TEMP")
    if not runner_temp:
        raise ValueError("RUNNER_TEMP is required to validate GITHUB_STEP_SUMMARY")
    return checked_repository_path(Path(runner_temp), Path(requested))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--patch-conf", default="deps/nginx-patches.conf")
    parser.add_argument("--report", default="patch-report.md")
    parser.add_argument("--write", action="store_true", help="sort and rewrite the canonical patch config, syncing the .deps copy and its SHA256 when present")
    parser.add_argument("--check-sort", action="store_true", help="fail if the patch config is not sorted")
    args = parser.parse_args(argv)

    root = Path.cwd().resolve()
    report_path = repository_path(root, args.report)
    step_summary = resolve_step_summary(root)
    patch_conf, warnings = resolve_patch_config(root, Path(args.patch_conf))
    parsed = parse_patch_conf(patch_conf)
    rendered = render_sorted_config(parsed)
    current_text = patch_conf.read_text(encoding="utf-8")
    sync_fail = int(any("differs from canonical" in warning for warning in warnings))
    sort_fail = 0
    if args.write:
        write_patch_configs(root, patch_conf, rendered)
        parsed = parse_patch_conf(patch_conf)
        current_text = rendered
        warnings = ["deps/nginx-patches.conf is canonical; the .deps copy and its SHA256 were synced when present"]
        sync_fail = 0
    if args.check_sort and current_text != rendered:
        print("ERROR: deps/nginx-patches.conf is not sorted. Run: python3 scripts/check-nginx-patches.py --write", flush=True)
        sort_fail = 1

    info = detect_nginx_version(parse_nginx_dep(root))
    openresty = parse_openresty_dep(root, info.source)
    summary, validation_failures = analyze(parsed.entries, root, info.version, os.environ.get("GITHUB_TOKEN"), openresty)
    report = build_report(parsed.entries, info, summary, warnings, openresty)
    with report_path.open("w", encoding="utf-8") as report_output:
        report_output.write(report)
    print("Nginx/OpenResty patch check summary")
    for key, value in summary.items():
        print(f"{key}: {value}")
    if warnings:
        for warning in warnings:
            print(f"WARNING: {warning}")
    if step_summary:
        with step_summary.open("w", encoding="utf-8") as summary_output:
            summary_output.write(report)
    if sync_fail:
        print("ERROR: .deps/nginx-patches.conf differs from canonical deps/nginx-patches.conf. Run: python3 scripts/check-nginx-patches.py --write", flush=True)
    return 1 if validation_failures or sort_fail or sync_fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
