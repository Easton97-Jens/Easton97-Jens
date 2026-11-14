import contextlib
import importlib.util
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]


def load_script(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


checker = load_script("safe_actions_checker", "check-github-actions-versions.py")
updater = load_script("safe_actions_updater", "update-github-actions-versions.py")


class ActionsPathSafetyTests(unittest.TestCase):
    def change_workflow(self, module, root, workflow):
        if module is checker:
            action = checker.ActionUse(workflow, 1, "actions/checkout@v4", "actions", "checkout", "", "v4")
            result = checker.CheckResult("Outdated", "ci.yml", 1, "actions/checkout", "v4", "v5", "")
            with contextlib.redirect_stdout(io.StringIO()):
                return checker.update_outdated_actions(root, [action], [result])
        updater._apply_workflow_replacements(root, {workflow: {1: "  - uses: actions/checkout@v5\n"}})

    def test_valid_repository_workflows_are_still_updated(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            workflow = root / ".github/workflows/ci.yml"
            workflow.parent.mkdir(parents=True)
            for module in (checker, updater):
                with self.subTest(module=module.__name__):
                    workflow.write_text("  - uses: actions/checkout@v4\n", encoding="utf-8")
                    self.change_workflow(module, root, workflow)
                    self.assertEqual(workflow.read_text(encoding="utf-8"),
                                     "  - uses: actions/checkout@v5\n")

    def test_workflow_writes_cannot_escape_the_workflow_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory).resolve()
            root = parent / "repo"
            root.mkdir()
            for target in (parent / "ci.yml", root / "unrelated.yml"):
                target.write_text("unchanged\n", encoding="utf-8")
                for module in (checker, updater):
                    with self.subTest(module=module.__name__, target=target), self.assertRaises(ValueError):
                        self.change_workflow(module, root, target)
                self.assertEqual(target.read_text(encoding="utf-8"), "unchanged\n")

    def test_cli_rejects_unsafe_report_paths_before_network_or_file_writes(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory).resolve()
            root = parent / "repo"
            root.mkdir()
            outside = parent / "outside.md"
            outside.write_text("unchanged\n", encoding="utf-8")
            paths = (str(outside), "../outside.md", ".git/config.md", "workflow.yml", "x" * 513 + ".md")
            for module in (checker, updater):
                for value in paths:
                    with self.subTest(module=module.__name__, path=value), \
                            patch.object(Path, "cwd", return_value=root), \
                            contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                        module.main(["--report", value])
                    self.assertEqual(error.exception.code, 2)
            self.assertEqual(outside.read_text(encoding="utf-8"), "unchanged\n")

    def test_relative_markdown_report_is_confined_to_repository(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            for module in (checker, updater):
                with self.subTest(module=module.__name__):
                    self.assertEqual(module.confined_report_path(root, Path("report.md")
                                     if module is checker else "report.md"), root / "report.md")

    def test_symlink_workflow_and_report_parents_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory).resolve()
            root, outside = parent / "repo", parent / "outside"
            root.mkdir()
            outside.mkdir()
            (outside / "ci.yml").write_text("unchanged\n", encoding="utf-8")
            try:
                (root / "linked").symlink_to(outside, target_is_directory=True)
            except OSError as exc:
                self.skipTest(str(exc))
            workflow_dir = root / ".github/workflows"
            workflow_dir.mkdir(parents=True)
            (workflow_dir / "ci.yml").symlink_to(outside / "ci.yml")
            for module in (checker, updater):
                with self.subTest(module=module.__name__), self.assertRaises(ValueError):
                    self.change_workflow(module, root, workflow_dir / "ci.yml")
                with self.subTest(module=module.__name__), self.assertRaises(ValueError):
                    module.confined_report_path(root, Path("linked/report.md")
                                                if module is checker else "linked/report.md")
            self.assertEqual((outside / "ci.yml").read_text(encoding="utf-8"), "unchanged\n")


if __name__ == "__main__":
    unittest.main()
