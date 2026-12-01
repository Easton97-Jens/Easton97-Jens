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

    def run_shell(self, body):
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
        environment = os.environ.copy()
        environment.pop("BASH_ENV", None)
        return subprocess.run(
            ["bash", "-c", script + body, "unbound-environment-test", str(BUILDER), str(self.work)],
            cwd=self.work, env=environment, text=True, capture_output=True,
            timeout=10, check=False,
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
