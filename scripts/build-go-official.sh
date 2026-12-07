#!/usr/bin/env bash
# Official Go source build: https://go.dev/doc/install/source
# Go source is fetched only from https://go.googlesource.com/go at a fixed SHA;
# reviewed hash-pinned corrections are declared in .deps/go-source-patches.json.
set -Eeuo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck source=lib/build-flags.sh
source "$SCRIPT_DIR/lib/build-flags.sh"
# shellcheck source=lib/build-toolchains.sh
source "$SCRIPT_DIR/lib/build-toolchains.sh"

die() { printf 'Go source build: %s\n' "$*" >&2; exit 1; }
usage() {
  cat <<'USAGE'
Usage: scripts/build-go-official.sh [--commit SHA40] [--workdir ABS_PATH]
                                     [--bootstrap-root ABS_PATH|auto] [--full-tests]
Official build: git pinned source -> src/make.bash -> go version + smoke test.
--full-tests uses make.bash and the complete dist suite with GO_TEST_SHORT=false.
Build and Gob preflights use GOMAXPROCS=1 and a soft GOMEMLIMIT=10GiB.
Runtime preflights and the complete suite clear both overrides for Go defaults.
Test modules use the public proxy and checksum database with isolated caches.
Official guide: https://go.dev/doc/install/source
The Go distribution stays inside WORKDIR/source; no system installation.
USAGE
}
load_build_flags "$REPO_ROOT/.deps/build-flags.conf" || die "Cannot load flags"
commit="$GO_SOURCE_COMMIT"
workdir="$REPO_ROOT/.build/toolchains/go"
bootstrap="$GO_BOOTSTRAP_ROOT"
full_tests=0
while (($#)); do
  case "$1" in
    --commit|--workdir|--bootstrap-root)
      (($# >= 2)) || die "Missing value for $1"
      case "$1" in
        --commit) commit="$2" ;;
        --workdir) workdir="$2" ;;
        --bootstrap-root) bootstrap="$2" ;;
        *) die "Unsupported source-build argument: $1" ;;
      esac
      shift 2 ;;
    --full-tests) full_tests=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "Unknown argument: $1" ;;
  esac
done
[[ "$commit" =~ ^[0-9a-fA-F]{40}$ ]] ||
  die "Source mode needs an exact 40-digit Git SHA (GO_SOURCE_COMMIT)"
