#!/usr/bin/env bash
# Select system tools, verified self-built binaries or pinned official source builds.
toolchain_error() { printf 'Toolchain error: %s\n' "$*" >&2; return 1; }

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
  git -C "$dest" diff --quiet && git -C "$dest" diff --cached --quiet ||
    { toolchain_error "$name checkout contains unreviewed changes"; return 1; }
}

toolchain_prepare() {
  local workdir="$1" shim="$workdir/toolchains/bin" go_bin="" python_bin="" name
  # Keep compiler objects outside the NGINX build-profile scan directory.
  local sources="$workdir/../toolchain-sources" install="$workdir/../python-toolchain-install"
  mkdir -p "$shim"
  for name in go python3; do
    if [[ -e "$shim/$name" && ! -L "$shim/$name" ]]; then
      toolchain_error "Refusing to replace unmanaged $shim/$name"
      return 1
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
      [[ "$GO_BOOTSTRAP_ROOT" == /* && -x "$GO_BOOTSTRAP_ROOT/bin/go" ]] ||
        { toolchain_error "Go source mode requires GO_BOOTSTRAP_ROOT"; return 1; }
      toolchain_clone_pinned go https://github.com/golang/go.git "$GO_SOURCE_COMMIT" "$sources/go" ||
        return 1
      if [[ ! -x "$sources/go/bin/go" ]]; then
        (cd "$sources/go/src" &&
          env GOROOT_BOOTSTRAP="$GO_BOOTSTRAP_ROOT" GOTOOLCHAIN=local bash ./make.bash) || return 1
      fi
      go_bin="$sources/go/bin/go"
      export GOROOT="$sources/go" ;;
  esac
  case "$PYTHON_MODE" in
    system) command -v python3 >/dev/null ||
      { toolchain_error "python3 missing"; return 1; } ;;
    custom)
      [[ "$PYTHON_CUSTOM_BIN" == /* && -x "$PYTHON_CUSTOM_BIN" ]] ||
        { toolchain_error "PYTHON_CUSTOM_BIN must be an absolute executable"; return 1; }
      python_bin="$PYTHON_CUSTOM_BIN" ;;
    source)
      toolchain_clone_pinned python https://github.com/python/cpython.git "$PYTHON_SOURCE_COMMIT" "$sources/cpython" ||
        return 1
      if [[ ! -x "$install/bin/python3" ]]; then
        (cd "$sources/cpython" &&
          env CFLAGS="${CFLAGS:-$BUILD_CC_OPT}" LDFLAGS="${LDFLAGS:-$BUILD_LD_OPT}" \
          ./configure "--prefix=$install" --with-ensurepip=no &&
          make -j"$(nproc)" && make install) || return 1
      fi
      python_bin="$install/bin/python3" ;;
  esac
  if [[ -n "$go_bin" ]]; then
    "$go_bin" version || { toolchain_error "Selected Go does not run"; return 1; }
    ln -s -- "$go_bin" "$shim/go" || return 1
  fi
  if [[ -n "$python_bin" ]]; then
    "$python_bin" -c 'import sys; assert sys.version_info >= (3, 10)' ||
      { toolchain_error "Selected Python does not run or is too old"; return 1; }
    ln -s -- "$python_bin" "$shim/python3" || return 1
  fi
  export PATH="$shim:$PATH"
  printf 'Go mode: %s; Python mode: %s\n' "$GO_MODE" "$PYTHON_MODE"
  command -v python3
  python3 --version
  if [[ "$GO_MODE" != system ]]; then command -v go; go version; fi
}
