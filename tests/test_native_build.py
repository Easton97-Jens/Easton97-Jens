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

    def test_optional_crs_setting_requires_modsecurity(self):
        self.assert_success(self.validate(INSTALL_CRS="1", ENABLE_MODSECURITY="1"))
        result = self.validate(INSTALL_CRS="1", ENABLE_MODSECURITY="0")
        self.assert_rejected(result)
        self.assertIn("CRS requires the ModSecurity connector", result.stderr)
        self.assert_rejected(self.validate(INSTALL_CRS="invalid"))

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

    def test_components_cannot_overlap_derived_private_curl_prefix(self):
        curl = self.work / "uncreated-prefix" / "curl"
        for value in (curl, curl / "openssl"):
            with self.subTest(openssl_prefix=value):
                result = self.validate(OPENSSL_PREFIX=str(value))
                self.assert_rejected(result)
                self.assertIn("Component prefixes must not overlap", result.stderr)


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


class CRSInstallationTests(NativeShellTest):
    def make_source(self, name, files):
        root = self.work / name
        root.mkdir()
        for relative, content in files.items():
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
        subprocess.run(["git", "init", "-q", root], check=True)
        subprocess.run(["git", "-C", root, "add", "."], check=True)
        subprocess.run(["git", "-C", root, "-c", "user.name=Fixture",
                        "-c", "user.email=fixture@example.invalid",
                        "commit", "-qm", "Fixture"], check=True)
        return subprocess.check_output(["git", "-C", root, "rev-parse", "HEAD"],
                                       text=True).strip()

    def setUp(self):
        super().setUp()
        self.modsec = self.make_source("ModSecurity", {
            "modsecurity.conf-recommended":
                "SecRuleEngine DetectionOnly\nSecUnicodeMapFile unicode.mapping 20127\n",
            "unicode.mapping": "20127\n",
        })
        self.crs = self.make_source("coreruleset", {
            "LICENSE": "Test license\n",
            "crs-setup.conf.example": "# CRS fixture\n",
            "rules/REQUEST-901-INITIALIZATION.conf": "# rules\n",
            "rules/fixture.data": "data needed by rules\n",
            "plugins/empty-config.conf": "",
            "plugins/empty-before.conf": "",
            "plugins/empty-after.conf": "",
        })
        self.lock = self.work / "deps.lock"
        self.lock.write_text(
            f"git\tModSecurity\thttps://github.com/owasp-modsecurity/ModSecurity.git\tcommit\t{self.modsec}\n"
            f"git\tcoreruleset\thttps://github.com/coreruleset/coreruleset.git\tcommit\t{self.crs}\n"
        )
        self.prefix = self.work / "uncreated-prefix"

    def run_install(self, enabled="1"):
        return self.run_shell(r"""
unset -f git mkdir install
# Isolated fixture repos, no network and no privileged operations.
clone_pinned() {
    local source="$1" target="$2"
    [[ "$(git -C "$PWD/$source" rev-parse HEAD)" == "$(deps_get "$source" sha)" ]]
    mkdir -p "$(dirname "$target")"
    [[ -d "$target" ]] || cp -a "$PWD/$source" "$target"
}
assert_root_owned_path() { [[ "$1" == "$PREFIX" || "$1" == "$PREFIX/"* ]]; }
as_root() {
    if [[ "$1" == install ]]; then
        shift
        local -a arguments=()
        while (( $# )); do
            case "$1" in
                -o|-g) shift 2 ;;
                *) arguments+=("$1"); shift ;;
            esac
        done
        command install "${arguments[@]}"
    else
        command "$@"
    fi
}
setup_defaults
step_crs
""", overrides={"DEPS_LOCK_FILE": str(self.lock), "ENABLE_MODSECURITY": enabled})

    def test_installs_exact_sources_and_configuration_without_activation(self):
        self.prefix.mkdir()
        conf = self.prefix / "conf"
        conf.mkdir()
        nginx = conf / "nginx.conf"
        nginx.write_text("unchanged nginx config\n")
        result = self.run_install()
        self.assert_success(result)
        self.assertEqual(nginx.read_text(), "unchanged nginx config\n")
        self.assertEqual((self.prefix / "crs/.source-commit").read_text().strip(), self.crs)
        self.assertTrue((self.prefix / "crs/rules/fixture.data").is_file())
        self.assertTrue((self.prefix / "crs/plugins/empty-after.conf").is_file())
        config = (conf / "modsecurity/modsecurity.conf").read_text()
        self.assertIn("SecRuleEngine DetectionOnly\n", config)
        self.assertIn(f"SecUnicodeMapFile {conf}/modsecurity/unicode.mapping 20127", config)
        includes = (conf / "modsec_includes.conf").read_text().splitlines()
        self.assertEqual(includes, [
            f"Include {conf}/modsecurity/modsecurity.conf",
            f"Include {self.prefix}/crs/crs-setup.conf",
            f"Include {self.prefix}/crs/plugins/*-config.conf",
            f"Include {self.prefix}/crs/plugins/*-before.conf",
            f"Include {self.prefix}/crs/rules/*.conf",
            f"Include {self.prefix}/crs/plugins/*-after.conf",
        ])
        self.assertEqual((self.prefix / "crs/rules/fixture.data").stat().st_mode & 0o777, 0o644)

    def test_repeat_install_preserves_existing_rules_and_config(self):
        self.assert_success(self.run_install())
        for relative in ("crs/crs-setup.conf", "crs/rules/fixture.data",
                         "conf/modsecurity/modsecurity.conf", "conf/modsec_includes.conf"):
            (self.prefix / relative).write_text("administrator configuration\n")
        result = self.run_install()
        self.assert_success(result)
        self.assertIn("Existing CRS installation preserved", result.stdout)
        for relative in ("crs/crs-setup.conf", "crs/rules/fixture.data",
                         "conf/modsecurity/modsecurity.conf", "conf/modsec_includes.conf"):
            self.assertEqual((self.prefix / relative).read_text(), "administrator configuration\n")

    def test_disabled_connector_rejected_before_fetch_or_install(self):
        result = self.run_install("0")
        self.assert_rejected(result)
        self.assertIn("CRS requires the ModSecurity connector", result.stderr)
        self.assertFalse(self.prefix.exists())

    def test_standalone_command_does_not_prepare_toolchains_or_rebuild(self):
        result = self.run_shell(r"""
unset -f mkdir
load_build_flags() { :; }
apply_central_nginx_flags() { :; }
assert_root_owned_path() { :; }
ensure_deps_lock() { :; }
setup_build_temp() { :; }
toolchain_prepare() { native_test_blocked toolchain; }
check_build_profile() { native_test_blocked build_profile; }
step_crs() { printf 'CRS_STANDALONE_RUN\n'; }
main crs
""", overrides={"JOBS": "1", "CPU_LIMIT": "0", "ENABLE_MODSECURITY": "1",
                "INSTALL_CRS": "0", "LD_LIBRARY_PATH": "",
                "OPENSSL_CONF": "", "OPENSSL_MODULES": ""})
        self.assert_success(result)
        self.assertIn("CRS_STANDALONE_RUN", result.stdout)

    def test_incomplete_existing_crs_fails_without_overlay(self):
        crs = self.prefix / "crs"
        crs.mkdir(parents=True)
        (crs / "existing").write_text("existing rules")
        result = self.run_install()
        self.assert_rejected(result)
        self.assertIn("Existing CRS directory is incomplete", result.stderr)
        self.assertEqual(list(crs.iterdir()), [crs / "existing"])
        self.assertFalse((self.prefix / "conf").exists())


