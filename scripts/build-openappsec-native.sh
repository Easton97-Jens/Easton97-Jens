#!/usr/bin/env bash
# Sourced by build-nginx.sh. This builds the NGINX attachment, not the agent.
# Reviewed upstream: openappsec/attachment@4c88f6389e301fd1958b0448f0e0ce01888a20c5.

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  printf '%s\n' 'Use scripts/build-nginx.sh openappsec to run this helper.' >&2
  exit 2
fi

step_openappsec() (
  set -euo pipefail
  local variable
  for variable in WORKDIR PREFIX OPENSSL_PREFIX APPSEC_PREFIX CC CXX HARDEN_CC_FLAGS HARDEN_LD_FLAGS JOBS CI_DIR; do
    [[ -n "${!variable:-}" ]] || { printf 'Missing build variable: %s\n' "$variable" >&2; exit 1; }
  done
  declare -F log die install_stage >/dev/null || {
    printf '%s\n' 'The main build script must define log, die and install_stage.' >&2
    exit 1
  }
  (( EUID != 0 )) || die 'Compile open-appsec as an unprivileged user.'
  [[ "$JOBS" =~ ^[1-9][0-9]*$ ]] || die 'JOBS must be a positive integer.'
  [[ "$APPSEC_PREFIX" == /* && "$APPSEC_PREFIX" != / ]] || die 'APPSEC_PREFIX must be an absolute installation directory.'
  [[ "$PREFIX" == /* && "$PREFIX" != / ]] || die 'PREFIX must be an absolute installation directory.'

  local source_dir="$WORKDIR/openappsec-attachment"
  local nginx_source="$WORKDIR/nginx"
  local nginx_bin="${NGINX_BIN:-$PREFIX/sbin/nginx}"
  [[ -f "$source_dir/CMakeLists.txt" ]] || die "Missing pinned attachment source: $source_dir"
  [[ -f "$nginx_source/objs/ngx_auto_config.h" && -f "$nginx_source/objs/ngx_auto_headers.h" ]] ||
    die 'Configure NGINX before building its open-appsec attachment.'
  [[ -f "$OPENSSL_PREFIX/include/openssl/ssl.h" && -f "$nginx_source/objs/lib/pcre/src/pcre2.h" ]] ||
    die 'Build the matching private OpenSSL and PCRE2 headers before the attachment.'
  [[ -x "$nginx_bin" ]] || die "Install the matching NGINX binary first: $nginx_bin"
  mkdir -p "$CI_DIR"

  # Apply only reviewed, exact source edits. Re-running is harmless, while a
  # changed upstream fragment fails instead of silently skipping an adapter.
  # The configured NGINX headers retain its module ABI and feature selection.
  python3 - "$source_dir" "$HARDEN_LD_FLAGS" <<'PY'
import pathlib
import re
import shlex
import sys

source = pathlib.Path(sys.argv[1])
link_flags = " ".join(shlex.split(sys.argv[2]))
if re.search(r"(?:^|[\s,])(?:-pie|-static-pie|--no-undefined|-zdefs|defs)(?:$|[\s,])", link_flags):
    raise SystemExit("HARDEN_LD_FLAGS must omit PIE and undefined-symbol rejection for the NGINX host module")

edits = {
    "CMakeLists.txt": [
        (
            'set(CMAKE_CXX_FLAGS "${CMAKE_CXX_FLAGS} -fPIC -Wno-terminate")\n',
            'set(CMAKE_CXX_FLAGS "${CMAKE_CXX_FLAGS} -fPIC")\n',
        ),
        (
            "find_package(Brotli REQUIRED MODULE)\n",
            "find_package(Brotli REQUIRED MODULE)\nfind_package(ZLIB REQUIRED)\n",
        ),
        (
            "add_subdirectory(docker)\nadd_subdirectory(nodes)\n",
            "# Native attachment: Docker packaging and agent nodes are built separately.\n",
        ),
    ],
    "core/CMakeLists.txt": [
        (
            "add_subdirectory(shmem_ipc)\n",
            "# Native NGINX attachment uses shmem_ipc_2; the legacy IPC target is unused.\n",
        ),
    ],
    "attachments/CMakeLists.txt": [
        (
            "add_subdirectory(nano_attachment)\n",
            "# Native NGINX attachment does not depend on the separate Nano attachment.\n",
        ),
    ],
    "core/compression/CMakeLists.txt": [
        (
            "target_link_libraries(osrc_compression_utils\n    ${Brotli_LIBRARIES}\n)",
            "target_link_libraries(osrc_compression_utils\n    ${Brotli_LIBRARIES}\n    ZLIB::ZLIB\n)",
        ),
    ],
    "attachments/nginx/ngx_module/CMakeLists.txt": [
        (
            "CREATE_INCLUDE_LIST(NGX_INCLUDES)\nREAD_COMPILE_FLAGS(CC_FLAG_LIST)",
            '''# Native build: use the actual configured source tree and retain all
# hardening options supplied through CMAKE_C_FLAGS/CMAKE_CXX_FLAGS.
if(NOT IS_ABSOLUTE "${NGINX_SOURCE_DIR}" OR
   NOT EXISTS "${NGINX_SOURCE_DIR}/objs/ngx_auto_config.h")
    message(FATAL_ERROR "NGINX_SOURCE_DIR must name the configured NGINX source tree")
endif()
if(NOT IS_ABSOLUTE "${NGINX_OPENSSL_INCLUDE_DIR}" OR
   NOT EXISTS "${NGINX_OPENSSL_INCLUDE_DIR}/openssl/ssl.h" OR
   NOT EXISTS "${NGINX_SOURCE_DIR}/objs/lib/pcre/src/pcre2.h")
    message(FATAL_ERROR "Matching private OpenSSL and PCRE2 headers are required")
endif()
set(NGX_INCLUDES
    "${NGINX_OPENSSL_INCLUDE_DIR}"
    "${NGINX_SOURCE_DIR}/objs/lib/pcre/src"
    "${NGINX_SOURCE_DIR}"
    "${NGINX_SOURCE_DIR}/src"
    "${NGINX_SOURCE_DIR}/src/core"
    "${NGINX_SOURCE_DIR}/src/event"
    "${NGINX_SOURCE_DIR}/src/event/modules"
    "${NGINX_SOURCE_DIR}/src/event/quic"
    "${NGINX_SOURCE_DIR}/src/http"
    "${NGINX_SOURCE_DIR}/src/http/v2"
    "${NGINX_SOURCE_DIR}/src/http/v3"
    "${NGINX_SOURCE_DIR}/src/http/modules"
    "${NGINX_SOURCE_DIR}/src/stream"
    "${NGINX_SOURCE_DIR}/src/os/unix"
    "${NGINX_SOURCE_DIR}/objs"
)
set(CC_FLAG_LIST "")''',
        ),
    ],
    "attachments/nginx/ngx_module/ngx_cp_utils.c": [
        (
            "initialize_web_response_data()\n{\n"
            "    char *title_pos = NULL;\n    char *body_pos = NULL;\n    char *uuid_pos = NULL;\n",
            "initialize_web_response_data()\n{\n"
            "    const char *title_pos = NULL;\n    const char *body_pos = NULL;\n    const char *uuid_pos = NULL;\n",
        ),
    ],
    "external/cereal/archives/json.hpp": [
        (
            "#ifndef CEREAL_RAPIDJSON_ASSERT\n"
            "#define CEREAL_RAPIDJSON_ASSERT(x) if(!(x)){ \\\n"
            "  throw ::cereal::RapidJSONException(\"rapidjson internal assertion failure: \" #x); }\n"
            "#define RAPIDJSON_ASSERT(x) CEREAL_RAPIDJSON_ASSERT(x)\n"
            "#endif // RAPIDJSON_ASSERT\n",
            "#ifndef CEREAL_RAPIDJSON_ASSERT\n"
            "namespace cereal\n{\n"
            "// Preserve catchable failures; noexcept callers retain C++ termination semantics.\n"
            "inline void rapidjson_assertion_failure(const char *message)\n"
            "{ throw RapidJSONException(message); }\n"
            "}\n"
            "#define CEREAL_RAPIDJSON_ASSERT(x) \\\n"
            "  ((!(x)) ? ::cereal::rapidjson_assertion_failure(\"rapidjson internal assertion failure: \" #x) : static_cast<void>(0))\n"
            "#define RAPIDJSON_ASSERT(x) CEREAL_RAPIDJSON_ASSERT(x)\n"
            "#ifndef RAPIDJSON_ASSERT_THROWS\n#define RAPIDJSON_ASSERT_THROWS\n#endif\n"
            "#ifndef RAPIDJSON_NOEXCEPT_ASSERT\n"
            "// Keep the original assertion checks active even when NDEBUG is defined.\n"
            "#define RAPIDJSON_NOEXCEPT_ASSERT(x) CEREAL_RAPIDJSON_ASSERT(x)\n"
            "#endif\n#endif // RAPIDJSON_ASSERT\n",
        ),
    ],
}

updated = {}
for relative, replacements in edits.items():
    path = source / relative
    text = path.read_text()
    for before, after in replacements:
        if after in text:
            if text.count(after) != 1 or before in text.replace(after, "", 1):
                raise SystemExit(f"Ambiguous native source adapter in {relative}")
            continue
        if text.count(before) != 1:
            raise SystemExit(f"Upstream source changed in {relative}; review the native adapter before rebuilding")
        text = text.replace(before, after, 1)
    updated[path] = text

# Validate every fragment first so a mismatch does not leave a partial edit.
for path, text in updated.items():
    path.write_text(text)
PY

  git -C "$source_dir" diff -- CMakeLists.txt core/CMakeLists.txt \
    attachments/CMakeLists.txt core/compression/CMakeLists.txt \
    attachments/nginx/ngx_module/CMakeLists.txt attachments/nginx/ngx_module/ngx_cp_utils.c \
    external/cereal/archives/json.hpp \
    > "$CI_DIR/openappsec-native-adapter.patch"

  # A fresh build directory prevents stale compiler, ABI or cached dependency
  # choices from a previous NGINX/OpenSSL build entering this module.
  local build_dir stage_root stage_dir upstream_stage
  build_dir="$(mktemp -d "$WORKDIR/openappsec-build.XXXXXX")"
  stage_root="$(mktemp -d "$WORKDIR/openappsec-stage.XXXXXX")"
  upstream_stage="$stage_root/upstream"
  stage_dir="$stage_root/install"
  mkdir -p "$upstream_stage" "$stage_dir"

  # -pie belongs only on executables; -z defs would reject the intentionally
  # unresolved ngx_* symbols that the NGINX host supplies to its module.
  local compile_flags="$HARDEN_CC_FLAGS -fPIC"
  local shared_flags="$HARDEN_LD_FLAGS -Wl,-z,relro,-z,now,-z,noexecstack"
  local build_rpath="$build_dir/core/shmem_ipc_2;$build_dir/core/compression;$build_dir/attachments/nginx/nginx_attachment_util"
  log 'Configure native open-appsec attachment with the matching NGINX headers.'
  cmake -S "$source_dir" -B "$build_dir" \
    -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_C_COMPILER="$CC" \
    -DCMAKE_CXX_COMPILER="$CXX" \
    -DCMAKE_C_FLAGS="$compile_flags" \
    -DCMAKE_CXX_FLAGS="$compile_flags" \
    -DCMAKE_C_FLAGS_RELEASE='-O2 -DNDEBUG' \
    -DCMAKE_CXX_FLAGS_RELEASE='-O2 -DNDEBUG' \
    -DCMAKE_POSITION_INDEPENDENT_CODE=ON \
    -DCMAKE_SHARED_LINKER_FLAGS="$shared_flags" \
    -DCMAKE_MODULE_LINKER_FLAGS="$shared_flags" \
    -DBUILD_SHARED_LIBS=OFF \
    -DCMAKE_EXPORT_COMPILE_COMMANDS=ON \
    -DCMAKE_SKIP_RPATH=OFF \
    -DCMAKE_BUILD_WITH_INSTALL_RPATH=OFF \
    -DCMAKE_BUILD_RPATH="$build_rpath" \
    -DCMAKE_INSTALL_RPATH="$APPSEC_PREFIX/lib" \
    -DCMAKE_INSTALL_RPATH_USE_LINK_PATH=OFF \
    -DCMAKE_INSTALL_PREFIX="$APPSEC_PREFIX" \
    -DNGINX_SOURCE_DIR="$nginx_source" \
    -DNGINX_OPENSSL_INCLUDE_DIR="$OPENSSL_PREFIX/include" \
    -DATTACHMENT_TYPE=nginx 2>&1 | tee "$CI_DIR/openappsec-configure.log"

  cmake --build "$build_dir" --target ngx_module --parallel "$JOBS" --verbose \
    2>&1 | tee "$CI_DIR/openappsec-build.log"
  DESTDIR="$upstream_stage" cmake --install "$build_dir" --config Release \
    2>&1 | tee "$CI_DIR/openappsec-stage.log"

  # Upstream also stages container-packaging copies. Install only the exact
  # native runtime set; never write into /usr/lib or alter the loader cache.
  local library
  for library in libshmem_ipc_2.so libosrc_compression_utils.so libosrc_nginx_attachment_util.so; do
    [[ -f "$upstream_stage$APPSEC_PREFIX/lib/$library" ]] || die "Missing open-appsec runtime library: $library"
    install -D -m 0755 "$upstream_stage$APPSEC_PREFIX/lib/$library" "$stage_dir$APPSEC_PREFIX/lib/$library"
  done
  [[ -f "$upstream_stage$APPSEC_PREFIX/lib/libngx_module.so" ]] || die 'Missing open-appsec NGINX module.'
  install -D -m 0755 "$upstream_stage$APPSEC_PREFIX/lib/libngx_module.so" "$stage_dir$PREFIX/modules/libngx_module.so"
  install -m 0644 "$build_dir/CMakeCache.txt" "$CI_DIR/openappsec-CMakeCache.txt"
  install -m 0644 "$build_dir/compile_commands.json" "$CI_DIR/openappsec-compile_commands.json"
  printf '%s\n' \
    "$PREFIX/modules/libngx_module.so" \
    "$APPSEC_PREFIX/lib/libshmem_ipc_2.so" \
    "$APPSEC_PREFIX/lib/libosrc_compression_utils.so" \
    "$APPSEC_PREFIX/lib/libosrc_nginx_attachment_util.so" > "$CI_DIR/openappsec-artifacts.txt"

  install_stage "$stage_dir"
  log "Installed open-appsec attachment: $PREFIX/modules/libngx_module.so"
)
