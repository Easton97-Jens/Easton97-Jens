import contextlib
import importlib.util
import io
import json
from email.message import Message
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "update_python_version", ROOT / "scripts" / "update-python-version.py"
)
updater = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = updater
SPEC.loader.exec_module(updater)


def release(version, *, pre_release=False):
    return {"name": f"Python {version}", "is_published": True, "pre_release": pre_release}


class PythonVersionUpdaterTests(unittest.TestCase):
    def test_fetches_only_bounded_json_from_the_official_endpoint(self):
        class Response(io.BytesIO):
            status = 200

            def __init__(self, payload):
                super().__init__(payload)
                self.headers = Message()
                self.headers["Content-Type"] = "application/json"

            def geturl(self):
                return updater.CANONICAL_RELEASE_API_URL

        class Opener:
            def __init__(self, response):
                self.response = response

            def open(self, request, timeout):
                self.request, self.timeout = request, timeout
                return self.response

        metadata = [release("3.15.7")]
        opener = Opener(Response(json.dumps(metadata).encode("utf-8")))
        self.assertEqual(updater.fetch_release_metadata(opener), metadata)
        self.assertEqual(opener.request.full_url, updater.CANONICAL_RELEASE_API_URL)
        self.assertEqual(opener.timeout, 30)
        for payload in (b"not-json", b"x" * (updater.MAX_METADATA_BYTES + 1)):
            opener = Opener(Response(payload))
            with self.subTest(size=len(payload)), self.assertRaises(updater.MetadataError):
                updater.fetch_release_metadata(opener)
        response = Response(b"[]")
        response.geturl = lambda: "https://other.example/releases"
        opener = Opener(response)
        with self.assertRaises(updater.MetadataError):
            updater.fetch_release_metadata(opener)
        redirect_handler = updater.NoRedirect()
        with self.assertRaises(updater.MetadataError):
            redirect_handler.redirect_request(None, None, 302, "Found", {},
                                              "https://other.example/releases")
        opener = Opener(Response(b"[]"))
        with patch.object(updater, "RELEASE_API_URL", "https://other.example/releases"), \
                self.assertRaises(updater.MetadataError):
            updater.fetch_release_metadata(opener)
        response = Response(b"[]")
        response.headers["Content-Length"] = "\u0663"
        opener = Opener(response)
        with self.assertRaises(updater.MetadataError):
            updater.fetch_release_metadata(opener)

    def test_selects_latest_stable_patch_only(self):
        metadata = [release("3.14.99"), release("3.16.0"),
                    release("3.15.9"), release("3.15.10"),
                    release("3.15.11rc1", pre_release=True)]
        self.assertEqual(str(updater.select_latest_stable_version(metadata)), "3.15.10")

    def test_accepts_exact_stable_versions_in_the_selected_minor(self):
        for value in ("3.15.0", "3.15.2", "3.15.10"):
            with self.subTest(value=value):
                self.assertEqual(str(updater.parse_stable_version(value)), value)

    def test_resolver_rejects_metadata_without_a_stable_selected_minor(self):
        for metadata in ([release("3.14.99")], [release("3.16.0")],
                         [release("3.15.3rc1", pre_release=True)]):
            with self.subTest(metadata=metadata), self.assertRaises(updater.MetadataError):
                updater.resolve_latest_stable_version(metadata=metadata)

    def test_rejects_invalid_versions_and_metadata(self):
        for value in ("3.14.10", "3.16.0", "3.15.01", "3.15.1rc1",
                      "3.15.1a1", "3.15.1b1", "3x15x1", "3.15.1\n", 3151):
            with self.subTest(value=value), self.assertRaises(updater.VersionError):
                updater.parse_stable_version(value)
        with self.assertRaises(updater.MetadataError):
            updater.select_latest_stable_version([{"name": "Python 3.15.9"}])

    def test_check_is_read_only_and_update_changes_only_version(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / ".python-version"
            target.write_bytes(b"3.15.6\n")
            metadata = [release("3.15.7")]
            result = updater.execute(root=root, metadata=metadata)
            self.assertEqual(result["status"], "update_available")
            self.assertTrue(result["update_available"])
            self.assertEqual(target.read_text(encoding="utf-8"), "3.15.6\n")
            result = updater.execute(root=root, metadata=metadata, update=True,
                                     expected_version="3.15.7")
            self.assertTrue(result["changed"])
            self.assertEqual(target.read_text(encoding="utf-8"), "3.15.7\n")
            self.assertEqual(list(root.iterdir()), [target])

    def test_current_version_does_not_change(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".python-version").write_bytes(b"3.15.6\n")
            result = updater.execute(root=root, metadata=[release("3.15.6")], update=True)
            self.assertEqual(result["status"], "current")
            self.assertFalse(result["update_available"])
            self.assertFalse(result["changed"])

    def test_rejects_stale_candidate_and_downgrade_without_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / ".python-version"
            target.write_bytes(b"3.15.6\n")
            for metadata, expected in (([release("3.15.7")], "3.15.8"),
                                       ([release("3.15.5")], None)):
                with self.subTest(expected=expected), self.assertRaises(updater.VersionError):
                    updater.execute(root=root, metadata=metadata, update=True,
                                    expected_version=expected)
                self.assertEqual(target.read_text(encoding="utf-8"), "3.15.6\n")

    def test_rejects_file_modified_during_metadata_resolution(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / ".python-version"
            target.write_bytes(b"3.15.6\n")
            def resolve(**kwargs):
                target.write_bytes(b"3.15.100\n")
                return updater.PythonVersion(7)
            with patch.object(updater, "resolve_latest_stable_version", side_effect=resolve), \
                    self.assertRaises(updater.VersionError):
                updater.execute(root=root, update=True)
            self.assertEqual(target.read_bytes(), b"3.15.100\n")
            self.assertEqual(list(root.iterdir()), [target])

    @unittest.skipUnless(hasattr(os, "symlink"), "symlinks unavailable")
    def test_rejects_symlink_version_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            real = root / "real-version"
            real.write_bytes(b"3.15.6\n")
            try:
                (root / ".python-version").symlink_to(real)
            except OSError as exc:
                self.skipTest(str(exc))
            with self.assertRaises(updater.VersionError):
                updater.read_current_version(root)

    def test_cli_json_and_errors(self):
        output = io.StringIO()
        with patch.object(updater, "execute", return_value={"status": "current"}), \
                contextlib.redirect_stdout(output):
            self.assertEqual(updater.main(["--check", "--json"]), 0)
        self.assertEqual(json.loads(output.getvalue()), {"status": "current"})
        with patch.object(updater, "execute", side_effect=updater.MetadataError("unavailable")), \
                contextlib.redirect_stdout(io.StringIO()) as errors:
            self.assertEqual(updater.main(["--check", "--json"]), 1)
        self.assertEqual(json.loads(errors.getvalue())["status"], "error")

    def workflow_output_validator(self, report):
        workflow = (ROOT / ".github" / "workflows" / "update-python-version.yml").read_text(
            encoding="utf-8"
        )
        body = re.search(r"          import json\n(.*?)          PY\n", workflow, re.S)
        self.assertIsNotNone(body)
        source = "import json\n" + "\n".join(
            line.removeprefix("          ") for line in body.group(1).splitlines()
        )
        with patch.dict(os.environ, {"REPORT": json.dumps(report)}):
            exec(compile(source, "workflow-output-validator", "exec"), {})

    def test_workflow_output_validator_accepts_exact_stable_versions(self):
        report = {"current_version": "3.15.1", "latest_version": "3.15.2",
                  "update_available": True, "status": "update_available"}
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.workflow_output_validator(report)
        self.assertEqual(output.getvalue(),
                         "current_version=3.15.1\nversion=3.15.2\nupdate_available=true\n")

    def test_workflow_output_validator_rejects_other_minors_and_prereleases(self):
        for field in ("current_version", "latest_version"):
            for version in ("3.14.10", "3.16.0", "3.15.3rc1", "3.15.3a1", "3.15.3b1"):
                report = {"current_version": "3.15.1", "latest_version": "3.15.2",
                          "update_available": True, "status": "update_available"}
                report[field] = version
                with self.subTest(field=field, version=version), \
                        contextlib.redirect_stdout(io.StringIO()) as output:
                    with self.assertRaises(SystemExit):
                        self.workflow_output_validator(report)
                    self.assertEqual(output.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