class CrowdSecInstallationTests(NativeShellTest):
    make_source = CRSInstallationTests.make_source

    def setUp(self):
        super().setUp()
        self.nginx = self.make_source("cs-nginx-bouncer", {
            "LICENSE": "fixture",
            "Makefile": "LUA_BOUNCER_BRANCH?=v1.0.19\n",
            "vendor/vendor.conf": "# pinned fixture\n",
            "vendor/lua-resty-http/lib/resty/http.lua": "return {}\n",
            "vendor/lua-resty-string/lib/resty/string.lua": "return {}\n",
            "nginx/crowdsec_nginx.conf":
                "lua_package_path '/usr/local/lua/crowdsec/?.lua;;';\n"
                "init_by_lua_block { cs.init(\"/etc/crowdsec/bouncers/crowdsec-nginx-bouncer.conf\", "
                "\"crowdsec-nginx-bouncer/dev\") }\n",
        })
        self.lua = self.make_source("lua-cs-bouncer", {
            "LICENSE": "fixture",
            "lib/crowdsec.lua": "return {}\n",
            "templates/ban.html": "ban",
            "config_example.conf": "ENABLED=true\nAPI_URL=${CROWDSEC_LAPI_URL}\n"
                                   "API_KEY=${API_KEY}\nBOUNCING_ON_TYPE=all\n"
                                   "BAN_TEMPLATE_PATH=/var/lib/crowdsec/lua/templates/ban.html\n",
        })
        self.lock = self.work / "deps.lock"
        self.lock.write_text(
            f"git\tcs-nginx-bouncer\thttps://github.com/crowdsecurity/cs-nginx-bouncer.git\tcommit\t{self.nginx}\t# from:tag:v1.2.6\n"
            f"git\tlua-cs-bouncer\thttps://github.com/crowdsecurity/lua-cs-bouncer.git\tcommit\t{self.lua}\t# from:tag:v1.0.19\n"
        )
        self.prefix = self.work / "uncreated-prefix"

    def run_install(self, enabled="1"):
        return self.run_shell(r"""
unset -f git mkdir install
clone_pinned() {
    local source="$1" target="$2"
    [[ "$(git -C "$PWD/$source" rev-parse HEAD)" == "$(deps_get "$source" sha)" ]]
    mkdir -p "$(dirname "$target")"
    [[ -d "$target" ]] || cp -a "$PWD/$source" "$target"
}
assert_root_owned_path() { [[ "$1" == "$PREFIX" || "$1" == "$PREFIX/"* ]]; }
as_root() {
    if [[ "$1" == install ]]; then
        shift
        local -a arguments=()
        while (( $# )); do
            case "$1" in
                -o|-g) shift 2 ;;
                *) arguments+=("$1"); shift ;;
            esac
        done
        command install "${arguments[@]}"
    else
        command "$@"
    fi
}
setup_defaults
step_crowdsec
""", overrides={"DEPS_LOCK_FILE": str(self.lock), "ENABLE_HTTP_LUA": enabled})

    def test_exact_pins_vendored_libraries_and_inactive_config(self):
        self.prefix.mkdir()
        (self.prefix / "conf").mkdir()
        nginx_conf = self.prefix / "conf/nginx.conf"
        nginx_conf.write_text("unchanged")
        result = self.run_install()
        self.assert_success(result)
        self.assertEqual(nginx_conf.read_text(), "unchanged")
        self.assertTrue((self.prefix / "crowdsec/lua/resty/http.lua").is_file())
        self.assertTrue((self.prefix / "crowdsec/lua/resty/string.lua").is_file())
        self.assertIn(self.nginx, (self.prefix / "crowdsec/source-commits").read_text())
        self.assertIn(self.lua, (self.prefix / "crowdsec/source-commits").read_text())
        conf = self.prefix / "conf/crowdsec"
        sample = (conf / "bouncer.conf.example").read_text()
        self.assertIn("ENABLED=false\n", sample)
        self.assertIn("API_KEY=REPLACE_WITH_LOCAL_API_KEY\n", sample)
        self.assertIn("BOUNCING_ON_TYPE=ban\n", sample)
        self.assertFalse((conf / "bouncer.conf").exists())
        snippet = (conf / "crowdsec-nginx.conf").read_text()
        self.assertIn(f"{self.prefix}/crowdsec/lua/?.lua", snippet)
        self.assertIn(f"{self.prefix}/lualib/?.so", snippet)
        self.assertIn(f"{conf}/bouncer.conf", snippet)
        self.assertIn("crowdsec-nginx-bouncer/v1.2.6", snippet)

    def test_existing_install_preserved_and_no_key_generated(self):
        self.assert_success(self.run_install())
        bouncer = self.prefix / "conf/crowdsec/bouncer.conf"
        bouncer.write_text("administrator-owned")
        lua = self.prefix / "crowdsec/lua/crowdsec.lua"
        lua.write_text("unchanged locally")
        self.assert_success(self.run_install())
        self.assertEqual(bouncer.read_text(), "administrator-owned")
        self.assertEqual(lua.read_text(), "unchanged locally")

    def test_no_lua_no_install(self):
        result = self.run_install("0")
        self.assert_rejected(result)
        self.assertIn("CrowdSec requires the NGINX HTTP Lua module", result.stderr)
        self.assertFalse(self.prefix.exists())

    def test_standalone_command_avoids_toolchain_and_native_build(self):
        result = self.run_shell(r"""
unset -f mkdir
load_build_flags() { :; }
apply_central_nginx_flags() { :; }
assert_root_owned_path() { :; }
ensure_deps_lock() { :; }
setup_build_temp() { :; }
toolchain_prepare() { native_test_blocked toolchain; }
check_build_profile() { native_test_blocked build_profile; }
step_crowdsec() { printf 'CROWDSEC_STANDALONE_RUN\n'; }
main crowdsec
""", overrides={"JOBS": "1", "CPU_LIMIT": "0", "ENABLE_HTTP_LUA": "1",
                "INSTALL_CROWDSEC": "0", "LD_LIBRARY_PATH": "",
                "OPENSSL_CONF": "", "OPENSSL_MODULES": ""})
        self.assert_success(result)
        self.assertIn("CROWDSEC_STANDALONE_RUN", result.stdout)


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


