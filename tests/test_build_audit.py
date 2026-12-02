"""Check source/evidence inventory without fetching, building, or linking."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/audit-build-flags.py"
spec = importlib.util.spec_from_file_location("audit_build_flags", SCRIPT)
assert spec is not None
assert spec.loader is not None
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)
CONF = ROOT / ".deps/build-flags.conf"
LOCK = ROOT / ".deps/deps.lock"


class BuildAuditTests(unittest.TestCase):
    def test_offline_cli_accepts_only_runner_temp_audit_filename(self):
        import os
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            allowed = Path(tmp) / "build-flags-audit.json"
            env = dict(os.environ, RUNNER_TEMP=tmp)
            result = subprocess.run(
                ["python3", str(SCRIPT), "--output", str(allowed)],
                capture_output=True, text=True, env=env, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(allowed.is_file())
            rejected = subprocess.run(
                ["python3", str(SCRIPT), "--output", str(Path(tmp) / "untrusted.json")],
                capture_output=True, text=True, env=env, check=False)
            self.assertNotEqual(rejected.returncode, 0)

    def test_audit_rejects_symlinked_report(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            target = directory / "target.json"
            target.write_text("protected")
            link = directory / "audit.json"
            link.symlink_to(target)
            report = audit.build_report(CONF, LOCK)
            with self.assertRaises(ValueError):
                audit.write_outputs(report, link)
            self.assertEqual(target.read_text(), "protected")

    def test_audit_rejects_traversing_output(self):
        import os
        import subprocess
        with tempfile.TemporaryDirectory() as temp:
            parent = Path(temp)
            env = dict(os.environ, RUNNER_TEMP=str(parent))
            outside = parent / "outside.json"
            cmd = ["python3", str(SCRIPT), "--output",
                   str(parent / ".." / "outside.json")]
            outcome = subprocess.run(cmd, capture_output=True, text=True, env=env)
            self.assertNotEqual(outcome.returncode, 0)
            self.assertFalse(outside.exists())

    def test_every_active_and_disabled_flag_has_a_reference(self):
        report = audit.build_report(CONF, LOCK)
        groups, scalars = audit.groups_and_scalars(CONF)
        expected = sum(len(items) for items in groups.values())
        self.assertEqual(len(report["options"]), expected)
        self.assertGreater(expected, 200)
        self.assertTrue(all(row["source_url"].startswith("https://")
                            for row in report["options"]))
        self.assertTrue(all(row["official_documentation"].startswith("https://")
                            for row in report["options"]))
        self.assertEqual({x["component"] for x in report["toolchains"]},
                         {"go", "python"})
        self.assertRegex(scalars["GO_SOURCE_COMMIT"], r"^[0-9a-f]{40}$")
        self.assertRegex(scalars["PYTHON_SOURCE_COMMIT"], r"^[0-9a-f]{40}$")

    def test_cli_supplied_program_cannot_run_as_compiler(self):
        with patch.object(audit.subprocess, "run") as process:
            ok, message = audit.probe_flag(
                "-O2", "/tmp/malicious-cc", "clang++", False)
        self.assertFalse(ok)
        self.assertIn("supported system driver", message)
        process.assert_not_called()

    def test_no_false_positive_build_evidence(self):
        report = audit.build_report(CONF, LOCK)
        selected = [x for x in report["options"] if x["selected"]]
        self.assertTrue(selected)
        self.assertTrue(all(x["successful_build_evidence"] is None
                            for x in selected))
        self.assertTrue(all(x["compatibility"] == "not_requested"
                            for x in report["options"] if not x["selected"]))
        self.assertEqual(report["summary"]["with_successful_evidence"], 0)

    def test_third_party_pin_is_not_misrepresented_as_official_nginx(self):
        report = audit.build_report(CONF, LOCK)
        row = next(x for x in report["options"] if
                   x["flag"] == "--add-module=objs/lib/ngx_brotli")
        self.assertEqual(row["source_type"],
                         "pinned_third_party_not_official_nginx")
        self.assertIn("Easton97-Jens/ngx_brotli/tree/", row["source_url"])

    def test_nix_cpp_test_option_is_not_claimed_buildable(self):
        report = audit.build_report(CONF, LOCK)
        row = next(x for x in report["options"] if
                   x["flag"] == "--with-cpp_test_module")
        self.assertFalse(row["selected"])
        self.assertIsNone(row["successful_build_evidence"])

    def test_nginx_evidence_must_match_selected_flag(self):
        with tempfile.TemporaryDirectory() as temp:
            status = Path(temp) / "nginx.tsv"
            status.write_text(
                "Gruppe\tAngefordert\tTatsaechlich-im-nginx-V\tOption\n"
                "NGINX_BASE_OPTIONS\t1\t1\t--with-compat\n")
            report = audit.build_report(CONF, LOCK, nginx_status=status)
            row = next(x for x in report["options"] if
                       x["flag"] == "--with-compat")
            self.assertEqual(row["compatibility"],
                             "nginx_v_report_without_elf_evidence")
            self.assertIsNone(row["successful_build_evidence"])
            status.write_text(
                "Gruppe\tAngefordert\tTatsaechlich-im-nginx-V\tOption\n"
                "NGINX_BASE_OPTIONS\t0\t1\t--with-compat\n")
            with self.assertRaises(ValueError):
                audit.build_report(CONF, LOCK, nginx_status=status)

    def test_reject_traversal_in_configured_module(self):
        with self.assertRaisesRegex(ValueError, "Unsafe external module path"):
            audit._module_reference(
                "--add-module=objs/lib/../secrets", True,
                {"../secrets": ("https://example.invalid/repo.git", "a" * 40)},
                True, ROOT)

    def test_reject_symlinked_toolchain_evidence(self):
        import hashlib
        import json
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            evidence_root = base / "evidence"
            evidence_root.mkdir()
            source = base / "outside.json"
            source.write_text(json.dumps({"component": "go"}))
            link = evidence_root / ("go-" + "a" * 40 + "-test")
            link.mkdir()
            (link / "build-evidence.json").symlink_to(source)
            with self.assertRaisesRegex(ValueError, "Unsafe toolchain evidence"):
                audit.toolchain_proof("GO", "a" * 40, evidence_root)

    def test_trusted_toolchain_root_uses_canonical_parent_path(self):
        import argparse
        import os
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            workspace = base / "nginx"
            workspace.mkdir()
            ci_dir = workspace / "ci"
            ci_dir.mkdir()
            expected = base / "toolchain-sources"
            args = argparse.Namespace(
                nginx_source=workspace / "nginx",
                openssl_source=workspace / "deps-src/openssl",
                output=ci_dir / audit.REPORT_NAME,
                openssl_evidence=None, nginx_status=None,
                nginx_binary_evidence=None, nginx_binary=None,
                toolchain_evidence=expected,
            )
            with patch.dict(os.environ, {"WORKDIR": str(workspace),
                                          "CI_DIR": str(ci_dir)}):
                paths = audit._trusted_build_paths(args)
                self.assertEqual(paths["toolchain_evidence"], expected)
                # The old CLI's literal /nginx/../ path must not bypass validation.
                args.toolchain_evidence = workspace / ".." / "toolchain-sources"
                with self.assertRaisesRegex(ValueError, "Untrusted toolchain"):
                    audit._trusted_build_paths(args)

    def test_report_writes_json_and_tsv_with_source_urls(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "audit.json"
            report = audit.build_report(CONF, LOCK)
            tsv = audit.write_outputs(report, path)
            self.assertTrue(tsv.is_file())
            self.assertEqual(json.loads(path.read_text())["format_version"], 1)
            self.assertIn("https://", tsv.read_text())

    def test_toolchain_proof_requires_matching_pinned_commit(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            source = folder / "source-fixture"
            source.mkdir()
            (source / "fixture.go").write_text("package fixture\n")
            (source / ".gitignore").write_text("bin/\n")
            subprocess.run(["git", "init", "-q", str(source)], check=True)
            subprocess.run(["git", "-C", str(source), "add", "."], check=True)
            subprocess.run(["git", "-C", str(source), "-c", "user.name=Fixture",
                            "-c", "user.email=fixture@example.invalid", "commit", "-qm",
                            "Pinned fixture"], check=True)
            source_pin = subprocess.run(
                ["git", "-C", str(source), "rev-parse", "HEAD"],
                check=True, capture_output=True, text=True).stdout.strip()
            build = folder / f"go-{source_pin}-fixture"
            build.mkdir()
            source = source.rename(build / "source")
            binary = source / "bin/go"
            binary.parent.mkdir()
            binary.write_bytes(b"fixture for source-build proof validation")
            source_patches = json.loads(subprocess.run(
                [sys.executable, str(ROOT / "scripts/apply-go-source-patches.py"),
                 "--describe", "--commit", source_pin],
                check=True, capture_output=True, text=True).stdout)
            evidence = {
                "component": "go",
                "source_url": "https://go.googlesource.com/go",
                "source_commit": source_pin,
                "config_sha256": __import__("hashlib").sha256(CONF.read_bytes()).hexdigest(),
                "binary_path": str(binary),
                "binary_sha256": __import__("hashlib").sha256(binary.read_bytes()).hexdigest(),
                "result": "passed",
                "smoke_test": "passed",
                "full_test": "not_run",
                "source_patches": source_patches,
            }
            (build / "build-evidence.json").write_text(json.dumps(evidence))
            proof = audit.toolchain_proof("GO", source_pin, folder, evidence["config_sha256"])
            self.assertEqual(proof["result"], "passed")
            self.assertEqual(proof["source_patches"], source_patches)
            evidence["source_patches"] = {**source_patches, "base_commit": "f" * 40}
            (build / "build-evidence.json").write_text(json.dumps(evidence))
            with self.assertRaisesRegex(ValueError, "reviewed Go source patches"):
                audit.toolchain_proof("GO", source_pin, folder)
            evidence["source_patches"] = source_patches
            (build / "build-evidence.json").write_text(json.dumps(evidence))
            (source / "fixture.go").write_text("package tampered\n")
            with self.assertRaisesRegex(ValueError, "source verification failed"):
                audit.toolchain_proof("GO", source_pin, folder)
            (source / "fixture.go").write_text("package fixture\n")
            with self.assertRaises(ValueError):
                audit.toolchain_proof("GO", "0" * 40, folder)
            with self.assertRaises(ValueError):
                audit.toolchain_proof("GO", source_pin, folder, "f" * 64)
            evidence["binary_path"] = "/etc/passwd"
            (build / "build-evidence.json").write_text(json.dumps(evidence))
            with self.assertRaisesRegex(ValueError, "trusted build layout"):
                audit.toolchain_proof("GO", source_pin, folder, evidence["config_sha256"])
            evidence["binary_path"] = str(binary)
            (build / "build-evidence.json").write_text(json.dumps(evidence))
            binary.write_bytes(b"changed-after-build")
            with self.assertRaises(ValueError):
                audit.toolchain_proof("GO", source_pin, folder)


if __name__ == "__main__":
    unittest.main()
