"""Exercise the pinned-recipe parser without executing its shell program."""

import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "order-nginx-patches.py"
SPEC = importlib.util.spec_from_file_location("native_nginx_patch_order", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)
order_patches = MODULE.order_patches
RecipeError = MODULE.RecipeError


def recipe(body):
    return '#!/usr/bin/env bash\nver="$main_ver"\n' + body + '\nver=0.65\n'


def apply(key, variable="$main_ver"):
    return f"patch -p1 < $root/patches/nginx/{variable}/nginx-{variable}-{key}.patch || exit 1\n"


class PatchOrderTests(unittest.TestCase):
    def test_inline_comments_do_not_change_patch_selection(self):
        body = recipe(apply("first") + apply("second"))
        with tempfile.TemporaryDirectory(prefix="patch-order-comments-") as directory:
            marker = Path(directory) / "never-created"
            for comment in ("Begründung für diesen Patch", f"$(touch {marker}); # still only text"):
                selected = f"second\t# {comment}\nfirst # Andere Begründung\n"
                with self.subTest(comment=comment):
                    self.assertEqual(MODULE.selected_keys(selected), ["second", "first"])
                    self.assertEqual(order_patches(selected, body, "1.31.8"), ["first", "second"])
                    self.assertFalse(marker.exists())
        with self.assertRaisesRegex(RecipeError, "literal patch key"):
            MODULE.selected_keys("first#no-whitespace\n")
        with self.assertRaisesRegex(RecipeError, "duplicate patch"):
            MODULE.selected_keys("first # one\nfirst\t# another comment\n")

    def test_tls_dependencies_follow_recipe_not_selection_order(self):
        # The order and version predicates mirror the pinned OpenResty recipe
        # 1779c93a7eb5ab5b3c0fc45b9224107db9f3829e, lines 494-519 and 715-718.
        body = apply("ssl_cert_cb_yield")
        body += 'answer=`$root/util/ver-ge "$main_ver" 1.17.1`\n'
        body += 'if [ "$answer" = "N" ]; then\n' + apply("ssl_pending_session")
        body += "else\n" + apply("ssl_sess_cb_yield") + "fi\n"
        body += 'answer=`$root/util/ver-ge "$main_ver" 1.19.9`\n'
        body += 'if [ "$answer" = "Y" ]; then\n' + apply("ssl_client_hello_cb_yield") + "fi\n"
        body += 'answer=`$root/util/ver-ge "$main_ver" 1.27.1`\n'
        body += 'if [ "$answer" = "Y" ]; then\n' + apply("proxy_ssl_verify_cb_yield") + "fi\n"
        body += 'answer=`$root/util/ver-ge "$main_ver" 1.27.1`\n'
        body += 'if [ "$answer" = "Y" ]; then\n' + apply("quic_ssl_lua_yield") + "fi\n"
        selected = "proxy_ssl_verify_cb_yield\nquic_ssl_lua_yield\nssl_cert_cb_yield\nssl_client_hello_cb_yield\nssl_sess_cb_yield\n"
        self.assertEqual(order_patches(selected, recipe(body), "1.31.8"), [
            "ssl_cert_cb_yield", "ssl_sess_cb_yield", "ssl_client_hello_cb_yield",
            "proxy_ssl_verify_cb_yield", "quic_ssl_lua_yield",
        ])

    def test_numeric_version_comparison_and_inactive_selection(self):
        body = 'answer=$($root/util/ver-ge "$main_ver" 1.10.0)\n'
        body += 'if [ "$answer" = "Y" ]; then\n' + apply("new")
        body += "else\n" + apply("old", "$ver") + "fi\n"
        self.assertEqual(order_patches("old\n", recipe(body), "1.9.9"), ["old"])
        self.assertEqual(order_patches("new\n", recipe(body), "1.10.0"), ["new"])
        compiled = recipe(body)
        with self.assertRaisesRegex(RecipeError, "does not apply"):
            order_patches("old\n", compiled, "1.31.8")

    def test_inline_version_comparison_in_elif(self):
        body = 'if [ "$main_ver" = "1.0.0" ]; then\n' + apply("ancient")
        body += 'elif [ `$root/util/ver-ge "$main_ver" 1.15.0` = "Y" ]; then\n'
        body += apply("current") + "else\n" + apply("intermediate") + "fi\n"
        self.assertEqual(order_patches("current\n", recipe(body), "1.31.8"), ["current"])

    def test_inactive_dynamic_loop_does_not_poison_known_recipe(self):
        body = 'if [ "$main_ver" = "1.27.1" ]; then\n'
        body += "for cve in 1 2; do\n" + apply("CVE-$cve") + "done\nfi\n"
        body += apply("active")
        self.assertEqual(order_patches("active\n", recipe(body), "1.31.8"), ["active"])

    def test_copied_patch_alias_is_ordered_at_application(self):
        body = "cp $root/patches/nginx/$ver/nginx-$ver-server_header.patch server_header.patch || exit 1\n"
        body += apply("before_header")
        body += "patch -p1 < server_header.patch || exit 1\n" + apply("after_header")
        self.assertEqual(order_patches("after_header\nserver_header\nbefore_header\n", recipe(body), "1.31.8"),
                         ["before_header", "server_header", "after_header"])

    def test_copy_alone_is_not_a_patch_application(self):
        body = apply("normal")
        body += "cp $root/patches/nginx/$ver/nginx-$ver-no_pool.patch ./nginx-no_pool.patch || exit 1\n"
        compiled = recipe(body)
        with self.assertRaisesRegex(RecipeError, "only copied, never applied"):
            order_patches("no_pool\n", compiled, "1.31.8")

    def test_braced_variables_and_quoted_paths(self):
        body = 'patch -p1 < "${root}/patches/nginx/${main_ver}/nginx-${main_ver}-quoted.patch"\n'
        self.assertEqual(order_patches("quoted\n", recipe(body), "1.31.8"), ["quoted"])

    def test_explicit_extras_use_virtual_recipe_anchors(self):
        body = apply("first") + apply("resolver_conf_parsing") + apply("safe_resolver_ipv6_option")
        selected = "resolver_hosts\nsafe_resolver_ipv6_option\ninitialize_quic_transport_id_variable\n"
        rules = "initialize_quic_transport_id_variable before *\nresolver_hosts after resolver_conf_parsing\n"
        self.assertEqual(order_patches(selected, recipe(body), "1.31.8", rules), [
            "initialize_quic_transport_id_variable", "resolver_hosts", "safe_resolver_ipv6_option",
        ])

    def test_unknown_extra_anchor_is_rejected(self):
        body = recipe(apply("normal"))
        with self.assertRaisesRegex(RecipeError, "anchor missing has no active"):
            order_patches("extra\n", body, "1.31.8", "extra after missing\n")

    def test_upstream_adoption_requires_review_of_extra_rule(self):
        body = recipe(apply("adopted"))
        with self.assertRaisesRegex(RecipeError, "obsolete extra-order"):
            order_patches("adopted\n", body, "1.31.8", "adopted before *\n")

    def test_explicit_extra_cannot_override_version_exclusion(self):
        body = 'answer=`$root/util/ver-ge "$main_ver" 1.7.1`\n'
        body += 'if [ "$answer" = "N" ]; then\n' + apply("old") + "fi\n"
        compiled = recipe(body)
        with self.assertRaisesRegex(RecipeError, "does not apply"):
            order_patches("old\n", compiled, "1.31.8", "old before *\n")

    def test_unknown_selected_patch_fails(self):
        body = recipe(apply("known"))
        with self.assertRaisesRegex(RecipeError, "not present in recipe"):
            order_patches("absent\n", body, "1.31.8")

    def test_duplicate_selected_key_fails(self):
        body = recipe(apply("known"))
        with self.assertRaisesRegex(RecipeError, "duplicate patch"):
            order_patches("known\nknown\n", body, "1.31.8")

    def test_repeated_active_application_is_ambiguous(self):
        body = recipe(apply("known") + apply("known"))
        with self.assertRaisesRegex(RecipeError, "ambiguous repeated application"):
            order_patches("known\n", body, "1.31.8")

    def test_same_name_in_exclusive_branches_is_unambiguous(self):
        body = 'if [ "$main_ver" = "1.31.8" ]; then\n' + apply("known")
        body += "else\n" + apply("known") + "fi\n"
        self.assertEqual(order_patches("known\n", recipe(body), "1.31.8"), ["known"])

    def test_unrecognized_active_control_flow_fails(self):
        for prefix, suffix in (("if command -v unknown; then\n", "fi\n"),
                               ("for value in one two; do\n", "done\n")):
            body = recipe(prefix + apply("known") + suffix)
            with self.subTest(prefix=prefix), self.assertRaisesRegex(RecipeError, "cannot determine"):
                order_patches("known\n", body, "1.31.8")

    def test_recipe_shell_commands_are_never_executed(self):
        with tempfile.TemporaryDirectory(prefix="patch-order-test-") as directory:
            marker = Path(directory) / "never-created"
            body = f"touch {marker}\n" + apply("known")
            self.assertEqual(order_patches("known\n", recipe(body), "1.31.8"), ["known"])
            self.assertFalse(marker.exists())
            body = f"answer=$(touch {marker})\nif [ \"$answer\" = \"Y\" ]; then\n"
            body += apply("known") + "fi\n"
            compiled = recipe(body)
            with self.assertRaisesRegex(RecipeError, "cannot determine"):
                order_patches("known\n", compiled, "1.31.8")
            self.assertFalse(marker.exists())

    def test_invalid_selection_and_extra_data_fail(self):
        body = recipe(apply("known"))
        for selection in ("$(touch marker)\n", "../escape\n", "two words\n"):
            with self.subTest(selection=selection), self.assertRaises(RecipeError):
                order_patches(selection, body, "1.31.8")
        for extra in ("extra after known\nextra before known\n", "extra execute known\n"):
            with self.subTest(extra=extra), self.assertRaises(RecipeError):
                order_patches("extra\n", body, "1.31.8", extra)

    def test_non_ascii_keys_and_version_digits_are_rejected(self):
        body = recipe(apply("known"))
        for selection in ("é\n", "١\n", "knowné\n"):
            with self.subTest(selection=selection), self.assertRaises(RecipeError):
                order_patches(selection, body, "1.31.8")
        for version in ("١.31.8", "1.３１.8"):
            with self.subTest(version=version), self.assertRaises(RecipeError):
                order_patches("known\n", body, version)
        with self.assertRaises(RecipeError):
            order_patches("extra\n", body, "1.31.8", "extra after knówn\n")

    def test_unknown_inline_commands_fail_without_execution(self):
        with tempfile.TemporaryDirectory(prefix="patch-order-command-") as directory:
            marker = Path(directory) / "never-created"
            for command in (f"$(touch {marker})", f"`touch {marker}`"):
                body = recipe(f'if [ "{command}" = "UNKNOWN" ]; then\n' + apply("known") + "fi\n")
                with self.subTest(command=command), self.assertRaisesRegex(RecipeError, "cannot determine"):
                    order_patches("known\n", body, "1.31.8")
                self.assertFalse(marker.exists())

    def test_empty_selection_does_not_add_recipe_patches(self):
        self.assertEqual(order_patches("# nothing pending\n", recipe(apply("known")), "1.31.8"), [])

    def test_cli_failure_has_no_partial_stdout(self):
        with tempfile.TemporaryDirectory(prefix="patch-order-cli-") as directory:
            work = Path(directory)
            config = work / "selected.conf"
            upstream = work / "mirror-tarballs"
            config.write_text("known\nmissing\n")
            upstream.write_text(recipe(apply("known")))
            result = subprocess.run(
                [sys.executable, str(SCRIPT), "--config", str(config), "--recipe", str(upstream), "--version", "1.31.8"],
                env={**os.environ, "WORKDIR": str(work), "CI_DIR": str(work)},
                text=True, capture_output=True, check=False,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            self.assertIn("missing: not present in recipe", result.stderr)


class PatchOrderInputTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="patch-order-input-", dir=ROOT.parent)
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name).resolve()
        self.work = self.base / "work"
        self.reports = self.base / "reports"
        self.outside = self.base / "outside"
        for directory in (self.work, self.reports, self.outside):
            directory.mkdir()
        self.config = self.reports / "selected.conf"
        self.upstream = self.work / "mirror-tarballs"
        self.rules = self.work / "extra.tsv"
        self.config.write_text("known\n")
        self.upstream.write_text(recipe(apply("known")))
        self.rules.write_text("")

    def run_cli(self, *, config=None, upstream=None, rules=None, roots=None):
        environment = os.environ.copy()
        environment.pop("WORKDIR", None)
        environment.pop("CI_DIR", None)
        environment.update(roots if roots is not None else {
            "WORKDIR": str(self.work), "CI_DIR": str(self.reports),
        })
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--config", str(config or self.config),
             "--recipe", str(upstream or self.upstream), "--version", "1.31.8",
             "--extra-order", str(rules or self.rules)],
            env=environment, text=True, capture_output=True, timeout=3, check=False,
        )

    def assert_denied(self, result):
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertIn("Patch-order error:", result.stderr)

    def test_explicit_work_and_ci_roots_allow_normal_files(self):
        result = self.run_cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "known\n")

    def test_unconfigured_external_paths_are_rejected(self):
        self.assert_denied(self.run_cli(roots={}))

    def test_each_input_rejects_a_file_outside_the_trusted_roots(self):
        for option, source in (("config", self.config), ("upstream", self.upstream),
                               ("rules", self.rules)):
            with self.subTest(option=option):
                external = self.outside / source.name
                external.write_bytes(source.read_bytes())
                result = self.run_cli(**{option: external})
                self.assert_denied(result)
                self.assertIn("outside the permitted input roots", result.stderr)

    def test_parent_traversal_is_rejected_even_when_it_returns_inside(self):
        nested = self.work / "nested"
        nested.mkdir()
        selected = nested / ".." / self.upstream.name
        result = self.run_cli(upstream=selected)
        self.assert_denied(result)
        self.assertIn("parent traversal", result.stderr)

    def test_long_uncommented_whitespace_is_rejected_without_backtracking(self):
        self.config.write_text("known" + " " * 300_000 + "other\n")
        result = self.run_cli()
        self.assert_denied(result)
        self.assertIn("literal patch key", result.stderr)

    def test_symlink_escape_is_rejected(self):
        target = self.outside / "mirror-tarballs"
        target.write_bytes(self.upstream.read_bytes())
        link = self.work / "linked-recipe"
        link.symlink_to(target)
        result = self.run_cli(upstream=link)
        self.assert_denied(result)
        self.assertIn("outside the permitted input roots", result.stderr)

    def test_directory_and_fifo_are_rejected_without_reading(self):
        fifo = self.work / "input.fifo"
        os.mkfifo(fifo)
        for candidate in (self.work, fifo):
            with self.subTest(candidate=candidate):
                result = self.run_cli(upstream=candidate)
                self.assert_denied(result)
                self.assertIn("regular file", result.stderr)

    def test_roots_must_be_absolute_canonical_existing_directories(self):
        link = self.base / "linked-work"
        link.symlink_to(self.work, target_is_directory=True)
        invalid = (".", "/", str(link), str(self.work / ".." / "work"),
                   str(self.base / "missing"), str(self.upstream))
        for root in invalid:
            with self.subTest(root=root):
                result = self.run_cli(roots={"WORKDIR": root, "CI_DIR": str(self.reports)})
                self.assert_denied(result)


if __name__ == "__main__":
    unittest.main()