@unittest.skipUnless(shutil.which("git"), "git required")
class NativePatchTest(NativeShellTest):
    NGINX_PIN = "1" * 40
    OPENRESTY_PIN = "2" * 40
    SOURCE = (
        b"static void run_daemon(void)\n"
        b"{\n"
        b"    switch (fork()) {\n"
        b"    case 0:\n"
        b"        break;\n"
        b"\n"
        b"    default:\n"
        b"        exit(0);\n"
        b"    }\n"
        b"}\n"
    )
    # Match the upstream daemon patch's defect: the body contains five old
    # lines and seven new lines, while the header declares six and eight.
    PATCH = (
        b"diff --git a/src/os/unix/ngx_daemon.c b/src/os/unix/ngx_daemon.c\n"
        b"--- a/src/os/unix/ngx_daemon.c\n"
        b"+++ b/src/os/unix/ngx_daemon.c\n"
        b"@@ -5,6 +5,8 @@ run_daemon(void)\n"
        b"         break;\n"
        b"\n"
        b"     default:\n"
        b"+        /* release inherited resources */\n"
        b"+        ngx_destroy_pool(ngx_cycle->pool);\n"
        b"         exit(0);\n"
        b"     }\n"
    )
    EXPECTED = SOURCE.replace(
        b"    default:\n",
        b"    default:\n"
        b"        /* release inherited resources */\n"
        b"        ngx_destroy_pool(ngx_cycle->pool);\n",
    )

    def setUp(self):
        super().setUp()
        self.nginx = self.work / "uncreated-work" / "nginx"
        self.source = self.nginx / "src" / "os" / "unix" / "ngx_daemon.c"
        self.source.parent.mkdir(parents=True)
        self.source.write_bytes(self.SOURCE)
        self.reports = self.work / "uncreated-ci"
        self.reports.mkdir()
        self.patch_report = self.reports / "applied-patches.txt"
        self.patch = self.work / "daemon_destroy_pool.patch"
        self.patch.write_bytes(self.PATCH)
        self.repo_root = self.work / "policy-repo"
        self.lock = self.repo_root / "deps" / "deps.lock"
        self.lock.parent.mkdir(parents=True)
        self.write_pins()
        subprocess.run(
            ["git", "init", "--quiet", "--template=", str(self.nginx)],
            check=True, capture_output=True, text=True, timeout=15,
        )

    def write_pins(self, **changed):
        pins = {"nginx": self.NGINX_PIN, "openresty": self.OPENRESTY_PIN}
        pins.update(changed)
        self.lock.write_text("".join(
            f"git\t{name}\thttps://example.invalid/{name}.git\t{name}\t{pin}\n"
            for name, pin in pins.items()
        ))

    def apply_patch(self, *, allow_git=True):
        # Permit only git apply in this isolated source fixture. Fetches,
        # builds, installation and all other Git operations stay blocked.
        local_git = r'''
git() {
    if [[ "${1-}" == -C && "${2-}" == "$WORKDIR/nginx" && "${3-}" == apply ]]; then
        command git "$@"
    else
        native_test_blocked git
    fi
}
''' if allow_git else ""
        return self.run_shell(
            'REPO_ROOT="$2"\nDEPS_LOCK_FILE="$3"\nsetup_defaults\n'
            + local_git + '\napply_required_patch "$1"\n',
            self.patch, self.repo_root, self.lock,
        )


