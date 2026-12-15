"""Exercise the real native Collector renderer without network or installation."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
RENDERER = ROOT / "scripts/configure-otelcol-native.sh"


class OtelConfigTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="otel-config-")
        self.addCleanup(self.temporary.cleanup)
        self.work = Path(self.temporary.name)
        self.environment = {key: value for key, value in os.environ.items()
                            if not key.startswith("OTEL_") and key not in ("BASH_ENV", "ENV")}
        self.counter = 0

    def run_renderer(self, values, *, output=None, extra_args=(), extra_env=None):
        self.counter += 1
        config = self.work / f"input-{self.counter}.conf"
        config.write_text("".join(f"{key}={value}\n" for key, value in values.items()))
        output = output or self.work / f"output-{self.counter}"
        environment = self.environment.copy()
        environment.update(extra_env or {})
        result = subprocess.run(
            ["bash", str(RENDERER), "--config", str(config),
             "--output-dir", str(output), *extra_args],
            env=environment, text=True, capture_output=True, timeout=10,
        )
        return result, output

    @staticmethod
    def sender(**overrides):
        return {"OTEL_ROLE": "sender", "OTEL_GATEWAY_ENDPOINT": "metrics.example.test:4317",
                "OTEL_INSTANCE_ID": "nginx-01", **overrides}

    @staticmethod
    def gateway(**overrides):
        return {"OTEL_ROLE": "gateway", "OTEL_LISTEN_ADDRESS": "192.0.2.20:4317", **overrides}

    def assert_rejected(self, values):
        result, output = self.run_renderer(values)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertFalse(output.exists(), "Invalid inputs must not leave a partial setup")
        return result

    def test_explicit_empty_role_override_is_rejected(self):
        for values in (self.sender(), self.gateway()):
            for arguments in (("--role", ""),
                              ("--role", values["OTEL_ROLE"], "--role", "")):
                with self.subTest(role=values["OTEL_ROLE"], arguments=arguments):
                    result, output = self.run_renderer(values, extra_args=arguments)
                    self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                    self.assertIn("--role requires sender or gateway", result.stderr)
                    self.assertFalse(output.exists())

    @staticmethod
    def read_environment(output):
        return dict((key, json.loads(value)) for line in (output / "collector.env").read_text().splitlines()
                    if line and not line.startswith("#") for key, value in [line.split("=", 1)])

    def test_sender_renders_mtls_queue_and_install_boundary(self):
        result, output = self.run_renderer(self.sender())
        self.assertEqual(result.returncode, 0, result.stderr)
        env = self.read_environment(output)
        self.assertEqual(env["OTEL_GATEWAY_ENDPOINT"], "metrics.example.test:4317")
        self.assertEqual(env["OTEL_SERVER_NAME"], "metrics.example.test")
        self.assertEqual(env["OTEL_NGINX_ENDPOINT"], "http://127.0.0.1:8080/stub_status")
        self.assertNotIn("OTEL_LISTEN_ADDRESS", env)
        pipeline = (output / "config.yaml").read_text()
        self.assertIn("exporters: [otlp_grpc]", pipeline)
        self.assertIn("storage: file_storage", pipeline)
        self.assertNotIn("insecure:", pipeline)
        self.assertNotIn("insecure_skip_verify:", pipeline)
        unit = (output / "otelcol-contrib.service").read_text()
        self.assertIn("User=otelcol\n", unit)
        self.assertIn("ReadWritePaths=/opt/nginx/otelcol/var\n", unit)
        self.assertIn("ProtectSystem=strict\n", unit)
        self.assertNotIn("@OTEL_", unit)
        install = (output / "INSTALL.de.md").read_text()
        self.assertLess(install.index("sudo bash ./preflight-install.sh"), install.index("sudo install -d"))
        self.assertIn("No installation or service change performed", result.stdout)

    def test_gateway_ipv6_renders_matching_local_prometheus_target(self):
        result, output = self.run_renderer(self.gateway(
            OTEL_LISTEN_ADDRESS="[fd00::20]:4317", OTEL_PROMETHEUS_LISTEN="[::1]:9465"))
        self.assertEqual(result.returncode, 0, result.stderr)
        env = self.read_environment(output)
        self.assertEqual(env["OTEL_LISTEN_ADDRESS"], "[fd00::20]:4317")
        self.assertNotIn("OTEL_GATEWAY_ENDPOINT", env)
        self.assertIn('targets: ["[::1]:9465"]', (output / "prometheus.yml").read_text())
        self.assertIn("client_ca_file:", (output / "config.yaml").read_text())

    def test_file_overrides_environment_and_role_option_overrides_file(self):
        result, output = self.run_renderer(
            self.gateway(OTEL_ROLE="sender"), extra_args=("--role", "gateway"),
            extra_env={"OTEL_LISTEN_ADDRESS": "0.0.0.0:4317"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.read_environment(output)["OTEL_ROLE"], "gateway")
        self.assertEqual(self.read_environment(output)["OTEL_LISTEN_ADDRESS"], "192.0.2.20:4317")

    def test_missing_or_malformed_target_fails_without_output(self):
        for endpoint in ("", "host-without-port", "https://metrics.example.test:4317",
                         "metrics.example.test:99999", "metrics.example.invalid:4317"):
            with self.subTest(endpoint=endpoint):
                self.assert_rejected(self.sender(OTEL_GATEWAY_ENDPOINT=endpoint))

    def test_shell_input_and_unknown_keys_cannot_execute(self):
        marker = self.work / "must-not-exist"
        self.assert_rejected(self.sender(OTEL_SERVER_NAME=f"$(touch {marker})"))
        self.assertFalse(marker.exists())
        self.assert_rejected(self.sender(PATH="/some/replacement"))

    def test_no_wildcard_receiver_public_metrics_or_remote_stub_status(self):
        for bind in ("0.0.0.0:4317", "[::]:4317", "239.1.1.1:4317"):
            with self.subTest(bind=bind):
                self.assert_rejected(self.gateway(OTEL_LISTEN_ADDRESS=bind))
        self.assert_rejected(self.gateway(OTEL_PROMETHEUS_LISTEN="192.0.2.20:9464"))
        self.assert_rejected(self.sender(OTEL_NGINX_ENDPOINT="http://192.0.2.21:8080/stub_status"))

    def test_state_cannot_make_code_configuration_or_keys_writable(self):
        for state in ("/etc", "/opt/nginx", "/opt/nginx/otelcol",
                      "/opt/nginx/otelcol/bin", "/opt/nginx/otelcol/etc"):
            with self.subTest(state=state):
                self.assert_rejected(self.sender(OTEL_STATE_DIR=state))
        self.assert_rejected(self.sender(OTEL_KEY_FILE="/opt/nginx/otelcol/var/client.key"))
        self.assert_rejected(self.sender(OTELCOL_BIN="/opt/nginx/otelcol/var/bin/otelcol-contrib"))
        self.assert_rejected(self.sender(OTELCOL_BIN="/opt/collector-app",
                                         OTEL_STATE_DIR="/opt/collector-app/state"))

    def test_path_aliases_and_file_collisions_are_rejected(self):
        self.assert_rejected(self.sender(OTEL_CONFIG_DIR="/etc"))
        for directory in ("/opt/nginx/../etc", "/opt/nginx/./otelcol/etc",
                          "/opt//nginx/otelcol/etc", "/opt/nginx/otelcol/etc/"):
            with self.subTest(directory=directory):
                self.assert_rejected(self.sender(OTEL_CONFIG_DIR=directory))
        self.assert_rejected(self.sender(OTEL_CA_FILE="/opt/nginx/otelcol/etc/tls/client.key"))
        self.assert_rejected(self.sender(OTEL_KEY_FILE="/opt/nginx/otelcol/etc/config.yaml"))
        self.assert_rejected(self.sender(OTELCOL_BIN="/opt/nginx/otelcol/etc"))
        self.assert_rejected(self.sender(OTEL_CERT_FILE="/opt/nginx/otelcol/bin/otelcol-contrib/cert"))

    def test_existing_output_and_symlink_output_are_preserved(self):
        existing = self.work / "existing"
        existing.mkdir()
        marker = existing / "keep.txt"
        marker.write_text("original content")
        result, _ = self.run_renderer(self.sender(), output=existing)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(marker.read_text(), "original content")
        self.assertEqual(list(existing.iterdir()), [marker])
        linked = self.work / "linked"
        linked.symlink_to(existing, target_is_directory=True)
        result, _ = self.run_renderer(self.sender(), output=linked)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(marker.read_text(), "original content")

    def test_empty_but_world_writable_output_is_not_used(self):
        output = self.work / "untrusted-output"
        output.mkdir(mode=0o777)
        output.chmod(0o777)
        result, _ = self.run_renderer(self.sender(), output=output)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(list(output.iterdir()), [])

    def test_generated_preflight_is_valid_shell_and_refuses_unsafe_destination(self):
        # Real stat/ownership checks, but no sudo, account creation or installation.
        destination = self.work / "untrusted" / "otelcol-contrib"
        destination.parent.mkdir()
        destination.symlink_to("/usr/bin/true")
        result, output = self.run_renderer(self.sender(OTELCOL_BIN=str(destination)))
        self.assertEqual(result.returncode, 0, result.stderr)
        preflight = output / "preflight-install.sh"
        syntax = subprocess.run(["bash", "-n", str(preflight)], capture_output=True, text=True, timeout=5)
        self.assertEqual(syntax.returncode, 0, syntax.stderr)
        check = subprocess.run(["bash", str(preflight)], capture_output=True, text=True, timeout=5)
        self.assertNotEqual(check.returncode, 0)
        self.assertIn("Symlink in installation path", check.stderr)
        self.assertTrue(destination.is_symlink())

    def test_generated_preflight_rejects_writable_code_without_changing_it(self):
        destination = self.work / "otelcol-contrib"
        destination.write_text("unchanged")
        destination.chmod(0o666)
        result, output = self.run_renderer(self.sender(OTELCOL_BIN=str(destination)))
        self.assertEqual(result.returncode, 0, result.stderr)
        check = subprocess.run(["bash", str(output / "preflight-install.sh")],
                               capture_output=True, text=True, timeout=5)
        self.assertNotEqual(check.returncode, 0)
        self.assertIn("root-owned, non-writable", check.stderr)
        self.assertEqual(destination.read_text(), "unchanged")
        self.assertEqual(destination.stat().st_mode & 0o777, 0o666)

    def test_install_block_stops_after_preflight_failure(self):
        result, output = self.run_renderer(self.sender())
        self.assertEqual(result.returncode, 0, result.stderr)
        install_block = (output / "INSTALL.de.md").read_text().split("```bash\n", 1)[1].split("```", 1)[0]
        tools = self.work / "tools"
        tools.mkdir()
        sudo = tools / "sudo"
        sudo.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$AUDIT_LOG"\n'
                        'if [ "$1" = bash ] && [ "$2" = ./preflight-install.sh ]; then exit 1; fi\n'
                        'exit 0\n')
        sudo.chmod(0o755)
        audit = self.work / "sudo-calls.txt"
        env = self.environment.copy()
        env.update({"PATH": str(tools) + os.pathsep + env["PATH"], "AUDIT_LOG": str(audit),
                    "OTEL_EXTRACTED_BINARY": "/unused/collector",
                    "OTEL_CA_SOURCE": "/unused/ca", "OTEL_CERT_SOURCE": "/unused/cert",
                    "OTEL_KEY_SOURCE": "/unused/key"})
        check = subprocess.run(["bash", "-c", install_block], cwd=output, env=env,
                               capture_output=True, text=True, timeout=5)
        self.assertNotEqual(check.returncode, 0)
        self.assertEqual(audit.read_text().splitlines(), ["bash ./preflight-install.sh"])


if __name__ == "__main__":
    unittest.main()
