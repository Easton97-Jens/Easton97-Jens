#!/usr/bin/env python3
"""Safely check or update the repository's Python 3.14 patch version."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import urllib.error
import urllib.request


CANONICAL_RELEASE_API_URL = "https://www.python.org/api/v2/downloads/release/?is_published=true"
RELEASE_API_URL = CANONICAL_RELEASE_API_URL
VERSION_FILENAME = ".python-version"
VERSION_RE = re.compile(r"^3\.14\.(?P<patch>0|[1-9]\d*)$", re.ASCII)
RELEASE_NAME_RE = re.compile(r"^Python 3\.14\.(?P<patch>0|[1-9]\d*)$", re.ASCII)
MAX_METADATA_BYTES = 2 * 1024 * 1024
MAX_VERSION_BYTES = 64
_UNSET = object()


class VersionError(ValueError):
    """Reject unsafe version files, candidates, and downgrade requests."""


class MetadataError(ValueError):
    """Reject unavailable or malformed official release metadata."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        raise MetadataError("Python.org release metadata must not redirect")


@dataclass(frozen=True, order=True)
class PythonVersion:
    """A validated stable Python 3.14 patch version."""

    patch: int

    def __str__(self) -> str:
        return f"3.14.{self.patch}"


def parse_stable_version(value: object) -> PythonVersion:
    """Return a stable supported version or reject every other representation."""

    if type(value) is not str:
        raise VersionError("version must be a string in the exact form 3.14.N")
    match = VERSION_RE.fullmatch(value)
    if match is None:
        raise VersionError("version must be an exact stable 3.14.N value with nonnegative N")
    return PythonVersion(patch=int(match.group("patch")))


def _validate_release_endpoint(url: object) -> None:
    """Defend the fixed API URL against accidental or test-time substitution."""

    if url != CANONICAL_RELEASE_API_URL:
        raise MetadataError("release metadata must use the canonical Python.org endpoint")


