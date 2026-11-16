import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
READER = ROOT / "scripts/lib/build-flags.sh"
CONFIG = ROOT / ".deps/build-flags.conf"

class BuildFlagsTests(unittest.TestCase):
    def run_reader(self, content):
        with tempfile.TemporaryDirectory() as tmp:
            file = pathlib.Path(tmp) / "flags.conf"
            file.write_text(content)
            return subprocess.run(
                ["bash", "-c", 'set -eu; source "$1"; load_build_flags "$2"; '
                 'build_flags_words OPENSSL_NGINX_OPTIONS opts; printf "%s\\n" "${opts[@]}"',
                 "_", str(READER), str(file)],
                capture_output=True, text=True)

    def test_checked_in_flags_load(self):
        result = self.run_reader(CONFIG.read_text())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("no-ktls", result.stdout)

    def test_unbound_profile_has_original_options(self):
        result = self.run_reader(CONFIG.read_text())
        self.assertEqual(result.returncode, 0, result.stderr)
        config = CONFIG.read_text()
        self.assertIn("OPENSSL_UNBOUND_OPTIONS=enable-quic enable-ktls", config)
        self.assertIn("enable-thread-pool enable-tfo", config)

    def test_custom_unbound_uses_shared_flags_for_every_provider(self):
        script = (ROOT / "scripts/build-custom-unbound.sh").read_text()
        self.assertIn('load_build_flags "$REPO_ROOT/.deps/build-flags.conf"', script)
        self.assertIn('build_flags_words OPENSSL_UNBOUND_OPTIONS openssl_options', script)
        self.assertIn('export CFLAGS="$BUILD_CC_OPT" CXXFLAGS="$BUILD_CC_OPT" LDFLAGS="$BUILD_LD_OPT"', script)
        self.assertGreaterEqual(script.count('-DCMAKE_C_FLAGS="$CFLAGS"'), 3)
        self.assertGreaterEqual(script.count('-DCMAKE_EXE_LINKER_FLAGS="$LDFLAGS"'), 3)
        self.assertNotIn('      enable-quic \\\n', script)

    def test_reject_shell_commands(self):
        result = self.run_reader(CONFIG.read_text().replace(
            "BUILD_CC_OPT=-O2", "BUILD_CC_OPT=-O2; touch /tmp/sentinel"))
        self.assertNotEqual(result.returncode, 0)

    def test_reject_duplicate(self):
        result = self.run_reader(CONFIG.read_text() + "\nBUILD_CC_OPT=-O0\n")
        self.assertNotEqual(result.returncode, 0)

    def test_reject_missing(self):
        result = self.run_reader("\n".join(line for line in CONFIG.read_text().splitlines()
            if not line.startswith("NGINX_BASE_OPTIONS=")))
        self.assertNotEqual(result.returncode, 0)

if __name__ == "__main__":
    unittest.main()
