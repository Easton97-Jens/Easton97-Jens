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
