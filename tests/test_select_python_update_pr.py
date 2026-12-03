import copy
import importlib.util
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "select_python_update_pr", ROOT / "scripts" / "select-python-update-pr.py"
)
selector = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(selector)
OPTIONS = dict(repository="owner/repo", owner="owner", base="main",
               branch="automation/update-python-315")
PR = {"number": 42, "state": "open",
      "head": {"ref": OPTIONS["branch"], "label": f"owner:{OPTIONS['branch']}",
               "repo": {"full_name": "owner/repo"}},
      "base": {"ref": "main", "repo": {"full_name": "owner/repo"}}}


class SelectPythonUpdatePrTests(unittest.TestCase):
    def test_selects_unique_trusted_pr_or_empty(self):
        self.assertEqual(selector.select_pull_request([PR], **OPTIONS), "42")
        self.assertEqual(selector.select_pull_request([], **OPTIONS), "")

    def test_rejects_duplicates_malformed_or_foreign_prs(self):
        foreign = copy.deepcopy(PR)
        foreign["head"]["repo"]["full_name"] = "attacker/fork"
        wrong_base = copy.deepcopy(PR)
        wrong_base["base"]["ref"] = "other"
        old_minor = copy.deepcopy(PR)
        old_minor["head"].update(ref="automation/update-python-314",
                                 label="owner:automation/update-python-314")
        for records in ({}, [None], [{"number": 42}], [PR, PR], [foreign],
                        [wrong_base], [old_minor]):
            with self.subTest(records=records), self.assertRaises(ValueError):
                selector.select_pull_request(records, **OPTIONS)


if __name__ == "__main__":
    unittest.main()
