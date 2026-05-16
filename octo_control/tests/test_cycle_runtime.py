from __future__ import annotations

import io
import time
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from octo_control.__main__ import _apply_cycle_runtime_guards
from octo_control.config import AppConfig, load_config
from octo_control.fan_control import FanDecision
from octo_control.logging_de import LoggerDE
from octo_control.octo import ApplyResult


class _RunnerNoop:
    def run(self, cmd, timeout_secs=None, capture_stderr=True):  # noqa: ANN001, D401
        del cmd, timeout_secs, capture_stderr
        raise AssertionError("runner.run should not be called in dryrun mode")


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


class CycleRuntimeGuardTest(unittest.TestCase):
    def _decision(self) -> FanDecision:
        return FanDecision(front=40, sock=30, chipset=35, rear=20)

    def test_control_slow_logs_warning(self) -> None:
        cfg = AppConfig(dryrun=1, debug=1, max_cycle_time_warn=10, max_cycle_time_critical=20)
        decision = self._decision()
        apply_result = ApplyResult(ok=True, first_rc=0, failed_commands=[], executed_commands=8)
        out = io.StringIO()
        with redirect_stdout(out):
            guarded_result, elapsed = _apply_cycle_runtime_guards(
                _logger(),
                cfg,
                _RunnerNoop(),
                decision,
                apply_result,
                cycle_start_monotonic=time.monotonic() - 11.0,
            )
        self.assertTrue(guarded_result.ok)
        self.assertGreater(elapsed, cfg.max_cycle_time_warn)
        self.assertIn("CONTROL_SLOW", out.getvalue())

    def test_control_overrun_forces_full_speed(self) -> None:
        cfg = AppConfig(dryrun=1, debug=1, max_cycle_time_warn=10, max_cycle_time_critical=20)
        decision = self._decision()
        apply_result = ApplyResult(ok=True, first_rc=0, failed_commands=[], executed_commands=8)
        out = io.StringIO()
        with redirect_stdout(out):
            guarded_result, elapsed = _apply_cycle_runtime_guards(
                _logger(),
                cfg,
                _RunnerNoop(),
                decision,
                apply_result,
                cycle_start_monotonic=time.monotonic() - 21.0,
            )
        self.assertTrue(guarded_result.ok)
        self.assertGreater(elapsed, cfg.max_cycle_time_critical)
        self.assertEqual(
            (decision.front, decision.sock, decision.chipset, decision.rear), (100, 100, 100, 100)
        )
        text = out.getvalue()
        self.assertIn("CONTROL_OVERRUN", text)
        self.assertIn("CONTROL_OVERRUN_FALLSAFE status=OK", text)


class ConfigDebugEnvTest(unittest.TestCase):
    def test_octo_debug_env_enables_debug(self) -> None:
        with patch.dict("os.environ", {"DEBUG": "0", "OCTO_DEBUG": "1"}, clear=False):
            cfg = load_config([])
        self.assertEqual(cfg.debug, 1)

    def test_cycle_thresholds_are_normalized(self) -> None:
        env = {
            "MAX_CYCLE_TIME_WARN": "20",
            "MAX_CYCLE_TIME_CRITICAL": "10",
        }
        with patch.dict("os.environ", env, clear=False):
            cfg = load_config([])
        self.assertEqual(cfg.max_cycle_time_warn, 20)
        self.assertGreater(cfg.max_cycle_time_critical, cfg.max_cycle_time_warn)


if __name__ == "__main__":
    unittest.main()
