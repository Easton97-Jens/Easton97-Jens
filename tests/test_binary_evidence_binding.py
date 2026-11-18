"""Regression tests for honest per-option build evidence (no build/network calls)."""
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / ".deps/build-flags.conf"
LOCK = ROOT / ".deps/deps.lock"


def load_script(name):
    source = ROOT / "scripts" / name
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), source)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


audit = load_script("audit-build-flags.py")
verifier = load_script("verify-nginx-configure-args.py")


class BinaryBuildEvidenceTests(unittest.TestCase):
    def make_evidence(self, directory):
        root = Path(directory)
        binary = root / "nginx"
        binary.write_bytes(b"\x7fELF" + b"\x00" * 128)  # Executable metadata fixture, not actual compiled NGINX.
        binary.chmod(0o755)
        options = ["--with-compat"]
        pins = audit.read_pins(LOCK)
        pin = pins["nginx"]
        proof = root / "nginx-evidence.json"
        proof.write_text(json.dumps({
            "component": "nginx", "result": "passed",
            "source_url": pin[0], "source_commit": pin[1],
            "config_sha256": hashlib.sha256(CONFIG.read_bytes()).hexdigest(),
            "binary_path": str(binary),
            "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
            "configure_argv": options,
        }))
        state = root / "feature.tsv"
        state.write_text(
            "Gruppe\tAngefordert\tTatsaechlich-im-nginx-V\tOption\n"
            "NGINX_BASE_OPTIONS\t1\t1\t--with-compat\n")
        completed = subprocess.CompletedProcess(
            args=[str(binary), "-V"], returncode=0,
            stdout="nginx version: nginx/1.31.8\nconfigure arguments: --with-compat\n",
            stderr="")
        return binary, proof, state, completed

    def test_selected_option_presence_matches_path_keys(self):
        self.assertTrue(verifier._option_present(
            "NGINX_PATH_OPTIONS", "--prefix=/opt/nginx", set(),
            ["--prefix=/srv/nginx"]))
        self.assertFalse(verifier._option_present(
            "NGINX_BASE_OPTIONS", "--with-stream", set(),
            ["--with-stream_ssl_module"]))

    def test_valid_mocked_elf_evidence_binds_exact_sha_and_argv(self):
        with tempfile.TemporaryDirectory() as directory:
            binary, proof, state, completed = self.make_evidence(directory)
            # Only the process execution is mocked; digest and config validation remain real.
            with patch.object(audit.subprocess, "run", return_value=completed):
                report = audit.build_report(
                    CONFIG, LOCK, nginx_status=state, nginx_binary_evidence=proof, nginx_binary=binary)
            match = next(r for r in report["options"]
                         if r["group"] == "NGINX_BASE_OPTIONS" and r["flag"] == "--with-compat")
            self.assertEqual(match["compatibility"], "selected_present_in_verified_nginx_elf")
            self.assertEqual(match["successful_build_evidence"]["result"], "passed")

    def test_status_cannot_claim_option_absent_from_actual_elf(self):
        with tempfile.TemporaryDirectory() as directory:
            binary, proof, status, completed = self.make_evidence(directory)
            status.write_text(
                "Gruppe\tAngefordert\tTatsaechlich-im-nginx-V\tOption\n"
                "NGINX_BASE_OPTIONS\t1\t1\t--with-http_v3_module\n")
            with patch.object(audit.subprocess, "run", return_value=completed):
                with self.assertRaisesRegex(ValueError, "NGINX status row"):
                    audit.build_report(
                        CONFIG, LOCK, nginx_status=status, nginx_binary_evidence=proof, nginx_binary=binary)

    def test_evidence_path_cannot_select_an_arbitrary_executable(self):
        with tempfile.TemporaryDirectory() as directory:
            binary, proof, state, completed = self.make_evidence(directory)
            data = json.loads(proof.read_text())
            data["binary_path"] = "/usr/bin/true"
            proof.write_text(json.dumps(data))
            with patch.object(audit.subprocess, "run", return_value=completed) as runner:
                with self.assertRaisesRegex(ValueError, "different executable"):
                    audit.build_report(CONFIG, LOCK, nginx_status=state,
                                       nginx_binary_evidence=proof, nginx_binary=binary)
            runner.assert_not_called()

    def test_modified_nginx_binary_invalidates_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            binary, proof, state, completed = self.make_evidence(directory)
            binary.write_bytes(b"\x7fELF" + b"changed")
            with patch.object(audit.subprocess, "run", return_value=completed):
                with self.assertRaises(ValueError):
                    audit.build_report(
                        CONFIG, LOCK, nginx_status=state, nginx_binary_evidence=proof, nginx_binary=binary)

    def test_modified_config_hash_invalidates_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            binary, proof, state, completed = self.make_evidence(directory)
            entry = json.loads(proof.read_text())
            entry["config_sha256"] = "a" * 64
            proof.write_text(json.dumps(entry))
            with patch.object(audit.subprocess, "run", return_value=completed):
                with self.assertRaises(ValueError):
                    audit.build_report(
                        CONFIG, LOCK, nginx_status=state, nginx_binary_evidence=proof, nginx_binary=binary)

    def test_fake_shell_script_is_not_nginx_elf(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shell = root / "fake-nginx"
            shell.write_text("#!/bin/sh\nprintf 'nginx fake\\n'\n")
            shell.chmod(0o755)
            with self.assertRaises(SystemExit):
                verifier.write_evidence(
                    root / "proof.json", CONFIG, shell, LOCK, ["--with-compat"])


if __name__ == "__main__":
    unittest.main()
