import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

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
        self.assertEqual(mod.select_latest_semver(["v5.0.0-rc1"]), "v5.0.0-rc1")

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
