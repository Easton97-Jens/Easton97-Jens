#!/usr/bin/env python3
"""Select a unique open Python-update PR from the exact trusted repository branch."""

import argparse
import json
import sys


def select_pull_request(records, *, repository, owner, base, branch):
    if not isinstance(records, list):
        raise ValueError("pull request response must be an array")
    selected = []
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("pull request response contains a non-object")
        number = record.get("number")
        head, target = record.get("head"), record.get("base")
        if not isinstance(head, dict) or not isinstance(target, dict):
            raise ValueError("pull request lacks its head or base")
        head_repo, base_repo = head.get("repo"), target.get("repo")
        if not isinstance(head_repo, dict) or not isinstance(base_repo, dict):
            raise ValueError("pull request repository is missing")
        if (
            type(number) is not int or number < 1 or record.get("state") != "open"
            or head.get("ref") != branch or head.get("label") != f"{owner}:{branch}"
            or head_repo.get("full_name") != repository
            or target.get("ref") != base or base_repo.get("full_name") != repository
        ):
            raise ValueError("pull request does not match the trusted update branch")
        selected.append(number)
    if len(selected) > 1:
        raise ValueError("multiple open pull requests match the update branch")
    return str(selected[0]) if selected else ""


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repository", "owner", "base", "branch"):
        parser.add_argument(f"--{name}", required=True)
    args = parser.parse_args(argv)
    try:
        payload = sys.stdin.read(1024 * 1024 + 1)
        if len(payload) > 1024 * 1024:
            raise ValueError("pull request response exceeds the size limit")
        number = select_pull_request(json.loads(payload), **vars(args))
    except ValueError as exc:
        print(f"python-update-pr: {exc}", file=sys.stderr)
        return 1
    if number:
        print(number)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
