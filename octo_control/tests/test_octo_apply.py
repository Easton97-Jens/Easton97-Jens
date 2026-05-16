from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout

from octo_control.logging_de import LoggerDE
from octo_control.octo import apply_outputs
from octo_control.utils import CommandResult


class _RunnerOK:
    def run(self, cmd, timeout_secs=None, capture_stderr=True):  # noqa: ANN001, D401
        del cmd, timeout_secs, capture_stderr
        return CommandResult(rc=0, out="")


class _RunnerFailFan4:
    def run(self, cmd, timeout_secs=None, capture_stderr=True):  # noqa: ANN001, D401
        del timeout_secs, capture_stderr
        if len(cmd) >= 3 and cmd[1] == "set" and cmd[2] == "fan4":
            return CommandResult(rc=5, out="simulated failure")
        return CommandResult(rc=0, out="")


class _RunnerPartialFailWithRecoveryOK:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []
        self.fail_once = True

    def run(self, cmd, timeout_secs=None, capture_stderr=True):  # noqa: ANN001, D401
        del timeout_secs, capture_stderr
        call = list(cmd)
        self.calls.append(call)
        # Fail only first normal apply on fan4=70, recovery (fan*=100) succeeds.
        if (
            self.fail_once
            and len(call) >= 5
            and call[1] == "set"
            and call[2] == "fan4"
            and call[4] == "70"
        ):
            self.fail_once = False
            return CommandResult(rc=5, out="simulated failure")
        return CommandResult(rc=0, out="")


def _logger() -> LoggerDE:
    return LoggerDE(
        debug=1,
        log_level="DEBUG",
        log_file="",
        log_color_mode="never",
        log_color_file=0,
        icons_enabled=0,
        log_max_width=120,
        force_color=0,
    )


class ApplyOutputTest(unittest.TestCase):
    def test_apply_outputs_success(self) -> None:
        logger = _logger()
        out = io.StringIO()
        with redirect_stdout(out):
            result = apply_outputs(logger, _RunnerOK(), 0, 50, 60, 70, 80, timeout_secs=1)
        self.assertTrue(result.ok)
        self.assertEqual(result.first_rc, 0)
        self.assertEqual(result.failed_commands, [])
        self.assertIn("APPLY OK", out.getvalue())

    def test_apply_outputs_failure_is_reported(self) -> None:
        logger = _logger()
        out = io.StringIO()
        with redirect_stdout(out):
            result = apply_outputs(logger, _RunnerFailFan4(), 0, 50, 60, 70, 80, timeout_secs=1)
        text = out.getvalue()
        self.assertFalse(result.ok)
        self.assertGreaterEqual(result.first_rc, 1)
        self.assertTrue(any("fan4" in cmd for cmd in result.failed_commands))
        self.assertIn("APPLY_FAIL", text)
        self.assertNotIn("APPLY OK", text)

    def test_apply_outputs_failure_triggers_full_speed_recovery(self) -> None:
        logger = _logger()
        runner = _RunnerPartialFailWithRecoveryOK()
        out = io.StringIO()
        with redirect_stdout(out):
            result = apply_outputs(logger, runner, 0, 50, 60, 70, 80, timeout_secs=1)

        text = out.getvalue()
        self.assertFalse(result.ok)
        self.assertTrue(result.recovered)
        self.assertEqual(result.recovery_failed_commands, [])
        self.assertIn("APPLY_FAIL", text)
        self.assertIn("APPLY_RECOVERY fallback=FULL_SPEED", text)
        recovery_calls = [
            cmd
            for cmd in runner.calls
            if len(cmd) >= 5 and cmd[0] == "liquidctl" and cmd[1] == "set" and cmd[4] == "100"
        ]
        self.assertEqual(len(recovery_calls), 8)


if __name__ == "__main__":
    unittest.main()
