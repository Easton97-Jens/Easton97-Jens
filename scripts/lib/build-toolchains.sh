#!/usr/bin/env bash
# Select system tools, verified self-built binaries or pinned official source builds.
toolchain_error() { printf 'Toolchain error: %s\n' "$*" >&2; return 1; }

# Go carries narrowly pinned source corrections. The helper verifies their
# complete pre/postimages and rejects every unrelated tracked modification.
toolchain_go_source_provenance() {
  local mode="$1" source_dir="$2" sha="$3" helper_dir
  helper_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)" || return 1
  python3 "$helper_dir/apply-go-source-patches.py" \
    "--$mode" --source "$source_dir" --commit "$sha"
}

toolchain_clone_pinned() {
  local name="$1" origin="$2" sha="$3" dest="$4" head actual
  [[ "$sha" =~ ^[a-fA-F0-9]{40}$ ]] ||
    { toolchain_error "$name source mode needs an exact 40-digit Git SHA"; return 1; }
  if [[ -e "$dest" ]]; then
    [[ -d "$dest/.git" ]] ||
      { toolchain_error "$name checkout is not a Git repository"; return 1; }
  else
    mkdir -p "$(dirname "$dest")"
    git init -q "$dest" || return 1
    git -C "$dest" remote add origin "$origin" || return 1
    git -C "$dest" fetch --depth=1 origin "$sha" || return 1
    git -C "$dest" checkout -q --detach "$sha" || return 1
  fi
  head="$(git -C "$dest" rev-parse HEAD)" || return 1
  actual="$(git -C "$dest" remote get-url origin)" || return 1
  [[ "$head" == "$sha" && "$actual" == "$origin" ]] ||
    { toolchain_error "$name source revision/origin differs from pinned official code"; return 1; }
  if [[ "$name" == go ]]; then
    toolchain_go_source_provenance apply "$dest" "$sha" >/dev/null || return 1
  elif ! git -C "$dest" diff --quiet || ! git -C "$dest" diff --cached --quiet; then
    toolchain_error "$name checkout contains unreviewed changes"
    return 1
  fi
}

# Cached source binaries must still match the pinned source, selected config and digest.
toolchain_verify_cache() {
  local evidence="$1" component="$2" sha="$3" binary="$4" conf="$5" provenance
  python3 - "$evidence" "$component" "$sha" "$binary" "$conf" <<'PY' || return 1
import hashlib
import json
from pathlib import Path
import sys

evidence, component, sha, binary, config = sys.argv[1:]
sources = {"go": "https://go.googlesource.com/go",
           "python": "https://github.com/python/cpython.git"}
data = json.loads(Path(evidence).read_text(encoding="utf-8"))
artifact = Path(binary)
try:
    resolved = artifact.resolve(strict=True)
    expected = Path(data["binary_path"]).resolve(strict=True)
except (OSError, KeyError):
    raise SystemExit("Toolchain cache: binary path missing")
if (not resolved.is_file() or
    not resolved.is_relative_to(Path(evidence).resolve().parent) or
    resolved != expected):
    raise SystemExit("Toolchain cache: external or unexpected binary target")
digest = hashlib.sha256(resolved.read_bytes()).hexdigest()
config_digest = hashlib.sha256(Path(config).read_bytes()).hexdigest()
if (data.get("component") != component or
    data.get("source_url") != sources[component] or
    data.get("source_commit") != sha or
    data.get("config_sha256") != config_digest or
    data.get("binary_sha256") != digest or
    data.get("result") != "passed" or
    data.get("smoke_test") != "passed"):
    raise SystemExit("Toolchain cache: source/flag/binary proof mismatch")
PY
  if [[ "$component" == go ]]; then
    provenance="$(toolchain_go_source_provenance verify \
      "$(dirname "$evidence")/source" "$sha")" || return 1
    python3 - "$evidence" "$provenance" <<'PY' || return 1
import json
from pathlib import Path
import sys

data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
if data.get("source_patches") != json.loads(sys.argv[2]):
    raise SystemExit("Toolchain cache: Go source-patch proof mismatch; rebuild required")
PY
  fi
  if [[ "$component" == python ]]; then
    # A cached binary must also satisfy the current runtime extension contract.
    "$binary" -I - <<'PY'
import _dbm
import _decimal
import decimal
from pathlib import Path
import tempfile

if decimal.Decimal is not _decimal.Decimal:
    raise SystemExit("Toolchain cache: decimal is not using the native extension")
if decimal.Decimal("0.1") + decimal.Decimal("0.2") != decimal.Decimal("0.3"):
    raise SystemExit("Toolchain cache: decimal arithmetic failed")
with tempfile.TemporaryDirectory(prefix="python-cache-dbm-") as directory:
    path = str(Path(directory) / "probe")
    with _dbm.open(path, "c") as database:
        database[b"probe"] = b"verified"
    with _dbm.open(path, "r") as database:
        if database[b"probe"] != b"verified":
            raise SystemExit("Toolchain cache: DBM roundtrip failed")
PY
  fi
}

