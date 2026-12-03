"""Check the verifier against real ELF artifacts with independent linker controls."""

import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
VERIFY = ROOT / "scripts" / "verify-nginx-build.sh"
FIPS_HELPER = ROOT / "scripts" / "verify-nginx-fips.c"
RUNTIME_TEST = ROOT / "scripts" / "test-nginx-runtime.sh"
PROXY_TEST = ROOT / "scripts" / "test-nginx-proxy-protocol.py"
SOURCE = """#include <stdio.h>
int emit(const char *s) {
    char buffer[64];
    snprintf(buffer, sizeof(buffer), "%s", s);
    return puts(buffer);
}
int main(int argc, char **argv) {
    return emit(argc > 1 ? argv[1] : "fixture") < 0;
}
"""


@unittest.skipUnless(shutil.which("gcc") and shutil.which("readelf"), "gcc/readelf required")
class ArtifactVerificationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="nginx-elf-test-")
        self.addCleanup(self.temporary.cleanup)
        self.work = Path(self.temporary.name)
        self.source = self.work / "fixture.c"
        self.source.write_text(SOURCE)

    def build(self, name, *extra, shared=False):
        output = self.work / name
        command = ["gcc", "-O2", "-fstack-protector-strong", "-D_FORTIFY_SOURCE=3"]
        command += ["-fPIC", "-shared"] if shared else ["-fPIE", "-pie"]
        command += ["-Wl,-z,relro,-z,now,-z,noexecstack", *extra, str(self.source), "-o", str(output)]
        subprocess.run(command, check=True, capture_output=True, text=True)
        return output

    def verify(self, *artifacts):
        environment = os.environ.copy()
        environment["VERIFY_REPORT_DIR"] = str(self.work / "report")
        return subprocess.run(
            ["bash", str(VERIFY), "--elf-only", *map(str, artifacts)],
            env=environment, text=True, capture_output=True, check=False,
        )

    def test_hardened_executable_and_dso_pass_without_requiring_dso_pie(self):
        executable = self.build("hardened")
        library = self.build("hardened.so", shared=True)
        result = self.verify(executable, library)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = (self.work / "report" / "elf.tsv").read_text()
        self.assertIn("shared\tnot-applicable\tyes\tyes\tyes", report)

    def test_non_pie_executable_fails(self):
        result = self.verify(self.build("non-pie", "-fno-PIE", "-no-pie"))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("PIE executable required", result.stderr)

    def test_missing_relro_fails(self):
        result = self.verify(self.build("no-relro", "-Wl,-z,norelro"))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("RELRO segment missing", result.stderr)

    def test_lazy_binding_fails_full_relro_gate(self):
        result = self.verify(self.build("lazy", "-Wl,-z,lazy"))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("NOW binding missing", result.stderr)

    def test_executable_stack_fails(self):
        result = self.verify(self.build("executable-stack", "-Wl,-z,execstack"))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("NX stack not established", result.stderr)

    def test_missing_artifact_fails(self):
        result = self.verify(self.work / "does-not-exist")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ELF artifact missing", result.stderr)

    def test_non_fips_defaults_fail_the_actual_crypto_helper(self):
        executable = self.work / "fips-check"
        compile_result = subprocess.run(
            ["gcc", "-O2", "-Wall", "-Wextra", "-Werror", str(FIPS_HELPER), "-lcrypto", "-o", str(executable)],
            text=True, capture_output=True, check=False,
        )
        if compile_result.returncode:
            self.skipTest("System OpenSSL 3+ development headers/library unavailable")
        environment = os.environ.copy()
        # This deliberately disables config loading so it cannot accidentally
        # pass merely because the test host has FIPS configured globally.
        environment["OPENSSL_CONF"] = os.devnull
        environment.pop("OPENSSL_MODULES", None)
        environment.pop("OPENSSL_CONF_INCLUDE", None)
        result = subprocess.run([str(executable)], env=environment, text=True, capture_output=True, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("default properties do not require fips=yes", result.stderr)


@unittest.skipUnless(shutil.which("gcc") and shutil.which("ldd") and shutil.which("readelf"),
                     "gcc/ldd/readelf required")
class CryptoDependencyTests(unittest.TestCase):
    """Use actual SONAMEs and loader resolution, including a transitive DSO."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="nginx-crypto-deps-")
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name)
        self.private = self.work / "private"
        self.foreign = self.work / "foreign"
        self.private.mkdir()
        self.foreign.mkdir()
        self.build_library(self.private / "libcrypto.so.4", "libcrypto.so.4",
                           "int private_crypto(void) { return 1; }")
        (self.private / "libcrypto.so").symlink_to("libcrypto.so.4")

    def build_library(self, output, soname, source, *link):
        source_file = output.with_suffix(".c")
        source_file.write_text(source)
        subprocess.run(
            ["gcc", "-shared", "-fPIC", f"-Wl,-soname,{soname}", str(source_file),
             "-o", str(output), *link], check=True, capture_output=True, text=True,
        )
        return output

    def verify(self, artifact):
        environment = os.environ.copy()
        environment.update({
            "OPENSSL_LIBDIR": str(self.private),
            "VERIFY_REPORT_DIR": str(self.work / "report"),
        })
        return subprocess.run(
            ["bash", str(VERIFY), "--dependencies-only", str(artifact)],
            env=environment, text=True, capture_output=True, check=False,
        )

    def test_private_transitive_crypto_passes(self):
        module = self.build_library(
            self.work / "module.so", "module.so",
            "int private_crypto(void); int use_crypto(void) { return private_crypto(); }",
            f"-L{self.private}", "-lcrypto", f"-Wl,-rpath,{self.private}",
        )
        result = self.verify(module)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("uses private transitive dependency libcrypto.so.4", result.stdout)

    def foreign_module(self, major):
        name = f"libcrypto.so.{major}"
        self.build_library(self.foreign / name, name, "int foreign_crypto(void) { return 2; }")
        return self.build_library(
            self.foreign / "bridge.so", "bridge.so",
            "int foreign_crypto(void); int bridge(void) { return foreign_crypto(); }",
            f"-L{self.foreign}", f"-l:{name}", f"-Wl,-rpath,{self.foreign}",
        )

    def test_distro_only_crypto_chain_fails_without_private_major_present(self):
        result = self.verify(self.foreign_module(3))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("foreign OpenSSL dependency libcrypto.so.3", result.stderr)

    def test_same_major_outside_private_prefix_fails(self):
        result = self.verify(self.foreign_module(4))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("foreign OpenSSL dependency libcrypto.so.4", result.stderr)

    def test_mixed_majors_through_indirect_dependency_fail(self):
        self.foreign_module(3)
        module = self.build_library(
            self.work / "module.so", "module.so",
            "int private_crypto(void); int bridge(void); "
            "int use_crypto(void) { return private_crypto() + bridge(); }",
            f"-L{self.private}", "-lcrypto", f"-L{self.foreign}", "-l:bridge.so",
            f"-Wl,-rpath,{self.private}:{self.foreign}",
        )
        result = self.verify(module)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("foreign OpenSSL dependency libcrypto.so.3", result.stderr)
        log = (self.work / "report/dependencies.log").read_text()
        self.assertIn("libcrypto.so.4", log)
        self.assertIn("libcrypto.so.3", log)


class SelectedComponentTests(unittest.TestCase):
    """Test selection/configuration and logging; real ELF gates are covered above."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="nginx-verifier-selection-")
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name)
        self.prefix = self.work / "nginx"
        self.report = self.work / "report"
        self.commands = self.work / "commands"
        self.commands.mkdir()
        self.write("openssl/lib/libssl.so", "fixture library\n")
        self.write("openssl/lib/libcrypto.so", "fixture library\n")
        self.write("openssl/bin/openssl", """#!/bin/bash
while (($#)); do
    if [[ "$1" == -out ]]; then shift; : > "$1"; exit 0; fi
    shift
done
exit 1
""", executable=True)
        self.write("sbin/nginx", """#!/bin/bash
while (($#)); do
    if [[ "$1" == -c ]]; then shift; cp "$1" "$VERIFY_REPORT_DIR/captured-nginx.conf"; exit 0; fi
    shift
done
exit 1
""", executable=True)
        # These stubs isolate component selection from ELF/crypto validation;
        # they are never used by the genuine compiler/linker tests above.
        readelf = self.commands / "readelf"
        readelf.write_text("""#!/bin/bash
case "$1" in
    -hW) printf '  Type: DYN (fixture)\\n' ;;
    -lW) printf '  GNU_RELRO 0 0 0 0 0 R 0\\n  GNU_STACK 0 0 0 0 0 RW 0\\n' ;;
    -sW) : ;;
    -dW)
        printf ' (FLAGS_1) Flags: NOW PIE\\n (NEEDED) [libssl.so.4]\\n (NEEDED) [libcrypto.so.4]\\n'
        case "${@: -1}" in
            */libssl.so) printf ' (SONAME) [libssl.so.4]\\n' ;;
            */libcrypto.so) printf ' (SONAME) [libcrypto.so.4]\\n' ;;
            */libcurl.so) printf ' (SONAME) [libcurl.so.4]\\n' ;;
            */libmodsecurity.so) printf ' (NEEDED) [libcurl.so.4]\\n' ;;
        esac
        ;;
    *) exit 1 ;;
esac
""")
        readelf.chmod(0o755)
        ldd = self.commands / "ldd"
        ldd.write_text("""#!/bin/bash
printf 'libssl.so.4 => %s/libssl.so (0x0)\\n' "$OPENSSL_LIBDIR"
printf 'libcrypto.so.4 => %s/libcrypto.so (0x0)\\n' "$OPENSSL_LIBDIR"
case "${@: -1}" in
    */libmodsecurity.so) printf 'libcurl.so.4 => %s/curl/lib/libcurl.so (0x0)\\n' "$PREFIX" ;;
esac
""")
        ldd.chmod(0o755)

    def write(self, path, content="fixture\n", executable=False):
        target = self.prefix / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
        if executable:
            target.chmod(0o755)
        return target

    def install_lua(self):
        self.write("luajit/bin/luajit", "#!/bin/bash\nexit 0\n", executable=True)
        self.write("luajit/lib/libluajit-5.1.so")
        self.write("lualib/cjson.so")
        for name in ("core", "lrucache", "string"):
            self.write(f"lualib/resty/{name}.lua")

    def install_appsec(self):
        self.write("modules/libngx_module.so")
        for name in ("shmem_ipc_2", "osrc_compression_utils", "osrc_nginx_attachment_util"):
            self.write(f"openappsec/lib/lib{name}.so")

    def install_modsecurity(self):
        self.write("modsecurity/lib/libmodsecurity.so")
        self.write("curl/lib/libcurl.so")
        self.write("curl/bin/curl", "#!/bin/bash\nexit 0\n", executable=True)

    def install_bootstrap_logging_nginx(self, rejected_config="nginx.conf"):
        # A directory is an invalid log file even when tests run as root. The
        # fixture exercises real file I/O before reading the NGINX config, as
        # ngx_log_init does, and keeps a distinct config error observable.
        default_log = self.work / "installation-error.log"
        default_log.mkdir()
        return self.write("sbin/nginx", f"""#!/usr/bin/env python3
from pathlib import Path
import sys

args = sys.argv[1:]
config = Path(args[args.index('-c') + 1])
destination = args[args.index('-e') + 1] if '-e' in args else {str(default_log)!r}
output = sys.stderr
if destination != 'stderr':
    try:
        output = open(destination, 'a')
    except OSError as error:
        print(f'nginx: [alert] could not open error log file: {{error}}', file=sys.stderr)
print(f'startup diagnostic before reading {{config.name}}', file=output, flush=True)
config.read_text()
if config.name == {rejected_config!r}:
    print(f'nginx: [emerg] fixture configuration error in {{config.name}}', file=sys.stderr)
    sys.exit(1)
""", executable=True)

    def verify(self, **settings):
        environment = os.environ.copy()
        environment.update({
            "PATH": str(self.commands) + os.pathsep + environment["PATH"],
            "PREFIX": str(self.prefix),
            "NGINX_BIN": str(self.prefix / "sbin/nginx"),
            "OPENSSL_PREFIX": str(self.prefix / "openssl"),
            "OPENSSL_LIBDIR": str(self.prefix / "openssl/lib"),
            "LUAJIT_PREFIX": str(self.prefix / "luajit"),
            "MODSECURITY_PREFIX": str(self.prefix / "modsecurity"),
            "OPENAPPSEC_PREFIX": str(self.prefix / "openappsec"),
            "VERIFY_REPORT_DIR": str(self.report),
            "ENABLE_FIPS": "0", "ENABLE_HTTP_LUA": "0",
            "ENABLE_MODSECURITY": "0", "ENABLE_OPENAPPSEC": "0",
            **settings,
        })
        return subprocess.run(
            ["bash", str(VERIFY)], env=environment, text=True,
            capture_output=True, check=False, timeout=20,
        )

    def test_disabled_components_are_not_required_or_loaded(self):
        stale = self.write("luajit/lib/stale-disabled-component.so")
        result = self.verify()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        config = (self.report / "captured-nginx.conf").read_text()
        self.assertNotIn("lua_package_", config)
        self.assertNotIn("load_module", config)
        self.assertNotIn(str(stale), (self.report / "elf.tsv").read_text())

    def test_enabled_lua_requires_its_runtime_and_helpers(self):
        result = self.verify(ENABLE_HTTP_LUA="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("libluajit-5.1.so", result.stderr)
        self.assertIn("cjson.so", result.stderr)
        self.assertIn("Required Lua helper missing", result.stderr)

    def test_enabled_components_are_checked_and_appsec_is_loaded(self):
        self.install_lua()
        self.install_appsec()
        self.install_modsecurity()
        result = self.verify(ENABLE_HTTP_LUA="1", ENABLE_MODSECURITY="1", ENABLE_OPENAPPSEC="1")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        config = (self.report / "captured-nginx.conf").read_text()
        self.assertIn(f'load_module "{self.prefix}/modules/libngx_module.so";', config)
        self.assertIn("lua_package_path", config)
        self.assertIn("lua_package_cpath", config)
        elf_report = (self.report / "elf.tsv").read_text()
        self.assertIn("libmodsecurity.so", elf_report)
        self.assertIn("curl/lib/libcurl.so", elf_report)
        self.assertIn("libosrc_nginx_attachment_util.so", elf_report)

    def test_modsecurity_cannot_fall_back_to_system_curl(self):
        self.install_modsecurity()
        foreign = self.write("foreign/libcurl.so")
        ldd = self.commands / "ldd"
        ldd.write_text(ldd.read_text().replace(
            '%s/curl/lib/libcurl.so (0x0)', str(foreign) + ' (0x0)'))
        result = self.verify(ENABLE_MODSECURITY="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("resolves libcurl outside the private prefix", result.stderr)

    def test_modsecurity_requires_private_curl(self):
        self.write("modsecurity/lib/libmodsecurity.so")
        result = self.verify(ENABLE_MODSECURITY="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("curl/lib/libcurl.so", result.stderr)

    def test_appsec_cannot_pass_with_a_missing_required_helper(self):
        self.install_appsec()
        missing = self.prefix / "openappsec/lib/libshmem_ipc_2.so"
        missing.unlink()
        result = self.verify(ENABLE_OPENAPPSEC="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(f"ELF artifact missing: {missing}", result.stderr)

    def assert_bootstrap_diagnostics(self, log, config="nginx.conf"):
        self.assertIn(f"startup diagnostic before reading {config}", log)
        self.assertIn(f"fixture configuration error in {config}", log)
        self.assertNotIn("could not open error log file", log)

    def test_verifier_keeps_config_error_without_opening_installation_log(self):
        self.install_bootstrap_logging_nginx()
        result = self.verify()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("NGINX TLS configuration test failed", result.stderr)
        self.assert_bootstrap_diagnostics((self.report / "nginx-tls-config.log").read_text())

    def test_runtime_checks_keep_errors_without_opening_installation_log(self):
        binary = self.install_bootstrap_logging_nginx(rejected_config="attachment.conf")
        environment = os.environ.copy()
        for variable in ("OPENSSL_CONF", "OPENSSL_MODULES", "LD_LIBRARY_PATH"):
            environment.pop(variable, None)
        environment.update({
            "PREFIX": str(self.prefix), "NGINX_BIN": str(binary),
            "OPENSSL_PREFIX": str(self.prefix / "openssl"),
            "CI_DIR": str(self.report), "ENABLE_HTTP_LUA": "0",
            "ENABLE_OPENAPPSEC": "1", "ENABLE_MODSECURITY": "0",
        })
        result = subprocess.run(
            ["bash", str(RUNTIME_TEST)], env=environment,
            text=True, capture_output=True, check=False, timeout=20,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("startup diagnostic before reading nginx.conf", result.stderr)
        self.assert_bootstrap_diagnostics(result.stderr, config="attachment.conf")

    def test_proxy_check_keeps_config_error_without_opening_installation_log(self):
        binary = self.install_bootstrap_logging_nginx()
        spec = importlib.util.spec_from_file_location("proxy_protocol_test", PROXY_TEST)
        proxy_test = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(proxy_test)
        runtime = self.work / "proxy-runtime"
        runtime.mkdir()
        with self.assertRaisesRegex(RuntimeError, "NGINX configuration test failed"):
            proxy_test.run_test(binary, runtime)
        self.assert_bootstrap_diagnostics((runtime / "config-test.log").read_text())


if __name__ == "__main__":
    unittest.main()
