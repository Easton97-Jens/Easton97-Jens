import pathlib
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest


# Exercise the adapter on pinned source fragments. The C++ fixture compiles its
# injected configuration with minimal dependencies, not the full upstream library.
ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/build-openappsec-native.sh"
ORIGINAL_CXX_FLAGS = 'set(CMAKE_CXX_FLAGS "${CMAKE_CXX_FLAGS} -fPIC -Wno-terminate")\n'
UPSTREAM_FILES = {
    "CMakeLists.txt": ORIGINAL_CXX_FLAGS
    + "find_package(Brotli REQUIRED MODULE)\n"
    + "add_subdirectory(docker)\nadd_subdirectory(nodes)\n",
    "core/CMakeLists.txt": "add_subdirectory(shmem_ipc)\n",
    "attachments/CMakeLists.txt": "add_subdirectory(nano_attachment)\n",
    "core/compression/CMakeLists.txt":
        "target_link_libraries(osrc_compression_utils\n    ${Brotli_LIBRARIES}\n)\n",
    "attachments/nginx/ngx_module/CMakeLists.txt":
        "CREATE_INCLUDE_LIST(NGX_INCLUDES)\nREAD_COMPILE_FLAGS(CC_FLAG_LIST)\n",
    "attachments/nginx/ngx_module/ngx_cp_utils.c": textwrap.dedent("""\
        #include <cstdlib>
        #include <cstring>

        static const char web_response_page_format[] = "title body uuid";

        static void
        initialize_web_response_data()
        {
            char *title_pos = NULL;
            char *body_pos = NULL;
            char *uuid_pos = NULL;

            title_pos = std::strstr(web_response_page_format, "title");
            body_pos = std::strstr(web_response_page_format, "body");
            uuid_pos = std::strstr(web_response_page_format, "uuid");
            if (std::strcmp(title_pos, "title body uuid") != 0 ||
                std::strcmp(body_pos, "body uuid") != 0 ||
                std::strcmp(uuid_pos, "uuid") != 0) {
                std::exit(7);
            }
        }
        """),
    "external/cereal/archives/json.hpp": textwrap.dedent("""\
        #include <cereal/cereal.hpp>
        #include <cereal/details/util.hpp>

        namespace cereal
        {
          struct RapidJSONException : Exception
          { RapidJSONException( const char * what_ ) : Exception( what_ ) {} };
        }

        // Override rapidjson assertions to throw exceptions by default
        #ifndef CEREAL_RAPIDJSON_ASSERT
        #define CEREAL_RAPIDJSON_ASSERT(x) if(!(x)){ \\
          throw ::cereal::RapidJSONException("rapidjson internal assertion failure: " #x); }
        #define RAPIDJSON_ASSERT(x) CEREAL_RAPIDJSON_ASSERT(x)
        #endif // RAPIDJSON_ASSERT
        """),
}

ASSERTION_PROBE = textwrap.dedent("""\
    #include <cereal/archives/json.hpp>
    #include "attachments/nginx/ngx_module/ngx_cp_utils.c"

    void invariant(bool condition) noexcept {
        RAPIDJSON_NOEXCEPT_ASSERT(condition);
    }
    static_assert(noexcept(invariant(true)), "invariant must remain noexcept");

    int main(int argc, char **) {
        std::set_terminate([]() noexcept { std::_Exit(42); });
        if (argc > 1) {
            invariant(false);
            return 3;
        }
        int evaluations = 0;
        const int expression = (RAPIDJSON_NOEXCEPT_ASSERT(++evaluations == 1), 9);
        if (evaluations != 1 || expression != 9) {
            return 4;
        }
        bool caught_invariant = false;
        try {
            RAPIDJSON_NOEXCEPT_ASSERT(false);
        } catch (const cereal::RapidJSONException &) {
            caught_invariant = true;
        }
        if (!caught_invariant) {
            return 6;
        }
        initialize_web_response_data();
        try {
            RAPIDJSON_ASSERT(false);
        } catch (const cereal::RapidJSONException &) {
            return 0;
        }
        return 5;
    }
    """)


class OpenAppsecAdapterTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.source = pathlib.Path(self.temporary.name) / "attachment"
        for relative, content in UPSTREAM_FILES.items():
            self.write(relative, content)
        script = SCRIPT.read_text()
        self.adapter = script.split("<<'PY'\n", 1)[1].split("\nPY\n", 1)[0]

    def write(self, relative, content):
        path = self.source / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)

    def snapshot(self):
        return {relative: (self.source / relative).read_bytes() for relative in UPSTREAM_FILES}

    def apply_adapter(self):
        return subprocess.run(
            [sys.executable, "-", str(self.source), "-Wl,-z,relro,-z,now"],
            input=self.adapter, capture_output=True, text=True,
        )

    def test_adapter_applies_all_changes_and_is_idempotent(self):
        original = self.snapshot()
        result = self.apply_adapter()
        self.assertEqual(result.returncode, 0, result.stderr)
        adapted = self.snapshot()
        self.assertEqual({name for name in original if original[name] != adapted[name]},
                         set(UPSTREAM_FILES))
        self.assertNotIn(b"-Wno-terminate", adapted["CMakeLists.txt"])
        self.assertIn(b'${CMAKE_CXX_FLAGS} -fPIC', adapted["CMakeLists.txt"])
        repeated = self.apply_adapter()
        self.assertEqual(repeated.returncode, 0, repeated.stderr)
        self.assertEqual(self.snapshot(), adapted)

    def test_adapter_rejects_upstream_drift_before_writing_any_file(self):
        changes = (
            ("CMakeLists.txt", "-Wno-terminate", "-Wno-future-option"),
            ("attachments/nginx/ngx_module/ngx_cp_utils.c",
             "char *uuid_pos = NULL;", "char *uuid_pos = unexpected_initializer;"),
            ("external/cereal/archives/json.hpp",
             "#define RAPIDJSON_ASSERT(x) CEREAL_RAPIDJSON_ASSERT(x)",
             "#define RAPIDJSON_ASSERT(x) changed_assertion(x)"),
        )
        for relative, before, after in changes:
            with self.subTest(path=relative):
                self.write(relative, UPSTREAM_FILES[relative].replace(before, after))
                snapshot = self.snapshot()
                result = self.apply_adapter()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(relative, result.stderr)
                self.assertIn("review the native adapter", result.stderr)
                self.assertEqual(self.snapshot(), snapshot)
                self.write(relative, UPSTREAM_FILES[relative])

    def test_adapter_rejects_mixed_original_and_adapted_fragments(self):
        result = self.apply_adapter()
        self.assertEqual(result.returncode, 0, result.stderr)
        path = self.source / "CMakeLists.txt"
        path.write_text(path.read_text() + ORIGINAL_CXX_FLAGS)
        snapshot = self.snapshot()
        rejected = self.apply_adapter()
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("Ambiguous native source adapter", rejected.stderr)
        self.assertEqual(self.snapshot(), snapshot)

    @unittest.skipUnless(shutil.which("g++"), "g++ is required for the assertion contract probe")
    def test_adapted_assertions_and_const_positions_in_debug_and_release(self):
        result = self.apply_adapter()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.write("external/cereal/cereal.hpp",
                   "#include <stdexcept>\nnamespace cereal { using Exception = std::runtime_error; }\n")
        self.write("external/cereal/details/util.hpp", "// Minimal dependency for the assertion fixture.\n")
        self.write("assertion-probe.cpp", ASSERTION_PROBE)
        for mode, flags in (("debug", []), ("release", ["-DNDEBUG"])):
            with self.subTest(mode=mode):
                binary = self.source / ("assertion-probe-" + mode)
                compiled = subprocess.run(
                    [shutil.which("g++"), "-std=c++11", "-Wall", "-Wextra", "-Werror",
                     "-Werror=terminate", *flags, "-I", str(self.source / "external"),
                     str(self.source / "assertion-probe.cpp"), "-o", str(binary)],
                    capture_output=True, text=True,
                )
                self.assertEqual(compiled.returncode, 0, compiled.stderr)
                normal = subprocess.run([str(binary)], capture_output=True, text=True)
                self.assertEqual(normal.returncode, 0, normal.stderr)
                rejected = subprocess.run([str(binary), "reject"], capture_output=True, text=True)
                self.assertEqual(rejected.returncode, 42, rejected.stderr)


if __name__ == "__main__":
    unittest.main()
