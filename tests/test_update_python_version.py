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

        metadata = [release("3.14.7")]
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
        metadata = [release("3.15.0"), release("3.14.9"), release("3.14.10"),
                    release("3.14.11rc1", pre_release=True)]
        self.assertEqual(str(updater.select_latest_stable_version(metadata)), "3.14.10")

    def test_rejects_invalid_versions_and_metadata(self):
        for value in ("3.15.0", "3.14.01", "3.14.1rc1", "3x14x1", "3.14.1\n", 3141):
            with self.subTest(value=value), self.assertRaises(updater.VersionError):
                updater.parse_stable_version(value)
        with self.assertRaises(updater.MetadataError):
            updater.select_latest_stable_version([{"name": "Python 3.14.9"}])

    def test_check_is_read_only_and_update_changes_only_version(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / ".python-version"
            target.write_bytes(b"3.14.6\n")
            metadata = [release("3.14.7")]
            result = updater.execute(root=root, metadata=metadata)
            self.assertEqual(result["status"], "update_available")
            self.assertTrue(result["update_available"])
            self.assertEqual(target.read_text(encoding="utf-8"), "3.14.6\n")
            result = updater.execute(root=root, metadata=metadata, update=True,
                                     expected_version="3.14.7")
            self.assertTrue(result["changed"])
            self.assertEqual(target.read_text(encoding="utf-8"), "3.14.7\n")
            self.assertEqual(list(root.iterdir()), [target])

    def test_current_version_does_not_change(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".python-version").write_bytes(b"3.14.6\n")
            result = updater.execute(root=root, metadata=[release("3.14.6")], update=True)
            self.assertEqual(result["status"], "current")
            self.assertFalse(result["update_available"])
            self.assertFalse(result["changed"])

    def test_rejects_stale_candidate_and_downgrade_without_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / ".python-version"
            target.write_bytes(b"3.14.6\n")
            for metadata, expected in (([release("3.14.7")], "3.14.8"),
                                       ([release("3.14.5")], None)):
                with self.subTest(expected=expected), self.assertRaises(updater.VersionError):
                    updater.execute(root=root, metadata=metadata, update=True,
                                    expected_version=expected)
                self.assertEqual(target.read_text(encoding="utf-8"), "3.14.6\n")

    def test_rejects_file_modified_during_metadata_resolution(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / ".python-version"
            target.write_bytes(b"3.14.6\n")
            def resolve(**kwargs):
                target.write_bytes(b"3.14.100\n")
                return updater.PythonVersion(7)
            with patch.object(updater, "resolve_latest_stable_version", side_effect=resolve), \
                    self.assertRaises(updater.VersionError):
                updater.execute(root=root, update=True)
            self.assertEqual(target.read_bytes(), b"3.14.100\n")
            self.assertEqual(list(root.iterdir()), [target])

    @unittest.skipUnless(hasattr(os, "symlink"), "symlinks unavailable")
    def test_rejects_symlink_version_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            real = root / "real-version"
            real.write_bytes(b"3.14.6\n")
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

    def test_workflow_output_validator_accepts_exact_stable_versions(self):
        workflow = (ROOT / ".github" / "workflows" / "update-python-version.yml").read_text(
            encoding="utf-8"
        )
        body = re.search(r"          import json\n(.*?)          PY\n", workflow, re.S)
        self.assertIsNotNone(body)
        source = "import json\n" + "\n".join(
            line.removeprefix("          ") for line in body.group(1).splitlines()
        )
        report = {"current_version": "3.14.6", "latest_version": "3.14.7",
                  "update_available": True, "status": "update_available"}
        with patch.dict(os.environ, {"REPORT": json.dumps(report)}), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            exec(compile(source, "workflow-output-validator", "exec"), {})
        self.assertEqual(output.getvalue(),
                         "current_version=3.14.6\nversion=3.14.7\nupdate_available=true\n")


if __name__ == "__main__":
    unittest.main()
