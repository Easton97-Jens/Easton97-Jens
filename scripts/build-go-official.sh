#!/usr/bin/env bash
# Official Go source build: https://go.dev/doc/install/source
# Go source is fetched only from https://go.googlesource.com/go at a fixed SHA.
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
--full-tests uses src/all.bash with GO_TEST_SHORT=false for upstream long tests.
Its resource profile is GOMAXPROCS=1 and a per-process soft GOMEMLIMIT=10GiB.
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
rm -f -- "$workdir/build-evidence.json" "$workdir/full-tests.log"
toolchain_clone_pinned go https://go.googlesource.com/go "$commit" "$source" ||
  die "Official Go source checkout/pin verification failed"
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
    # all.bash also builds Go. Its upstream default is short mode, so explicitly
    # enable long tests without filters. Keep upstream per-test deadlines finite.
    # Serial scheduling and a soft GC limit reduce simultaneous long-test heaps;
    # the CI separately supplies swap for Zip64 tests with large live allocations.
    env -u GOROOT GOROOT_BOOTSTRAP="$bootstrap" GOTOOLCHAIN=local \
      GOPROXY=off GOSUMDB=off GO_TEST_SHORT=false GO_TEST_TIMEOUT_SCALE=2 \
      GOMAXPROCS=1 GOMEMLIMIT=10GiB \
      bash ./all.bash 2>&1 | tee "$workdir/full-tests.log"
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
config_sha="$(sha256sum "$REPO_ROOT/.deps/build-flags.conf")"
config_sha="${config_sha%% *}"
binary_sha="$(sha256sum "$binary")"
binary_sha="${binary_sha%% *}"
test_command=""
test_scope=""
test_log=""
test_resources="null"
if ((full_tests)); then
  test_command="env -u GOROOT GOROOT_BOOTSTRAP=$bootstrap GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off GO_TEST_SHORT=false GO_TEST_TIMEOUT_SCALE=2 GOMAXPROCS=1 GOMEMLIMIT=10GiB bash ./all.bash"
  test_scope="upstream dist host tests in long mode; linux/amd64; serial default scheduling; upstream conditional skips remain visible"
  test_log="$workdir/full-tests.log"
  test_resources='{"GOMAXPROCS": 1, "GOMEMLIMIT": "10GiB", "memory_limit_kind": "soft per Go process"}'
fi
cat > "$workdir/build-evidence.json" <<EOF
{
  "component": "go",
  "source_url": "https://go.googlesource.com/go",
  "documentation": "https://go.dev/doc/install/source",
  "source_commit": "$commit",
  "config_sha256": "$config_sha",
  "binary_path": "$binary",
  "binary_sha256": "$binary_sha",
  "release": "$target_version",
  "build": "$(if ((full_tests)); then printf src/all.bash; else printf src/make.bash; fi)",
  "smoke_test": "passed",
  "full_test": "$(if ((full_tests)); then printf passed; else printf not_run; fi)",
  "full_test_command": "$test_command",
  "full_test_scope": "$test_scope",
  "full_test_log": "$test_log",
  "full_test_resources": $test_resources,
  "result": "passed"
}
EOF
printf 'Success: %s\nEvidence: %s\n' "$binary" "$workdir/build-evidence.json"
