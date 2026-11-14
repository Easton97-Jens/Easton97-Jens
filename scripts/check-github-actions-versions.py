#!/usr/bin/env python3
"""Check GitHub Actions `uses:` references in workflow files."""
from __future__ import annotations

import argparse
import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

WORKFLOW_GLOBS = ("*.yml", "*.yaml")
USES_RE = re.compile(r"^\s*(?:-\s*)?uses\s*:\s*['\"]?([^'\"\s#]+)", re.IGNORECASE)
ACTION_RE = re.compile(r"^(?P<owner>[^/]+)/(?P<repo>[^/@]+)(?:/(?P<path>[^@]+))?@(?P<ref>[^\s]+)$")
SHA_RE = re.compile(r"^[0-9a-fA-F]{40}$")
SEMVER_RE = re.compile(r"^v?(?P<major>\d+)(?:\.(?P<minor>\d+))?(?:\.(?P<patch>\d+))?$", re.IGNORECASE)
PRERELEASE_RE = re.compile(r"(?:alpha|beta|rc|pre|preview|nightly|dev|-)", re.IGNORECASE)


@dataclass
class ActionUse:
    workflow: Path
    line: int
    action: str
    owner: str
    repo: str
    path: str
    ref: str


@dataclass
class CheckResult:
    status: str
    workflow: str
    line: int
    action: str
    current_ref: str
    latest_ref: str
    note: str


def parse_semver(ref: str) -> tuple[int, int, int] | None:
    base = re.split(r"[-+]", ref.strip(), maxsplit=1)[0]
    match = SEMVER_RE.fullmatch(base)
    if not match:
        return None
    return (int(match.group("major")), int(match.group("minor") or 0), int(match.group("patch") or 0))


def semver_precision(ref: str) -> int:
    base = re.split(r"[-+]", ref.strip(), maxsplit=1)[0]
    match = SEMVER_RE.fullmatch(base)
    if not match:
        return 0
    if match.group("patch") is not None:
        return 3
    if match.group("minor") is not None:
        return 2
    return 1


def is_newer(candidate: str, current: str) -> bool:
    candidate_version = parse_semver(candidate)
    current_version = parse_semver(current)
    if candidate_version is None or current_version is None:
        return False
    precision = semver_precision(current)
    if precision == 1:
        return candidate_version[0] > current_version[0]
    if precision == 2:
        return candidate_version[:2] > current_version[:2]
    return candidate_version > current_version


def is_prerelease(ref: str) -> bool:
    return bool(PRERELEASE_RE.search(ref))


def find_workflow_files(root: Path) -> list[Path]:
    root = root.resolve()
    workflows = root / ".github" / "workflows"
    if not workflows.exists():
        return []
    files: list[Path] = []
    for pattern in WORKFLOW_GLOBS:
        files.extend(workflows.glob(pattern))
    return sorted(confined_workflow_path(root, path) for path in files)


def confined_workflow_path(root: Path, candidate: Path) -> Path:
    root = root.resolve()
    relative = candidate.absolute().relative_to(root)
    if len(relative.parts) != 3 or relative.parts[:2] != (".github", "workflows"):
        raise ValueError("workflow path must be directly inside .github/workflows")
    if candidate.suffix not in {".yml", ".yaml"}:
        raise ValueError("workflow path must name a YAML file")
    current = root
    for component in relative.parts:
        current = current / component
        if current.is_symlink():
            raise ValueError("workflow paths must not contain symbolic links")
    resolved = candidate.resolve(strict=True)
    if not resolved.is_relative_to(root) or not resolved.is_file():
        raise ValueError("workflow must be a regular file inside the repository")
    return resolved


def confined_report_path(root: Path, report: Path) -> Path:
    root = root.resolve()
    if len(str(report)) > 512 or ".." in report.parts or report.suffix != ".md":
        raise ValueError("report must be a bounded Markdown path without '..' components")
    candidate = report if report.is_absolute() else root / report
    relative = candidate.relative_to(root)
    if any(part.startswith(".") for part in relative.parts):
        raise ValueError("report must not overwrite hidden repository files")
    current = root
    for component in relative.parts:
        current = current / component
        if current.is_symlink():
            raise ValueError("report paths must not contain symbolic links")
    resolved = candidate.resolve()
    if not resolved.is_relative_to(root) or (resolved.exists() and not resolved.is_file()):
        raise ValueError("report must remain a regular file inside the repository")
    return resolved


