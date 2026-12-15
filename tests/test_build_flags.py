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
        self.assertIn("OPENSSL_UNBOUND_OPTIONS=\n", config)
        self.assertIn("  1 enable-quic", config)
        self.assertIn("  1 enable-ktls", config)
        self.assertIn("  1 enable-thread-pool", config)
        self.assertIn("  1 enable-tfo", config)

    def test_matrix_openssl_uses_verified_private_shared_libraries(self):
        script = (ROOT / "scripts/build_test_unbound.sh").read_text()
        self.assertIn("--libdir=lib shared no-tests", script)
        self.assertNotIn("no-shared no-tests", script)
        self.assertIn('verify_private_openssl_api "$SSL_PREFIX"', script)
        for symbol in ("EVP_PKEY_fromdata", "ECDSA_sign", "OPENSSL_init_ssl"):
            self.assertIn(symbol, script)
        self.assertIn("does not resolve to the private prefix", script)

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
            "  1 -O2 ", "  1 -O2; touch /tmp/sentinel ", 1))
        self.assertNotEqual(result.returncode, 0)

    def test_one_flag_per_line(self):
        headers = 0
        for line in CONFIG.read_text().splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            if line.endswith("=") and not line[0].isspace():
                headers += 1
                continue
            if "=" in line and not line[0].isspace():
                self.assertTrue(line.split("=", 1)[1].strip(), line)
                continue
            self.assertTrue(line.startswith("  "), line)
            flag, marker, comment = line.partition("#")
            self.assertEqual(marker, "#", line)
            self.assertTrue(comment.strip(), line)
            self.assertEqual(len(flag.split()), 2, line)
            self.assertIn(flag.split()[0], ("0","1"), line)
        self.assertEqual(headers, 11)

    def test_reject_unindented_flag(self):
        data = CONFIG.read_text().replace("  1 -O2 ", "-O2 ", 1)
        self.assertNotEqual(self.run_reader(data).returncode, 0)

    def test_reject_two_indented_flags(self):
        data = CONFIG.read_text().replace("  1 -O2 ", "  1 -O2 -g ", 1)
        self.assertNotEqual(self.run_reader(data).returncode, 0)

    def test_reject_bare_numeric_flag_rows(self):
        data = CONFIG.read_text()
        for value in ("0", "1", "2", "3", "17"):
            with self.subTest(value=value):
                result = self.run_reader(data.replace("  1 -O2 ", f"  {value} ", 1))
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("expected 0/1 plus one literal option", result.stderr)

    def test_reject_non_boolean_flag_status(self):
        data = CONFIG.read_text()
        for value in ("2", "3"):
            with self.subTest(value=value):
                result = self.run_reader(data.replace("  1 ENABLE_FIPS ", f"  {value} ENABLE_FIPS ", 1))
                self.assertNotEqual(result.returncode, 0)

    def test_reject_unknown_nginx_feature_switches(self):
        data = CONFIG.read_text()
        for bad_row in ("  1 ENABLE_FIPSS ", "  0 ENABLE_FIPSS ", "  ENABLE_FIPSS "):
            with self.subTest(row=bad_row):
                result = self.run_reader(data.replace("  1 ENABLE_FIPS ", bad_row, 1))
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("unknown NGINX feature switch ENABLE_FIPSS", result.stderr)
        inline = data.replace("NGINX_FEATURE_SWITCHES=\n", "NGINX_FEATURE_SWITCHES=ENABLE_FIPSS\n", 1)
        result = self.run_reader(inline)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unknown NGINX feature switch ENABLE_FIPSS", result.stderr)

    def test_legacy_inline_format(self):
        lines = CONFIG.read_text().splitlines()
        index = lines.index("BUILD_CC_OPT=")
        self.assertTrue(lines[index + 1].strip().startswith("1 -O2 "))
        self.assertTrue(lines[index + 2].strip().startswith("1 -fstack-protector-strong "))
        lines[index:index + 3] = ["BUILD_CC_OPT=-O2 -fstack-protector-strong # Altformat"]
        self.assertEqual(self.run_reader("\n".join(lines)).returncode, 0)

    def test_inline_comments_are_ignored(self):
        result = self.run_reader(CONFIG.read_text())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("no-ktls", result.stdout)
        self.assertNotIn("Kernel-TLS", result.stdout)
        self.assertNotIn("#", result.stdout)

    def test_no_deprecated_keeps_unbound_ecdsa_available(self):
        # Unbound uses ECDSA_sign on OpenSSL configurations without EVP_PKEY_fromdata.
        text = CONFIG.read_text()
        self.assertIn("no-deprecated nicht setzen", text)
        self.assertNotIn("  no-deprecated ", text)

    def test_comment_requires_separator(self):
        altered = CONFIG.read_text().replace("  1 -O2 ", "  -O2#", 1)
        self.assertNotEqual(self.run_reader(altered).returncode, 0)

    def test_reject_flag_after_comment(self):
        # A misleading second option in a comment must never be interpreted as a flag.
        altered = CONFIG.read_text().replace("  1 -O2 ", "  1 -O2 # -fomit-frame-pointer ", 1)
        result = self.run_reader(altered)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_reject_duplicate(self):
        result = self.run_reader(CONFIG.read_text() + "\nBUILD_CC_OPT=-O0\n")
        self.assertNotEqual(result.returncode, 0)

    def test_reject_missing(self):
        result = self.run_reader("\n".join(line for line in CONFIG.read_text().splitlines()
            if not line.startswith("NGINX_BASE_OPTIONS=")))
        self.assertNotEqual(result.returncode, 0)

if __name__ == "__main__":
    unittest.main()
