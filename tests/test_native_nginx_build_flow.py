"""Offline regression checks for native NGINX build controls and staging."""
import hashlib
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "scripts/build-nginx.sh"


def bash(code, *args, data=None, check=True):
    return subprocess.run(
        ["bash", "-c", code, "test", str(BUILD), *map(str, args)],
        cwd=ROOT, input=data, text=True, capture_output=True, check=check,
    )


class NativeNginxBuildFlowTests(unittest.TestCase):
    def test_explicit_jobs_override_config_and_environment(self):
        with tempfile.TemporaryDirectory() as work:
            conf = Path(work) / "native.conf"
            conf.write_text("JOBS=3\n")
            for args in (("--jobs", "8"), ("--jobs=8",)):
                with self.subTest(args=args):
                    result = bash(
                        'source "$1"; shift; export JOBS=2;'
                        'unset OPENSSL_CONF OPENSSL_MODULES LD_LIBRARY_PATH;'
                        'step_deps() { printf "jobs=%s\\n" "$JOBS"; }; main "$@"',
                        "--config", conf, *args, "deps",
                    )
                    self.assertIn("jobs=8", result.stdout)

    def test_external_crypto_environment_still_rejected(self):
        result = bash(
            'source "$1"; shift; export LD_LIBRARY_PATH=/foreign;'
            'step_deps() { printf "unexpected start"; }; main "$@"',
            "--jobs", "8", "deps", check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Unset OPENSSL_CONF, OPENSSL_MODULES and LD_LIBRARY_PATH", result.stderr)
        self.assertNotIn("unexpected start", result.stdout)

    @unittest.skipUnless(hasattr(os, "sched_getaffinity"), "requires Linux CPU affinity")
    def test_cpu_limit_applies_to_build_children_only_and_preserves_jobs(self):
        probe = 'import os; print(",".join(map(str, sorted(os.sched_getaffinity(0)))))'
        with tempfile.TemporaryDirectory() as work:
            config = Path(work) / "native.conf"
            config.write_text("CPU_LIMIT=0\nJOBS=4\n")
            result = bash(
                '''
                source "$1"
                probe="$2"
                shift 2
                unset OPENSSL_CONF OPENSSL_MODULES LD_LIBRARY_PATH
                printf 'before=%s\n' "$(python3 -c "$probe")"
                step_deps() {
                  printf 'child=%s\njobs=%s\n' "$(python3 -c "$probe")" "$JOBS"
                }
                main "$@"
                printf 'after=%s\n' "$(python3 -c "$probe")"
                ''',
                probe, "--config", config, "--cpus=1", "--jobs", "3", "deps",
            )
        values = dict(
            line.split("=", 1) for line in result.stdout.splitlines()
            if line.startswith(("before=", "child=", "jobs=", "after="))
        )
        self.assertEqual(values["after"], values["before"])
        self.assertEqual(values["child"], values["before"].split(",")[0])
        self.assertEqual(values["jobs"], "3")

    @unittest.skipUnless(hasattr(os, "sched_getaffinity"), "requires Linux CPU affinity")
    def test_config_cpu_limit_sets_default_jobs(self):
        with tempfile.TemporaryDirectory() as work:
            config = Path(work) / "native.conf"
            config.write_text("CPU_LIMIT=1\n")
            result = bash(
                '''
                source "$1"
                shift
                unset JOBS OMP_NUM_THREADS OMP_THREAD_LIMIT
                unset OPENSSL_CONF OPENSSL_MODULES LD_LIBRARY_PATH
                step_deps() {
                  python3 -c 'import os; print(f"cpus={len(os.sched_getaffinity(0))}")'
                  printf 'jobs=%s\n' "$JOBS"
                }
                main "$@"
                ''',
                "--config", config, "deps",
            )
        self.assertIn("cpus=1\njobs=1\n", result.stdout)

    @unittest.skipUnless(hasattr(os, "sched_getaffinity"), "requires Linux CPU affinity")
    def test_cpu_limit_over_available_cpus_is_rejected(self):
        count = len(os.sched_getaffinity(0))
        result = bash(
            'source "$1"; shift; step_deps() { printf "unexpected start"; }; main "$@"',
            "--cpus", str(count + 1), "deps", check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(f"exceeds the {count} available logical CPUs", result.stderr)
        self.assertNotIn("unexpected start", result.stdout)

    def test_bad_cpu_limits_rejected_before_startup(self):
        for args in (
            ("--cpus",), ("--cpus=-1", "deps"), ("--cpus", "1.5", "deps"),
            ("--cpus=0", "--cpus=1", "deps"),
        ):
            with self.subTest(args=args):
                result = bash('source "$1"; shift; main "$@"', *args, check=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("--cpus", result.stderr)

    def test_bad_jobs_rejected_before_startup(self):
        for args in (
            ("--jobs",), ("--jobs=0", "deps"), ("--jobs=-1", "deps"),
            ("--jobs", "oops", "deps"), ("--jobs=2", "--jobs=3", "deps"),
        ):
            with self.subTest(args=args):
                result = bash('source "$1"; shift; main "$@"', *args, check=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("--jobs", result.stderr)

    def test_unknown_command_rejected_before_startup(self):
        with tempfile.TemporaryDirectory() as root:
            work = Path(root) / "work"
            for args in ((), ("--config", Path(root) / "missing.conf"), ("--interactive",)):
                with self.subTest(args=args):
                    result = bash(
                        '''
                        source "$1"
                        export WORKDIR="$2" CI_DIR="$2/ci"
                        shift 2
                        toolchain_prepare() { exit 97; }
                        main "$@"
                        ''',
                        work, *args, "misspelled-command", check=False,
                    )
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("Unknown command: misspelled-command", result.stderr)
                    self.assertFalse(work.exists())

    def test_numeric_prompt_retries_and_trims_spaces(self):
        code = (
            'source "$1"; JOBS=4; native_ask_positive_integer JOBS Jobs;'
            'printf "%s" "$JOBS"'
        )
        result = bash(code, data="0\nwrong\n  12 \t\n")
        self.assertEqual(result.stdout, "12")
        self.assertEqual(result.stderr.count("positive ganze Zahl"), 2)
        self.assertEqual(bash(code, data="\n").stdout, "4")

    def test_private_temp_for_build_tools_and_explicit_override(self):
        with tempfile.TemporaryDirectory() as work:
            result = bash(
                'source "$1"; WORKDIR="$2"; unset TMPDIR GOTMPDIR;'
                'setup_build_temp; printf "%s\\n" "$TMPDIR" "$GOTMPDIR"',
                work,
            )
            expected = Path(work) / "tmp"
            self.assertEqual(result.stdout.splitlines(), [str(expected)] * 2)
            self.assertEqual(stat.S_IMODE(expected.stat().st_mode), 0o700)
            result = bash(
                'source "$1"; WORKDIR="$2"; TMPDIR="$2/explicit"; GOTMPDIR="$2/go";'
                'setup_build_temp; printf "%s\\n" "$TMPDIR" "$GOTMPDIR"',
                work,
            )
            self.assertEqual(result.stdout.splitlines(), [work + "/explicit", work + "/go"])

    def test_explicit_install_mode_survives_restrictive_umask(self):
        with tempfile.TemporaryDirectory() as root:
            work = Path(root) / "work"
            prefix = Path(root) / "install"
            src = Path(str(work / "stage") + str(prefix))
            src.mkdir(parents=True)
            executable = src / "nginx"
            executable.write_text("#!/bin/sh\nexit 0\n")
            executable.chmod(0o775)
            library = src / "test.so"
            library.write_bytes(b"synthetic fixture")
            library.chmod(0o664)
            (src / "link.so").symlink_to("test.so")
            bash(
                """
                source "$1"
                WORKDIR="$2"; PREFIX="$3"
                OPENSSL_PREFIX="$PREFIX/openssl"; LUAJIT_PREFIX="$PREFIX/luajit"
                MODSECURITY_PREFIX="$PREFIX/modsecurity"; APPSEC_PREFIX="$PREFIX/openappsec"
                assert_root_owned_path() { :; }
                as_root() {
                  local -a args=()
                  while (( $# )); do
                    case "$1" in -o|-g) shift 2 ;; *) args+=("$1"); shift ;; esac
                  done
                  (umask 027; "${args[@]}")
                }
                install_stage "$WORKDIR/stage"
                """,
                work, prefix,
            )
            self.assertEqual(stat.S_IMODE((prefix / "nginx").stat().st_mode), 0o755)
            self.assertEqual(stat.S_IMODE((prefix / "test.so").stat().st_mode), 0o644)
            self.assertEqual(os.readlink(prefix / "link.so"), "test.so")

    def test_manifest_excludes_runtime_scratch_but_hashes_binaries(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            for name in ("work", "ci", "install/temp", "install/sbin"):
                (root / name).mkdir(parents=True)
            (root / "lock").write_text("fixture")
            exe = root / "install/sbin/nginx"
            exe.write_bytes(b"binary fixture")
            temp = root / "install/temp"
            (temp / "do-not-read.so").write_bytes(b"worker data")
            temp.chmod(0)
            try:
                bash(
                    '''
                    source "$1"; WORKDIR="$2/work"; CI_DIR="$2/ci"; PREFIX="$2/install"
                    DEPS_LOCK_FILE="$2/lock"; NGINX_BIN="$PREFIX/sbin/nginx"
                    CC=true; CXX=true; step_manifest
                    ''',
                    root,
                )
            finally:
                temp.chmod(0o700)
            manifest = (root / "ci/artifact-sha256.txt").read_text()
            self.assertIn(hashlib.sha256(exe.read_bytes()).hexdigest(), manifest)
            self.assertNotIn("do-not-read", manifest)

    def test_tls_fixture_uses_private_temp_and_checks_optional_directive(self):
        verifier = (ROOT / "scripts/verify-nginx-build.sh").read_text()
        body = verifier.split("\nverify_nginx_tls_config() {", 1)[1].split('\n}\n\nif [[ "$mode" == dependencies ]];', 1)[0]
        with tempfile.TemporaryDirectory() as root:
            work = Path(root)
            (work / "bin").mkdir()
            (work / "verification").mkdir()
            for exe in (work / "bin/openssl", work / "bin/nginx"):
                exe.touch(mode=0o755)
            for active in (0, 1):
                with self.subTest(active=active):
                    bash(
                        '''
                        set -eu
                        scratch="$2"; OPENSSL_PREFIX="$2"; NGINX_BIN="$2/bin/nginx"
                        VERIFY_REPORT_DIR="$2/verification"; PREFIX=/opt/nginx
                        ENABLE_TLS_DYN_SIZE="$3"; ENABLE_FIPS=0
                        ENABLE_HTTP_LUA=0; ENABLE_OPENAPPSEC=0
                        clean_crypto_env() { :; }
                        pass() { :; }; fail() { return 1; }
                        verify_nginx_tls_config() {''' + body +
                        "\n}\nverify_nginx_tls_config",
                        root, active,
                    )
                    config = (work / "nginx.conf").read_text()
                    for path in ("client_body", "proxy", "fastcgi", "uwsgi", "scgi"):
                        self.assertIn(f'{path}_temp_path "{work}/{path}";', config)
                    self.assertNotIn("/opt/nginx/temp", config)
                    self.assertEqual("ssl_dyn_rec_enable on;" in config, bool(active))


if __name__ == "__main__":
    unittest.main()