class NativeTlsPatchSelectionTests(NativePatchTest):
    PATCH_NAME = "nginx__dynamic_tls_records_1.29.2+.patch"

    def setUp(self):
        super().setUp()
        header = self.nginx / "src" / "core" / "nginx.h"
        header.parent.mkdir(parents=True)
        header.write_text('#define NGINX_VERSION "1.31.8"\n')
        patch_directory = self.nginx.parent / "ngx_http_tls_dyn_size"
        patch_directory.mkdir()
        self.patch = self.patch.rename(patch_directory / self.PATCH_NAME)

    def run_patches(self, patch_name):
        # Exercise selection and a real git apply, without fetching a source
        # or asserting compatibility of the upstream TLS implementation.
        return self.run_shell(
            'REPO_ROOT="$1"\nDEPS_LOCK_FILE="$2"\nsetup_defaults\n'
            'ENABLE_OPENRESTY_PATCHES=0\nENABLE_TLS_DYN_SIZE=1\n'
            'TLS_DYN_PATCH="$3"\n'
            r'''
git() {
    if [[ "${1-}" == -C && "${2-}" == "$WORKDIR/nginx" &&
          ( "${3-}" == apply || "${3-}" == diff ) ]]; then
        command git "$@"
    else
        native_test_blocked git
    fi
}
step_patches
''',
            self.repo_root, self.lock, patch_name,
        )

    def test_plus_in_upstream_filename_selects_and_applies_patch(self):
        self.assert_success(self.run_patches(self.PATCH_NAME))
        self.assertEqual(self.source.read_bytes(), self.EXPECTED)
        self.assertEqual(self.patch.read_bytes(), self.PATCH)
        self.assertEqual(self.patch_report.read_text().splitlines(), [
            "applied\t" + hashlib.sha256(self.PATCH).hexdigest() + "  " + str(self.patch)
        ])

    def test_missing_selected_patch_fails_without_changing_source(self):
        result = self.run_patches("missing-reviewed.patch")
        self.assert_rejected(result)
        self.assertIn("Requested patch is missing", result.stderr)
        self.assertEqual(self.source.read_bytes(), self.SOURCE)

    def test_path_traversal_and_nonliteral_names_are_rejected(self):
        for name in ("", "../" + self.PATCH_NAME, "subdir/" + self.PATCH_NAME,
                     "patch name.patch", "$(touch injected).patch", "bad\nname.patch"):
            with self.subTest(name=name):
                result = self.run_patches(name)
                self.assert_rejected(result)
                self.assertIn("Specify the exact reviewed TLS_DYN_PATCH filename", result.stderr)
                self.assertEqual(self.source.read_bytes(), self.SOURCE)
                self.assertFalse((self.work / "injected").exists())


class CentralFlagDefaultsTests(unittest.TestCase):
    def test_optional_tls_dyn_has_pinned_default_filename(self):
        script = (ROOT / "scripts/build-nginx.sh").read_text()
        self.assertIn('TLS_DYN_PATCH="${TLS_DYN_PATCH:-nginx__dynamic_tls_records_1.31.11+.patch}"', script)



