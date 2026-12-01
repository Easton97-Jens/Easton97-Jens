import contextlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
FLAGS = ROOT / "scripts/lib/build-flags.sh"
HELPER = ROOT / "scripts/lib/build-toolchains.sh"
CONFIG = ROOT / ".deps/build-flags.conf"

# These orchestration fixtures do not build native extensions. Model their
# interfaces explicitly so they also work on setup-python hosts without _decimal
# or _dbm. The actual source-build jobs execute the unchanged probes against both
# real interpreters, and the negative fixtures below still reject missing modules.
MODULE_PROBE_FIXTURE = textwrap.dedent("""\
    import sys
    import types
    import _pydecimal
    import dbm
    import dbm.dumb

    decimal_fixture = types.ModuleType("_decimal")
    decimal_fixture.Decimal = _pydecimal.Decimal
    decimal_fixture.__libmpdec_version__ = "unit-test fixture"
    sys.modules["_decimal"] = decimal_fixture
    sys.modules["decimal"] = _pydecimal

    dbm_fixture = types.ModuleType("_dbm")
    dbm_fixture.open = dbm.dumb.open
    dbm_fixture.library = "unit-test fixture"
    sys.modules["_dbm"] = dbm_fixture
    dbm.ndbm = types.ModuleType("dbm.ndbm")
    dbm.ndbm.open = dbm.dumb.open
    sys.modules["dbm.ndbm"] = dbm.ndbm
    """)