toolchain_prepare() {
  local workdir="$1" shim name go_bin="" python_bin=""
  # Bash expands assignments in one local command before earlier names are set.
  shim="$workdir/toolchains/bin"
  local helper_dir repo_root base go_work py_work config_hash
  helper_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  repo_root="$(cd "$helper_dir/../.." && pwd)"
  config_hash="$(sha256sum "$repo_root/.deps/build-flags.conf")"
  config_hash="${config_hash%% *}"
  base="$(dirname "$workdir")/toolchain-sources"
  go_work="$base/go-$GO_SOURCE_COMMIT-${config_hash:0:12}"
  py_work="$base/python-$PYTHON_SOURCE_COMMIT-${config_hash:0:12}"
  mkdir -p "$shim"
  for name in go python3; do
    if [[ -e "$shim/$name" && ! -L "$shim/$name" ]]; then
      toolchain_error "Refusing to replace unmanaged $shim/$name"; return 1
    fi
    if [[ -L "$shim/$name" ]]; then rm -f -- "$shim/$name"; fi
  done
  case "$GO_MODE" in
    system) : ;;
    custom)
      [[ "$GO_CUSTOM_BIN" == /* && -x "$GO_CUSTOM_BIN" ]] ||
        { toolchain_error "GO_CUSTOM_BIN must be an absolute executable"; return 1; }
      go_bin="$GO_CUSTOM_BIN" ;;
    source)
      [[ "$GO_SOURCE_COMMIT" =~ ^[a-fA-F0-9]{40}$ ]] ||
        { toolchain_error "Go source mode needs an exact 40-digit Git SHA"; return 1; }
      if [[ "$GO_BOOTSTRAP_ROOT" != none && "$GO_BOOTSTRAP_ROOT" != auto ]]; then
        [[ "$GO_BOOTSTRAP_ROOT" == /* && -x "$GO_BOOTSTRAP_ROOT/bin/go" ]] ||
          { toolchain_error "GOROOT_BOOTSTRAP must contain bin/go"; return 1; }
      fi
      if [[ -e "$go_work/source/bin/go" || -e "$go_work/build-evidence.json" ]]; then
        toolchain_verify_cache "$go_work/build-evidence.json" go "$GO_SOURCE_COMMIT" \
          "$go_work/source/bin/go" "$repo_root/.deps/build-flags.conf" || return 1
      else
        bash "$repo_root/scripts/build-go-official.sh" \
          --commit "$GO_SOURCE_COMMIT" --workdir "$go_work" \
          --bootstrap-root "$GO_BOOTSTRAP_ROOT" || return 1
        toolchain_verify_cache "$go_work/build-evidence.json" go "$GO_SOURCE_COMMIT" \
          "$go_work/source/bin/go" "$repo_root/.deps/build-flags.conf" || return 1
      fi
      toolchain_clone_pinned go https://go.googlesource.com/go \
        "$GO_SOURCE_COMMIT" "$go_work/source" || return 1
      go_bin="$go_work/source/bin/go"
      export GOROOT="$go_work/source" ;;
    *) toolchain_error "Invalid GO_MODE=$GO_MODE"; return 1 ;;
  esac
  case "$PYTHON_MODE" in
    system)
      command -v python3 >/dev/null ||
        { toolchain_error "python3 missing"; return 1; } ;;
    custom)
      [[ "$PYTHON_CUSTOM_BIN" == /* && -x "$PYTHON_CUSTOM_BIN" ]] ||
        { toolchain_error "PYTHON_CUSTOM_BIN must be an absolute executable"; return 1; }
      python_bin="$PYTHON_CUSTOM_BIN" ;;
    source)
      [[ "$PYTHON_SOURCE_COMMIT" =~ ^[a-fA-F0-9]{40}$ ]] ||
        { toolchain_error "Python source mode needs an exact 40-digit Git SHA"; return 1; }
      if [[ -e "$py_work/install/bin/python3" || -e "$py_work/build-evidence.json" ]]; then
        toolchain_verify_cache "$py_work/build-evidence.json" python "$PYTHON_SOURCE_COMMIT" \
          "$py_work/install/bin/python3" "$repo_root/.deps/build-flags.conf" || return 1
      else
        bash "$repo_root/scripts/build-python-official.sh" \
          --commit "$PYTHON_SOURCE_COMMIT" --workdir "$py_work" \
          --jobs "${JOBS:-$(nproc)}" || return 1
        toolchain_verify_cache "$py_work/build-evidence.json" python "$PYTHON_SOURCE_COMMIT" \
          "$py_work/install/bin/python3" "$repo_root/.deps/build-flags.conf" || return 1
      fi
      toolchain_clone_pinned python https://github.com/python/cpython.git \
        "$PYTHON_SOURCE_COMMIT" "$py_work/source" || return 1
      python_bin="$py_work/install/bin/python3" ;;
    *) toolchain_error "Invalid PYTHON_MODE=$PYTHON_MODE"; return 1 ;;
  esac
  if [[ -n "$go_bin" ]]; then
    [[ -x "$go_bin" ]] || { toolchain_error "Selected Go is not executable"; return 1; }
    "$go_bin" version || { toolchain_error "Selected Go failed version check"; return 1; }
    ln -s -- "$go_bin" "$shim/go" || return 1
  fi
  if [[ -n "$python_bin" ]]; then
    [[ -x "$python_bin" ]] ||
      { toolchain_error "Selected Python is not executable"; return 1; }
    "$python_bin" -c 'import sys; assert sys.version_info >= (3, 10)' ||
      { toolchain_error "Selected Python failed version check"; return 1; }
    ln -s -- "$python_bin" "$shim/python3" || return 1
  fi
  export PATH="$shim:$PATH"
  hash -r
  printf 'Go mode: %s; Python mode: %s\n' "$GO_MODE" "$PYTHON_MODE"
  command -v python3
  python3 --version
  if [[ "$GO_MODE" != system ]]; then command -v go; go version; fi
}
