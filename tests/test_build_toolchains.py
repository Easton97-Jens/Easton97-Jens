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
                toolchain_go_source_provenance() {
                  printf '%s %s\\n' "$1" "$3" >> "$FIXTURE_GO_PROVENANCE_TRACE"
                  printf '{"schema_version":1,"base_commit":"%s","patches":[]}\\n' "$3"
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
                               FIXTURE_BLOCK_MODULE="", FIXTURE_GO_MAKE_STATUS="0",
                               FIXTURE_GO_ENV_STATUS="0", FIXTURE_GO_GOB_STATUS="0",
                               FIXTURE_GO_REGRESSION_STATUS="0",
                               FIXTURE_GO_RUNTIME_STATUS="0",
                               FIXTURE_GO_SMOKE_STATUS="0",
                               FIXTURE_GO_BINARY_TRACE=str(work / "go-binary-invocations.log"),
                               FIXTURE_GO_PROVENANCE_TRACE=str(work / "go-provenance-invocations.log"))

            def executable(path, body):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("#!/usr/bin/env bash\nset -eu\n" + textwrap.dedent(body))
                path.chmod(0o755)

            for name in ("git", "gcc"):
                executable(commands / name, "exit 0\n")
            if component == "go":
                (source / "VERSION").write_text("go1.27.4\n")
                profile_recorder = root / "record-go-profile.py"
                profile_recorder.write_text(textwrap.dedent("""\
                    import json
                    import os
                    import pathlib
                    import sys

                    path = pathlib.Path(os.environ["FIXTURE_WORK"]) / "go-test-invocations.json"
                    calls = json.loads(path.read_text()) if path.exists() else []
                    keys = (
                        "GOENV", "GOWORK", "GOTOOLCHAIN", "GOPROXY", "GOSUMDB",
                        "GOPRIVATE", "GONOPROXY", "GONOSUMDB", "GOINSECURE",
                        "GOPATH", "GOMODCACHE", "GOCACHE", "GOFLAGS", "GOROOT",
                        "GOHOSTOS", "GO_TEST_SHORT", "GO_TEST_TIMEOUT_SCALE",
                        "GOMAXPROCS", "GOMEMLIMIT",
                    )
                    calls.append({"arguments": sys.argv[1:], "cwd": os.getcwd(),
                                  "environment": {key: os.environ.get(key) for key in keys}})
                    path.write_text(json.dumps(calls))
                    """))
                environment["FIXTURE_GO_PROFILE_RECORDER"] = str(profile_recorder)
                executable(source / "bin/go", """\
                    printf '%s\\n' "$*" >> "$FIXTURE_GO_BINARY_TRACE"
                    case "$1" in
                      version) echo 'go version go1.27.4 linux/amd64' ;;
                      run)
                        [[ "$GOPROXY" == off && "$GOSUMDB" == off ]]
                        if [[ "$FIXTURE_GO_SMOKE_STATUS" != 0 ]]; then exit "$FIXTURE_GO_SMOKE_STATUS"; fi
                        echo 'official-go-build-ok' ;;
                      test)
                        "$FIXTURE_REAL_PYTHON" "$FIXTURE_GO_PROFILE_RECORDER" "$@"
                        if [[ "$*" == 'test -count=1 -short=false -run ^TestCountDecodeMallocs$ -v encoding/gob' ]]; then
                          echo 'gob preflight' >> "$FIXTURE_TRACE"
                          echo 'fixture Gob allocation preflight'
                          exit "$FIXTURE_GO_GOB_STATUS"
                        elif [[ "$#" == 4 && "$2" == -count=1 && "$3" == -v && "$4" == */tests/go/gob_byte_slice_regression_test.go ]]; then
                          echo 'local Gob regression' >> "$FIXTURE_TRACE"
                          echo 'fixture local Gob regression'
                          exit "$FIXTURE_GO_REGRESSION_STATUS"
                        elif [[ "$*" == 'test -count=1 -short=false -run ^TestMemoryLimit(NoGCPercent)?$ -v runtime' ]]; then
                          echo 'runtime memory-limit preflight' >> "$FIXTURE_TRACE"
                          [[ ! -v GOMAXPROCS && ! -v GOMEMLIMIT ]]
                          echo 'fixture runtime memory-limit preflight'
                          exit "$FIXTURE_GO_RUNTIME_STATUS"
                        fi
                        exit 99 ;;
                      tool)
                        [[ "$2" == dist ]]
                        case "$3" in
                          env)
                            echo 'dist env' >> "$FIXTURE_TRACE"
                            printf 'GOENV=off; GOFLAGS=""; GOWORK=off; GOHOSTOS=linux;\\n'
                            exit "$FIXTURE_GO_ENV_STATUS" ;;
                          test)
                            "$FIXTURE_REAL_PYTHON" "$FIXTURE_GO_PROFILE_RECORDER" "$@"
                            [[ "$#" == 4 && "$4" == --no-rebuild ]]
                            for cache in "$GOPATH" "$GOMODCACHE" "$GOCACHE"; do
                              [[ -d "$cache" ]]
                              touch "$cache/fixture-cache-write"
                            done
                            mkdir -p "$GOPATH/pkg/sumdb/sum.golang.org"
                            echo 'fixture sumdb checkpoint' > "$GOPATH/pkg/sumdb/sum.golang.org/latest"
                            printf 'dist short=%s timeout_scale=%s gomaxprocs=%s gomemlimit=%s\\n' "$GO_TEST_SHORT" "$GO_TEST_TIMEOUT_SCALE" "${GOMAXPROCS-unset}" "${GOMEMLIMIT-unset}" >> "$FIXTURE_TRACE"
                            echo 'fixture upstream Go suite'
                            exit "$FIXTURE_SUITE_STATUS" ;;
                          banner) echo 'dist banner' >> "$FIXTURE_TRACE" ;;
                          *) exit 99 ;;
                        esac ;;
                      *) exit 99 ;;
                    esac
                    """)
                executable(source / "src/make.bash", """\
                    printf 'make gomaxprocs=%s gomemlimit=%s\\n' "${GOMAXPROCS-unset}" "${GOMEMLIMIT-unset}" >> "$FIXTURE_TRACE"
                    [[ "$GOPROXY" == off && "$GOSUMDB" == off ]]
                    if [[ "$FIXTURE_GO_MAKE_STATUS" != 0 ]]; then exit "$FIXTURE_GO_MAKE_STATUS"; fi
                    export GOROOT="$(cd .. && pwd)"
                    export PATH="$GOROOT/bin:$PATH"
                    """)
                executable(source / "src/all.bash", """\
                    echo 'all.bash would discard the writable GOPATH' >&2
                    exit 97
                    """)
                bootstrap = root / "bootstrap"
                environment["FIXTURE_BOOTSTRAP"] = str(bootstrap)
                executable(bootstrap / "bin/go", """\
                    case "$1" in
                      version) echo 'go version go1.26.0 linux/amd64' ;;
                      env)
                        [[ "$#" == 2 && "$2" == GOROOT ]]
                        printf '%s\\n' "$FIXTURE_BOOTSTRAP" ;;
                      *) exit 99 ;;
                    esac
                    """)
                (commands / "go").symlink_to(bootstrap / "bin/go")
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
                    self.assertEqual(proof["source_patches"], {
                        "schema_version": 1, "base_commit": "a" * 40, "patches": [],
                    })
                    self.assertEqual(json.loads((work / "source-patches.json").read_text()),
                                     proof["source_patches"])
                    self.assertEqual(trace.read_text(),
                                     "make gomaxprocs=1 gomemlimit=10GiB\n"
                                     "dist env\ngob preflight\nlocal Gob regression\n"
                                     "runtime memory-limit preflight\n"
                                     "dist short=false timeout_scale=3 gomaxprocs=unset gomemlimit=unset\n"
                                     "dist banner\n")
                    self.assertEqual(proof["build"], "src/make.bash --no-banner")
                    self.assertEqual(proof["full_test_command"],
                                     "../bin/go tool dist test --no-rebuild")
                    self.assertEqual(proof["full_test_working_directory"],
                                     str(work / "source/src"))
                    self.assertIn("source ./make.bash --no-banner (GOPROXY=off GOSUMDB=off)",
                                  proof["full_test_steps"])
                    self.assertIn("../bin/go test -count=1 -short=false -run '^TestCountDecodeMallocs$' -v encoding/gob",
                                  proof["full_test_steps"])
                    self.assertIn("unset GOMAXPROCS GOMEMLIMIT", proof["full_test_steps"])
                    self.assertIn("../bin/go test -count=1 -short=false -run '^TestMemoryLimit(NoGCPercent)?$' -v runtime",
                                  proof["full_test_steps"])
                    self.assertEqual(proof["full_test_resources"], {
                        "GOMAXPROCS": None, "GOMEMLIMIT": None,
                        "runtime_policy": "upstream defaults",
                        "build_and_gob_preflights": {
                            "GOMAXPROCS": 1, "GOMEMLIMIT": "10GiB",
                            "memory_limit_kind": "soft per Go process",
                        },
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
                    self.assertIsNone(proof["full_test_environment"]["GOMAXPROCS"])
                    self.assertIsNone(proof["full_test_environment"]["GOMEMLIMIT"])
                else:
                    self.assertEqual(trace.read_text(), "make gomaxprocs=7 gomemlimit=99GiB\n")
                    self.assertIsNone(proof["full_test_resources"])
                    self.assertIsNone(proof["full_test_environment"])

    def test_go_full_suite_clears_build_and_caller_runtime_limits(self):
        with self.source_build_fixture("go") as fixture:
            command, environment, work, trace = fixture
            environment.update(GOMAXPROCS="7", GOMEMLIMIT="99GiB")
            result = subprocess.run(command + ["--full-tests"], env=environment,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            calls = json.loads((work / "go-test-invocations.json").read_text())
            suite, = [call for call in calls
                      if call["arguments"][:3] == ["tool", "dist", "test"]]
            self.assertEqual(
                (suite["environment"]["GOMAXPROCS"], suite["environment"]["GOMEMLIMIT"]),
                (None, None), "Runtime tests need the upstream CPU and memory-limit defaults")
            self.assertTrue(trace.read_text().startswith("make gomaxprocs=1 gomemlimit=10GiB\n"))
            for preflight in calls[:2]:
                self.assertEqual(preflight["environment"]["GOMAXPROCS"], "1")
                self.assertEqual(preflight["environment"]["GOMEMLIMIT"], "10GiB")
            runtime_preflight, = [call for call in calls
                                  if call["arguments"][-1] == "runtime"]
            self.assertIsNone(runtime_preflight["environment"]["GOMAXPROCS"])
            self.assertIsNone(runtime_preflight["environment"]["GOMEMLIMIT"])

    def test_go_long_tests_use_verified_downloads_and_isolated_writable_caches(self):
        with self.source_build_fixture("go") as fixture:
            command, environment, work, _ = fixture
            environment.update(
                GOENV="/unrelated/go/env", GOWORK="/unrelated/go.work",
                GOTOOLCHAIN="auto", GOPROXY="off", GOSUMDB="off",
                GOPRIVATE="*", GONOPROXY="*", GONOSUMDB="*", GOINSECURE="*",
                GOPATH="/nonexist-gopath", GOMODCACHE="/unrelated/modules",
                GOCACHE="/unrelated/build-cache", GOFLAGS="-trimpath",
            )
            result = subprocess.run(command + ["--full-tests"], env=environment,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            calls = json.loads((work / "go-test-invocations.json").read_text())
            self.assertEqual([call["arguments"] for call in calls], [
                ["test", "-count=1", "-short=false", "-run", "^TestCountDecodeMallocs$",
                 "-v", "encoding/gob"],
                ["test", "-count=1", "-v",
                 str(pathlib.Path(command[1]).parents[1] / "tests/go/gob_byte_slice_regression_test.go")],
                ["test", "-count=1", "-short=false", "-run", "^TestMemoryLimit(NoGCPercent)?$",
                 "-v", "runtime"],
                ["tool", "dist", "test", "--no-rebuild"],
            ])
            proof = json.loads((work / "build-evidence.json").read_text())
            expected = {
                "GOENV": "off", "GOWORK": "off", "GOTOOLCHAIN": "local", "GOFLAGS": "",
                "GOPROXY": "https://proxy.golang.org,direct", "GOSUMDB": "sum.golang.org",
                "GOPRIVATE": "", "GONOPROXY": "", "GONOSUMDB": "", "GOINSECURE": "",
                "GOPATH": str(work / "test-gopath"),
                "GOMODCACHE": str(work / "test-gopath/pkg/mod"),
                "GOCACHE": str(work / "test-build-cache"),
                "GO_TEST_SHORT": "false", "GO_TEST_TIMEOUT_SCALE": "3",
                "GOMAXPROCS": None, "GOMEMLIMIT": None,
            }
            self.assertEqual(proof["full_test_environment"], expected)
            for index, call in enumerate(calls):
                self.assertEqual(call["cwd"], str(work / "source/src"))
                call_environment = dict(expected, GOROOT=str(work / "source"),
                                        GOHOSTOS="linux")
                if index < 2:
                    call_environment.update(GOMAXPROCS="1", GOMEMLIMIT="10GiB")
                self.assertEqual(call["environment"], call_environment)
            for cache in (work / "test-gopath", work / "test-gopath/pkg/mod",
                          work / "test-build-cache"):
                self.assertTrue((cache / "fixture-cache-write").is_file())
            self.assertTrue((work / "test-gopath/pkg/sumdb/sum.golang.org/latest").is_file())

    def test_go_cache_preparation_failure_cannot_leave_success_evidence(self):
        with self.source_build_fixture("go") as fixture:
            command, environment, work, trace = fixture
            (work / "build-evidence.json").write_text('{"result":"passed"}')
            (work / "test-gopath").write_text("blocks creation of the isolated cache\n")
            result = subprocess.run(command + ["--full-tests"], env=environment,
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertFalse((work / "build-evidence.json").exists())
            self.assertFalse(trace.exists())

    def test_go_preflight_failures_stop_before_full_suite_and_success_evidence(self):
        for variable, status, last_call in (
            ("FIXTURE_GO_MAKE_STATUS", 17, "make gomaxprocs=1 gomemlimit=10GiB"),
            ("FIXTURE_GO_ENV_STATUS", 23, "dist env"),
            ("FIXTURE_GO_GOB_STATUS", 29, "gob preflight"),
            ("FIXTURE_GO_REGRESSION_STATUS", 31, "local Gob regression"),
            ("FIXTURE_GO_RUNTIME_STATUS", 37, "runtime memory-limit preflight"),
        ):
            with self.subTest(stage=variable), self.source_build_fixture("go") as fixture:
                command, environment, work, trace = fixture
                (work / "build-evidence.json").write_text('{"result":"passed"}')
                environment[variable] = str(status)
                result = subprocess.run(command + ["--full-tests"], env=environment,
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, status, result.stdout + result.stderr)
                self.assertFalse((work / "build-evidence.json").exists())
                self.assertTrue((work / "full-tests.log").exists())
                self.assertEqual(trace.read_text().splitlines()[-1], last_call)
                self.assertNotIn("dist short=", trace.read_text())

    def run_ci_source_build(self, component, fixture):
        """Run the actual workflow branch with the local source-build fixture."""
        command, environment, work, _ = fixture
        workflow = (ROOT / ".github/workflows/official-toolchains.yml").read_text()
        step = workflow.split(
            "      - name: Build pinned official source and verify language checks\n", 1)[1]
        step = step.split("\n      - name:", 1)[0]
        script = textwrap.dedent(step.split("        run: |\n", 1)[1])
        commands = work.parent / "commands"
        for name, body in {
            "python3": 'exec "$FIXTURE_REAL_PYTHON" "$@"\n',
            "xvfb-run": '[[ "$1" == -a ]]\nshift\nexec "$@"\n',
        }.items():
            wrapper = commands / name
            wrapper.write_text("#!/usr/bin/env bash\nset -eu\n" + body)
            wrapper.chmod(0o755)
        summary = work / "step-summary.md"
        environment = dict(environment, TOOL=component, SOURCE_BUILD_DIR=str(work),
                           GITHUB_STEP_SUMMARY=str(summary))
        result = subprocess.run(["bash", "-c", script],
                                cwd=pathlib.Path(command[1]).parents[1], env=environment,
                                capture_output=True, text=True)
        return result, summary

    def test_go_ci_builds_and_smokes_without_running_the_upstream_suite(self):
        with self.source_build_fixture("go") as fixture:
            _, environment, work, trace = fixture
            environment.pop("GOMAXPROCS", None)
            environment.pop("GOMEMLIMIT", None)
            result, summary = self.run_ci_source_build("go", fixture)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            proof = json.loads((work / "build-evidence.json").read_text())
            self.assertEqual(proof["component"], "go")
            self.assertEqual(proof["source_url"], "https://go.googlesource.com/go")
            self.assertEqual(proof["source_commit"], "a" * 40)
            self.assertEqual(proof["release"], "go1.27.4")
            self.assertEqual(proof["build"], "src/make.bash")
            self.assertEqual(proof["smoke_test"], "passed")
            self.assertEqual(proof["result"], "passed")
            self.assertEqual(proof["full_test"], "not_run")
            self.assertEqual(proof["full_test_command"], "")
            self.assertEqual(proof["full_test_log"], "")
            self.assertIsNone(proof["full_test_environment"])
            self.assertIsNone(proof["full_test_resources"])
            self.assertEqual(proof["source_patches"], {
                "schema_version": 1, "base_commit": "a" * 40, "patches": [],
            })
            self.assertEqual(json.loads((work / "source-patches.json").read_text()),
                             proof["source_patches"])
            self.assertEqual((work / "go-provenance-invocations.log").read_text().splitlines(),
                             ["verify " + "a" * 40, "verify " + "a" * 40])
            self.assertEqual(trace.read_text(), "make gomaxprocs=unset gomemlimit=unset\n")
            self.assertEqual((work / "go-binary-invocations.log").read_text().splitlines(),
                             ["version", "run hello.go"])
            self.assertFalse((work / "go-test-invocations.json").exists())
            self.assertFalse((work / "full-tests.log").exists())
            self.assertIn("go version go1.27.4", (work / "build.log").read_text())
            self.assertIn("full_test: not_run", summary.read_text())
            self.assertNotIn("full upstream host test suite passed", summary.read_text())

    def test_go_ci_build_and_smoke_failures_cannot_publish_success(self):
        for variable, status in (("FIXTURE_GO_MAKE_STATUS", 17),
                                 ("FIXTURE_GO_SMOKE_STATUS", 29)):
            with self.subTest(stage=variable), self.source_build_fixture("go") as fixture:
                _, environment, work, _ = fixture
                environment[variable] = str(status)
                (work / "build-evidence.json").write_text('{"result":"passed"}')
                result, summary = self.run_ci_source_build("go", fixture)
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertFalse((work / "build-evidence.json").exists())
                self.assertFalse(summary.exists())
                self.assertTrue((work / "build.log").exists())
                self.assertFalse((work / "go-test-invocations.json").exists())

    def test_python_ci_keeps_the_complete_upstream_suite(self):
        with self.source_build_fixture("python") as fixture:
            _, _, work, trace = fixture
            result, summary = self.run_ci_source_build("python", fixture)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            proof = json.loads((work / "build-evidence.json").read_text())
            self.assertEqual(proof["component"], "python")
            self.assertEqual(proof["full_test"], "passed")
            calls = trace.read_text().splitlines()
            self.assertEqual((calls[0], calls[-1]), ("built", "installed"))
            self.assertRegex(calls[1],
                             r"^-m test -j[1-9][0-9]* -u all --timeout=1200 --fail-env-changed ")
            self.assertIn("fixture upstream CPython suite", (work / "full-tests.log").read_text())
            self.assertIn("full upstream host test suite passed", summary.read_text())
            self.assertNotIn("full_test: not_run", summary.read_text())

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

    def test_checked_in_default_builds_go_and_python_from_source(self):
        result = subprocess.run(
            ["bash", "-c", 'set -eu; source "$1"; load_build_flags "$2"; '
             'printf "%s\n" "$GO_MODE" "$PYTHON_MODE"',
             "_", str(FLAGS), str(CONFIG)],
            capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), ["source", "source"])

    def run_mode(self, **settings):
        import re
        # Isolate mode tests from the real source-build defaults and network.
        settings = {"GO_MODE": "system", "PYTHON_MODE": "system", **settings}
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

    def test_cached_go_checks_actual_source_and_patch_proof(self):
        import hashlib
        with tempfile.TemporaryDirectory() as temporary:
            work = pathlib.Path(temporary)
            source = work / "source"
            source.mkdir()
            (source / "fixture.go").write_text("package fixture\n")
            (source / ".gitignore").write_text("bin/\n")
            subprocess.run(["git", "init", "-q", str(source)], check=True)
            subprocess.run(["git", "-C", str(source), "add", "."], check=True)
            subprocess.run(["git", "-C", str(source), "-c", "user.name=Fixture",
                            "-c", "user.email=fixture@example.invalid", "commit", "-qm",
                            "Pinned cache fixture"], check=True)
            pin = subprocess.run(["git", "-C", str(source), "rev-parse", "HEAD"],
                                 check=True, capture_output=True, text=True).stdout.strip()
            binary = source / "bin/go"
            binary.parent.mkdir()
            binary.write_bytes(b"cached compiler fixture")
            evidence = work / "build-evidence.json"
            proof = {
                "component": "go", "source_url": "https://go.googlesource.com/go",
                "source_commit": pin,
                "source_patches": {"schema_version": 1, "base_commit": pin, "patches": []},
                "binary_path": str(binary),
                "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
                "config_sha256": hashlib.sha256(CONFIG.read_bytes()).hexdigest(),
                "result": "passed", "smoke_test": "passed",
            }
            evidence.write_text(json.dumps(proof))
            command = ["bash", "-c", 'set -eu; source "$1"; '
                       'toolchain_verify_cache "$2" go "$3" "$4" "$5"',
                       "_", str(HELPER), str(evidence), pin, str(binary), str(CONFIG)]
            good = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(good.returncode, 0, good.stdout + good.stderr)
            (source / "fixture.go").write_text("package changed\n")
            changed = subprocess.run(command, capture_output=True, text=True)
            self.assertNotEqual(changed.returncode, 0)
            self.assertIn("Unexpected tracked changes", changed.stderr)
            (source / "fixture.go").write_text("package fixture\n")
            del proof["source_patches"]
            evidence.write_text(json.dumps(proof))
            stale = subprocess.run(command, capture_output=True, text=True)
            self.assertNotEqual(stale.returncode, 0)
            self.assertIn("source-patch proof mismatch", stale.stderr)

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
