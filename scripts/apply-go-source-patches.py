#!/usr/bin/env python3
"""Apply or verify the small, hash-pinned Go source patch set.

Only existing, disjoint tracked text files may change. The index must match
HEAD; ignored compiler output is allowed, extra untracked source is not.
No checkout/reset/clean is used.
Apply, verify and describe emit the same deterministic provenance document.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
import tempfile


ROOT = Path(__file__).absolute().parents[1]
COMMIT = re.compile(r"[0-9a-f]{40}\Z")
SHA256 = re.compile(r"[0-9a-f]{64}\Z")
IDENTIFIER = re.compile(r"[a-z0-9][a-z0-9._-]*\Z")
RELATIVE = re.compile(r"[A-Za-z0-9._/-]+\Z")
GIT_FIXED_ARGUMENTS = (
    ("apply", "--summary", "-"),
    ("apply", "--numstat", "-z", "-"),
    ("apply", "--check", "-"),
    ("apply", "-"),
    ("rev-parse", "--show-toplevel"),
    ("rev-parse", "--verify", "HEAD"),
    ("diff", "--cached", "--quiet", "--no-ext-diff", "--no-textconv", "HEAD", "--"),
    ("diff", "--name-only", "-z", "--no-renames", "--no-ext-diff", "--no-textconv", "HEAD", "--"),
    ("ls-files", "-v", "-z"),
    ("ls-files", "--others", "--exclude-standard", "-z", "--", "src"),
    ("init", "--quiet"),
)


class PatchError(ValueError):
    pass


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise PatchError(message)


def keys(value, expected, label):
    require(isinstance(value, dict) and set(value) == set(expected),
            f"{label}: expected fields {', '.join(expected)}")


def relative_path(value):
    require(isinstance(value, str) and RELATIVE.fullmatch(value)
            and not value.startswith("/")
            and all(part not in ("", ".", "..", ".git") for part in value.split("/")),
            f"Unsafe relative path: {value!r}")
    return PurePosixPath(value)


def checked_absolute(path):
    path = Path(path)
    require(path.is_absolute() and ".." not in path.parts,
            f"Expected an absolute path without '..': {path}")
    for component in (*reversed(path.parents), path):
        require(not component.is_symlink(), f"Symlink path is not allowed: {component}")
    return path


def regular_file(root, relative):
    path = checked_absolute(root / relative_path(relative))
    require(path.is_file() and stat.S_ISREG(path.stat().st_mode),
            f"Expected an existing regular file: {path}")
    return path


def checked_git_arguments(arguments):
    """Select fixed Git operations; validate the two variable operands."""
    require(all(isinstance(argument, str) for argument in arguments),
            "Git arguments must be strings")
    for fixed in GIT_FIXED_ARGUMENTS:
        if arguments == fixed:
            return list(fixed)
    if len(arguments) == 5 and arguments[:4] == ("ls-tree", "-z", "HEAD", "--"):
        return ["ls-tree", "-z", "HEAD", "--", str(relative_path(arguments[4]))]
    if len(arguments) == 3 and arguments[:2] == ("cat-file", "blob"):
        require(COMMIT.fullmatch(arguments[2]), "Git blob operand must be a full lowercase SHA")
        return ["cat-file", "blob", arguments[2]]
    raise PatchError("Unsupported Git command arguments")


def git(directory, *arguments, data=None, check=True):
    directory = checked_absolute(directory)
    arguments = checked_git_arguments(arguments)
    # Caller Git overrides must not redirect this operation to another index
    # or work tree. Diff commands never invoke external diff/textconv tools.
    environment = {key: value for key, value in os.environ.items()
                   if not key.startswith("GIT_")}
    environment.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                       GIT_OPTIONAL_LOCKS="0", LC_ALL="C")
    result = subprocess.run(
        ["git", "-c", "core.fsmonitor=false",
         "-c", "core.fileMode=true", "-c", "core.autocrlf=false",
         "--literal-pathspecs", *arguments], input=data, capture_output=True,
        cwd=directory, env=environment, check=False,
    )
    if check and result.returncode:
        detail = result.stderr.decode("utf-8", "replace").strip()
        raise PatchError(f"git {' '.join(arguments[:3])} failed: {detail}")
    return result


def no_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"Duplicate manifest field: {key}")
        result[key] = value
    return result


def validate_patch_metadata(patch, base, identifiers):
    """Validate patch identity and provenance before reading its content."""
    keys(patch, ("id", "kind", "description", "path", "sha256", "upstream",
                 "source_urls", "files"), "Patch")
    identifier = patch["id"]
    require(isinstance(identifier, str) and IDENTIFIER.fullmatch(identifier)
            and identifier not in identifiers, "Invalid or duplicate patch id")
    identifiers.add(identifier)
    require(patch["kind"] in ("upstream-backport", "local-fix"), "Invalid patch kind")
    require(isinstance(patch["description"], str) and patch["description"].strip(),
            "Patch description is required")
    upstream = patch["upstream"]
    keys(upstream, ("repository", "commit", "url"), "Upstream provenance")
    require(upstream["repository"] == "https://github.com/golang/go"
            and isinstance(upstream["commit"], str) and COMMIT.fullmatch(upstream["commit"])
            and upstream["url"] == upstream["repository"] + "/commit/" + upstream["commit"],
            "Invalid official Go source provenance")
    require(patch["kind"] != "local-fix" or upstream["commit"] == base,
            "A local fix must cite its official base commit, not an upstream fix")
    require(isinstance(patch["source_urls"], list) and patch["source_urls"]
            and all(isinstance(url, str) and url.startswith("https://")
                    for url in patch["source_urls"]), "source_urls must contain HTTPS sources")


def validate_patch_files(patch, targets):
    """Validate declared file hashes and enforce disjoint targets per set."""
    require(isinstance(patch["files"], list) and patch["files"], "Patch files are required")
    declared = set()
    for entry in patch["files"]:
        keys(entry, ("path", "pre_sha256", "post_sha256"), "Patched file")
        relative_path(entry["path"])
        require(entry["path"] not in targets, "Patches must modify disjoint files")
        targets.add(entry["path"])
        declared.add(entry["path"])
        require(all(isinstance(entry[key], str) and SHA256.fullmatch(entry[key])
                    for key in ("pre_sha256", "post_sha256"))
                and entry["pre_sha256"] != entry["post_sha256"], "Invalid file hashes")
    return declared


def validate_patch_paths(root, identifier, content, declared):
    """Validate the paths reported by Git against the declared targets."""
    # Renames, modes, binary/add/delete patches are deliberately unsupported
    # by this text-only backport helper.
    summary = git(root, "apply", "--summary", "-", data=content).stdout
    require(not summary, f"Only existing text-file modifications are allowed: {identifier}")
    actual = []
    for record in git(root, "apply", "--numstat", "-z", "-", data=content).stdout.split(b"\0"):
        if record:
            added, removed, path = record.decode("utf-8").split("\t", 2)
            require(added.isdecimal() and removed.isdecimal(), "Binary patch is not allowed")
            relative_path(path)
            actual.append(path)
    require(len(actual) == len(set(actual)) and set(actual) == declared,
            f"Patch paths do not match manifest: {identifier}")


def load_manifest(root):
    """Validate all manifest entries and patch bytes, including unused sets."""
    root = checked_absolute(root)
    manifest_path = regular_file(root, ".deps/go-source-patches.json")
    manifest = json.loads(manifest_path.read_text(), object_pairs_hook=no_duplicate_keys)
    keys(manifest, ("schema_version", "patch_sets"), "Manifest")
    require(manifest["schema_version"] == 1 and isinstance(manifest["patch_sets"], list),
            "Unsupported Go source patch manifest")
    commits, patch_bytes = set(), {}
    for patch_set in manifest["patch_sets"]:
        keys(patch_set, ("base_commit", "patches"), "Patch set")
        base = patch_set["base_commit"]
        require(isinstance(base, str) and COMMIT.fullmatch(base) and base not in commits,
                "Invalid or duplicate base_commit")
        commits.add(base)
        require(isinstance(patch_set["patches"], list), "patches must be a list")
        identifiers, targets = set(), set()
        for patch in patch_set["patches"]:
            validate_patch_metadata(patch, base, identifiers)
            identifier = patch["id"]
            patch_path = relative_path(patch["path"])
            require(patch_path.parts[:2] == ("patches", "go"), "Patch must be under patches/go")
            content = regular_file(root, patch["path"]).read_bytes()
            require(isinstance(patch["sha256"], str) and SHA256.fullmatch(patch["sha256"])
                    and sha256(content) == patch["sha256"], f"Patch SHA256 mismatch: {identifier}")
            declared = validate_patch_files(patch, targets)
            validate_patch_paths(root, identifier, content, declared)
            patch_bytes[(base, identifier)] = content
    return manifest, patch_bytes


def inspect_source(source, commit, patches):
    """Return exact pre/post states, rejecting unrelated or hidden changes."""
    source = checked_absolute(source)
    require(source.is_dir(), f"Source directory does not exist: {source}")
    top = git(source, "rev-parse", "--show-toplevel").stdout.decode().strip()
    require(Path(top) == source, "--source must be the Git work-tree root")
    head = git(source, "rev-parse", "--verify", "HEAD").stdout.decode().strip()
    require(head == commit, f"Source HEAD {head} does not match requested commit {commit}")
    require(git(source, "diff", "--cached", "--quiet", "--no-ext-diff", "--no-textconv",
                "HEAD", "--", check=False).returncode == 0,
            "Staged changes are not allowed; the index must match HEAD")
    flags = git(source, "ls-files", "-v", "-z").stdout.split(b"\0")
    require(all(not entry or entry[:1] == b"H" for entry in flags),
            "Index flags or conflicts can hide tracked changes")
    extra_source = git(source, "ls-files", "--others", "--exclude-standard", "-z", "--", "src").stdout
    require(not extra_source, "Untracked source files are not allowed: " +
            ", ".join(path.decode("utf-8", "replace") for path in extra_source.split(b"\0") if path))
    states, snapshots, post_paths = {}, {}, set()
    for patch in patches:
        patch_states = set()
        for entry in patch["files"]:
            name = entry["path"]
            path = regular_file(source, name)
            tree_entry = git(source, "ls-tree", "-z", "HEAD", "--", name).stdout
            metadata, separator, tree_path = tree_entry.rstrip(b"\0").partition(b"\t")
            fields = metadata.split()
            require(separator and tree_path.decode() == name and len(fields) == 3
                    and fields[0] in (b"100644", b"100755") and fields[1] == b"blob",
                    f"Patched path is not a regular tracked file: {name}")
            original = git(source, "cat-file", "blob", fields[2].decode()).stdout
            require(sha256(original) == entry["pre_sha256"], f"Committed preimage mismatch: {name}")
            mode = path.stat().st_mode
            require(bool(mode & 0o111) == (fields[0] == b"100755"), f"File mode changed: {name}")
            content = path.read_bytes()
            digest = sha256(content)
            require(digest in (entry["pre_sha256"], entry["post_sha256"]),
                    f"Unexpected file contents: {name}")
            state = "pre" if digest == entry["pre_sha256"] else "post"
            patch_states.add(state)
            snapshots[name] = (content, stat.S_IMODE(mode))
            if state == "post":
                post_paths.add(name)
        require(len(patch_states) == 1, f"Partially applied patch: {patch['id']}")
        states[patch["id"]] = patch_states.pop()
    changed = {path.decode("utf-8") for path in git(
        source, "diff", "--name-only", "-z", "--no-renames", "--no-ext-diff",
        "--no-textconv", "HEAD", "--").stdout.split(b"\0") if path}
    require(changed == post_paths,
            "Unexpected tracked changes: " + ", ".join(sorted(changed.symmetric_difference(post_paths))))
    return states, snapshots


def rollback_owned(source, before, expected):
    """Restore only our pending files still equal to what our patch wrote."""
    retained = []
    for name, (content, mode) in before.items():
        try:
            path = regular_file(source, name)
            current = path.read_bytes()
            if current == content:
                continue
            if current != expected[name] or stat.S_IMODE(path.stat().st_mode) != mode:
                retained.append(name)
                continue
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".go-patch-", delete=False) as handle:
                temporary = Path(handle.name)
                try:
                    handle.write(content)
                    handle.flush()
                    os.fchmod(handle.fileno(), mode)
                    # Check again immediately before replacement; preserve any
                    # concurrently changed content instead of overwriting it.
                    require(regular_file(source, name).read_bytes() == expected[name],
                            f"File changed during rollback: {name}")
                    os.replace(temporary, path)
                finally:
                    temporary.unlink(missing_ok=True)
        except (OSError, PatchError):
            retained.append(name)
    return retained


def apply_pending(source, commit, patches, patch_bytes, states, snapshots):
    pending = [patch for patch in patches if states[patch["id"]] == "pre"]
    if not pending:
        return
    payload = b"\n".join(patch_bytes[(commit, patch["id"])] for patch in pending)
    before = {entry["path"]: snapshots[entry["path"]]
              for patch in pending for entry in patch["files"]}
    expected = {}
    # Rehearse on private copies, checking postimages before touching source.
    # The same bytes then go through Git's atomic check/apply in the real tree.
    with tempfile.TemporaryDirectory(prefix=".go-source-patches-", dir=source) as directory:
        rehearsal = Path(directory)
        git(rehearsal, "init", "--quiet")
        for name, (content, mode) in before.items():
            path = rehearsal / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            path.chmod(mode)
        git(rehearsal, "apply", "--check", "-", data=payload)
        git(rehearsal, "apply", "-", data=payload)
        for patch in pending:
            for entry in patch["files"]:
                content = regular_file(rehearsal, entry["path"]).read_bytes()
                require(sha256(content) == entry["post_sha256"],
                        f"Patch postimage mismatch: {entry['path']}")
                expected[entry["path"]] = content
    current_states, current_snapshots = inspect_source(source, commit, patches)
    require(current_states == states and current_snapshots == snapshots,
            "Source changed while preparing patches")
    git(source, "apply", "--check", "-", data=payload)
    git(source, "apply", "-", data=payload)
    try:
        final_states, _ = inspect_source(source, commit, patches)
        require(all(state == "post" for state in final_states.values()), "Post-apply verification failed")
    except (OSError, PatchError) as error:
        retained = rollback_owned(source, before, expected)
        detail = "; preserved independently changed files: " + ", ".join(retained) if retained else ""
        raise PatchError(f"Post-apply verification failed; restored only our own changes{detail}: {error}") from error


def run(root, commit, action, source=None):
    require(isinstance(commit, str) and COMMIT.fullmatch(commit), "--commit must be a full lowercase Git SHA")
    manifest, patch_bytes = load_manifest(root)
    patches = next((entry["patches"] for entry in manifest["patch_sets"]
                    if entry["base_commit"] == commit), [])
    if action != "describe":
        states, snapshots = inspect_source(Path(source), commit, patches)
        if action == "apply":
            apply_pending(Path(source), commit, patches, patch_bytes, states, snapshots)
        else:
            require(all(state == "post" for state in states.values()), "Required source patches are not applied")
    return {"schema_version": 1, "base_commit": commit, "patches": patches}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", help="Absolute path to the checked-out Go work-tree root")
    parser.add_argument("--commit", required=True, help="Exact expected source commit")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_const", const="apply", dest="action")
    mode.add_argument("--verify", action="store_const", const="verify", dest="action")
    mode.add_argument("--describe", action="store_const", const="describe", dest="action")
    args = parser.parse_args(argv)
    if (args.action == "describe") != (args.source is None):
        parser.error("--apply/--verify require --source; --describe takes no --source")
    try:
        result = run(ROOT, args.commit, args.action, args.source)
        print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    except (OSError, ValueError) as error:
        print(f"Go source patches: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
