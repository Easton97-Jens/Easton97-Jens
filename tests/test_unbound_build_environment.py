"""Exercise build flag failures and scope without fetching or compiling sources."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
BUILDER = ROOT / "scripts/build-custom-unbound.sh"


class UnboundBuildEnvironmentTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="unbound-environment-")
        self.addCleanup(self.temporary.cleanup)
        self.work = Path(self.temporary.name)
        self.tls_prefix = self.work / "tls"
        self.tls_prefix.mkdir()

    def run_bash(self, *args):
        environment = os.environ.copy()
        environment.pop("BASH_ENV", None)
        return subprocess.run(
            ["bash", *args], cwd=self.work, env=environment,
            text=True, capture_output=True, timeout=10, check=False,
        )

    def run_shell(self, body, *args):
        # A regression in the source guard must not reach network/build commands.
        script = r'''
set -euo pipefail
blocked() { printf 'UNEXPECTED BUILD COMMAND: %s\n' "$*" >&2; return 97; }
git() { blocked git; }
curl() { blocked curl; }
sudo() { blocked sudo; }
cmake() { blocked cmake; }
make() { blocked make; }
source "$1"
WORKDIR="$2/work"
INSTALL_PREFIX="$2/install"
TLS_DEP_PREFIX="$2/tls"
'''
        return self.run_bash(
            "-c", script + body, "unbound-environment-test", str(BUILDER), str(self.work), *args,
        )

    def assert_success(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("UNEXPECTED BUILD COMMAND", result.stderr)

    def test_sourcing_defines_helpers_without_building_or_installing_an_exit_trap(self):
        result = self.run_shell(r'''
declare -F setup_global_tls_env configure_unbound build_dependency_if_needed >/dev/null
test -z "$(trap -p EXIT)"
''')
        self.assert_success(result)
        self.assertFalse((self.work / "work").exists())
        self.assertFalse((self.work / "install").exists())

    def test_help_and_malformed_arguments_preserve_existing_temporary_files(self):
        workdir = self.work / "work"
        marker = workdir / "tmp/marker"
        marker.parent.mkdir(parents=True)
        marker.write_text("existing temporary file\n")

        for options, status in ((["--help"], 0), (["--invalid-option"], 1), (["--checkout-dir"], 1)):
            with self.subTest(options=options):
                result = self.run_bash(str(BUILDER), "--workdir", str(workdir), *options)
                self.assertEqual(result.returncode, status, result.stdout + result.stderr)
                self.assertTrue(marker.is_file(), "CLI removed the existing temporary file")
                self.assertEqual(marker.read_text(), "existing temporary file\n")

    def test_value_options_report_missing_values_without_build_setup(self):
        value_options = (
            "--deps-lock", "--deps-lock-sha256", "--workdir", "--checkout-dir",
            "--backup-dir", "--install-prefix", "--tls-provider",
        )
        for option in value_options:
            with self.subTest(option=option):
                result = self.run_bash(str(BUILDER), option)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(f"Missing value for {option}", result.stderr)
                self.assertNotIn("unbound variable", result.stderr)
                self.assertFalse((self.work / "work").exists())

    def test_unsupported_tls_provider_is_rejected_before_build_setup(self):
        result = self.run_shell(r'''
require_cmd() { blocked require_cmd; }
main --tls-provider unsupported --backup-dir "$2/backups"
''')
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("Unsupported --tls-provider 'unsupported'", result.stderr)
        self.assertFalse((self.work / "work").exists())

    def test_build_exit_only_removes_temporary_files_it_created(self):
        for name, preexisting, keep in (("new", False, False), ("existing", True, False), ("kept", False, True)):
            with self.subTest(name=name):
                workdir = self.work / name
                marker = workdir / "tmp/marker"
                if preexisting:
                    marker.parent.mkdir(parents=True)
                    marker.write_text("existing temporary file\n")
                options = ("--keep-workdir",) if keep else ()
                result = self.run_shell(r'''
require_cmd() { :; }
load_build_flags() { BUILD_CC_OPT=""; BUILD_LD_OPT=""; }
toolchain_prepare() {
  [[ -d "$1/tmp" ]] || die "Fixture temporary directory was not created"
  die "Fixture build stopped"
}
main --workdir "$3" --backup-dir "$2/backups" "${@:4}"
''', str(workdir), *options)
                output = result.stdout + result.stderr
                self.assertEqual(result.returncode, 1, output)
                self.assertIn("Fixture build stopped", output)
                self.assertEqual(marker.parent.is_dir(), preexisting or keep)
                if preexisting:
                    self.assertEqual(marker.read_text(), "existing temporary file\n")

    def test_tls_path_failure_is_not_masked_by_export(self):
        result = self.run_shell(r'''
prepend_colon_path_once() { return 23; }
resolve_tls_openssl_libraries() { printf 'UNEXPECTED RESOLUTION\n'; }
if setup_global_tls_env; then
  printf 'TLS setup accepted a failed path helper\n' >&2
  exit 1
fi
''')
        self.assert_success(result)
        self.assertNotIn("UNEXPECTED RESOLUTION", result.stdout)

    def test_unbound_configure_stops_when_linker_flag_preparation_fails(self):
        dependency = self.work / "install/deps/openssl/lib"
        dependency.mkdir(parents=True)
        result = self.run_shell(r'''
SELECTED_DEPS=(unbound openssl)
TLS_PROVIDER=openssl
append_flag_once() { return 23; }
if configure_unbound "$2/source-that-must-not-be-entered"; then
  printf 'Configure accepted a failed flag helper\n' >&2
  exit 1
fi
''')
        self.assert_success(result)
        self.assertNotIn("Configuring Unbound", result.stdout)
        self.assertNotIn("No such file or directory", result.stderr)

    def test_optional_dependency_receives_runtime_paths_without_changing_caller_flags(self):
        source = self.work / "source"
        source.mkdir()
        configure = source / "configure"
        configure.write_text('#!/usr/bin/env bash\nprintf "%s" "$LDFLAGS" > "$CAPTURE_FLAGS"\n')
        configure.chmod(0o755)
        result = self.run_shell(r'''
DEP_SOURCE_DIR[ngtcp2]="$2/source"
export CAPTURE_FLAGS="$2/configure-flags.txt"
export LDFLAGS='-Wl,-z,now'
make() { :; }
validate_dependency_targets() { :; }
build_dependency_if_needed ngtcp2
printf '%s' "$LDFLAGS" > "$2/caller-flags.txt"
''')
        self.assert_success(result)
        self.assertEqual((self.work / "caller-flags.txt").read_text(), "-Wl,-z,now")
        observed = (self.work / "configure-flags.txt").read_text().split()
        self.assertEqual(observed[0], "-Wl,-z,now")
        expected_paths = (
            self.work / "install/deps/ngtcp2/lib",
            self.work / "install/deps/ngtcp2/lib64",
            self.tls_prefix / "lib",
            self.tls_prefix / "lib64",
        )
        self.assertEqual(observed[1:], [f"-Wl,-rpath,{path}" for path in expected_paths])


if __name__ == "__main__":
    unittest.main()
