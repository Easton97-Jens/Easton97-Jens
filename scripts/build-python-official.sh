#!/usr/bin/env bash
# Official CPython build instructions:
# https://docs.python.org/3/using/unix.html
# https://devguide.python.org/getting-started/setup-building/
set -Eeuo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck source=lib/build-flags.sh
source "$SCRIPT_DIR/lib/build-flags.sh"
# shellcheck source=lib/build-toolchains.sh
source "$SCRIPT_DIR/lib/build-toolchains.sh"

die() { printf 'Python source build: %s\n' "$*" >&2; exit 1; }
usage() {
  cat <<'USAGE'
Usage: scripts/build-python-official.sh [--commit SHA40] [--workdir ABS_PATH]
                                         [--jobs N] [--full-tests]
Official build: pinned python/cpython -> configure -> make -> make altinstall.
--full-tests discovers all regression modules and uses upstream -u all resources.
Upstream all omits extralargefile, tzdata, xpickle and wantobjects; platform,
build, tool and memory-limit skips remain visible in the test reports.
Docs: https://docs.python.org/3/using/unix.html
Installs only inside WORKDIR/install; never modifies /usr/bin/python3.
USAGE
}
verify_python_modules() {
  local python_binary="$1"
  "$python_binary" -I - <<'PY'
import _dbm
import _decimal
import bz2
import dbm.ndbm
import decimal
import hashlib
import json
import lzma
from pathlib import Path
import sqlite3
import ssl
import sys
import tempfile
import zlib

if decimal.Decimal is not _decimal.Decimal:
    raise SystemExit("decimal silently selected the pure-Python fallback")
if decimal.Decimal("0.1") + decimal.Decimal("0.2") != decimal.Decimal("0.3"):
    raise SystemExit("C decimal arithmetic failed")
with tempfile.TemporaryDirectory() as directory:
    database = str(Path(directory) / "module-probe")
    with _dbm.open(database, "n") as handle:
        handle[b"official-source"] = b"round-trip"
    with dbm.ndbm.open(database, "r") as handle:
        if handle[b"official-source"] != b"round-trip":
            raise SystemExit("ndbm persistent round-trip failed")
print(json.dumps({
    "python_version": sys.version.split()[0],
    "required_extensions": ["_dbm", "_decimal"],
    "decimal_backend": "_decimal",
    "mpdecimal_version": _decimal.__libmpdec_version__,
    "dbm_backend": _dbm.library,
    "result": "passed",
}, sort_keys=True))
PY
}
load_build_flags "$REPO_ROOT/.deps/build-flags.conf" || die "Cannot load flags"
commit="$PYTHON_SOURCE_COMMIT"
workdir="$REPO_ROOT/.build/toolchains/python"
jobs="$(nproc)"
full_tests=0
while (($#)); do
  case "$1" in
    --commit|--workdir|--jobs)
      (($# >= 2)) || die "Missing value for $1"
      case "$1" in
        --commit) commit="$2" ;;
        --workdir) workdir="$2" ;;
        --jobs) jobs="$2" ;;
        *) die "Unsupported source-build argument: $1" ;;
      esac
      shift 2 ;;
    --full-tests) full_tests=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "Unknown argument: $1" ;;
  esac
done
[[ "$commit" =~ ^[0-9a-fA-F]{40}$ ]] ||
  die "Source mode needs an exact 40-digit Git SHA (PYTHON_SOURCE_COMMIT)"
