"""Exercise the native build's trust boundaries without compiling or installing."""

import ctypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "scripts" / "build-nginx.sh"
CONFIG_LOADER = ROOT / "scripts" / "lib" / "native-config.sh"

# Sourcing build helpers must never reach a fetch, build, installation or
# service operation. Block these operations in every test, including if a
# future regression accidentally removes the main-entry guard.
SIDE_EFFECT_GUARD = r"""
set -euo pipefail
native_test_blocked() {
    printf 'TEST BLOCKED SIDE EFFECT: %s\n' "$*" >&2
    return 97
}
git() { native_test_blocked git; }
curl() { native_test_blocked curl; }
wget() { native_test_blocked wget; }
sudo() { native_test_blocked sudo; }
apt() { native_test_blocked apt; }
apt-get() { native_test_blocked apt-get; }
cmake() { native_test_blocked cmake; }
make() { native_test_blocked make; }
rustup() { native_test_blocked rustup; }
cargo() { native_test_blocked cargo; }
systemctl() { native_test_blocked systemctl; }
install() { native_test_blocked install; }
mkdir() { native_test_blocked mkdir; }
"""


class NativeShellTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="native-build-test-")
        self.addCleanup(self.temporary.cleanup)
        self.work = Path(self.temporary.name)

    def run_shell(self, body, *arguments, source=BUILD, overrides=None):
        environment = os.environ.copy()
        environment.update({
            "WORKDIR": str(self.work / "uncreated-work"),
            "PREFIX": str(self.work / "uncreated-prefix"),
            "CI_DIR": str(self.work / "uncreated-ci"),
        })
        if overrides:
            environment.update(overrides)
        script = SIDE_EFFECT_GUARD + '\nsource "$1"\nshift\n' + body
        return subprocess.run(
            ["bash", "-c", script, "native-build-test", str(source), *map(str, arguments)],
            cwd=self.work, env=environment, text=True, capture_output=True,
            timeout=15, check=False,
        )

    def assert_success(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def assert_rejected(self, result):
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("TEST BLOCKED SIDE EFFECT", result.stderr)
        self.assertNotIn("command not found", result.stderr)
        self.assertNotIn("unbound variable", result.stderr)


class SourceBoundaryTests(NativeShellTest):
    def test_sourcing_main_defines_helpers_without_running_the_build(self):
        result = self.run_shell(
            'declare -F setup_defaults verify_checksum >/dev/null\n'
            'printf "%s\\n" SOURCE_COMPLETE\n'
        )
        self.assert_success(result)
        self.assertIn("SOURCE_COMPLETE", result.stdout)
        self.assertFalse((self.work / "uncreated-work").exists())
        self.assertFalse((self.work / "uncreated-prefix").exists())
        self.assertFalse((self.work / "uncreated-ci").exists())


class ChecksumBoundaryTests(NativeShellTest):
    def setUp(self):
        super().setUp()
        # Whitespace in the consumed path also exercises shell quoting.
        self.target = self.work / "consumed source.txt"
        self.target.write_bytes(b"the exact source that will be consumed\n")
        self.checksum = self.work / "source.sha256"
        self.digest = hashlib.sha256(self.target.read_bytes()).hexdigest()

    def verify(self, target=None, checksum=None):
        return self.run_shell(
            'verify_checksum "test source" "$1" "$2" "$3"\n',
            target or self.target, checksum or self.checksum, self.work,
        )

    def test_raw_checksum_accepts_the_exact_target(self):
        self.checksum.write_text(self.digest + "\n")
        self.assert_success(self.verify())

    def test_named_checksum_hashes_the_explicit_target(self):
        # The advisory filename is intentionally absent. The hash belongs to
        # the explicit consumed target, not a second pathname in a manifest.
        self.checksum.write_text(self.digest + "  unrelated-name\n")
        self.assert_success(self.verify())

    def test_named_checksum_cannot_validate_a_different_good_file(self):
        other = self.work / "other-good-file"
        other.write_bytes(self.target.read_bytes())
        self.checksum.write_text(self.digest + "  other-good-file\n")
        self.target.write_bytes(b"tampered payload\n")
        self.assert_rejected(self.verify())

    def test_raw_checksum_rejects_modified_payload(self):
        self.checksum.write_text(self.digest + "\n")
        self.target.write_bytes(b"different bytes\n")
        self.assert_rejected(self.verify())

    def test_missing_checksum_is_fatal(self):
        self.assert_rejected(self.verify())

    def test_empty_checksum_is_fatal(self):
        for content in ("", " \n\t\n"):
            with self.subTest(content=repr(content)):
                self.checksum.write_text(content)
                self.assert_rejected(self.verify())

    def test_multiple_checksum_records_are_rejected(self):
        for content in (
            self.digest + "\n" + self.digest + "\n",
            self.digest + "  first\n" + self.digest + "  second\n",
        ):
            with self.subTest(content=content):
                self.checksum.write_text(content)
                self.assert_rejected(self.verify())

    def test_invalid_digest_is_rejected(self):
        for content in ("g" * 64, "0" * 63, "0" * 65, "not a digest"):
            with self.subTest(content=content):
                self.checksum.write_text(content + "\n")
                self.assert_rejected(self.verify())

    def test_missing_consumed_target_is_fatal(self):
        self.checksum.write_text(self.digest + "\n")
        self.target.unlink()
        self.assert_rejected(self.verify())


class ConfigurationBoundaryTests(NativeShellTest):
    def setUp(self):
        super().setUp()
        self.config = self.work / "native.conf"

    def load(self, text, body=""):
        self.config.write_text(text)
        return self.run_shell(
            'load_native_config "$1"\n' + body,
            self.config, source=CONFIG_LOADER,
        )

    def test_literal_assignments_are_exported_without_shell_evaluation(self):
        result = self.load(
            "# Build configuration\n\nPREFIX=/opt/nginx-test\nJOBS=2\nCC=clang\n",
            "python3 -c 'import json, os; print(json.dumps({k: os.environ.get(k) "
            'for k in ("PREFIX", "JOBS", "CC")}))\'\n',
        )
        self.assert_success(result)
        self.assertEqual(
            json.loads(result.stdout.splitlines()[-1]),
            {"PREFIX": "/opt/nginx-test", "JOBS": "2", "CC": "clang"},
        )

    def test_unknown_keys_are_rejected(self):
        for line in ("UNKNOWN_NATIVE_KEY=value\n", "PATH=/tmp/unsafe-bin\n"):
            with self.subTest(line=line):
                self.assert_rejected(self.load(line))

    def test_duplicate_setting_is_rejected(self):
        self.assert_rejected(self.load("ENABLE_FIPS=1\nENABLE_FIPS=0\n"))

    def test_shell_syntax_is_rejected_without_executing_it(self):
        marker = self.work / "must-not-be-created"
        payloads = (
            f"PREFIX=$(touch {marker})\n",
            f'PREFIX="$(touch {marker})"\n',
            f"PREFIX=`touch {marker}`\n",
            f"PREFIX=/opt/nginx; touch {marker}\n",
            f"touch {marker}\n",
        )
        for text in payloads:
            with self.subTest(text=text):
                result = self.load(text)
                self.assertFalse(marker.exists(), "Configuration executed a shell command")
                self.assert_rejected(result)

    def test_missing_configuration_file_is_rejected(self):
        result = self.run_shell(
            'load_native_config "$1"\n', self.config, source=CONFIG_LOADER,
        )
        self.assert_rejected(result)


class SettingsBoundaryTests(NativeShellTest):
    BOOLEAN_SETTINGS = (
        "ENABLE_FIPS", "ENABLE_HTTP3", "ENABLE_BROTLI", "ENABLE_ZSTD",
        "ENABLE_GEOIP2", "ENABLE_ACME", "ENABLE_HTTP_LUA",
        "ENABLE_MODSECURITY", "ENABLE_OPENAPPSEC", "ENABLE_CET",
        "ENABLE_VTS", "ENABLE_STS", "ENABLE_LTO",
        "ENABLE_OPENRESTY_PATCHES", "ENABLE_TLS_DYN_SIZE",
    )

    def validate(self, **settings):
        environment = {
            "JOBS": "2", "REMOTE_DEPS": "0", "OPENSSL_CONF": "",
            "OPENSSL_MODULES": "", "LD_LIBRARY_PATH": "",
        }
        environment.update(settings)
        return self.run_shell(
            "setup_defaults\nvalidate_settings\n", overrides=environment,
        )

    def test_canonical_boolean_values_are_accepted(self):
        for value in ("0", "1"):
            with self.subTest(value=value):
                self.assert_success(self.validate(**{key: value for key in self.BOOLEAN_SETTINGS}))

    def test_each_boolean_rejects_ambiguous_values(self):
        for key in self.BOOLEAN_SETTINGS:
            with self.subTest(key=key):
                result = self.validate(**{key: "maybe"})
                self.assert_rejected(result)
                self.assertIn(key + " must be 0 or 1", result.stderr)

    def test_parallelism_requires_a_positive_integer(self):
        for value in ("0", "-1", "2x", "1;touch marker"):
            with self.subTest(value=value):
                result = self.validate(JOBS=value)
                self.assert_rejected(result)
                self.assertIn("JOBS must be a positive integer", result.stderr)

    def test_installation_cannot_share_the_writable_source_directory(self):
        result = self.validate(PREFIX=str(self.work / "uncreated-work" / "installed"))
        self.assert_rejected(result)
        self.assertIn("WORKDIR and installed code must be separate", result.stderr)


class StagingBoundaryTests(NativeShellTest):
    def test_stage_outside_workdir_is_rejected_before_installation(self):
        outside = self.work / "outside-stage"
        outside.mkdir()
        result = self.run_shell(
            'setup_defaults\ninstall_stage "$1"\n', outside,
        )
        self.assert_rejected(result)
        self.assertIn("Staging directory is outside WORKDIR", result.stderr)

    def test_staged_global_library_is_not_installed(self):
        workdir = self.work / "uncreated-work"
        stage = workdir / "stage"
        library = stage / "usr" / "lib" / "unrequested-library.so"
        library.parent.mkdir(parents=True)
        library.write_bytes(b"outside the allowed private installation prefixes")
        result = self.run_shell(
            'setup_defaults\ninstall_stage "$1"\n', stage,
        )
        self.assert_success(result)
        # install/sudo are blocked by the harness. Success means the unrelated
        # staged /usr payload never reached a privileged installation call.
        self.assertEqual(library.read_bytes(), b"outside the allowed private installation prefixes")


class OpenSSLPolicyBoundaryTests(NativeShellTest):
    def setUp(self):
        super().setUp()
        (self.work / "uncreated-work" / "deps-src" / "openssl").mkdir(parents=True)
        self.policy = self.work / "uncreated-prefix" / "openssl" / "ssl" / "openssl.cnf"
        self.policy.parent.mkdir(parents=True)

    def test_unmanaged_policy_is_rejected_before_build_or_install(self):
        original = "openssl_conf = administrator_policy\n"
        self.policy.write_text(original)
        result = self.run_shell("setup_defaults\nstep_openssl\n")
        self.assert_rejected(result)
        self.assertIn("Review existing", result.stderr)
        self.assertEqual(self.policy.read_text(), original)
        self.assertFalse((self.work / "uncreated-work" / "stage").exists())

    def test_policy_symlink_is_rejected_without_changing_its_target(self):
        outside = self.work / "unrelated-policy.cnf"
        original = "# Managed by build-nginx.sh; private OpenSSL only.\n"
        outside.write_text(original)
        self.policy.symlink_to(outside)
        result = self.run_shell("setup_defaults\nstep_openssl\n")
        self.assert_rejected(result)
        self.assertIn("OpenSSL policy must not be a symlink", result.stderr)
        self.assertTrue(self.policy.is_symlink())
        self.assertEqual(outside.read_text(), original)


@unittest.skipUnless(shutil.which("gcc") and shutil.which("make"), "gcc/make required")
class NativeRebuildTests(NativeShellTest):
    def test_text_export_manifest_with_so_suffix_is_not_a_native_object(self):
        workdir = self.work / "uncreated-work"
        workdir.mkdir()
        (self.work / "uncreated-ci").mkdir()
        (workdir / "manifest-libpcre2-16.so").write_text(
            "T pcre2_compile_16@@PCRE2_10.47\n", encoding="ascii"
        )
        result = self.run_shell(
            "setup_defaults\n"
            "HARDEN_CC_FLAGS='-O2 -fstack-protector-strong'\n"
            "HARDEN_LD_FLAGS='-Wl,-z,relro,-z,now,-z,noexecstack'\n"
            "check_build_profile\n",
            overrides={"CC": "gcc", "CXX": "gcc", "JOBS": "1"},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((workdir / "build-profile.sha256").exists())

    def test_changed_profile_cannot_install_a_stale_native_library(self):
        # Use a real tiny shared library and ordinary Make prerequisites. A
        # changed command-line macro does not itself invalidate an object; the
        # build orchestrator must prevent a stale native library being reused.
        libdir = self.work / "uncreated-work" / "nginx" / "objs" / "lib"
        cjson = libdir / "lua-cjson"
        cjson.mkdir(parents=True)
        for name in ("lua-resty-core", "lua-resty-lrucache", "lua-resty-string"):
            (libdir / name / "lib").mkdir(parents=True)
        reports = self.work / "uncreated-ci"
        reports.mkdir()
        (cjson / "fixture.c").write_text("int build_profile(void) { return BUILD_PROFILE; }\n")
        (cjson / "Makefile").write_text(
            ".PHONY: all clean install\n"
            "all: cjson.so\n"
            "fixture.o: fixture.c\n"
            "\t$(CC) $(CFLAGS) -fPIC -c fixture.c -o fixture.o\n"
            "cjson.so: fixture.o\n"
            "\t$(CC) $(LDFLAGS) -shared fixture.o -o cjson.so\n"
            "install: cjson.so\n"
            '\tmkdir -p "$(DESTDIR)$(LUA_CMODULE_DIR)"\n'
            '\tcp cjson.so "$(DESTDIR)$(LUA_CMODULE_DIR)/cjson.so"\n'
            "clean:\n"
            "\trm -f fixture.o cjson.so\n"
        )
        result = self.run_shell(
            r'''
unset -f make mkdir
setup_defaults
# Replace only the privileged deployment boundary. All builds, copies into
# DESTDIR and normal Make dependency tracking execute for real.
install_stage() {
    [[ "$1/" == "$WORKDIR/"* ]] || return 98
    cp "$1$PREFIX/lualib/cjson.so" "$CI_DIR/profile-$PROFILE_ID.so"
}
HARDEN_LD_FLAGS='-Wl,-z,relro,-z,now,-z,noexecstack'
PROFILE_ID=1
HARDEN_CC_FLAGS='-O2 -DBUILD_PROFILE=1'
LIB_CC_FLAGS="$HARDEN_CC_FLAGS -fPIC"
check_build_profile
# An unchanged profile must remain usable for individual build steps.
check_build_profile
step_lua
PROFILE_ID=2
HARDEN_CC_FLAGS='-O2 -DBUILD_PROFILE=2'
LIB_CC_FLAGS="$HARDEN_CC_FLAGS -fPIC"
check_build_profile
step_lua
''',
            overrides={"CC": "gcc", "CXX": "gcc", "JOBS": "1", "ENABLE_HTTP_LUA": "1"},
        )
        self.assert_rejected(result)
        self.assertIn("fresh WORKDIR", result.stderr)
        library = ctypes.CDLL(str(reports / "profile-1.so"))
        library.build_profile.restype = ctypes.c_int
        self.assertEqual(library.build_profile(), 1)
        self.assertFalse((reports / "profile-2.so").exists())

    def test_first_profile_rejects_preexisting_unprofiled_native_objects(self):
        workdir = self.work / "uncreated-work"
        workdir.mkdir()
        (self.work / "uncreated-ci").mkdir()
        source = workdir / "old-build.c"
        source.write_text("int old_build(void) { return 1; }\n")
        subprocess.run(
            ["gcc", "-c", str(source), "-o", str(workdir / "old-build.o")],
            check=True, capture_output=True, text=True,
        )
        result = self.run_shell(
            "setup_defaults\n"
            "HARDEN_CC_FLAGS='-O2 -fstack-protector-strong'\n"
            "HARDEN_LD_FLAGS='-Wl,-z,relro,-z,now,-z,noexecstack'\n"
            "check_build_profile\n",
            overrides={"CC": "gcc", "CXX": "gcc", "JOBS": "1"},
        )
        self.assert_rejected(result)
        self.assertIn("fresh WORKDIR", result.stderr)
        self.assertFalse((workdir / "build-profile.sha256").exists())


if __name__ == "__main__":
    unittest.main()