class NativePatchBoundaryTests(NativePatchTest):
    def test_inaccurate_hunk_counts_apply_without_changing_the_original_patch(self):
        plain = subprocess.run(
            ["git", "-C", str(self.nginx), "apply", "--check", str(self.patch)],
            capture_output=True, text=True, timeout=15, check=False,
        )
        self.assertNotEqual(plain.returncode, 0, "Fixture must expose the upstream parse defect")
        self.assert_success(self.apply_patch())
        self.assertEqual(self.source.read_bytes(), self.EXPECTED)
        self.assertEqual(self.patch.read_bytes(), self.PATCH)
        self.assertEqual(self.patch_report.read_text().splitlines(), [
            "applied\t" + hashlib.sha256(self.PATCH).hexdigest() + "  " + str(self.patch)
        ])

    def test_second_application_reports_already_in_source(self):
        self.assert_success(self.apply_patch())
        self.assert_success(self.apply_patch())
        self.assertEqual(self.source.read_bytes(), self.EXPECTED)
        self.assertEqual(
            [row.split("\t", 1)[0] for row in self.patch_report.read_text().splitlines()],
            ["applied", "already-in-source"],
        )

    def test_missing_final_lf_is_normalized_and_both_hashes_are_recorded(self):
        original = self.PATCH.rstrip(b"\n")
        self.patch.write_bytes(original)
        recount_only = subprocess.run(
            ["git", "-C", str(self.nginx), "apply", "--recount", "--check", str(self.patch)],
            capture_output=True, text=True, timeout=15, check=False,
        )
        self.assertNotEqual(recount_only.returncode, 0, "Fixture must require the final LF")
        self.assert_success(self.apply_patch())
        self.assertEqual(self.source.read_bytes(), self.EXPECTED)
        self.assertEqual(self.patch.read_bytes(), original)
        normalized = self.reports / "normalized-patches" / self.patch.name
        self.assertEqual(normalized.read_bytes(), original + b"\n")
        self.assertEqual(self.patch_report.read_text().splitlines(), [
            "applied\t" + hashlib.sha256(original).hexdigest() + "  " + str(self.patch),
            "prepared-copy\t" + hashlib.sha256(original + b"\n").hexdigest()
            + "  " + str(normalized),
        ])
        self.assert_success(self.apply_patch())
        self.assertEqual(self.source.read_bytes(), self.EXPECTED)
        self.assertTrue(self.patch_report.read_text().splitlines()[2].startswith("already-in-source\t"))

    def test_wrong_context_is_fatal_without_changing_the_source(self):
        changed_source = self.SOURCE.replace(b"exit(0)", b"exit(1)")
        self.source.write_bytes(changed_source)
        result = self.apply_patch()
        self.assert_rejected(result)
        self.assertIn("Patch does not apply to this exact NGINX revision", result.stderr)
        self.assertEqual(self.source.read_bytes(), changed_source)
        self.assertEqual(self.patch.read_bytes(), self.PATCH)
        self.assertFalse((self.reports / "applied-patches.txt").exists())


class NativePatchOverrideBoundaryTests(NativePatchTest):
    def setUp(self):
        super().setUp()
        # Upstream context drift is represented by exit(1) instead of exit(0).
        # The replacement changes only context; its added code stays identical.
        self.source.write_bytes(self.SOURCE.replace(b"exit(0)", b"exit(1)"))
        self.replacement = self.repo_root / "patches" / "nginx" / "1.31.8" / self.patch.name
        self.replacement.parent.mkdir(parents=True)
        self.replacement.write_bytes(self.PATCH.replace(b"         exit(0);", b"         exit(1);"))
        self.manifest = self.repo_root / "deps" / "nginx-patch-overrides.json"
        self.entry = {
            "upstream_sha256": hashlib.sha256(self.PATCH).hexdigest(),
            "replacement": str(self.replacement.relative_to(self.repo_root)),
            "replacement_sha256": hashlib.sha256(self.replacement.read_bytes()).hexdigest(),
        }
        self.write_manifest()

    def write_manifest(self):
        self.manifest.write_text(json.dumps({
            "nginx_commit": self.NGINX_PIN,
            "openresty_commit": self.OPENRESTY_PIN,
            "patches": {self.patch.name: self.entry},
        }))

    def assert_override_rejected(self, message):
        source_before = self.source.read_bytes()
        # Git remains completely blocked: a bad binding must fail before even
        # a Git applicability check, and before writing any prepared patch.
        result = self.apply_patch(allow_git=False)
        self.assert_rejected(result)
        self.assertIn(message, result.stderr)
        self.assertEqual(self.source.read_bytes(), source_before)
        self.assertEqual(self.patch.read_bytes(), self.PATCH)
        self.assertFalse((self.reports / "normalized-patches").exists())
        self.assertFalse((self.reports / "applied-patches.txt").exists())

    def test_exactly_bound_context_override_applies_and_preserves_original(self):
        original_check = subprocess.run(
            ["git", "-C", str(self.nginx), "apply", "--recount", "--check", str(self.patch)],
            capture_output=True, text=True, timeout=15, check=False,
        )
        self.assertNotEqual(original_check.returncode, 0, "Original context must no longer match")
        self.assert_success(self.apply_patch())
        self.assertEqual(self.source.read_bytes(), self.EXPECTED.replace(b"exit(0)", b"exit(1)"))
        self.assertEqual(self.patch.read_bytes(), self.PATCH)
        prepared = self.reports / "normalized-patches" / self.patch.name
        self.assertEqual(prepared.read_bytes(), self.replacement.read_bytes())
        self.assertEqual(self.patch_report.read_text().splitlines(), [
            "applied\t" + self.entry["upstream_sha256"] + "  " + str(self.patch),
            "prepared-copy\t" + self.entry["replacement_sha256"] + "  " + str(prepared),
        ])

    def test_changed_nginx_or_openresty_pin_rejects_override_before_application(self):
        for name in ("nginx", "openresty"):
            with self.subTest(changed_pin=name):
                self.write_pins(**{name: "3" * 40})
                self.assert_override_rejected("Patch override needs review for changed dependency pins")

    def test_wrong_upstream_digest_rejects_override_before_application(self):
        self.entry["upstream_sha256"] = "0" * 64
        self.write_manifest()
        self.assert_override_rejected("Patch override upstream digest mismatch")

    def test_wrong_replacement_digest_rejects_override_before_application(self):
        self.entry["replacement_sha256"] = "0" * 64
        self.write_manifest()
        self.assert_override_rejected("Patch override replacement digest mismatch")

    def test_repository_escape_rejects_override_before_application(self):
        outside = self.work / "outside"
        outside.mkdir()
        outside_patch = outside / self.patch.name
        outside_patch.write_bytes(self.replacement.read_bytes())
        escape_link = self.repo_root / "patches" / "nginx" / "escape"
        escape_link.symlink_to(outside, target_is_directory=True)
        cases = (
            ("patches/nginx/../../../outside/" + self.patch.name,
             "Patch override must name a repository-local NGINX patch"),
            (str(outside_patch), "Patch override must name a repository-local NGINX patch"),
            ("patches/nginx/escape/" + self.patch.name, "Patch override escapes its repository"),
        )
        for replacement, message in cases:
            with self.subTest(replacement=replacement):
                self.entry["replacement"] = replacement
                self.write_manifest()
                self.assert_override_rejected(message)
        self.assertEqual(outside_patch.read_bytes(), self.replacement.read_bytes())


