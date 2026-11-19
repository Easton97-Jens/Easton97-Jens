import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
FLAGS = ROOT / "scripts/lib/build-flags.sh"
HELPER = ROOT / "scripts/lib/build-toolchains.sh"
CONFIG = ROOT / ".deps/build-flags.conf"


class ToolchainConfigTests(unittest.TestCase):
    def run_mode(self, **settings):
        import re
        with tempfile.TemporaryDirectory() as tmp:
            data = CONFIG.read_text()
            for key, value in settings.items():
                data = re.sub(r"(?m)^" + re.escape(key) + r"=[^#]+",
                              key + "=" + value + " ", data)
            conf = pathlib.Path(tmp) / "flags.conf"
            conf.write_text(data)
            return subprocess.run([
                "bash", "-c", 'set -eu; source "$1"; source "$2"; '
                'load_build_flags "$3"; toolchain_prepare "$4"',
                "_", str(FLAGS), str(HELPER), str(conf), str(pathlib.Path(tmp) / "work"),
            ], capture_output=True, text=True)

    def test_source_python_inherits_central_flags(self):
        source = (ROOT / "scripts/build-python-official.sh").read_text()
        self.assertIn('env CFLAGS="$BUILD_CC_OPT" LDFLAGS="$BUILD_LD_OPT"', source)

    def test_official_build_scripts_have_help(self):
        for script in ("build-go-official.sh", "build-python-official.sh"):
            command = ["bash", str(ROOT / "scripts" / script), "--help"]
            result = subprocess.run(command, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Official", result.stdout)

    def test_go_is_bootstrapped_from_official_repo(self):
        script = (ROOT / "scripts/build-go-official.sh").read_text()
        self.assertIn("https://go.googlesource.com/go", script)
        self.assertIn("bash ./make.bash", script)
        self.assertIn("GOROOT_BOOTSTRAP", script)

    def test_python_uses_altinstall_not_global_install(self):
        script = (ROOT / "scripts/build-python-official.sh").read_text()
        self.assertIn("https://github.com/python/cpython.git", script)
        self.assertIn("make altinstall", script)
        self.assertNotIn("sudo make install", script)

    def test_cached_build_proof_rejects_bad_sha_without_network(self):
        import hashlib
        import json
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            exe = root / "bin" / "go"
            exe.parent.mkdir()
            exe.write_bytes(b"test-binary")
            exe.chmod(0o755)
            evidence = root / "build-evidence.json"
            evidence.write_text(json.dumps({
                "component": "go",
                "source_url": "https://go.googlesource.com/go",
                "source_commit": "a" * 40,
                "binary_path": str(exe),
                "config_sha256": hashlib.sha256(CONFIG.read_bytes()).hexdigest(),
                "binary_sha256": "0" * 64,
                "result": "passed", "smoke_test": "passed",
            }))
            result = subprocess.run([
                "bash", "-c", 'set -eu; source "$1"; '
                'toolchain_verify_cache "$2" go "$3" "$4" "$5"',
                "_", str(HELPER), str(evidence), "a" * 40, str(exe), str(CONFIG)
            ], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("proof mismatch", result.stderr)

    def test_cached_python_altinstall_symlink_is_verified(self):
        import hashlib
        import json
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            install = root / "install" / "bin"
            install.mkdir(parents=True)
            executable = install / "python3.15"
            executable.write_bytes(b"versioned-python-executable")
            executable.chmod(0o755)
            shortcut = install / "python3"
            shortcut.symlink_to("python3.15")
            evidence = root / "build-evidence.json"
            evidence.write_text(json.dumps({
                "component": "python",
                "source_url": "https://github.com/python/cpython.git",
                "source_commit": "a" * 40,
                "binary_path": str(executable),
                "config_sha256": hashlib.sha256(CONFIG.read_bytes()).hexdigest(),
                "binary_sha256": hashlib.sha256(executable.read_bytes()).hexdigest(),
                "result": "passed", "smoke_test": "passed",
            }))
            command = ["bash", "-c",
                       'set -eu; source "$1"; '
                       'toolchain_verify_cache "$2" python "$3" "$4" "$5"',
                       "_", str(HELPER), str(evidence), "a" * 40, str(shortcut), str(CONFIG)]
            ok = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(ok.returncode, 0, ok.stderr)
            shortcut.unlink()
            shortcut.symlink_to("/usr/bin/python3")
            bad = subprocess.run(command, capture_output=True, text=True)
            self.assertNotEqual(bad.returncode, 0)

    def test_system_python(self):
        result = self.run_mode()
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_source_build_paths_do_not_contain_dotdot(self):
        helper = HELPER.read_text()
        nginx = (ROOT / "scripts/build-nginx.sh").read_text()
        self.assertIn('base="$(dirname "$workdir")/toolchain-sources"', helper)
        self.assertIn(
            '--toolchain-evidence "$(dirname "$WORKDIR")/toolchain-sources"', nginx)
        self.assertNotIn('$WORKDIR/../toolchain-sources', nginx)

    def test_toolchain_workdir_is_initialized_before_shim_path(self):
        script = HELPER.read_text()
        self.assertIn('shim="$workdir/toolchains/bin"', script)
        self.assertNotIn('local workdir="$1" shim="$workdir/', script)

    def test_official_python_build_uses_private_prefix_and_hardening(self):
        source = (ROOT / "scripts/build-python-official.sh").read_text()
        self.assertIn('env CFLAGS="$BUILD_CC_OPT" LDFLAGS="$BUILD_LD_OPT"', source)
        self.assertIn('make altinstall', source)

    def test_reject_unpinned_python_source(self):
        result = self.run_mode(PYTHON_MODE="source", PYTHON_SOURCE_COMMIT="none")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("exact 40-digit Git SHA", result.stderr)

    def test_reject_relative_custom_python(self):
        result = self.run_mode(PYTHON_MODE="custom", PYTHON_CUSTOM_BIN="python3")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("absolute executable", result.stderr)

    def test_reject_invalid_go_bootstrap(self):
        result = self.run_mode(GO_MODE="source", GO_BOOTSTRAP_ROOT="/nonexistent-bootstrap")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("GOROOT_BOOTSTRAP", result.stderr)


if __name__ == "__main__":
    unittest.main()
