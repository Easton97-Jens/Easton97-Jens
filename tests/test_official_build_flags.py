import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/verify-official-build-flags.py"
spec = importlib.util.spec_from_file_location("official_build_options", SCRIPT)
assert spec is not None
assert spec.loader is not None
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class OfficialBuildFlagTests(unittest.TestCase):
    def test_module_names_exist_in_locked_sources(self):
        groups = module.read_groups(ROOT / ".deps/build-flags.conf")
        deps = module.pinned_dependencies(ROOT / ".deps/deps.lock")
        keys = {name.split("=", 1)[0] for group in
                ("NGINX_BASE_OPTIONS", "NGINX_PATH_OPTIONS")
                for _, name in groups[group]}
        count, selected = module.verify_config(groups, keys, deps)
        self.assertGreater(count, 20)
        self.assertGreater(selected, 5)

    def test_optional_modules_are_selected_without_deprecated_ipv6_option(self):
        groups = module.read_groups(ROOT / ".deps/build-flags.conf")
        enabled = {option for selected, option in groups["NGINX_BASE_OPTIONS"]
                   if selected}
        requested = {"--with-http_gunzip_module",
                     "--with-http_geoip_module", "--with-stream_geoip_module"}
        self.assertTrue(requested.issubset(enabled), requested - enabled)
        self.assertNotIn("--with-ipv6", enabled)

    def test_reject_unknown_core_flag(self):
        groups = module.read_groups(ROOT / ".deps/build-flags.conf")
        deps = module.pinned_dependencies(ROOT / ".deps/deps.lock")
        keys = {name.split("=", 1)[0] for group in
                ("NGINX_BASE_OPTIONS", "NGINX_PATH_OPTIONS")
                for _, name in groups[group]}
        groups["NGINX_BASE_OPTIONS"].append((0, "--with-nonexistent-module"))
        with self.assertRaises(SystemExit):
            module.verify_config(groups, keys, deps)

    def test_cpp_test_stays_disallowed(self):
        groups = module.read_groups(ROOT / ".deps/build-flags.conf")
        deps = module.pinned_dependencies(ROOT / ".deps/deps.lock")
        keys = {name.split("=", 1)[0] for group in
                ("NGINX_BASE_OPTIONS", "NGINX_PATH_OPTIONS")
                for _, name in groups[group]}
        groups["NGINX_BASE_OPTIONS"] = [
            (1, option) if option == "--with-cpp_test_module" else (status, option)
            for status, option in groups["NGINX_BASE_OPTIONS"]]
        with self.assertRaises(SystemExit):
            module.verify_config(groups, keys, deps)


if __name__ == "__main__":
    unittest.main()