[[ "$workdir" == /* && "$workdir" != / && ! -L "$workdir" ]] ||
  die "Workdir must be a dedicated absolute non-symlink path"
[[ "$(uname -s)" == Linux && "$(uname -m)" == x86_64 ]] ||
  die "This pinned build profile targets Linux x86-64"
for tool in git bash make go; do
  if [[ "$tool" != go ]]; then command -v "$tool" >/dev/null || die "$tool missing"; fi
done

# The official guide allows Go in PATH or an explicit GOROOT_BOOTSTRAP.
if [[ "$bootstrap" == none || "$bootstrap" == auto ]]; then
  command -v go >/dev/null || die "No bootstrap Go in PATH; set GO_BOOTSTRAP_ROOT"
  bootstrap="$(env GOTOOLCHAIN=local go env GOROOT)" ||
    die "Cannot locate bootstrap GOROOT"
fi
[[ "$bootstrap" == /* && -x "$bootstrap/bin/go" ]] ||
  die "GOROOT_BOOTSTRAP must contain bin/go"
source="$workdir/source"
mkdir -p "$workdir"
# Do not retain successful evidence if this build or its tests fail.
rm -f -- "$workdir/build-evidence.json" "$workdir/full-tests.log" "$workdir/source-patches.json"
toolchain_clone_pinned go https://go.googlesource.com/go "$commit" "$source" ||
  die "Official Go source checkout/pin verification failed"
source_patches="$(toolchain_go_source_provenance verify "$source" "$commit")" ||
  die "Go source correction verification failed"
printf '%s\n' "$source_patches" > "$workdir/source-patches.json"
printf 'Go source corrections: %s\n' "$source_patches"
# Source release requirements: version 1.N needs 1.(N-2 rounded to even) bootstrap.
target_version="$(head -n1 "$source/VERSION")"
bootstrap_version="$(env GOTOOLCHAIN=local "$bootstrap/bin/go" version)"
[[ "$target_version" =~ ^go1\.([0-9]+) ]] || die "Invalid target version"
target_minor="${BASH_REMATCH[1]}"
[[ "$bootstrap_version" =~ go1\.([0-9]+) ]] || die "Invalid bootstrap version"
bootstrap_minor="${BASH_REMATCH[1]}"
required_minor=$(( (target_minor - 2) / 2 * 2 ))
((bootstrap_minor >= required_minor)) ||
  die "Go 1.$target_minor requires bootstrap Go >= 1.$required_minor"
printf 'Go pinned SHA: %s\nGo release: %s\nBootstrap: %s\n' \
  "$commit" "$target_version" "$bootstrap_version"
(
  cd "$source/src"
  if ((full_tests)); then
    # Follow all.bash's make + dist sequence directly: run.bash overwrites
    # GOPATH with /nonexist-gopath, which prevents long tests from storing module
    # downloads and checksum-database checkpoints. Keep those writable caches
    # inside this build's workdir and verify public test-module downloads.
    # Limit the build and Gob preflights, then restore Go's runtime defaults for
    # the upstream tests below. CI supplies swap for large Zip64 allocations.
    # Fuzz scripts share one deadline; allow headroom before the cleanup window.
    mkdir -p "$workdir/test-gopath/pkg/mod" "$workdir/test-build-cache"
    env -u GOROOT GOROOT_BOOTSTRAP="$bootstrap" GOTOOLCHAIN=local \
      GOENV=off GOWORK=off GOPRIVATE= GONOPROXY= GONOSUMDB= GOINSECURE= \
      GOPATH="$workdir/test-gopath" GOMODCACHE="$workdir/test-gopath/pkg/mod" \
      GOCACHE="$workdir/test-build-cache" \
      GOPROXY=off GOSUMDB=off GO_TEST_SHORT=false GO_TEST_TIMEOUT_SCALE=3 \
      GOMAXPROCS=1 GOMEMLIMIT=10GiB \
      bash -e -o pipefail -c "$(cat <<'GO_FULL_TESTS'
# all.bash sources make.bash without nounset; upstream reads optional unset vars.
set +u
. ./make.bash --no-banner
export GOPROXY=https://proxy.golang.org,direct GOSUMDB=sum.golang.org
# Preserve run.bash's environment setup without its global GOPATH override.
# Capture first: eval alone would mask a failed dist env command.
dist_environment="$(../bin/go tool dist env)"
eval "$dist_environment"
unset CDPATH
export GOHOSTOS CC GOFLAGS
ulimit -c 0
# Check the affected Gob paths first, before starting the long complete suite.
../bin/go test -count=1 -short=false -run '^TestCountDecodeMallocs$' -v encoding/gob
../bin/go test -count=1 -v "$1"
# runtime/testdata/testprog/gc.go requires at least four Ps and the default
# initial memory limit. Neither build limits nor caller overrides may leak in.
unset GOMAXPROCS GOMEMLIMIT
../bin/go test -count=1 -short=false -run '^TestMemoryLimit(NoGCPercent)?$' -v runtime
# all.bash passes --no-rebuild to run.bash, overriding its -rebuild default.
# No test-name, regexp, short-mode or builder-name exclusions are added here.
../bin/go tool dist test --no-rebuild
../bin/go tool dist banner
GO_FULL_TESTS
)" go-full-tests "$REPO_ROOT/tests/go/gob_byte_slice_regression_test.go" \
      2>&1 | tee "$workdir/full-tests.log"
  else
    env -u GOROOT GOROOT_BOOTSTRAP="$bootstrap" GOTOOLCHAIN=local \
      GOPROXY=off GOSUMDB=off bash ./make.bash
  fi
)
binary="$source/bin/go"
[[ -x "$binary" ]] || die "Go compiler was not produced"
version="$(env GOROOT="$source" GOTOOLCHAIN=local "$binary" version)" ||
  die "Go executable failed"
printf '%s\n' "$version"
[[ "$version" == *"$target_version"* ]] ||
  die "Built Go version does not match source"
mkdir -p "$workdir/smoke"
cat > "$workdir/smoke/hello.go" <<'GO'
package main
import "fmt"
func main() { fmt.Println("official-go-build-ok") }
GO
smoke="$(cd "$workdir/smoke" && env GOROOT="$source" GOTOOLCHAIN=local \
  GOPROXY=off GOSUMDB=off GO111MODULE=off "$binary" run hello.go)" ||
  die "Official Go smoke program failed"
[[ "$smoke" == official-go-build-ok ]] || die "Unexpected Go smoke output"
verified_source_patches="$(toolchain_go_source_provenance verify "$source" "$commit")" ||
  die "Go source changed during the build or tests"
[[ "$verified_source_patches" == "$source_patches" ]] ||
  die "Go source correction manifest changed during the build or tests"
config_sha="$(sha256sum "$REPO_ROOT/.deps/build-flags.conf")"
config_sha="${config_sha%% *}"
binary_sha="$(sha256sum "$binary")"
binary_sha="${binary_sha%% *}"
test_command=""
test_scope=""
test_log=""
test_resources="null"
test_environment="null"
test_steps="[]"
if ((full_tests)); then
  test_command="../bin/go tool dist test --no-rebuild"
  test_scope="upstream dist host tests in long mode; linux/amd64; upstream runtime defaults; upstream conditional skips remain visible"
  test_log="$workdir/full-tests.log"
  test_resources='{"GOMAXPROCS": null, "GOMEMLIMIT": null, "runtime_policy": "upstream defaults", "build_and_gob_preflights": {"GOMAXPROCS": 1, "GOMEMLIMIT": "10GiB", "memory_limit_kind": "soft per Go process"}}'
  test_environment=$(cat <<EOF
{
    "GOENV": "off", "GOWORK": "off", "GOTOOLCHAIN": "local", "GOFLAGS": "",
    "GOPROXY": "https://proxy.golang.org,direct", "GOSUMDB": "sum.golang.org",
    "GOPRIVATE": "", "GONOPROXY": "", "GONOSUMDB": "", "GOINSECURE": "",
    "GOPATH": "$workdir/test-gopath", "GOMODCACHE": "$workdir/test-gopath/pkg/mod",
    "GOCACHE": "$workdir/test-build-cache",
    "GO_TEST_SHORT": "false", "GO_TEST_TIMEOUT_SCALE": "3",
    "GOMAXPROCS": null, "GOMEMLIMIT": null
  }
EOF
)
  test_steps=$(cat <<EOF
[
    "source ./make.bash --no-banner (GOPROXY=off GOSUMDB=off)",
    "capture and evaluate ../bin/go tool dist env",
    "unset CDPATH; export GOHOSTOS CC GOFLAGS; ulimit -c 0",
    "../bin/go test -count=1 -short=false -run '^TestCountDecodeMallocs$' -v encoding/gob",
    "../bin/go test -count=1 -v $REPO_ROOT/tests/go/gob_byte_slice_regression_test.go",
    "unset GOMAXPROCS GOMEMLIMIT",
    "../bin/go test -count=1 -short=false -run '^TestMemoryLimit(NoGCPercent)?$' -v runtime",
    "../bin/go tool dist test --no-rebuild",
    "../bin/go tool dist banner"
  ]
EOF
)
fi
cat > "$workdir/build-evidence.json" <<EOF
{
  "component": "go",
  "source_url": "https://go.googlesource.com/go",
  "documentation": "https://go.dev/doc/install/source",
  "source_commit": "$commit",
  "source_patches": $source_patches,
  "config_sha256": "$config_sha",
  "binary_path": "$binary",
  "binary_sha256": "$binary_sha",
  "release": "$target_version",
  "build": "$(if ((full_tests)); then printf 'src/make.bash --no-banner'; else printf src/make.bash; fi)",
  "smoke_test": "passed",
  "full_test": "$(if ((full_tests)); then printf passed; else printf not_run; fi)",
  "full_test_command": "$test_command",
  "full_test_working_directory": "$(if ((full_tests)); then printf '%s/src' "$source"; fi)",
  "full_test_steps": $test_steps,
  "full_test_environment": $test_environment,
  "full_test_scope": "$test_scope",
  "full_test_log": "$test_log",
  "full_test_resources": $test_resources,
  "result": "passed"
}
EOF
printf 'Success: %s\nEvidence: %s\n' "$binary" "$workdir/build-evidence.json"
