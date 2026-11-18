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
Docs: https://docs.python.org/3/using/unix.html
Installs only inside WORKDIR/install; never modifies /usr/bin/python3.
USAGE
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
toolchain_clone_pinned python https://github.com/python/cpython.git "$commit" "$source" ||
  die "Official CPython checkout or SHA validation failed"
mkdir -p "$build" "$install"
printf 'CPython pinned source SHA: %s\n' "$commit"
(
  cd "$build"
  # Out-of-tree build, with the same hardened compiler and linker profile.
  env CFLAGS="$BUILD_CC_OPT" LDFLAGS="$BUILD_LD_OPT" \
    "$source/configure" "--prefix=$install" --with-ensurepip=no
  make -j"$jobs"
  ./python -c 'import sys, ssl, sqlite3, zlib, bz2, lzma, hashlib; assert sys.version_info >= (3, 10)'
  if ((full_tests)); then
    ./python -m test -j"$jobs"
  fi
  # Official docs recommend altinstall to protect the system's python3.
  make altinstall
)
version="$("$build/python" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')" ||
  die "Cannot read built CPython version"
[[ "$version" =~ ^3\.[0-9]+$ ]] || die "Unexpected interpreter version: $version"
binary="$install/bin/python$version"
[[ -x "$binary" ]] || die "make altinstall did not create $binary"
"$binary" -c 'import ssl, sqlite3, zlib, bz2, lzma, hashlib; print("official-python-build-ok")' ||
  die "Installed CPython lacks required modules (inspect build dependencies)"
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
  "full_test": "$(if ((full_tests)); then printf passed; else printf not_run; fi)",
  "result": "passed"
}
EOF
printf 'Success: %s\nEvidence: %s\n' "$binary" "$workdir/build-evidence.json"