[[ "$jobs" =~ ^[1-9][0-9]*$ ]] || die "--jobs must be a positive integer"
[[ "$workdir" == /* && "$workdir" != / && ! -L "$workdir" ]] ||
  die "Workdir must be a dedicated absolute non-symlink path"
[[ "$(uname -s)" == Linux && "$(uname -m)" == x86_64 ]] ||
  die "This build targets Linux x86-64"
for program in git make gcc; do
  command -v "$program" >/dev/null || die "Missing build dependency: $program"
done
if [[ " $BUILD_LD_OPT " == *" -fuse-ld=lld "* ]]; then
  command -v ld.lld >/dev/null || die "Configured LLVM linker requires ld.lld"
fi
source="$workdir/source"
build="$workdir/build"
install="$workdir/install"
mkdir -p "$workdir"
# A failed new attempt must not leave a previous success certificate behind.
rm -f -- "$workdir/build-evidence.json" "$workdir/built-modules.json" \
  "$workdir/installed-modules.json" "$workdir/full-tests.log" "$workdir/full-tests.xml"
toolchain_clone_pinned python https://github.com/python/cpython.git "$commit" "$source" ||
  die "Official CPython checkout or SHA validation failed"
mkdir -p "$build" "$install"
printf 'CPython pinned source SHA: %s\n' "$commit"
(
  cd "$build"
  # Out-of-tree build, with the same hardened compiler and linker profile.
  env CFLAGS="$BUILD_CC_OPT" LDFLAGS="$BUILD_LD_OPT" \
    "$source/configure" "--prefix=$install" --with-ensurepip=no --with-system-libmpdec
  make -j"$jobs"
  verify_python_modules ./python | tee "$workdir/built-modules.json"
  if ((full_tests)); then
    # No test-name filter or retry-to-pass. Upstream -u all leaves extralargefile,
    # tzdata, xpickle and wantobjects opt-in; its platform, build, tool and
    # memory-limit skips remain visible in the text log and JUnit report.
    ./python -m test -j"$jobs" -u all --timeout=1200 --fail-env-changed \
      --junit-xml "$workdir/full-tests.xml" 2>&1 | tee "$workdir/full-tests.log"
  fi
  # Official docs recommend altinstall to protect the system's python3.
  make altinstall
)
version="$("$build/python" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')" ||
  die "Cannot read built CPython version"
[[ "$version" =~ ^3\.[0-9]+$ ]] || die "Unexpected interpreter version: $version"
binary="$install/bin/python$version"
[[ -x "$binary" ]] || die "make altinstall did not create $binary"
verify_python_modules "$binary" | tee "$workdir/installed-modules.json"
# A private convenience symlink. No global installation or replacement.
if [[ -e "$install/bin/python3" && ! -L "$install/bin/python3" ]]; then
  die "Refusing to replace unmanaged $install/bin/python3"
fi
if [[ -L "$install/bin/python3" ]]; then rm -f "$install/bin/python3"; fi
ln -s "python$version" "$install/bin/python3"
config_sha="$(sha256sum "$REPO_ROOT/.deps/build-flags.conf")"
config_sha="${config_sha%% *}"
binary_sha="$(sha256sum "$binary")"
binary_sha="${binary_sha%% *}"
test_command=""
test_scope=""
test_log=""
test_report=""
if ((full_tests)); then
  test_command="./python -m test -j$jobs -u all --timeout=1200 --fail-env-changed --junit-xml $workdir/full-tests.xml"
  test_scope="all discovered regression modules; upstream -u all excludes extralargefile, tzdata, xpickle, wantobjects; host/build/tool skips and default big-memory limits"
  test_log="$workdir/full-tests.log"
  test_report="$workdir/full-tests.xml"
fi
cat > "$workdir/build-evidence.json" <<EOF
{
  "component": "python",
  "source_url": "https://github.com/python/cpython.git",
  "documentation": "https://docs.python.org/3/using/unix.html",
  "source_commit": "$commit",
  "config_sha256": "$config_sha",
  "binary_path": "$binary",
  "binary_sha256": "$binary_sha",
  "python_version": "$version",
  "build": "configure; make; make altinstall",
  "smoke_test": "passed",
  "required_extensions": ["_dbm", "_decimal"],
  "built_modules_report": "$workdir/built-modules.json",
  "installed_modules_report": "$workdir/installed-modules.json",
  "full_test": "$(if ((full_tests)); then printf passed; else printf not_run; fi)",
  "full_test_command": "$test_command",
  "full_test_scope": "$test_scope",
  "full_test_log": "$test_log",
  "full_test_report": "$test_report",
  "result": "passed"
}
EOF
printf 'Success: %s\nEvidence: %s\n' "$binary" "$workdir/build-evidence.json"