@unittest.skipUnless(shutil.which("gcc") and shutil.which("make"), "gcc/make required")
class ModSecurityPrivateCurlLinkTests(NativeShellTest):
    def test_auxiliary_executable_links_and_loads_private_curl_from_global_flags(self):
        source = self.work / "uncreated-work/deps-src/ModSecurity"
        source.mkdir(parents=True)
        (self.work / "uncreated-ci").mkdir()
        curl = self.work / "uncreated-prefix/curl"
        (curl / "lib/pkgconfig").mkdir(parents=True)
        (curl / "lib/pkgconfig/libcurl.pc").write_text("fixture metadata\n")
        fixture = self.work / "private-curl.c"
        fixture.write_text("int private_curl_fixture(void) { return 42; }\n")
        subprocess.run(
            ["gcc", "-shared", "-fPIC", str(fixture), "-o", str(curl / "lib/libcurl.so")],
            check=True, capture_output=True, text=True,
        )
        (source / "probe.c").write_text(
            "int private_curl_fixture(void);\n"
            "int main(void) { return private_curl_fixture() != 42; }\n"
        )
        (source / "build.sh").write_text("#!/bin/sh\nexit 0\n")
        configure = source / "configure"
        configure.write_text(
            '#!/bin/sh\nprintf "LDFLAGS = %s\\n" "$LDFLAGS" > configured.mk\n'
        )
        configure.chmod(0o755)
        # Reproduce upstream auxiliary targets: -lcurl is present, but only
        # the global LDFLAGS are propagated, not pkg-config's CURL_LDFLAGS.
        (source / "Makefile").write_text(
            "-include configured.mk\n.PHONY: all install distclean\n"
            "all:\n\tgcc probe.c $(LDFLAGS) -lcurl -o curl-probe\n"
            "install: all\n\t./curl-probe\n"
            "distclean:\n\trm -f configured.mk curl-probe\n"
        )
        result = self.run_shell(
            r'''
unset -f make mkdir
setup_defaults
LIB_CC_FLAGS='-O2 -fPIC'
HARDEN_LD_FLAGS='-Wl,-z,relro,-z,now'
pkg-config() {
    [[ "$*" == '--variable=prefix libcurl' ]] || return 98
    printf '%s\n' "$CURL_PREFIX"
}
install_stage() { :; }
step_modsecurity
''', overrides={"CC": "gcc", "CXX": "g++", "JOBS": "1"},
        )
        self.assert_success(result)
        self.assertTrue((source / "curl-probe").is_file())
        # Successful execution also proves RUNPATH locates the private DSO.
        subprocess.run([str(source / "curl-probe")], check=True, capture_output=True)


@unittest.skipUnless(shutil.which("git") and shutil.which("gcc") and shutil.which("true"),
                     "git/gcc and an existing ELF executable required")
