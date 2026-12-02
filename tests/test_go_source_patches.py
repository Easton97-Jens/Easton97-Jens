"""Exercise the Go patch gate against real, disposable Git work trees."""

import copy
import difflib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "apply-go-source-patches.py"
SPEC = importlib.util.spec_from_file_location("go_source_patches", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def digest(content):
    return hashlib.sha256(content.encode()).hexdigest()


class GoSourcePatchTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="go-source-patch-test-", dir=ROOT.parent)
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.source = self.directory / "go"
        self.assets = self.directory / "assets"
        self.source.mkdir()
        (self.assets / "scripts").mkdir(parents=True)
        (self.assets / ".deps").mkdir()
        (self.assets / "patches/go/test").mkdir(parents=True)
        shutil.copyfile(SCRIPT, self.assets / "scripts/apply-go-source-patches.py")
        self.before = {"src/first.txt": "first\nvalue=old\nlast\n",
                       "src/second.txt": "second\nvalue=old\nlast\n",
                       "untouched.txt": "keep this file\n",
                       ".gitignore": "/bin/\n/pkg/\n/src/generated.go\n"}
        self.after = {name: content.replace("value=old", "value=new")
                      for name, content in self.before.items()}
        for name, content in self.before.items():
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
        self.git("init", "--quiet")
        self.git("add", ".")
        self.git("-c", "user.name=Patch Fixture", "-c", "user.email=fixture@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "--quiet", "-m", "Fixture")
        self.commit = self.git("rev-parse", "HEAD").stdout.strip()
        self.manifest = {"schema_version": 1,
                         "patch_sets": [{"base_commit": self.commit, "patches": []}]}
        self.add_patch("first", ["src/first.txt"])

    def git(self, *arguments):
        environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        environment.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        return subprocess.run(["git", "-C", str(self.source), *arguments],
                              text=True, capture_output=True, check=True, env=environment)

    def save_manifest(self):
        (self.assets / ".deps/go-source-patches.json").write_text(json.dumps(self.manifest))

    def add_patch(self, identifier, files):
        content = "".join("".join(difflib.unified_diff(
            self.before[name].splitlines(keepends=True), self.after[name].splitlines(keepends=True),
            fromfile="a/" + name, tofile="b/" + name)) for name in files)
        path = f"patches/go/test/{identifier}.patch"
        (self.assets / path).write_text(content)
        patch = {
            "id": identifier, "kind": "local-fix", "description": "Test-only local source change.",
            "path": path, "sha256": digest(content),
            "upstream": {"repository": "https://github.com/golang/go", "commit": self.commit,
                         "url": "https://github.com/golang/go/commit/" + self.commit},
            "source_urls": ["https://github.com/golang/go/commit/" + self.commit],
            "files": [{"path": name, "pre_sha256": digest(self.before[name]),
                       "post_sha256": digest(self.after[name])} for name in files],
        }
        self.manifest["patch_sets"][0]["patches"].append(patch)
        self.save_manifest()
        return patch

    def cli(self, action="apply", *, commit=None, source=None):
        command = [sys.executable, str(self.assets / "scripts/apply-go-source-patches.py"),
                   "--commit", commit or self.commit, "--" + action]
        if action != "describe":
            command.extend(["--source", str(source or self.source)])
        return subprocess.run(command, text=True, capture_output=True, check=False)

    def assert_rejected(self, result, message=None):
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertEqual(result.stdout, "")
        if message:
            self.assertIn(message, result.stderr)

    def assert_original(self, name="src/first.txt"):
        self.assertEqual((self.source / name).read_text(), self.before[name])

    def test_git_rejects_unexpected_operations_and_operands_before_execution(self):
        attempts = (
            ("--exec-path=/untrusted", "apply", "-"),
            ("-c", "alias.untrusted=!unexpected-command", "untrusted"),
            ("reset", "--hard", "HEAD"),
            ("apply", "--unsafe-paths", "-"),
            ("apply", "--directory=../outside", "-"),
            ("ls-tree", "-z", "HEAD", "--", "src/first.txt", "--output=outside"),
            ("ls-tree", "-z", "HEAD", "--", "../outside"),
            ("ls-tree", "-z", "HEAD", "--", ".git/config"),
            ("cat-file", "blob", "--filters"),
            ("cat-file", "blob", "HEAD:src/first.txt"),
        )
        for arguments in attempts:
            with self.subTest(arguments=arguments):
                with mock.patch.object(MODULE.subprocess, "run") as process:
                    with self.assertRaises(MODULE.PatchError):
                        MODULE.git(self.source, *arguments)
                    self.assertFalse(process.called, "Rejected Git arguments reached process execution")
        self.assert_original()

    def test_git_accepts_literal_worktree_names_with_shell_metacharacters(self):
        literal = self.directory / "go with spaces; $(touch injected)"
        self.source.rename(literal)
        self.source = literal
        result = self.cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.cli("verify").stdout, result.stdout)
        self.assertEqual((self.source / "src/first.txt").read_text(), self.after["src/first.txt"])
        self.assertFalse((self.source / "injected").exists())
        self.assertFalse((self.directory / "injected").exists())

    def test_apply_verify_describe_and_repeats_have_identical_provenance(self):
        expected = self.cli("describe")
        self.assertEqual(expected.returncode, 0, expected.stderr)
        self.assertEqual(json.loads(expected.stdout)["patches"], self.manifest["patch_sets"][0]["patches"])
        for action in ("apply", "verify", "apply", "verify"):
            result = self.cli(action)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, expected.stdout)
        self.assertEqual((self.source / "src/first.txt").read_text(), self.after["src/first.txt"])
        self.assertEqual(self.git("diff", "--cached", "--name-only").stdout, "")

    def test_verify_requires_complete_postimages(self):
        self.assert_rejected(self.cli("verify"), "not applied")
        self.assert_original()

    def test_ignored_compiler_outputs_and_untracked_root_logs_are_allowed(self):
        (self.source / "bin").mkdir()
        (self.source / "bin/go").write_text("compiler fixture\n")
        (self.source / "src/generated.go").write_text("generated build output\n")
        (self.source / "build.log").write_text("build log\n")
        result = self.cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.cli("verify").returncode, 0)
        self.assertTrue((self.source / "bin/go").exists())
        self.assertTrue((self.source / "src/generated.go").exists())

    def test_untracked_source_injection_is_rejected_without_deletion(self):
        injected = self.source / "src/injected.go"
        injected.write_text("package runtime\nfunc init() {}\n")
        for action in ("apply", "verify"):
            self.assert_rejected(self.cli(action), "Untracked source files")
        self.assertTrue(injected.exists())
        self.assert_original()

    def test_unrelated_tracked_change_is_preserved_and_rejected(self):
        other = self.source / "untouched.txt"
        other.write_text("user change\n")
        self.assert_rejected(self.cli(), "Unexpected tracked changes")
        self.assertEqual(other.read_text(), "user change\n")
        self.assert_original()

    def test_staged_even_legitimate_patch_is_rejected(self):
        (self.source / "src/first.txt").write_text(self.after["src/first.txt"])
        self.git("add", "src/first.txt")
        self.assert_rejected(self.cli(), "Staged changes")
        self.assertIn("src/first.txt", self.git("diff", "--cached", "--name-only").stdout)

    def test_assume_unchanged_and_skip_worktree_cannot_hide_changes(self):
        for flag, undo in (("--assume-unchanged", "--no-assume-unchanged"),
                           ("--skip-worktree", "--no-skip-worktree")):
            with self.subTest(flag=flag):
                self.git("update-index", flag, "untouched.txt")
                (self.source / "untouched.txt").write_text("hidden user edit\n")
                self.assert_rejected(self.cli(), "Index flags")
                self.assert_original()
                self.git("update-index", undo, "untouched.txt")
                (self.source / "untouched.txt").write_text(self.before["untouched.txt"])

    def test_incorrect_worktree_preimage_is_rejected(self):
        target = self.source / "src/first.txt"
        target.write_text("foreign source contents\n")
        self.assert_rejected(self.cli(), "Unexpected file contents")
        self.assertEqual(target.read_text(), "foreign source contents\n")

    def test_manifest_preimage_must_match_committed_blob(self):
        self.manifest["patch_sets"][0]["patches"][0]["files"][0]["pre_sha256"] = "0" * 64
        self.save_manifest()
        self.assert_rejected(self.cli(), "Committed preimage mismatch")
        self.assert_original()

    def test_bad_postimage_is_detected_before_source_is_modified(self):
        self.manifest["patch_sets"][0]["patches"][0]["files"][0]["post_sha256"] = "0" * 64
        self.save_manifest()
        self.assert_rejected(self.cli(), "Patch postimage mismatch")
        self.assert_original()
        self.assertEqual(self.git("status", "--porcelain").stdout, "")

    def test_tampered_patch_bytes_are_rejected(self):
        patch = self.manifest["patch_sets"][0]["patches"][0]
        path = self.assets / patch["path"]
        path.write_text(path.read_text() + "tampering\n")
        self.assert_rejected(self.cli(), "Patch SHA256 mismatch")
        self.assert_original()

    def test_undeclared_patch_target_is_rejected(self):
        first = self.manifest["patch_sets"][0]["patches"][0]
        second = self.add_patch("second", ["src/second.txt"])
        combined = (self.assets / first["path"]).read_text() + (self.assets / second["path"]).read_text()
        (self.assets / first["path"]).write_text(combined)
        first["sha256"] = digest(combined)
        self.manifest["patch_sets"][0]["patches"].pop()
        self.save_manifest()
        self.assert_rejected(self.cli(), "Patch paths do not match manifest")
        self.assert_original()
        self.assert_original("src/second.txt")

    def test_multiple_disjoint_patches_allow_one_already_applied(self):
        self.add_patch("second", ["src/second.txt"])
        (self.source / "src/first.txt").write_text(self.after["src/first.txt"])
        result = self.cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in ("src/first.txt", "src/second.txt"):
            self.assertEqual((self.source / name).read_text(), self.after[name])
        self.assertEqual(self.cli("verify").stdout, result.stdout)

    def test_partial_multi_file_patch_is_rejected(self):
        self.manifest["patch_sets"][0]["patches"] = []
        self.add_patch("combined", ["src/first.txt", "src/second.txt"])
        (self.source / "src/first.txt").write_text(self.after["src/first.txt"])
        self.assert_rejected(self.cli(), "Partially applied patch")
        self.assert_original("src/second.txt")

    def test_overlap_between_patch_targets_is_rejected(self):
        self.add_patch("duplicate", ["src/first.txt"])
        self.assert_rejected(self.cli(), "disjoint files")
        self.assert_original()

    def test_second_patch_failure_is_atomic_for_source(self):
        second = self.add_patch("second", ["src/second.txt"])
        path = self.assets / second["path"]
        bad = path.read_text().replace("-value=old", "-value=absent")
        path.write_text(bad)
        second["sha256"] = digest(bad)
        self.save_manifest()
        self.assert_rejected(self.cli(), "git apply --check")
        self.assert_original()
        self.assert_original("src/second.txt")

    def test_custom_commit_has_empty_patch_set_and_requires_pristine_source(self):
        self.git("-c", "user.name=Patch Fixture", "-c", "user.email=fixture@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "--allow-empty", "--quiet", "-m", "Custom")
        custom = self.git("rev-parse", "HEAD").stdout.strip()
        for action in ("describe", "apply", "verify"):
            result = self.cli(action, commit=custom)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout),
                             {"schema_version": 1, "base_commit": custom, "patches": []})
        (self.source / "src/first.txt").write_text(self.after["src/first.txt"])
        self.assert_rejected(self.cli("verify", commit=custom), "Unexpected tracked changes")

    def test_wrong_head_or_relative_source_is_rejected(self):
        self.assert_rejected(self.cli(commit="f" * 40), "does not match requested commit")
        self.assert_rejected(self.cli(source=Path("relative-source")), "absolute path")
        self.assert_original()

    def test_file_mode_change_is_rejected_even_when_repo_disables_filemode(self):
        self.git("config", "core.fileMode", "false")
        (self.source / "src/first.txt").chmod(0o755)
        self.assert_rejected(self.cli(), "File mode changed")
        self.assert_original()

    def test_symlink_source_and_target_are_rejected(self):
        alias = self.directory / "source-alias"
        alias.symlink_to(self.source, target_is_directory=True)
        self.assert_rejected(self.cli(source=alias), "Symlink path")
        target = self.source / "src/first.txt"
        outside = self.directory / "outside.txt"
        outside.write_text(self.before["src/first.txt"])
        target.unlink()
        target.symlink_to(outside)
        self.assert_rejected(self.cli(), "Symlink path")
        self.assertEqual(outside.read_text(), self.before["src/first.txt"])

    def test_symlink_parent_is_rejected(self):
        original = self.source / "src"
        moved = self.directory / "moved-src"
        original.rename(moved)
        original.symlink_to(moved, target_is_directory=True)
        # Git may report the replacement directory itself as extra source
        # before the individual target-path check; either gate must reject it.
        self.assert_rejected(self.cli())
        self.assertEqual((moved / "first.txt").read_text(), self.before["src/first.txt"])

    def test_symlink_patch_and_manifest_are_rejected(self):
        for relative in (self.manifest["patch_sets"][0]["patches"][0]["path"],
                         ".deps/go-source-patches.json"):
            with self.subTest(relative=relative):
                path = self.assets / relative
                content = path.read_bytes()
                outside = self.directory / "outside-asset"
                outside.write_bytes(content)
                path.unlink()
                path.symlink_to(outside)
                self.assert_rejected(self.cli("describe"), "Symlink path")
                path.unlink()
                path.write_bytes(content)
        self.assert_original()

    def test_manifest_paths_cannot_escape(self):
        original = copy.deepcopy(self.manifest)
        for field in ("patch", "target"):
            for path in ("../outside", "/absolute", "src/../outside", "src/.git/config"):
                with self.subTest(field=field, path=path):
                    self.manifest = copy.deepcopy(original)
                    patch = self.manifest["patch_sets"][0]["patches"][0]
                    if field == "patch":
                        patch["path"] = path
                    else:
                        patch["files"][0]["path"] = path
                    self.save_manifest()
                    self.assert_rejected(self.cli("describe"), "Unsafe relative path")

    def test_post_apply_failure_restores_own_changes_and_preserves_foreign_file(self):
        real_git = MODULE.git

        def mutate_after_apply(directory, *arguments, **kwargs):
            result = real_git(directory, *arguments, **kwargs)
            if Path(directory) == self.source and arguments == ("apply", "-"):
                (self.source / "untouched.txt").write_text("concurrent foreign edit\n")
            return result

        with mock.patch.object(MODULE, "git", side_effect=mutate_after_apply):
            with self.assertRaisesRegex(MODULE.PatchError, "restored only our own changes"):
                MODULE.run(self.assets, self.commit, "apply", self.source)
        self.assert_original()
        self.assertEqual((self.source / "untouched.txt").read_text(), "concurrent foreign edit\n")

    def test_rollback_does_not_overwrite_foreign_change_to_a_patched_file(self):
        self.add_patch("second", ["src/second.txt"])
        real_git = MODULE.git

        def mutate_after_apply(directory, *arguments, **kwargs):
            result = real_git(directory, *arguments, **kwargs)
            if Path(directory) == self.source and arguments == ("apply", "-"):
                (self.source / "src/first.txt").write_text("concurrent foreign edit\n")
            return result

        with mock.patch.object(MODULE, "git", side_effect=mutate_after_apply):
            with self.assertRaisesRegex(MODULE.PatchError, "preserved independently changed files: src/first.txt"):
                MODULE.run(self.assets, self.commit, "apply", self.source)
        self.assertEqual((self.source / "src/first.txt").read_text(), "concurrent foreign edit\n")
        self.assert_original("src/second.txt")

    def test_rollback_preserves_a_patch_already_present_before_this_invocation(self):
        self.add_patch("second", ["src/second.txt"])
        (self.source / "src/first.txt").write_text(self.after["src/first.txt"])
        real_git = MODULE.git

        def mutate_after_apply(directory, *arguments, **kwargs):
            result = real_git(directory, *arguments, **kwargs)
            if Path(directory) == self.source and arguments == ("apply", "-"):
                (self.source / "untouched.txt").write_text("concurrent foreign edit\n")
            return result

        with mock.patch.object(MODULE, "git", side_effect=mutate_after_apply):
            with self.assertRaises(MODULE.PatchError):
                MODULE.run(self.assets, self.commit, "apply", self.source)
        self.assertEqual((self.source / "src/first.txt").read_text(), self.after["src/first.txt"])
        self.assert_original("src/second.txt")


if __name__ == "__main__":
    unittest.main()
