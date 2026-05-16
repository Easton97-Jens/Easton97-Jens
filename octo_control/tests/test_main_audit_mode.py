from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from octo_control.config import AppConfig
from octo_control.fan_control import FanDecision
from octo_control.octo import ApplyResult
from octo_control.postrun_checks import AuditResult
from octo_control.state import MainState
from octo_control.utils import CommandResult

SENSORS_ALARM_STDERR = "ERROR: Can't get value of subfeature temp1_min_alarm: Can't read\n"


class _RunnerCriticalSensors:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def run(self, cmd, timeout_secs=None, capture_stderr=True):  # noqa: ANN001, D401
        del timeout_secs, capture_stderr
        self.calls.append(list(cmd))
        if list(cmd) == ["pgrep", "-x", "sensors"]:
            return CommandResult(rc=1, out="")
        if list(cmd) == ["sensors"]:
            return CommandResult(
                rc=0, out=SENSORS_ALARM_STDERR, err=SENSORS_ALARM_STDERR, stdout=""
            )
        return CommandResult(rc=0, out="")


class MainAuditModeTest(unittest.TestCase):
    @staticmethod
    def _main_mod():
        os.environ.setdefault("OCTO_CONTROL_VENV_MODE", "off")
        import octo_control.__main__ as main_mod  # noqa: PLC0415

        return main_mod

    def test_no_audit_on_lock_collision_in_control_mode(self) -> None:
        main_mod = self._main_mod()
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg = AppConfig(
                cache_dir=Path(tmpdir) / "cache",
                state_file=Path(tmpdir) / "state",
                lock_file=Path(tmpdir) / "lock",
                label_overrides_file=Path(tmpdir) / "labels.tsv",
                enable_postrun_audit=0,
                audit_only=0,
            )
            with (
                patch.object(main_mod, "load_config", return_value=cfg),
                patch.object(main_mod, "load_state", return_value=MainState()),
                patch.object(main_mod, "_emit_calls", return_value=None),
                patch.object(
                    main_mod, "_audit_phase", side_effect=AssertionError("audit must not run")
                ),
                patch.object(main_mod, "FileLock") as lock_cls,
            ):
                lock_obj = MagicMock()
                lock_obj.acquire_nonblocking.return_value = False
                lock_cls.return_value = lock_obj
                rc = main_mod.main([])
                self.assertEqual(rc, 0)

    def test_audit_only_mode_runs_audit(self) -> None:
        main_mod = self._main_mod()
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg = AppConfig(
                cache_dir=Path(tmpdir) / "cache",
                state_file=Path(tmpdir) / "state",
                lock_file=Path(tmpdir) / "lock",
                label_overrides_file=Path(tmpdir) / "labels.tsv",
                audit_only=1,
            )
            with (
                patch.object(main_mod, "load_config", return_value=cfg),
                patch.object(main_mod, "_emit_calls", return_value=None),
                patch.object(
                    main_mod,
                    "_audit_phase",
                    return_value=AuditResult(
                        status="PASS", ok=1, warn=0, err=0, installed=0, duration_s=0.1
                    ),
                ) as audit_mock,
            ):
                rc = main_mod.main([])
                self.assertEqual(rc, 0)
                audit_mock.assert_called_once()

    def test_persist_apply_outcome_does_not_commit_new_outputs_on_failure(self) -> None:
        main_mod = self._main_mod()
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg = AppConfig(state_file=Path(tmpdir) / "state")
            state = MainState(
                sys_ipmi=41,
                ram_max=72,
                front_last=50,
                sock_last=60,
                rear_last=70,
                outputs_last_ts=123,
            )
            decision = FanDecision(front=95, sock=96, chipset=97, rear=98, sys_ipmi=90, ram_max=91)
            fail = ApplyResult(
                ok=False,
                first_rc=5,
                failed_commands=["liquidctl set fan4 speed 97"],
                executed_commands=8,
                recovered=True,
            )

            rc = main_mod._persist_apply_outcome(
                main_mod.LoggerDE(0, "INFO", "", "never", 0, 0), cfg, state, decision, fail, now=777
            )
            self.assertEqual(rc, 5)
            self.assertEqual(state.front_last, 50)
            self.assertEqual(state.sock_last, 60)
            self.assertEqual(state.rear_last, 70)
            self.assertEqual(state.outputs_last_ts, 123)
            self.assertEqual(state.last_apply_ok, 0)
            self.assertEqual(state.last_apply_rc, 5)
            self.assertEqual(state.last_apply_recovered, 1)

    def test_persist_apply_outcome_commits_on_success(self) -> None:
        main_mod = self._main_mod()
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg = AppConfig(state_file=Path(tmpdir) / "state")
            state = MainState()
            decision = FanDecision(front=95, sock=96, chipset=97, rear=98, sys_ipmi=90, ram_max=91)
            ok = ApplyResult(ok=True, first_rc=0, failed_commands=[], executed_commands=8)

            rc = main_mod._persist_apply_outcome(
                main_mod.LoggerDE(0, "INFO", "", "never", 0, 0), cfg, state, decision, ok, now=777
            )
            self.assertEqual(rc, 0)
            self.assertEqual(state.front_last, 95)
            self.assertEqual(state.sock_last, 96)
            self.assertEqual(state.rear_last, 98)
            self.assertEqual(state.outputs_last_ts, 777)
            self.assertEqual(state.last_apply_ok, 1)
            self.assertEqual(state.last_apply_rc, 0)
            self.assertEqual(state.last_apply_recovered, 0)

    def test_hardware_check_mode_skips_control_path(self) -> None:
        main_mod = self._main_mod()
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg = AppConfig(
                cache_dir=Path(tmpdir) / "cache",
                state_file=Path(tmpdir) / "state",
                lock_file=Path(tmpdir) / "lock",
                label_overrides_file=Path(tmpdir) / "labels.tsv",
                hardware_check=1,
            )
            with (
                patch.object(main_mod, "load_config", return_value=cfg),
                patch.object(main_mod, "_emit_calls", return_value=None),
                patch.object(main_mod, "_run_hardware_check", return_value=0) as hw_mock,
                patch.object(
                    main_mod,
                    "load_state",
                    side_effect=AssertionError("control path must be skipped"),
                ),
            ):
                rc = main_mod.main([])
                self.assertEqual(rc, 0)
                hw_mock.assert_called_once()

    def test_run_hardware_check_uses_read_only_commands(self) -> None:
        main_mod = self._main_mod()
        cfg = AppConfig()
        logger = main_mod.LoggerDE(0, "INFO", "", "never", 0, 0)

        class _Runner:
            def __init__(self) -> None:
                self.calls: list[list[str]] = []

            def run(self, cmd: list[str], timeout_secs: int = 0) -> CommandResult:
                del timeout_secs
                self.calls.append(list(cmd))
                if cmd == ["sensors"]:
                    return CommandResult(rc=0, out="coretemp-isa-0000\n")
                if cmd == ["ipmitool", "mc", "info"]:
                    return CommandResult(rc=0, out="Firmware Revision : 1.0\n")
                if cmd == ["ipmitool", "-c", "sdr", "type", "Temperature"]:
                    return CommandResult(rc=0, out="System Temp,0x01,ok,7.1,45 degrees C\n")
                return CommandResult(rc=0, out="")

        runner = _Runner()
        with (
            patch.object(
                main_mod,
                "hot_path_read",
                return_value=SimpleNamespace(w83795_hwmon="hwmon0", chip_ci=44, sys_ci=42),
            ),
            patch.object(
                main_mod,
                "read_octo_sensors_1_2_c",
                return_value=SimpleNamespace(octo_ok=1, octo1_ci=30, octo2_ci=31),
            ),
        ):
            rc = main_mod._run_hardware_check(logger, cfg, runner)

        self.assertEqual(rc, 0)
        self.assertTrue(runner.calls)
        self.assertFalse(any(cmd and cmd[0] == "ipmitool" for cmd in runner.calls))
        self.assertFalse(any(any(part == "set" for part in cmd) for cmd in runner.calls))

    def test_critical_sensors_stderr_aborts_cycle_without_apply_outputs(self) -> None:
        main_mod = self._main_mod()
        runner = _RunnerCriticalSensors()
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg = AppConfig(
                cache_dir=Path(tmpdir) / "cache",
                state_file=Path(tmpdir) / "state",
                lock_file=Path(tmpdir) / "lock",
                sensor_hw_lock_file=Path(tmpdir) / "sensor-hw.lock",
                label_overrides_file=Path(tmpdir) / "labels.tsv",
                dryrun=0,
                enable_shutdown=0,
            )
            with (
                patch.object(main_mod, "load_config", return_value=cfg),
                patch.object(main_mod, "load_state", return_value=MainState()),
                patch.object(main_mod, "CommandRunner", return_value=runner),
                patch.object(main_mod, "_emit_sysfs_label_table", return_value=({}, [])),
                patch.object(main_mod, "_emit_sysfs_alias_table", return_value=None),
                patch.object(main_mod, "_emit_octo_label_table", return_value=("OCTO1", "OCTO2")),
                patch.object(main_mod, "_emit_hot_path_result", return_value=None),
                patch.object(
                    main_mod, "hot_path_read", return_value=SimpleNamespace(w83795_hwmon=None)
                ),
                patch.object(
                    main_mod,
                    "read_octo_sensors_1_2_c",
                    return_value=SimpleNamespace(octo_ok=1, octo1_ci=30, octo2_ci=31),
                ),
                patch.object(
                    main_mod,
                    "_refresh_ipmi_dimms_with_policy",
                    side_effect=AssertionError("IPMI must not run"),
                ),
                patch.object(
                    main_mod,
                    "apply_outputs",
                    side_effect=AssertionError("apply_outputs must not run"),
                ) as apply_mock,
                patch.object(main_mod, "do_beep", return_value=None) as beep_mock,
                patch.object(
                    main_mod, "safe_run", return_value=CommandResult(rc=0, out="")
                ) as safe_run_mock,
                patch.object(main_mod, "_emit_calls", return_value=None) as emit_calls_mock,
            ):
                rc = main_mod.main([])

        self.assertEqual(rc, 1)
        self.assertEqual(
            runner.calls,
            [
                ["pgrep", "-x", "sensors"],
                ["sensors"],
                ["sensors"],
                ["dmesg", "--ctime", "--level=err,crit,alert,emerg"],
            ],
        )
        apply_mock.assert_not_called()
        beep_mock.assert_called_once()
        safe_run_mock.assert_not_called()
        emit_calls_mock.assert_called_once()

    def test_sensors_stderr_failsafe_shutdown_only_when_enabled(self) -> None:
        main_mod = self._main_mod()
        cfg = AppConfig(
            dryrun=0,
            enable_shutdown=1,
            sensors_stderr_triggers_shutdown=1,
        )
        exc = main_mod.SensorsCriticalStderrError(SENSORS_ALARM_STDERR, "", 0)
        with (
            patch.object(
                main_mod, "apply_outputs", side_effect=AssertionError("apply_outputs must not run")
            ) as apply_mock,
            patch.object(
                main_mod, "safe_run", return_value=CommandResult(rc=0, out="")
            ) as safe_run_mock,
            patch.object(main_mod, "do_beep", return_value=None) as beep_mock,
            patch.object(main_mod, "_emit_calls", return_value=None),
        ):
            rc = main_mod._handle_sensors_critical_stderr(
                main_mod.LoggerDE(0, "INFO", "", "never", 0, 0),
                cfg,
                counters=main_mod.HardwareCallCounter(),
                exc=exc,
            )

        self.assertEqual(rc, 1)
        apply_mock.assert_not_called()
        beep_mock.assert_called_once()
        safe_run_mock.assert_called_once()
        self.assertEqual(safe_run_mock.call_args.args[0][:3], ["/sbin/shutdown", "-h", "now"])

    def test_sensors_stderr_failsafe_beep_once(self) -> None:
        main_mod = self._main_mod()
        cfg = AppConfig(dryrun=0, sensors_stderr_triggers_shutdown=0)
        exc = main_mod.SensorsCriticalStderrError(SENSORS_ALARM_STDERR, "", 0)
        with (
            patch.object(
                main_mod, "apply_outputs", side_effect=AssertionError("apply_outputs must not run")
            ) as apply_mock,
            patch.object(
                main_mod, "safe_run", return_value=CommandResult(rc=0, out="")
            ) as safe_run_mock,
            patch.object(main_mod, "do_beep", return_value=None) as beep_mock,
            patch.object(main_mod, "_emit_calls", return_value=None),
        ):
            rc = main_mod._handle_sensors_critical_stderr(
                main_mod.LoggerDE(0, "INFO", "", "never", 0, 0),
                cfg,
                counters=main_mod.HardwareCallCounter(),
                exc=exc,
            )

        self.assertEqual(rc, 1)
        apply_mock.assert_not_called()
        beep_mock.assert_called_once()
        safe_run_mock.assert_not_called()

    def test_sensors_stderr_failsafe_blocks_shutdown_when_enable_shutdown_is_zero(self) -> None:
        main_mod = self._main_mod()
        cfg = AppConfig(dryrun=0, enable_shutdown=0, sensors_stderr_triggers_shutdown=1)
        exc = main_mod.SensorsCriticalStderrError(SENSORS_ALARM_STDERR, "", 0)
        with (
            patch.object(
                main_mod, "apply_outputs", side_effect=AssertionError("apply_outputs must not run")
            ) as apply_mock,
            patch.object(
                main_mod, "safe_run", return_value=CommandResult(rc=0, out="")
            ) as safe_run_mock,
            patch.object(main_mod, "do_beep", return_value=None) as beep_mock,
            patch.object(main_mod, "_emit_calls", return_value=None),
        ):
            rc = main_mod._handle_sensors_critical_stderr(
                main_mod.LoggerDE(0, "INFO", "", "never", 0, 0),
                cfg,
                counters=main_mod.HardwareCallCounter(),
                exc=exc,
            )

        self.assertEqual(rc, 1)
        apply_mock.assert_not_called()
        beep_mock.assert_called_once()
        safe_run_mock.assert_not_called()

    def test_sensors_stderr_shutdown_default_is_enabled(self) -> None:
        self.assertEqual(AppConfig().sensors_stderr_triggers_shutdown, 1)


if __name__ == "__main__":
    unittest.main()
