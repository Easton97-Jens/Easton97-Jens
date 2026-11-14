import contextlib
import importlib.util
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("unbound_tls_smoke", ROOT / "ci/checks/unbound-tls-smoke.py")
smoke = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(smoke)


class UnboundTlsSmokePathsTests(unittest.TestCase):
    def test_supported_providers_map_to_fixed_installed_binaries(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            for provider in ("openssl", "aws-lc", "boringssl"):
                bindir = root / ".work/custom-unbound" / provider / "install/unbound/sbin"
                bindir.mkdir(parents=True)
                expected = (bindir / "unbound", bindir / "unbound-checkconf")
                for binary in expected:
                    binary.write_bytes(b"fixture")
                with patch.object(smoke, "REPOSITORY_ROOT", root):
                    self.assertEqual(smoke.provider_binaries(provider), expected)

    def test_provider_cannot_select_arbitrary_executables(self):
        for value in ("../../outside", "/bin/sh", "mbedtls", "openssl;id"):
            with self.subTest(provider=value), self.assertRaises(ValueError):
                smoke.provider_binaries(value)
        for arguments in (["--provider", "/bin/sh"], ["--unbound", "/bin/sh"]):
            with self.subTest(arguments=arguments), patch("sys.argv", ["tls-smoke", *arguments]), \
                    contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                smoke.main()
            self.assertEqual(error.exception.code, 2)

    def test_directory_cannot_be_used_as_an_executable(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            bindir = root / ".work/custom-unbound/openssl/install/unbound/sbin"
            (bindir / "unbound").mkdir(parents=True)
            with patch.object(smoke, "REPOSITORY_ROOT", root), self.assertRaises(ValueError):
                smoke.provider_binaries("openssl")

    def test_symlinked_provider_directory_cannot_escape_repository(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory).resolve()
            root, outside = parent / "repo", parent / "outside"
            (root / ".work/custom-unbound").mkdir(parents=True)
            outside.mkdir()
            try:
                (root / ".work/custom-unbound/openssl").symlink_to(outside, target_is_directory=True)
            except OSError as exc:
                self.skipTest(str(exc))
            with patch.object(smoke, "REPOSITORY_ROOT", root), self.assertRaises(ValueError):
                smoke.provider_binaries("openssl")


if __name__ == "__main__":
    unittest.main()
