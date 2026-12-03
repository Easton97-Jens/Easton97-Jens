import contextlib
import importlib.util
from pathlib import Path
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "python_interpreter_contract",
    ROOT / "ci" / "checks" / "common" / "check-python-interpreter-contract.py",
)
contract = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(contract)


class PythonInterpreterContractTests(unittest.TestCase):
    def test_accepts_exact_stable_versions_in_the_selected_minor(self):
        for version in ("3.15.0", "3.15.2", "3.15.10"):
            with self.subTest(version=version):
                self.assertEqual(contract.exact_version(version, "candidate"), version)

    def test_rejects_other_minors_prereleases_and_noncanonical_versions(self):
        for version in ("3.14.10", "3.16.0", "3.15.3a1", "3.15.3b1", "3.15.3rc1",
                        "3.15", "3.15.02", "3.15.2\n", " 3.15.2", "3.15.2 "):
            with self.subTest(version=version), self.assertRaises(contract.ContractInputError):
                contract.exact_version(version, "candidate")

    def test_reads_canonical_version_file_with_optional_final_newline(self):
        with tempfile.TemporaryDirectory() as directory, contextlib.chdir(directory):
            target = Path(".python-version")
            for content in (b"3.15.2", b"3.15.2\n"):
                with self.subTest(content=content):
                    target.write_bytes(content)
                    self.assertEqual(contract.read_canonical_version_file(), "3.15.2")

    def test_rejects_invalid_canonical_version_file(self):
        with tempfile.TemporaryDirectory() as directory, contextlib.chdir(directory):
            target = Path(".python-version")
            for content in (b"3.14.10\n", b"3.16.0\n", b"3.15.3rc1\n",
                            b"3.15.2\n\n", b"3.15.2\r\n", b"3.15.2\n3.15.3\n"):
                with self.subTest(content=content):
                    target.write_bytes(content)
                    with self.assertRaises(contract.ContractInputError):
                        contract.read_canonical_version_file()

    def test_repository_version_is_accepted_by_the_interpreter_contract(self):
        with contextlib.chdir(ROOT):
            version = contract.read_canonical_version_file()
        self.assertEqual(version, (ROOT / ".python-version").read_text(encoding="utf-8").rstrip("\n"))


if __name__ == "__main__":
    unittest.main()
