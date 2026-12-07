"""Validate OpenSSL evidence capture without compiling or claiming real success."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "scripts/record-openssl-build-evidence.py"
spec = importlib.util.spec_from_file_location("openssl_build_evidence", SOURCE)
assert spec is not None
assert spec.loader is not None
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class OpenSSLBuildEvidenceTests(unittest.TestCase):
    def prepare(self, folder):
        from importlib.util import spec_from_file_location, module_from_spec
        audit_source = ROOT / "scripts/audit-build-flags.py"
        audit_spec = spec_from_file_location("audit_for_openssl", audit_source)
        audit = module_from_spec(audit_spec)
        audit_spec.loader.exec_module(audit)
        conf = ROOT / ".deps/build-flags.conf"
        groups, _ = audit.groups_and_scalars(conf)
        options = folder / "options.txt"
        options.write_text("\n".join(["linux-x86_64"] + [
            flag for enabled, flag, _ in groups["OPENSSL_NGINX_OPTIONS"]
            if enabled]) + "\n")
        version = folder / "version.txt"
        version.write_text("OpenSSL 4.1.1 official pinned fixture\n")
        testlog = folder / "make-tests.log"
        testlog.write_text("Unit test placeholder; not a CI build proof.\n")
        out = folder / "evidence.json"
        return conf, ROOT / ".deps/deps.lock", options, version, testlog, out

    def test_record_binds_configuration_and_pinned_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = self.prepare(Path(tmp))
            record = module.write_record(*args)
            self.assertEqual(record["result"], "passed")
            self.assertEqual(record["make_test"], "passed")
            self.assertIn("CMVP", record["proof_scope"])
            self.assertEqual(record["config_sha256"],
                             __import__("hashlib").sha256(args[0].read_bytes()).hexdigest())
            self.assertEqual(json.loads(args[5].read_text())["source_commit"],
                             record["source_commit"])

    def test_rejects_symlinked_evidence_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = list(self.prepare(Path(tmp)))
            target = Path(tmp) / "protected.json"
            target.write_text("protected")
            args[5].symlink_to(target)
            with self.assertRaises(ValueError):
                module.write_record(*args)
            self.assertEqual(target.read_text(), "protected")

    def test_rejects_missing_selected_option(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = self.prepare(Path(tmp))
            args[2].write_text("linux-x86_64\n")
            with self.assertRaises(ValueError):
                module.write_record(*args)

    def test_rejects_unverified_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = self.prepare(Path(tmp))
            args[3].write_text("OpenSSL version unavailable\n")
            with self.assertRaises(ValueError):
                module.write_record(*args)


if __name__ == "__main__":
    unittest.main()
