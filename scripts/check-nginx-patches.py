#!/usr/bin/env python3
"""Check the local OpenResty/nginx patch list and write a Markdown report."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

CVE_RE = re.compile(r"CVE-\d{4}-\d{4,7}", re.IGNORECASE)
PATCH_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+/-]*(?:\.patch)?")
NGINX_LOCK_RE = re.compile(r"^\s*git\s+nginx\s+(?P<url>\S+)\s+commit\s+(?P<commit>[0-9a-fA-F]{7,40})(?P<rest>.*)$")
NGINX_CONF_RE = re.compile(r"^\s*nginx\s+(?P<url>\S+)(?P<rest>.*)$")
CATEGORY_ORDER = [
    "Security / CVE",
    "SSL / TLS",
    "Resolver / DNS",
    "Proxy",
    "Stream",
    "Upstream / Balancer",
    "Process / Thread Pool",
    "Core / Nginx",
    "Optional / Disabled",
    "Unknown",
]
CATEGORY_PATTERNS = [
    ("SSL / TLS", re.compile(r"\b(ssl|tls|quic|cert|sess|client_hello)\b|(?:^|[_-])(ssl|tls|quic)(?:[_-]|$)", re.I)),
    ("Resolver / DNS", re.compile(r"\b(resolver|dns|hosts)\b", re.I)),
    ("Proxy", re.compile(r"\bproxy\b|(?:^|[_-])proxy(?:[_-]|$)", re.I)),
    ("Stream", re.compile(r"\sstream\b|(?:^|[_-])stream(?:[_-]|$)", re.I)),
    ("Upstream / Balancer", re.compile(r"\b(upstream|balancer)\b", re.I)),
    ("Process / Thread Pool", re.compile(r"\b(process|thread|thread_pool|daemon|proc|reuseport|worker)\b", re.I)),
    ("Core / Nginx", re.compile(r"\b(core|nginx|cycle|pool|hash|log|pcre|win32|http2|error|socket|uri)\b", re.I)),
]

@dataclass
class Entry:
    name: str
    line: int
    state: str  # active, optional, disabled
    comment: str = ""
    context: list[str] = field(default_factory=list)
    cves: set[str] = field(default_factory=set)
    source: str = ""
    status: str = ""
    category: str = "Unknown"

@dataclass
class NginxInfo:
    source: str = "not found"
    repo: str = "unknown"
    commit: str = "unknown"
    ref: str = "unknown"
    version: str = "unknown"
    version_source: str = "unknown"


def normalize_patch_name(token: str) -> str:
    token = token.strip().strip('"\'')
    token = Path(token).name
    if token.endswith(".patch"):
        token = token[:-6]
    m = re.match(r"nginx-[0-9][0-9.]*-(.+)$", token)
    return m.group(1) if m else token


def extract_cves(text: str) -> set[str]:
    return {m.upper() for m in CVE_RE.findall(text or "")}


def parse_patch_conf(path: Path) -> list[Entry]:
    if not path.exists():
        raise FileNotFoundError(f"patch config not found: {path}")
    entries: list[Entry] = []
    context: list[str] = []
    optional_context = False
    pending_cves: set[str] = set()
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        stripped = raw.strip()
        if not stripped:
            continue
        is_comment = stripped.startswith("#")
        body = stripped[1:].strip() if is_comment else stripped
        cves = extract_cves(body)
        if cves and (body.upper().startswith("CVE-") or not PATCH_TOKEN_RE.fullmatch(body)):
            pending_cves = cves
            context.append(body)
            continue
        if is_comment and not PATCH_TOKEN_RE.fullmatch(body) and ("optional" in body.lower() or "deaktiv" in body.lower() or "disabled" in body.lower()):
            optional_context = True
            context.append(body)
            continue
        token = body.split()[0] if body else ""
        # Commented patch entries are expected to be a single token plus an optional inline comment.
        # Skip shell snippets and prose such as: # patch -p1 <...
        if is_comment and not PATCH_TOKEN_RE.fullmatch(body) and not re.match(r"^[A-Za-z0-9_.+/-]+\s+#", body):
            if body:
                context.append(body)
            continue
        if not PATCH_TOKEN_RE.fullmatch(token) or token.upper().startswith("CVE-"):
            if is_comment and body:
                context.append(body)
            continue
        name = normalize_patch_name(token)
        state = "active"
        if is_comment:
            state = "optional" if optional_context or "optional" in body.lower() else "disabled"
        entry_cves = set(pending_cves) | extract_cves(body) | extract_cves(name) | extract_cves(" ".join(context[-3:]))
        entries.append(Entry(name=name, line=lineno, state=state, comment=body[len(token):].strip(), context=context[-3:].copy(), cves=entry_cves))
        # Keep CVE context for the following patch group until another comment/context changes it.
    return entries


def find_local_patch(name: str, root: Path) -> Path | None:
    candidates = {name, f"{name}.patch"}
    for path in root.rglob("*.patch"):
        if ".git" in path.parts:
            continue
        stem = normalize_patch_name(path.name)
        if path.name in candidates or stem == name:
            return path
    return None


def fetch_url(url: str, token: str | None = None, timeout: int = 30) -> str:
    headers = {"User-Agent": "nginx-patch-check", "Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
    return data.decode("utf-8", errors="replace")


def upstream_patch_exists(name: str, version: str, token: str | None) -> tuple[bool, str]:
    if version == "unknown":
        return False, "upstream skipped: unknown nginx version"
    url = f"https://api.github.com/repos/openresty/openresty/contents/patches/nginx/{version}?ref=master"
    try:
        payload = json.loads(fetch_url(url, token))
    except Exception as exc:
        return False, f"upstream check failed: {exc}"
    prefix = f"nginx-{version}-"
    names = {normalize_patch_name(item.get("name", "")) for item in payload if item.get("name", "").endswith(".patch")}
    return name in names, url


def parse_nginx_dep(root: Path) -> NginxInfo:
    lock = root / "deps.lock"
    conf = root / "deps.conf"
    info = NginxInfo()
    if lock.exists():
        for line in lock.read_text(encoding="utf-8").splitlines():
            m = NGINX_LOCK_RE.match(line)
            if m:
                info.source, info.repo, info.commit = "deps.lock", m.group("url"), m.group("commit")
                ref = re.search(r"from:(\S+)", m.group("rest"))
                info.ref = ref.group(1) if ref else "unknown"
                return info
    if conf.exists():
        for line in conf.read_text(encoding="utf-8").splitlines():
            m = NGINX_CONF_RE.match(line)
            if m:
                info.source, info.repo = "deps.conf", m.group("url")
                rest = m.group("rest")
                ref = re.search(r"(?:tag|branch):([^\s]+)", rest)
                info.ref = ref.group(1) if ref else "unknown"
                info.commit = info.ref
                return info
    return info


def find_nginx_h(root: Path) -> Path | None:
    for p in root.rglob("src/core/nginx.h"):
        if ".git" not in p.parts:
            return p
    return None


def detect_nginx_version(root: Path, info: NginxInfo) -> NginxInfo:
    text = None
    local = find_nginx_h(root)
    if local:
        text = local.read_text(encoding="utf-8", errors="replace")
        info.version_source = str(local.relative_to(root))
    elif info.commit != "unknown":
        ref = info.commit
        url = f"https://raw.githubusercontent.com/nginx/nginx/{ref}/src/core/nginx.h"
        try:
            text = fetch_url(url)
            info.version_source = url
        except Exception as exc:
            info.version_source = f"failed to fetch nginx.h: {exc}"
    if text:
        m = re.search(r'#define\s+NGINX_VERSION\s+"([^"]+)"', text)
        if m:
            info.version = m.group(1)
        else:
            n = re.search(r"#define\s+nginx_version\s+(\d+)", text)
            if n:
                v = n.group(1).zfill(7)
                info.version = f"{int(v[:-6])}.{int(v[-6:-3])}.{int(v[-3:])}"
    return info


def categorize(entry: Entry) -> str:
    hay = " ".join([entry.name, entry.comment, *entry.context])
    if entry.state in {"optional", "disabled"}:
        return "Optional / Disabled"
    if entry.cves:
        return "Security / CVE"
    for category, pattern in CATEGORY_PATTERNS:
        if pattern.search(hay.replace("_", " ")) or pattern.search(hay):
            return category
    return "Unknown"


def markdown_escape(s: str) -> str:
    return (s or "").replace("|", "\\|").replace("\n", " ")


def build_report(entries: list[Entry], info: NginxInfo, summary: dict[str, int]) -> str:
    rows = sorted(entries, key=lambda e: (CATEGORY_ORDER.index(e.category) if e.category in CATEGORY_ORDER else 99, e.name, e.line))
    lines = [
        "# Nginx/OpenResty Patch Check Report", "",
        "## NGINX dependency", "",
        f"- NGINX repo: `{info.repo}`",
        f"- NGINX commit: `{info.commit}`",
        f"- NGINX ref/from: `{info.ref}`",
        f"- erkannte NGINX_VERSION: `{info.version}`",
        f"- Quelle: `{info.source}`",
        f"- Version source: `{info.version_source}`", "",
        "## Summary", "",
    ]
    for k, v in summary.items():
        lines.append(f"- {k}: `{v}`")
    lines += ["", "## Patch overview", "", "| Status | Patchname | Kategorie | CVE-ID | Quelle / Fundort | Kommentar |", "| --- | --- | --- | --- | --- | --- |"]
    for e in rows:
        lines.append(f"| {e.status} | `{markdown_escape(e.name)}` | {e.category} | {', '.join(sorted(e.cves)) or '-'} | {markdown_escape(e.source)} | {markdown_escape(e.comment or '; '.join(e.context))} |")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--patch-conf", default="deps/nginx-patches.conf")
    ap.add_argument("--report", default="patch-report.md")
    ap.add_argument("--write", action="store_true", help="reserved for future non-default sorted rewrite mode")
    args = ap.parse_args(argv)
    root = Path.cwd()
    patch_conf = root / args.patch_conf
    if not patch_conf.exists() and (root / ".deps/nginx-patches.conf").exists():
        patch_conf = root / ".deps/nginx-patches.conf"
    entries = parse_patch_conf(patch_conf)
    info = detect_nginx_version(root, parse_nginx_dep(root))
    counts: dict[str, int] = {}
    for e in entries:
        counts[e.name] = counts.get(e.name, 0) + 1
    has_any_local_patches = any(p for p in root.rglob("*.patch") if ".git" not in p.parts)
    token = os.environ.get("GITHUB_TOKEN")
    active_missing = 0
    cve_bad = 0
    for e in entries:
        e.category = categorize(e)
        duplicate = counts[e.name] > 1
        local = find_local_patch(e.name, root) if has_any_local_patches else None
        if local:
            e.source = str(local.relative_to(root))
            content_cves = extract_cves(local.read_text(encoding="utf-8", errors="replace"))
            e.cves |= content_cves
        elif e.state == "active":
            ok, source = upstream_patch_exists(e.name, info.version, token)
            e.source = source
            if not ok:
                active_missing += 1
        else:
            e.source = f"{patch_conf.relative_to(root)}:{e.line}"
        if e.state == "active" and e.category == "Security / CVE" and not e.cves:
            cve_bad += 1
        if duplicate:
            e.status = "Duplicate"
        elif e.state == "optional":
            e.status = "Optional"
        elif e.state == "disabled":
            e.status = "Disabled"
        elif not local and e.source.startswith("upstream check failed") or e.source.startswith("upstream skipped"):
            e.status = "Missing"
        elif e.state == "active" and not local and "api.github.com" not in e.source:
            e.status = "Missing"
        else:
            e.status = "OK"
    summary = {
        "active patches": sum(1 for e in entries if e.state == "active"),
        "optional/disabled patches": sum(1 for e in entries if e.state != "active"),
        "CVE patches": sum(1 for e in entries if e.cves),
        "missing patches": active_missing,
        "unknown categories": sum(1 for e in entries if e.category == "Unknown"),
        "duplicate entries": sum(1 for e in entries if counts[e.name] > 1),
    }
    report = build_report(entries, info, summary)
    Path(args.report).write_text(report, encoding="utf-8")
    print("Nginx/OpenResty patch check summary")
    for k, v in summary.items():
        print(f"{k}: {v}")
    gh_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if gh_summary:
        Path(gh_summary).write_text(report, encoding="utf-8")
    return 1 if active_missing or cve_bad else 0

if __name__ == "__main__":
    raise SystemExit(main())