def parse_action_uses(root: Path) -> list[ActionUse]:
    uses: list[ActionUse] = []
    for workflow in find_workflow_files(root):
        for line_number, line in enumerate(workflow.read_text(encoding="utf-8").splitlines(), 1):
            match = USES_RE.match(line)
            if not match:
                continue
            value = match.group(1).strip()
            if value.startswith(("./", "docker://")):
                continue
            action_match = ACTION_RE.match(value)
            if not action_match:
                uses.append(ActionUse(workflow=workflow, line=line_number, action=value, owner="", repo="", path="", ref=""))
                continue
            uses.append(
                ActionUse(
                    workflow=workflow,
                    line=line_number,
                    action=value,
                    owner=action_match.group("owner"),
                    repo=action_match.group("repo"),
                    path=action_match.group("path") or "",
                    ref=action_match.group("ref"),
                )
            )
    return uses


def github_json(url: str, token: str | None = None) -> object:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "github-actions-version-check"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def select_latest_semver(refs: list[str]) -> str | None:
    semver_refs = [ref for ref in refs if parse_semver(ref) is not None]
    stable = [ref for ref in semver_refs if not is_prerelease(ref)]
    candidates = stable or semver_refs
    if not candidates:
        return None
    return max(candidates, key=lambda ref: parse_semver(ref) or (0, 0, 0))


def latest_from_releases(owner: str, repo: str, token: str | None) -> str | None:
    payload = github_json(f"https://api.github.com/repos/{owner}/{repo}/releases?per_page=100", token)
    if not isinstance(payload, list):
        return None
    stable: list[str] = []
    prerelease: list[str] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        tag = str(item.get("tag_name") or "")
        if parse_semver(tag) is None:
            continue
        if item.get("prerelease") or is_prerelease(tag):
            prerelease.append(tag)
        else:
            stable.append(tag)
    return select_latest_semver(stable or prerelease)


def latest_from_tags(owner: str, repo: str, token: str | None) -> str | None:
    payload = github_json(f"https://api.github.com/repos/{owner}/{repo}/tags?per_page=100", token)
    if not isinstance(payload, list):
        return None
    tags = [str(item.get("name") or "") for item in payload if isinstance(item, dict)]
    return select_latest_semver(tags)


def latest_ref(owner: str, repo: str, token: str | None) -> tuple[str, str]:
    try:
        release = latest_from_releases(owner, repo, token)
        if release:
            return release, "latest stable release"
        tag = latest_from_tags(owner, repo, token)
        if tag:
            return tag, "latest semver tag"
        return "", "no semver release or tag found"
    except urllib.error.HTTPError as exc:
        if exc.code in {403, 429}:
            return "", f"GitHub API rate limit or access error: HTTP {exc.code}"
        return "", f"GitHub API error: HTTP {exc.code}"
    except (OSError, json.JSONDecodeError) as exc:
        return "", f"network/API error: {exc}"


def check_action(action: ActionUse, root: Path, token: str | None) -> CheckResult:
    workflow = str(action.workflow.relative_to(root))
    if not action.owner or not action.repo or not action.ref:
        return CheckResult("Error", workflow, action.line, action.action, action.ref or "-", "-", "unable to parse external uses entry")
    if SHA_RE.fullmatch(action.ref):
        return CheckResult("Pinned SHA", workflow, action.line, f"{action.owner}/{action.repo}" + (f"/{action.path}" if action.path else ""), action.ref, "-", "SHA-pinned action; not counted as outdated")
    latest, note = latest_ref(action.owner, action.repo, token)
    short_action = f"{action.owner}/{action.repo}" + (f"/{action.path}" if action.path else "")
    if not latest:
        status = "Unknown" if "rate limit" in note.lower() or "no semver" in note.lower() else "Error"
        return CheckResult(status, workflow, action.line, short_action, action.ref, "-", note)
    status = "Outdated" if is_newer(latest, action.ref) else "OK"
    return CheckResult(status, workflow, action.line, short_action, action.ref, latest, note)