def fetch_release_metadata(opener: object | None = None) -> object:
    """Fetch the fixed release API with no redirects and bounded JSON input."""

    _validate_release_endpoint(RELEASE_API_URL)
    client = opener if opener is not None else urllib.request.build_opener(NoRedirect())
    request = urllib.request.Request(
        RELEASE_API_URL,
        headers={"Accept": "application/json", "User-Agent": "python-version-updater"},
    )
    try:
        with client.open(request, timeout=30) as response:
            if response.geturl() != CANONICAL_RELEASE_API_URL or response.status != 200:
                raise MetadataError("Python.org returned an unexpected release metadata response")
            if response.headers.get_content_type() != "application/json":
                raise MetadataError("Python.org release metadata is not JSON")
            length = response.headers.get("Content-Length")
            if length is not None and (
                not re.fullmatch(r"[0-9]+", length) or int(length) > MAX_METADATA_BYTES
            ):
                raise MetadataError("Python.org release metadata exceeds the size limit")
            payload = response.read(MAX_METADATA_BYTES + 1)
            if len(payload) > MAX_METADATA_BYTES:
                raise MetadataError("Python.org release metadata exceeds the size limit")
        return json.loads(payload.decode("utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        if isinstance(exc, MetadataError):
            raise
        raise MetadataError("cannot read valid Python.org release metadata") from exc


def _required_boolean(record: dict[str, object], field: str, index: int) -> bool:
    value = record.get(field, _UNSET)
    if type(value) is not bool:
        raise MetadataError(f"release metadata record {index} has an invalid {field}")
    return value


def select_latest_stable_version(metadata: object) -> PythonVersion:
    """Select the highest published, non-prerelease stable 3.14 patch."""

    if type(metadata) is not list:
        raise MetadataError("release metadata must be a JSON array")

    candidates: list[PythonVersion] = []
    for index, record in enumerate(metadata):
        if type(record) is not dict:
            raise MetadataError(f"release metadata record {index} is not an object")
        name = record.get("name", _UNSET)
        if type(name) is not str:
            raise MetadataError(f"release metadata record {index} has an invalid name")
        if not _required_boolean(record, "is_published", index):
            raise MetadataError("release metadata contained an unpublished release")
        pre_release = _required_boolean(record, "pre_release", index)
        if not name.startswith("Python 3.14.") or pre_release:
            continue

        match = RELEASE_NAME_RE.fullmatch(name)
        if match is None:
            raise MetadataError(f"release metadata record {index} has an invalid stable 3.14 name")
        candidates.append(PythonVersion(patch=int(match.group("patch"))))

    if not candidates:
        raise MetadataError("release metadata contains no published stable Python 3.14 patch")
    return max(candidates)


def resolve_latest_stable_version(
    *,
    opener: object | None = None,
    metadata: object = _UNSET,
) -> PythonVersion:
    """Resolve metadata through an injectable offline seam for focused tests."""

    if metadata is _UNSET:
        metadata = fetch_release_metadata(opener=opener)
    return select_latest_stable_version(metadata)


def repository_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _read_current_version_with_stat(root: Path | None = None):
    target = (root if root is not None else repository_root()) / VERSION_FILENAME
    try:
        before = target.lstat()
        if not stat.S_ISREG(before.st_mode) or before.st_size > MAX_VERSION_BYTES:
            raise VersionError(".python-version must be a small regular non-symlink file")
        descriptor = os.open(target, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(descriptor, "rb") as source:
            after = os.fstat(source.fileno())
            if (before.st_dev, before.st_ino, before.st_mtime_ns, before.st_size) != (
                after.st_dev, after.st_ino, after.st_mtime_ns, after.st_size
            ):
                raise VersionError(".python-version changed while being read")
            content = source.read(MAX_VERSION_BYTES + 1).decode("utf-8")
    except (OSError, UnicodeError) as exc:
        raise VersionError("cannot read canonical .python-version safely") from exc
    if content.endswith("\n"):
        content = content[:-1]
    return parse_stable_version(content), before


def read_current_version(root: Path | None = None) -> PythonVersion:
    return _read_current_version_with_stat(root)[0]


def atomic_update_version(version: PythonVersion, *, root: Path, previous_stat) -> None:
    target = root / VERSION_FILENAME
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="wb", prefix=".python-version-", dir=root,
                                         delete=False) as output:
            temporary = Path(output.name)
            output.write(f"{version}\n".encode("utf-8"))
            output.flush()
            os.fsync(output.fileno())
        os.chmod(temporary, stat.S_IMODE(previous_stat.st_mode))
        current = target.lstat()
        if not stat.S_ISREG(current.st_mode) or (
            current.st_dev, current.st_ino, current.st_mtime_ns, current.st_size
        ) != (
            previous_stat.st_dev, previous_stat.st_ino,
            previous_stat.st_mtime_ns, previous_stat.st_size
        ):
            raise VersionError(".python-version changed before the update")
        os.replace(temporary, target)
    except OSError as exc:
        raise VersionError("cannot atomically update .python-version") from exc
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def execute(*, update=False, expected_version=None, metadata=_UNSET, root=None) -> dict:
    root = root if root is not None else repository_root()
    current, previous_stat = _read_current_version_with_stat(root)
    latest = resolve_latest_stable_version(metadata=metadata)
    if latest < current:
        raise VersionError("Python.org release metadata would downgrade the current version")
    if expected_version is not None and latest != parse_stable_version(expected_version):
        raise VersionError("latest Python version no longer matches the validated candidate")
    available = latest != current
    if update and available:
        atomic_update_version(latest, root=root, previous_stat=previous_stat)
    return {
        "current_version": str(current),
        "latest_version": str(latest),
        "update_available": available,
        "status": "update_available" if available else "current",
        "changed": bool(update and available),
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--update", action="store_true")
    parser.add_argument("--expected-version", metavar="3.14.N")
    parser.add_argument("--json", action="store_true")
    return parser


def main(argv=None) -> int:
    args = build_arg_parser().parse_args(argv)
    try:
        result = execute(update=args.update, expected_version=args.expected_version)
    except (VersionError, MetadataError) as exc:
        if args.json:
            print(json.dumps({"status": "error", "error": str(exc)}))
        else:
            print(f"python-version-updater: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True) if args.json else
          f"Python {result['current_version']}: {result['status']} (latest {result['latest_version']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