class ToolchainConfigTests(unittest.TestCase):
    @contextlib.contextmanager
    def source_build_fixture(self, component):
        """Exercise the real orchestration with local stand-ins for upstream builds."""
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            repository = root / "repository"
            scripts = repository / "scripts"
            libraries = scripts / "lib"
            libraries.mkdir(parents=True)
            (repository / ".deps").mkdir()
            (repository / ".deps/build-flags.conf").write_text("fixture configuration\n")
            script = scripts / f"build-{component}-official.sh"
            shutil.copyfile(ROOT / "scripts" / script.name, script)
            (libraries / "build-flags.sh").write_text(textwrap.dedent("""\
                load_build_flags() {
                  GO_SOURCE_COMMIT=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
                  PYTHON_SOURCE_COMMIT=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
                  GO_BOOTSTRAP_ROOT=auto
                  BUILD_CC_OPT=
                  BUILD_LD_OPT=
                }
                """))
            (libraries / "build-toolchains.sh").write_text(textwrap.dedent("""\
                toolchain_clone_pinned() {
                  mkdir -p "$4"
                  cp -R "$FIXTURE_SOURCE/." "$4/"
                }
                """))
            source = root / "upstream-fixture"
            source.mkdir()
            commands = root / "commands"
            commands.mkdir()
            work = root / "work"
            work.mkdir()
            trace = root / "trace"
            environment = dict(os.environ, PATH=f"{commands}:{os.environ['PATH']}",
                               FIXTURE_SOURCE=str(source), FIXTURE_WORK=str(work),
                               FIXTURE_TRACE=str(trace), FIXTURE_REAL_PYTHON=sys.executable,
                               FIXTURE_SUITE_STATUS="0", FIXTURE_BLOCK_STAGE="",
                               FIXTURE_BLOCK_MODULE="")

            def executable(path, body):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("#!/usr/bin/env bash\nset -eu\n" + textwrap.dedent(body))
                path.chmod(0o755)

            for name in ("git", "gcc"):
                executable(commands / name, "exit 0\n")
            if component == "go":
                (source / "VERSION").write_text("go1.27.4\n")
                executable(source / "bin/go", """\
                    case "$1" in
                      version) echo 'go version go1.27.4 linux/amd64' ;;
                      run) echo 'official-go-build-ok' ;;
                      *) exit 99 ;;
                    esac
                    """)
                executable(source / "src/make.bash", """\
                    printf 'make gomaxprocs=%s gomemlimit=%s\\n' "${GOMAXPROCS-unset}" "${GOMEMLIMIT-unset}" >> "$FIXTURE_TRACE"
                    """)
                executable(source / "src/all.bash", """\
                    printf 'all short=%s timeout_scale=%s gomaxprocs=%s gomemlimit=%s\\n' "$GO_TEST_SHORT" "$GO_TEST_TIMEOUT_SCALE" "$GOMAXPROCS" "$GOMEMLIMIT" >> "$FIXTURE_TRACE"
                    echo 'fixture upstream Go suite'
                    exit "$FIXTURE_SUITE_STATUS"
                    """)
                bootstrap = root / "bootstrap"
                executable(bootstrap / "bin/go", "echo 'go version go1.26.0 linux/amd64'\n")
                arguments = ["--bootstrap-root", str(bootstrap)]
                executable(commands / "make", "exit 0\n")
            else:
                wrapper = root / "python-wrapper"
                environment["FIXTURE_PYTHON_WRAPPER"] = str(wrapper)
                module_runner = root / "module-probe-fixture.py"
                module_runner.write_text(MODULE_PROBE_FIXTURE + textwrap.dedent("""\
                    import builtins
                    original_import = builtins.__import__
                    def checked_import(name, *args, **kwargs):
                        if name == sys.argv[1]:
                            raise ModuleNotFoundError("fixture missing " + name)
                        return original_import(name, *args, **kwargs)
                    builtins.__import__ = checked_import
                    exec(compile(sys.stdin.read(), "module-probe", "exec"))
                    """))
                environment["FIXTURE_MODULE_RUNNER"] = str(module_runner)
                executable(wrapper, """\
                    if [[ "$1" == -I ]]; then shift; fi
                    case "$1" in
                      -)
                        stage=built
                        if [[ "$0" == */install/* ]]; then stage=installed; fi
                        echo "$stage" >> "$FIXTURE_TRACE"
                        blocked_module=
                        if [[ "$FIXTURE_BLOCK_STAGE" == "$stage" ]]; then
                          blocked_module="$FIXTURE_BLOCK_MODULE"
                        fi
                        exec "$FIXTURE_REAL_PYTHON" -I "$FIXTURE_MODULE_RUNNER" "$blocked_module" ;;
                      -m)
                        printf '%s\\n' "$*" >> "$FIXTURE_TRACE"
                        echo 'fixture upstream CPython suite'
                        echo '<testsuites/>' > "$FIXTURE_WORK/full-tests.xml"
                        exit "$FIXTURE_SUITE_STATUS" ;;
                      -c) echo 3.15 ;;
                      *) exit 99 ;;
                    esac
                    """)
                executable(source / "configure", """\
                    cp "$FIXTURE_PYTHON_WRAPPER" ./python
                    chmod +x ./python
                    """)
                executable(commands / "make", """\
                    if [[ "$1" == altinstall ]]; then
                      mkdir -p "$FIXTURE_WORK/install/bin"
                      cp "$FIXTURE_PYTHON_WRAPPER" "$FIXTURE_WORK/install/bin/python3.15"
                      chmod +x "$FIXTURE_WORK/install/bin/python3.15"
                    fi
                    """)
                arguments = ["--jobs", "2"]
            command = ["bash", str(script), "--workdir", str(work), *arguments]
            yield command, environment, work, trace

    def test_upstream_suites_are_executed_and_recorded_without_shortcuts(self):
        for component in ("go", "python"):
            with self.subTest(component=component), self.source_build_fixture(component) as fixture:
                command, environment, work, trace = fixture
                result = subprocess.run(command + ["--full-tests"], env=environment,
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                proof = json.loads((work / "build-evidence.json").read_text())
                self.assertEqual(proof["full_test"], "passed")
                self.assertIn("fixture upstream", (work / "full-tests.log").read_text())
                if component == "go":
                    self.assertEqual(trace.read_text(),
                                     "all short=false timeout_scale=2 gomaxprocs=1 gomemlimit=10GiB\n")
                    self.assertEqual(proof["build"], "src/all.bash")
                    self.assertEqual(proof["full_test_resources"], {
                        "GOMAXPROCS": 1, "GOMEMLIMIT": "10GiB",
                        "memory_limit_kind": "soft per Go process",
                    })
                else:
                    calls = trace.read_text().splitlines()
                    self.assertEqual((calls[0], calls[-1]), ("built", "installed"))
                    self.assertIn("-m test -j2 -u all --timeout=1200 --fail-env-changed", calls[1])
                    for report in ("built-modules.json", "installed-modules.json"):
                        self.assertEqual(json.loads((work / report).read_text())["decimal_backend"],
                                         "_decimal")

    def test_failed_upstream_suite_cannot_leave_success_evidence(self):
        for component in ("go", "python"):
            with self.subTest(component=component), self.source_build_fixture(component) as fixture:
                command, environment, work, _ = fixture
                (work / "build-evidence.json").write_text('{"result":"passed"}')
                environment["FIXTURE_SUITE_STATUS"] = "19"
                result = subprocess.run(command + ["--full-tests"], env=environment,
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 19, result.stdout + result.stderr)
                self.assertFalse((work / "build-evidence.json").exists())
                self.assertIn("fixture upstream", (work / "full-tests.log").read_text())

    def test_go_full_test_resource_profile_preserves_smoke_only_caller_settings(self):
        for full_tests in (False, True):
            with self.subTest(full_tests=full_tests), self.source_build_fixture("go") as fixture:
                command, environment, work, trace = fixture
                environment.update(GOMAXPROCS="7", GOMEMLIMIT="99GiB")
                result = subprocess.run(command + (["--full-tests"] if full_tests else []),
                                        env=environment, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                proof = json.loads((work / "build-evidence.json").read_text())
                if full_tests:
                    self.assertIn("gomaxprocs=1 gomemlimit=10GiB", trace.read_text())
                    self.assertIn("GOMAXPROCS=1 GOMEMLIMIT=10GiB", proof["full_test_command"])
                else:
                    self.assertEqual(trace.read_text(), "make gomaxprocs=7 gomemlimit=99GiB\n")
                    self.assertIsNone(proof["full_test_resources"])

    def test_go_ci_swap_preparation_handles_runner_layouts(self):
        """Run the actual CI arithmetic with fake sensors and no real swap changes."""
        workflow = (ROOT / ".github/workflows/official-toolchains.yml").read_text()
        step = workflow.split("      - name: Prepare temporary swap for the full Go suite\n", 1)[1]
        step = step.split("\n      - name:", 1)[0]
        script = textwrap.dedent(step.split("        run: |\n", 1)[1])
        cases = (
            ("runner_without_swap", 17829273600, 0, False, 10737422336, 0),
            ("runner_with_3gib_swap", 14149464064, 3221221376, False, 7516200960, 0),
            ("already_sufficient", 8589934592, 10737418240, True, None, 0),
            ("insufficient_disk", 14149464064, 0, False, None, 1),
            ("existing_path", 17829273600, 0, True, None, 1),
        )
        for name, disk, free_swap, existing_path, allocation, status in cases:
            with self.subTest(layout=name), tempfile.TemporaryDirectory() as temporary:
                root = pathlib.Path(temporary)
                commands = root / "commands"
                commands.mkdir()
                work = root / "work"
                work.mkdir()
                swap_file = work / "ci-go.swap"
                if existing_path:
                    swap_file.write_text("existing file must remain untouched\n")
                environment = dict(os.environ, PATH=f"{commands}:{os.environ['PATH']}",
                                   SOURCE_BUILD_DIR=str(work), GITHUB_OUTPUT=str(root / "outputs"),
                                   FIXTURE_DISK_BYTES=str(disk), FIXTURE_SWAP_FREE_KIB=str(free_swap // 1024),
                                   FIXTURE_ALLOCATION=str(root / "allocation"))
                stand_ins = {
                    "df": """\
                        if [[ "$1" == -B1 ]]; then
                          printf 'Avail\\n%s\\n' "$FIXTURE_DISK_BYTES"
                        else
                          echo 'fixture disk inventory'
                        fi
                        """,
                    "free": "echo 'fixture memory inventory'\n",
                    "swapon": "echo 'fixture existing swap inventory'\n",
                    "awk": "printf '%s\\n' \"$FIXTURE_SWAP_FREE_KIB\"\n",
                    "getconf": "echo 4096\n",
                    "sudo": """\
                        case "$1" in
                          install) shift; exec install "$@" ;;
                          fallocate) printf '%s\\n' "$3" > "$FIXTURE_ALLOCATION" ;;
                          mkswap|swapon) exit 0 ;;
                          *) exit 99 ;;
                        esac
                        """,
                }
                for program, body in stand_ins.items():
                    path = commands / program
                    path.write_text("#!/usr/bin/env bash\nset -eu\n" + textwrap.dedent(body))
                    path.chmod(0o755)
                result = subprocess.run(["bash", "-c", script], env=environment,
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, status, result.stdout + result.stderr)
                outputs = root / "outputs"
                output_text = outputs.read_text() if outputs.exists() else ""
                if allocation is None:
                    self.assertFalse((root / "allocation").exists())
                    self.assertNotIn("swap_created=true", output_text)
                    self.assertEqual(swap_file.exists(), existing_path)
                else:
                    self.assertEqual(int((root / "allocation").read_text()), allocation)
                    self.assertIn("swap_created=true", output_text)
                    self.assertEqual(swap_file.stat().st_mode & 0o777, 0o600)
                    self.assertGreaterEqual(free_swap + allocation - 4096, 10737418240)
                    self.assertGreaterEqual(disk - allocation, 6442450944)
                if existing_path:
                    self.assertEqual(swap_file.read_text(), "existing file must remain untouched\n")

    def test_smoke_only_build_does_not_reuse_prior_full_test_reports(self):
        for component in ("go", "python"):
            with self.subTest(component=component), self.source_build_fixture(component) as fixture:
                command, environment, work, _ = fixture
                (work / "full-tests.log").write_text("old passing suite\n")
                result = subprocess.run(command, env=environment, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                proof = json.loads((work / "build-evidence.json").read_text())
                self.assertEqual(proof["full_test"], "not_run")
                self.assertEqual(proof["full_test_command"], "")
                self.assertEqual(proof["full_test_log"], "")
                self.assertFalse((work / "full-tests.log").exists())

    def test_missing_python_extensions_fail_before_success_for_both_interpreters(self):
        for stage in ("built", "installed"):
            for module in ("_dbm", "_decimal"):
                with self.subTest(stage=stage, module=module), self.source_build_fixture("python") as fixture:
                    command, environment, work, _ = fixture
                    environment.update(FIXTURE_BLOCK_STAGE=stage, FIXTURE_BLOCK_MODULE=module)
                    result = subprocess.run(command, env=environment, capture_output=True, text=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("fixture missing " + module, result.stderr)
                    self.assertFalse((work / "build-evidence.json").exists())

    def run_mode(self, **settings):
        import re
        with tempfile.TemporaryDirectory() as tmp:
            data = CONFIG.read_text()
            for key, value in settings.items():
                data = re.sub(r"(?m)^" + re.escape(key) + r"=[^#]+",
                              key + "=" + value + " ", data)
            conf = pathlib.Path(tmp) / "flags.conf"
            conf.write_text(data)
            return subprocess.run([
                "bash", "-c", 'set -eu; source "$1"; source "$2"; '
                'load_build_flags "$3"; toolchain_prepare "$4"',
                "_", str(FLAGS), str(HELPER), str(conf), str(pathlib.Path(tmp) / "work"),
            ], capture_output=True, text=True)

    def test_source_python_inherits_central_flags(self):
        source = (ROOT / "scripts/build-python-official.sh").read_text()
        self.assertIn('env CFLAGS="$BUILD_CC_OPT" LDFLAGS="$BUILD_LD_OPT"', source)

    def test_official_build_scripts_have_help(self):
        for script in ("build-go-official.sh", "build-python-official.sh"):
            command = ["bash", str(ROOT / "scripts" / script), "--help"]
            result = subprocess.run(command, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Official", result.stdout)

    def test_go_is_bootstrapped_from_official_repo(self):
        script = (ROOT / "scripts/build-go-official.sh").read_text()
        self.assertIn("https://go.googlesource.com/go", script)
        self.assertIn("bash ./make.bash", script)
        self.assertIn("GOROOT_BOOTSTRAP", script)

    def test_python_uses_altinstall_not_global_install(self):
        script = (ROOT / "scripts/build-python-official.sh").read_text()
        self.assertIn("https://github.com/python/cpython.git", script)
        self.assertIn("make altinstall", script)
        self.assertNotIn("sudo make install", script)

    def test_cached_build_proof_rejects_bad_sha_without_network(self):
        import hashlib
        import json
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            exe = root / "bin" / "go"
            exe.parent.mkdir()
            exe.write_bytes(b"test-binary")
            exe.chmod(0o755)
            evidence = root / "build-evidence.json"
            evidence.write_text(json.dumps({
                "component": "go",
                "source_url": "https://go.googlesource.com/go",
                "source_commit": "a" * 40,
                "binary_path": str(exe),
                "config_sha256": hashlib.sha256(CONFIG.read_bytes()).hexdigest(),
                "binary_sha256": "0" * 64,
                "result": "passed", "smoke_test": "passed",
            }))
            result = subprocess.run([
                "bash", "-c", 'set -eu; source "$1"; '
                'toolchain_verify_cache "$2" go "$3" "$4" "$5"',
                "_", str(HELPER), str(evidence), "a" * 40, str(exe), str(CONFIG)
            ], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("proof mismatch", result.stderr)

    def test_cached_python_altinstall_symlink_is_verified(self):
        import hashlib
        import json
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            install = root / "install" / "bin"
            install.mkdir(parents=True)
            executable = install / "python3.15"
            executable.write_text(f"#!{sys.executable}\n" + MODULE_PROBE_FIXTURE +
                                  'exec(compile(sys.stdin.read(), "cache-module-probe", "exec"))\n')
            executable.chmod(0o755)
            shortcut = install / "python3"
            shortcut.symlink_to("python3.15")
            evidence = root / "build-evidence.json"
            evidence.write_text(json.dumps({
                "component": "python",
                "source_url": "https://github.com/python/cpython.git",
                "source_commit": "a" * 40,
                "binary_path": str(executable),
                "config_sha256": hashlib.sha256(CONFIG.read_bytes()).hexdigest(),
                "binary_sha256": hashlib.sha256(executable.read_bytes()).hexdigest(),
                "result": "passed", "smoke_test": "passed",
            }))
            command = ["bash", "-c",
                       'set -eu; source "$1"; '
                       'toolchain_verify_cache "$2" python "$3" "$4" "$5"',
                       "_", str(HELPER), str(evidence), "a" * 40, str(shortcut), str(CONFIG)]
            ok = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(ok.returncode, 0, ok.stderr)
            shortcut.unlink()
            shortcut.symlink_to("/usr/bin/python3")
            bad = subprocess.run(command, capture_output=True, text=True)
            self.assertNotEqual(bad.returncode, 0)

    def test_cached_python_missing_required_extension_is_rejected(self):
        import hashlib
        for module in ("_dbm", "_decimal"):
            with self.subTest(module=module), tempfile.TemporaryDirectory() as temporary:
                root = pathlib.Path(temporary)
                binary = root / "python3.15"
                binary.write_text(f"#!{sys.executable}\n" + MODULE_PROBE_FIXTURE + textwrap.dedent(f"""\
                    import builtins
                    import sys
                    original_import = builtins.__import__
                    def checked_import(name, *args, **kwargs):
                        if name == {module!r}:
                            raise ModuleNotFoundError("fixture missing " + name)
                        return original_import(name, *args, **kwargs)
                    builtins.__import__ = checked_import
                    exec(compile(sys.stdin.read(), "cache-module-probe", "exec"))
                    """))
                binary.chmod(0o755)
                evidence = root / "build-evidence.json"
                evidence.write_text(json.dumps({
                    "component": "python",
                    "source_url": "https://github.com/python/cpython.git",
                    "source_commit": "a" * 40,
                    "binary_path": str(binary),
                    "config_sha256": hashlib.sha256(CONFIG.read_bytes()).hexdigest(),
                    "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
                    "result": "passed", "smoke_test": "passed",
                }))
                result = subprocess.run([
                    "bash", "-c", 'set -eu; source "$1"; '
                    'toolchain_verify_cache "$2" python "$3" "$4" "$5"',
                    "_", str(HELPER), str(evidence), "a" * 40, str(binary), str(CONFIG),
                ], capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("fixture missing " + module, result.stderr)

    def test_system_python(self):
        result = self.run_mode()
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_source_build_paths_do_not_contain_dotdot(self):
        helper = HELPER.read_text()
        nginx = (ROOT / "scripts/build-nginx.sh").read_text()
        self.assertIn('base="$(dirname "$workdir")/toolchain-sources"', helper)
        self.assertIn(
            '--toolchain-evidence "$(dirname "$WORKDIR")/toolchain-sources"', nginx)
        self.assertNotIn('$WORKDIR/../toolchain-sources', nginx)

    def test_toolchain_workdir_is_initialized_before_shim_path(self):
        script = HELPER.read_text()
        self.assertIn('shim="$workdir/toolchains/bin"', script)
        self.assertNotIn('local workdir="$1" shim="$workdir/', script)

    def test_official_python_build_uses_private_prefix_and_hardening(self):
        source = (ROOT / "scripts/build-python-official.sh").read_text()
        self.assertIn('env CFLAGS="$BUILD_CC_OPT" LDFLAGS="$BUILD_LD_OPT"', source)
        self.assertIn('make altinstall', source)

    def test_reject_unpinned_python_source(self):
        result = self.run_mode(PYTHON_MODE="source", PYTHON_SOURCE_COMMIT="none")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("exact 40-digit Git SHA", result.stderr)

    def test_reject_relative_custom_python(self):
        result = self.run_mode(PYTHON_MODE="custom", PYTHON_CUSTOM_BIN="python3")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("absolute executable", result.stderr)

    def test_reject_invalid_go_bootstrap(self):
        result = self.run_mode(GO_MODE="source", GO_BOOTSTRAP_ROOT="/nonexistent-bootstrap")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("GOROOT_BOOTSTRAP", result.stderr)


if __name__ == "__main__":
    unittest.main()