def summarize(results: list[CheckResult]) -> dict[str, int]:
    return {
        "found actions": len(results),
        "current actions": sum(1 for result in results if result.status == "OK"),
        "outdated actions": sum(1 for result in results if result.status == "Outdated"),
        "SHA-pinned actions": sum(1 for result in results if result.status == "Pinned SHA"),
        "errors/unknown": sum(1 for result in results if result.status in {"Error", "Unknown"}),
    }


def md(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ")


def render_report(results: list[CheckResult]) -> str:
    summary = summarize(results)
    lines = [
        "# GitHub Actions Version Report",
        "",
        "Dieser Report wird automatisch erzeugt und prüft externe `uses:`-Einträge in GitHub-Actions-Workflows.",
        "Lokale Actions (`./...`) und Docker Actions (`docker://...`) werden ignoriert.",
        "",
        "## Summary",
        "",
    ]
    lines.extend(f"- {key}: `{value}`" for key, value in summary.items())
    lines.extend([
        "",
        "## Actions",
        "",
        "| Status | Workflow-Datei | Zeile | Action | aktuell verwendeter Ref | neuester Ref | Hinweis |",
        "| --- | --- | ---: | --- | --- | --- | --- |",
    ])
    for result in sorted(results, key=lambda item: (item.workflow, item.line, item.action)):
        lines.append(
            f"| {result.status} | `{md(result.workflow)}` | {result.line} | `{md(result.action)}` | "
            f"`{md(result.current_ref)}` | `{md(result.latest_ref)}` | {md(result.note)} |"
        )
    return "\n".join(lines) + "\n"


def update_outdated_actions(root: Path, actions: list[ActionUse], results: list[CheckResult]) -> int:
    updates = 0
    for action, result in zip(actions, results):
        if result.status != "Outdated" or not result.latest_ref:
            continue
        workflow = confined_workflow_path(root, action.workflow)
        lines = workflow.read_text(encoding="utf-8").splitlines()
        index = action.line - 1
        if index < 0 or index >= len(lines):
            continue
        old_ref = action.action
        new_ref = f"{result.action}@{result.latest_ref}"
        if old_ref not in lines[index]:
            continue
        lines[index] = lines[index].replace(old_ref, new_ref, 1)
        with confined_workflow_path(root, workflow).open("w", encoding="utf-8") as output:
            output.write("\n".join(lines) + "\n")
        updates += 1
        print(f"Updated {action.workflow.relative_to(root)}:{action.line}: {old_ref} -> {new_ref}")
    return updates


def run(root: Path, report: Path, allow_outdated: bool, write: bool) -> int:
    root = root.resolve()
    report = confined_report_path(root, report)
    token = os.environ.get("GITHUB_TOKEN")
    actions = parse_action_uses(root)
    results = [check_action(action, root, token) for action in actions]
    if write:
        updates = update_outdated_actions(root, actions, results)
        if updates:
            actions = parse_action_uses(root)
            results = [check_action(action, root, token) for action in actions]
    report.write_text(render_report(results), encoding="utf-8")
    summary = summarize(results)
    print("GitHub Actions version check summary")
    for key, value in summary.items():
        print(f"{key}: {value}")
    if allow_outdated:
        return 0
    fail = any(result.status == "Outdated" or result.status == "Error" for result in results)
    return 1 if fail else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", default="actions-version-report.md")
    parser.add_argument("--allow-outdated", action="store_true", help="write the report without failing on outdated actions")
    parser.add_argument("--write", action="store_true", help="update outdated GitHub Actions uses references in workflow files")
    args = parser.parse_args(argv)
    try:
        return run(Path.cwd(), Path(args.report), args.allow_outdated, args.write)
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
