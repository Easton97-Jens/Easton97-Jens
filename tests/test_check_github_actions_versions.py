import importlib.util
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check-github-actions-versions.py"
spec = importlib.util.spec_from_file_location("check_github_actions_versions", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)


class GitHubActionsVersionsTests(unittest.TestCase):
    def test_parse_uses_entries_and_ignores_local_and_docker(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workflows = root / ".github" / "workflows"
            workflows.mkdir(parents=True)
            (workflows / "ci.yml").write_text(
                "steps:\n"
                "  - uses: actions/checkout@v4\n"
                "  - uses: github/codeql-action/init@v3\n"
                "  - uses: ./foo\n"
                "  - uses: docker://alpine:3\n",
                encoding="utf-8",
            )
            uses = mod.parse_action_uses(root)
        self.assertEqual([use.action for use in uses], ["actions/checkout@v4", "github/codeql-action/init@v3"])
        self.assertEqual(uses[1].owner, "github")
        self.assertEqual(uses[1].repo, "codeql-action")
        self.assertEqual(uses[1].path, "init")
        self.assertEqual(uses[1].ref, "v3")

    def test_sha_pinned_action_is_reported_without_outdated_failure(self):
        sha = "0123456789abcdef0123456789abcdef01234567"
        action = mod.ActionUse(Path(".github/workflows/ci.yml"), 12, f"actions/checkout@{sha}", "actions", "checkout", "", sha)
        result = mod.check_action(action, Path("."), token=None)
        self.assertEqual(result.status, "Pinned SHA")
        self.assertEqual(result.current_ref, sha)

    def test_semver_comparison_major_and_minor(self):
        self.assertTrue(mod.is_newer("v5", "v4"))
        self.assertFalse(mod.is_newer("v4.2.0", "v4"))
        self.assertTrue(mod.is_newer("v4.2.0", "v4.1.0"))
        self.assertFalse(mod.is_newer("v4.1.0", "v4.2.0"))
        self.assertFalse(mod.is_newer("v6.2.0", "v6"))

    def test_select_latest_semver_ignores_prerelease_when_stable_exists(self):
        self.assertEqual(mod.select_latest_semver(["v4.0.0", "v5.0.0-rc1", "v4.2.0"]), "v4.2.0")
        self.assertIsNone(mod.select_latest_semver(["v5.0.0-rc1"]))
        self.assertEqual(mod.select_latest_semver(["v4.2.0+build-1", "v5.0.0-rc1"]), "v4.2.0+build-1")

    def test_write_uses_only_stable_versions(self):
        unpublished = [
            {"tag_name": "v9", "draft": True},
            {"tag_name": "v8", "prerelease": True},
            {"tag_name": "v7.0.0-rc1"},
        ]
        unpublished_tags = [{"name": item["tag_name"]} for item in unpublished]
        for releases, tags, expected in (
            ([{"tag_name": "v2"}], [{"name": "v3"}], "v2"),
            ([], [{"name": "v3"}], "v3"),
            ([], [], "v1"),
        ):
            with self.subTest(expected=expected), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                workflow = root / ".github" / "workflows" / "ci.yml"
                workflow.parent.mkdir(parents=True)
                workflow.write_text("steps:\n  - uses: actions/checkout@v1\n", encoding="utf-8")

                def fake_api(url, _token):
                    return unpublished + releases if "/releases?" in url else unpublished_tags + tags

                with patch.object(mod, "github_json", side_effect=fake_api), redirect_stdout(io.StringIO()):
                    self.assertEqual(mod.run(root, Path("report.md"), allow_outdated=False, write=True), 0)
                self.assertEqual(
                    workflow.read_text(encoding="utf-8"),
                    f"steps:\n  - uses: actions/checkout@{expected}\n",
                )

    def test_allow_outdated_still_fails_on_api_error(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workflow = root / ".github" / "workflows" / "ci.yml"
            workflow.parent.mkdir(parents=True)
            workflow.write_text("steps:\n  - uses: actions/checkout@v1\n", encoding="utf-8")
            report = Path("report.md")

            with patch.object(mod, "github_json", return_value=[{"tag_name": "v2"}]), redirect_stdout(io.StringIO()):
                self.assertEqual(mod.run(root, report, allow_outdated=True, write=False), 0)
            error = HTTPError("https://example.test/", 500, "fixture", None, None)
            with patch.object(mod, "github_json", side_effect=error), redirect_stdout(io.StringIO()):
                self.assertEqual(mod.run(root, report, allow_outdated=True, write=False), 1)
            self.assertIn("HTTP 500", (root / report).read_text(encoding="utf-8"))

    def test_report_rendering(self):
        report = mod.render_report([
            mod.CheckResult("OK", ".github/workflows/ci.yml", 3, "actions/checkout", "v7", "v7", "latest stable release"),
            mod.CheckResult("Outdated", ".github/workflows/ci.yml", 4, "actions/setup-python", "v5", "v6", "latest stable release"),
        ])
        self.assertIn("# GitHub Actions Version Report", report)
        self.assertIn("outdated actions: `1`", report)
        self.assertIn("| Outdated | `.github/workflows/ci.yml` | 4 | `actions/setup-python` | `v5` | `v6`", report)

    def test_gitignore_contains_actions_version_report(self):
        gitignore = (Path(__file__).resolve().parents[1] / ".gitignore").read_text(encoding="utf-8")
        self.assertRegex(gitignore, r"(?m)^actions-version-report\.md$")


if __name__ == "__main__":
    unittest.main()
