"""Exercise the pinned-recipe parser without executing its shell program."""

import importlib.util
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
        with self.assertRaisesRegex(RecipeError, "does not apply"):
            order_patches("old\n", recipe(body), "1.31.8")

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
        with self.assertRaisesRegex(RecipeError, "only copied, never applied"):
            order_patches("no_pool\n", recipe(body), "1.31.8")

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
        with self.assertRaisesRegex(RecipeError, "anchor missing has no active"):
            order_patches("extra\n", recipe(apply("normal")), "1.31.8", "extra after missing\n")

    def test_upstream_adoption_requires_review_of_extra_rule(self):
        with self.assertRaisesRegex(RecipeError, "obsolete extra-order"):
            order_patches("adopted\n", recipe(apply("adopted")), "1.31.8", "adopted before *\n")

    def test_explicit_extra_cannot_override_version_exclusion(self):
        body = 'answer=`$root/util/ver-ge "$main_ver" 1.7.1`\n'
        body += 'if [ "$answer" = "N" ]; then\n' + apply("old") + "fi\n"
        with self.assertRaisesRegex(RecipeError, "does not apply"):
            order_patches("old\n", recipe(body), "1.31.8", "old before *\n")

    def test_unknown_selected_patch_fails(self):
        with self.assertRaisesRegex(RecipeError, "not present in recipe"):
            order_patches("absent\n", recipe(apply("known")), "1.31.8")

    def test_duplicate_selected_key_fails(self):
        with self.assertRaisesRegex(RecipeError, "duplicate patch"):
            order_patches("known\nknown\n", recipe(apply("known")), "1.31.8")

    def test_repeated_active_application_is_ambiguous(self):
        with self.assertRaisesRegex(RecipeError, "ambiguous repeated application"):
            order_patches("known\n", recipe(apply("known") + apply("known")), "1.31.8")

    def test_same_name_in_exclusive_branches_is_unambiguous(self):
        body = 'if [ "$main_ver" = "1.31.8" ]; then\n' + apply("known")
        body += "else\n" + apply("known") + "fi\n"
        self.assertEqual(order_patches("known\n", recipe(body), "1.31.8"), ["known"])

    def test_unrecognized_active_control_flow_fails(self):
        for prefix, suffix in (("if command -v unknown; then\n", "fi\n"),
                               ("for value in one two; do\n", "done\n")):
            with self.subTest(prefix=prefix), self.assertRaisesRegex(RecipeError, "cannot determine"):
                order_patches("known\n", recipe(prefix + apply("known") + suffix), "1.31.8")

    def test_recipe_shell_commands_are_never_executed(self):
        with tempfile.TemporaryDirectory(prefix="patch-order-test-") as directory:
            marker = Path(directory) / "never-created"
            body = f"touch {marker}\n" + apply("known")
            self.assertEqual(order_patches("known\n", recipe(body), "1.31.8"), ["known"])
            self.assertFalse(marker.exists())
            body = f"answer=$(touch {marker})\nif [ \"$answer\" = \"Y\" ]; then\n"
            body += apply("known") + "fi\n"
            with self.assertRaisesRegex(RecipeError, "cannot determine"):
                order_patches("known\n", recipe(body), "1.31.8")
            self.assertFalse(marker.exists())

    def test_invalid_selection_and_extra_data_fail(self):
        for selection in ("$(touch marker)\n", "../escape\n", "two words\n"):
            with self.subTest(selection=selection), self.assertRaises(RecipeError):
                order_patches(selection, recipe(apply("known")), "1.31.8")
        for extra in ("extra after known\nextra before known\n", "extra execute known\n"):
            with self.subTest(extra=extra), self.assertRaises(RecipeError):
                order_patches("extra\n", recipe(apply("known")), "1.31.8", extra)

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
                text=True, capture_output=True, check=False,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            self.assertIn("missing: not present in recipe", result.stderr)


if __name__ == "__main__":
    unittest.main()