class NativeArtifactFixtureTests(NativeShellTest):
    def setUp(self):
        super().setUp()
        self.workdir = self.work / "uncreated-work"
        self.repo = (
            self.workdir / "deps-src" / "openssl" / "cloudflare-quiche"
            / "quiche" / "deps" / "boringssl"
        )
        self.fixture = self.repo / "src" / "util" / "ar" / "testdata" / "linux" / "foo.c.o"
        self.fixture.parent.mkdir(parents=True)
        (self.work / "uncreated-ci").mkdir()
        # A real, existing ELF input exercises the artifact boundary without
        # compiling a dependency or executing the fixture itself.
        self.original = Path(shutil.which("true")).read_bytes()
        if not self.original.startswith(b"\x7fELF"):
            self.skipTest("The local true executable is not ELF")
        self.fixture.write_bytes(self.original)
        self.git("init", "--quiet", "--template=", ".")
        self.git("add", "--", str(self.fixture.relative_to(self.repo)))
        self.git(
            "-c", "user.name=Native Build Test", "-c", "user.email=native-test@example.invalid",
            "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null",
            "commit", "--quiet", "-m", "Track an upstream binary test fixture",
        )

    def git(self, *arguments):
        return subprocess.run(
            ["git", "-C", str(self.repo), *arguments],
            check=True, capture_output=True, text=True, timeout=15,
        )

    def check_profile(self):
        return self.run_shell(
            "setup_defaults\n"
            "HARDEN_CC_FLAGS='-O2 -fstack-protector-strong'\n"
            "HARDEN_LD_FLAGS='-Wl,-z,relro,-z,now,-z,noexecstack'\n"
            "check_build_profile\n",
            overrides={"CC": "gcc", "CXX": "gcc", "JOBS": "1"},
        )

    def test_first_profile_accepts_elf_fixture_identical_to_head(self):
        self.assert_success(self.check_profile())
        self.assertEqual(self.fixture.read_bytes(), self.original)
        self.assertTrue((self.workdir / "build-profile.sha256").exists())

    def test_first_profile_rejects_modified_tracked_elf_fixture(self):
        changed = self.original + b"modified after checkout\n"
        self.fixture.write_bytes(changed)
        result = self.check_profile()
        self.assert_rejected(result)
        self.assertIn("Unstamped native artifacts exist", result.stderr)
        self.assertEqual(self.fixture.read_bytes(), changed)
        self.assertFalse((self.workdir / "build-profile.sha256").exists())

    def test_staging_modified_elf_fixture_does_not_make_it_trusted(self):
        changed = self.original + b"modified and staged after checkout\n"
        self.fixture.write_bytes(changed)
        self.git("add", "--", str(self.fixture.relative_to(self.repo)))
        result = self.check_profile()
        self.assert_rejected(result)
        self.assertIn("Unstamped native artifacts exist", result.stderr)
        self.assertEqual(self.fixture.read_bytes(), changed)
        self.assertFalse((self.workdir / "build-profile.sha256").exists())


@unittest.skipUnless(shutil.which("make"), "make required")
class NativeInstallRustTests(NativeShellTest):
    TOOLCHAIN = "1.99.0"

    def setUp(self):
        super().setUp()
        self.nginx = self.work / "uncreated-work" / "nginx"
        self.nginx.mkdir(parents=True)
        self.reports = self.work / "uncreated-ci"
        self.reports.mkdir()
        self.prefix = self.work / "uncreated-prefix"
        self.tools = self.work / "path-tools"
        self.tools.mkdir()
        self.selected = self.work / "selected-toolchain"
        self.selected.mkdir()
        self.rustc = self.selected / "rustc"
        self.cargo = self.selected / "cargo"
        self.write_executable(self.rustc,
                              '#!/bin/sh\n[ "$1" = --version ] || exit 98\n'
                              'printf "rustc selected-fixture 1.99.0\\n"\n')
        self.write_executable(self.tools / "rustc",
                              '#!/bin/sh\nprintf "unexpected PATH compiler\\n" '
                              '> "$NATIVE_TEST_REPORTS/path-compiler-used"\nexit 96\n')
        self.write_executable(self.tools / "rustup", r'''#!/bin/sh
case "$*" in
    'run 1.99.0 rustc --version') exec "$NATIVE_TEST_TOOLCHAIN/rustc" --version ;;
    'which --toolchain 1.99.0 cargo') printf '%s/cargo\n' "$NATIVE_TEST_TOOLCHAIN" ;;
    'which --toolchain 1.99.0 rustc') printf '%s/rustc\n' "$NATIVE_TEST_TOOLCHAIN" ;;
    *) printf 'Unexpected fixture rustup command\n' >&2; exit 98 ;;
esac
''')
        self.write_executable(self.cargo, r'''#!/usr/bin/env python3
import json
import os
from pathlib import Path
import subprocess
import sys

if sys.argv[1:] == ["--version"]:
    print("cargo selected-fixture 1.99.0")
    raise SystemExit(0)
if sys.argv[1:] != ["build", "--locked"]:
    raise SystemExit("Unexpected fixture cargo command")
reports = Path(os.environ["NATIVE_TEST_REPORTS"])
environment = {name: os.environ.get(name) for name in (
    "RUSTC", "RUSTUP_TOOLCHAIN", "OPENSSL_DIR", "RUSTFLAGS", "NGX_RUSTC_OPT",
)}
(reports / "install-cargo-environment.json").write_text(json.dumps(environment))
# Reproduce Cargo's compiler selection: a missing RUSTC falls back to PATH.
compiler = os.environ.get("RUSTC") or "rustc"
result = subprocess.run([compiler, "--version"], check=True, capture_output=True, text=True)
(reports / "install-compiler.txt").write_text(result.stdout)
''')
        # A generated NGINX Makefile already contains Cargo's selected path.
        # Its install target may still run the Rust dependency in a new process.
        (self.nginx / "Makefile").write_text(
            ".PHONY: install acme\n"
            "install: acme\n"
            '\tmkdir -p "$(DESTDIR)$(PREFIX)/sbin"\n'
            '\tprintf "fixture nginx\\n" > "$(DESTDIR)$(PREFIX)/sbin/nginx"\n'
            "acme:\n"
            f'\tprintf "make dependency started\\n" > "{self.reports}/make-started"\n'
            f'\t"{self.cargo}" build --locked\n'
        )

    def write_executable(self, path, content):
        path.write_text(content)
        path.chmod(0o755)

    def install(self):
        return self.run_shell(
            r'''
unset -f make mkdir rustup
unset RUSTC NGX_CARGO RUSTUP_TOOLCHAIN
setup_defaults
LIB_CC_FLAGS='-O2 -fPIC -fstack-protector-strong'
HARDEN_LD_FLAGS='-Wl,-z,relro,-z,now,-z,noexecstack'
# The real Make/Cargo dependency chain runs. Replace only deployment with
# a copy into the temporary test prefix; no ownership changes or sudo run.
install_stage() {
    [[ "$1/" == "$WORKDIR/stage/"* && "$PREFIX" == "$NATIVE_TEST_TARGET" ]] || return 98
    mkdir -p "$PREFIX/sbin"
    cp "$1$PREFIX/sbin/nginx" "$PREFIX/sbin/nginx"
}
as_root() {
    [[ "${1-}" == install && "${2-}" == -d ]] || return 98
    printf '%s\n' "$*" >> "$CI_DIR/deployment-directory-requests"
}
step_install
''',
            overrides={
                "PATH": str(self.tools) + os.pathsep + os.environ.get("PATH", ""),
                "NATIVE_TEST_REPORTS": str(self.reports),
                "NATIVE_TEST_TOOLCHAIN": str(self.selected),
                "NATIVE_TEST_TARGET": str(self.prefix),
                "RUST_TOOLCHAIN": self.TOOLCHAIN,
                "ENABLE_ACME": "1", "JOBS": "1",
                "OPENSSL_PREFIX": str(self.prefix / "openssl"),
            },
        )

    def test_install_make_dependency_uses_selected_rust_compiler_and_build_environment(self):
        self.assert_success(self.install())
        environment = json.loads((self.reports / "install-cargo-environment.json").read_text())
        self.assertEqual(environment["RUSTC"], str(self.rustc))
        self.assertEqual(environment["RUSTUP_TOOLCHAIN"], self.TOOLCHAIN)
        self.assertEqual(environment["OPENSSL_DIR"], str(self.prefix / "openssl"))
        self.assertEqual(environment["NGX_RUSTC_OPT"], "--locked")
        self.assertIn("relocation-model=pic", environment["RUSTFLAGS"])
        self.assertEqual((self.reports / "install-compiler.txt").read_text(),
                         "rustc selected-fixture 1.99.0\n")
        self.assertFalse((self.reports / "path-compiler-used").exists())
        self.assertEqual((self.prefix / "sbin/nginx").read_text(), "fixture nginx\n")

    def test_missing_or_failed_selected_compiler_stops_install_before_make_and_deployment(self):
        for failure in ("missing", "failed"):
            with self.subTest(compiler=failure):
                if failure == "missing":
                    self.rustc.unlink()
                else:
                    self.write_executable(self.rustc, "#!/bin/sh\nexit 42\n")
                result = self.install()
                self.assert_rejected(result)
                self.assertIn("Requested Rust toolchain is not installed", result.stderr)
                self.assertFalse((self.reports / "make-started").exists())
                self.assertFalse((self.reports / "install-cargo-environment.json").exists())
                self.assertFalse((self.reports / "path-compiler-used").exists())
                self.assertFalse((self.reports / "deployment-directory-requests").exists())
                self.assertFalse(self.prefix.exists())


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
        for name in ("lua-resty-core", "lua-resty-lrucache", "lua-resty-string", "lua-resty-openssl"):
            (libdir / name / "lib").mkdir(parents=True)
        openssl_lua = libdir / "lua-resty-openssl" / "lib" / "resty"
        openssl_lua.mkdir()
        (openssl_lua / "openssl.lua").write_text("return {}\n")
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
    cp "$1$PREFIX/lualib/resty/openssl.lua" "$CI_DIR/profile-$PROFILE_ID-openssl.lua"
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
        self.assertEqual((reports / "profile-1-openssl.lua").read_text(), "return {}\n")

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
