from __future__ import annotations

import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from octo_control.config import AppConfig
from octo_control.logging_de import LoggerDE
from octo_control.utils import CommandResult

GOOD_SENSORS_STDOUT = """w83795adg-i2c-0-2f
Adapter: SMBus I801 adapter at 0000:00:1f.3
temp1:        +40.0 C
temp5:        +42.0 C

coretemp-isa-0000
Adapter: ISA adapter
Core 0:       +37.0 C
"""

SENSORS_ALARM_STDERR = "ERROR: Can't get value of subfeature temp1_min_alarm: Can't read\n"


class _PolicyCache:
    def __init__(
        self, *, has_cache: bool, age: int, ok: int, data: str = GOOD_SENSORS_STDOUT
    ) -> None:
        self._has_cache = has_cache
        self._age = age
        self._ok = ok
        self._data = data
        self.writes: list[dict[str, object]] = []
        self.finalized: list[dict[str, object]] = []

    def has_cache(self, name: str) -> bool:
        del name
        return self._has_cache

    def age(self, name: str) -> int:
        del name
        return self._age

    def read_ok(self, name: str) -> int:
        del name
        return self._ok

    def read_data(self, name: str) -> str:
        del name
        return self._data

    def read_meta(self, name: str) -> dict[str, str]:
        del name
        return {}

    def next_in(self, name: str, ttl: int) -> int:
        del name
        return max(0, ttl - self._age)

    def finalize_meta(self, **kwargs) -> None:  # noqa: ANN003
        self.finalized.append(dict(kwargs))

    def write(self, name: str, ttl: int, ok: int, data: str, *, meta=None) -> None:  # noqa: ANN001
        self.writes.append(
            {"name": name, "ttl": ttl, "ok": ok, "data": data, "meta": dict(meta or {})}
        )
        self._has_cache = True
        self._age = 0
        self._ok = ok
        self._data = data


class _PolicyRunner:
    def __init__(
        self,
        *,
        pgrep: CommandResult | None = None,
        ps: CommandResult | None = None,
        sensors: CommandResult | None = None,
    ) -> None:
        self.pgrep = pgrep if pgrep is not None else CommandResult(rc=1, out="")
        self.ps = ps if ps is not None else CommandResult(rc=0, out="")
        self.sensors = (
            sensors
            if sensors is not None
            else CommandResult(rc=0, out=GOOD_SENSORS_STDOUT, stdout=GOOD_SENSORS_STDOUT)
        )
        self.calls: list[list[str]] = []

    def run(self, cmd, timeout_secs=None, capture_stderr=True):  # noqa: ANN001, D401
        del timeout_secs, capture_stderr
        self.calls.append(list(cmd))
        if list(cmd) == ["pgrep", "-x", "sensors"]:
            return self.pgrep
        if list(cmd) == ["ps", "-eo", "comm="]:
            return self.ps
        if list(cmd) == ["sensors"]:
            return self.sensors
        return CommandResult(rc=127, out="unexpected")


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


class SensorsPolicyTest(unittest.TestCase):
    @staticmethod
    def _main_mod():
        os.environ.setdefault("OCTO_CONTROL_VENV_MODE", "off")
        import octo_control.__main__ as main_mod  # noqa: PLC0415

        return main_mod

    def _run_policy(self, cache: _PolicyCache, runner: _PolicyRunner, cfg: AppConfig | None = None):
        main_mod = self._main_mod()
        return main_mod._refresh_sensors_plain_with_policy(
            _logger(),
            cache,
            runner,
            cfg or AppConfig(),
            SimpleNamespace(w83795_hwmon=None),
            main_mod.HardwareCallCounter(),
        )

    def test_young_cache_skips_sensors_call(self) -> None:
        cache = _PolicyCache(has_cache=True, age=100, ok=1)
        runner = _PolicyRunner()

        rc = self._run_policy(cache, runner)

        self.assertIsNone(rc)
        self.assertNotIn(["sensors"], runner.calls)
        self.assertEqual(cache.finalized[-1]["action"], "SKIP_MIN_INTERVAL")

    def test_old_cache_with_plausible_sysfs_skips_sensors_call(self) -> None:
        main_mod = self._main_mod()
        cache = _PolicyCache(has_cache=True, age=700, ok=1)
        runner = _PolicyRunner()
        delta = SimpleNamespace(max_delta_c=2, comparable_pairs=2, sysfs_missing=0)

        with patch.object(
            main_mod, "compute_sysfs_vs_sensors_delta", return_value=delta
        ) as delta_mock:
            rc = self._run_policy(cache, runner)

        self.assertIsNone(rc)
        self.assertNotIn(["sensors"], runner.calls)
        delta_mock.assert_called_once()
        self.assertEqual(cache.finalized[-1]["action"], "SKIP_SYSFS_OK")

    def test_old_cache_with_large_delta_refreshes_sensors(self) -> None:
        main_mod = self._main_mod()
        cache = _PolicyCache(has_cache=True, age=700, ok=1)
        runner = _PolicyRunner()
        delta = SimpleNamespace(max_delta_c=12, comparable_pairs=2, sysfs_missing=0)

        with patch.object(main_mod, "compute_sysfs_vs_sensors_delta", return_value=delta):
            rc = self._run_policy(cache, runner)

        self.assertIsNone(rc)
        self.assertIn(["sensors"], runner.calls)
        self.assertEqual(cache.finalized[-1]["action"], "REFRESH_DELTA_TOO_HIGH")
        self.assertEqual(cache.finalized[-1]["source"], "REFRESH")

    def test_old_cache_with_missing_sysfs_refreshes_sensors(self) -> None:
        main_mod = self._main_mod()
        cache = _PolicyCache(has_cache=True, age=700, ok=1)
        runner = _PolicyRunner()
        delta = SimpleNamespace(max_delta_c=-1, comparable_pairs=0, sysfs_missing=1)

        with patch.object(main_mod, "compute_sysfs_vs_sensors_delta", return_value=delta):
            rc = self._run_policy(cache, runner)

        self.assertIsNone(rc)
        self.assertIn(["sensors"], runner.calls)
        self.assertEqual(cache.finalized[-1]["action"], "REFRESH_SYSFS_MISSING")

    def test_hard_stale_refreshes_without_delta_compare(self) -> None:
        main_mod = self._main_mod()
        cache = _PolicyCache(has_cache=True, age=3700, ok=1)
        runner = _PolicyRunner()

        with patch.object(
            main_mod,
            "compute_sysfs_vs_sensors_delta",
            side_effect=AssertionError("delta must not run"),
        ):
            rc = self._run_policy(cache, runner)

        self.assertIsNone(rc)
        self.assertIn(["sensors"], runner.calls)
        self.assertEqual(cache.finalized[-1]["action"], "REFRESH_HARD_STALE")

    def test_already_running_with_valid_cache_does_not_start_second_sensors(self) -> None:
        cache = _PolicyCache(has_cache=True, age=700, ok=1)
        runner = _PolicyRunner(pgrep=CommandResult(rc=0, out="123\n", stdout="123\n"))

        rc = self._run_policy(cache, runner)

        self.assertIsNone(rc)
        self.assertEqual(runner.calls, [["pgrep", "-x", "sensors"]])
        self.assertEqual(cache.finalized[-1]["action"], "SKIP_ALREADY_RUNNING")

    def test_already_running_without_valid_cache_aborts_and_beeps_once(self) -> None:
        main_mod = self._main_mod()
        cache = _PolicyCache(has_cache=False, age=999999, ok=0, data="")
        runner = _PolicyRunner(pgrep=CommandResult(rc=0, out="123\n", stdout="123\n"))
        counters = main_mod.HardwareCallCounter()

        with (
            patch.object(main_mod, "do_beep", return_value=None) as beep_mock,
            patch.object(main_mod, "_emit_calls", return_value=None) as emit_calls_mock,
        ):
            rc = main_mod._refresh_sensors_plain_with_policy(
                _logger(),
                cache,
                runner,
                AppConfig(),
                SimpleNamespace(w83795_hwmon=None),
                counters,
            )

        self.assertEqual(rc, 1)
        self.assertEqual(runner.calls, [["pgrep", "-x", "sensors"]])
        self.assertNotIn(["sensors"], runner.calls)
        beep_mock.assert_called_once()
        emit_calls_mock.assert_called_once()

    def test_process_check_unavailable_with_valid_cache_does_not_refresh_until_hard_stale(
        self,
    ) -> None:
        cache = _PolicyCache(has_cache=True, age=700, ok=1)
        runner = _PolicyRunner(
            pgrep=CommandResult(rc=127, out="missing"), ps=CommandResult(rc=127, out="missing")
        )

        rc = self._run_policy(cache, runner)

        self.assertIsNone(rc)
        self.assertEqual(runner.calls, [["pgrep", "-x", "sensors"], ["ps", "-eo", "comm="]])
        self.assertNotIn(["sensors"], runner.calls)
        self.assertEqual(cache.finalized[-1]["action"], "PROCESS_CHECK_UNAVAILABLE")

    def test_process_check_unavailable_allows_refresh_when_no_valid_cache(self) -> None:
        cache = _PolicyCache(has_cache=False, age=999999, ok=0, data="")
        runner = _PolicyRunner(
            pgrep=CommandResult(rc=127, out="missing"), ps=CommandResult(rc=127, out="missing")
        )

        rc = self._run_policy(cache, runner)

        self.assertIsNone(rc)
        self.assertIn(["sensors"], runner.calls)
        self.assertEqual(cache.finalized[-1]["action"], "REFRESH_SYSFS_MISSING")

    def test_process_check_unavailable_allows_refresh_when_hard_stale(self) -> None:
        cache = _PolicyCache(has_cache=True, age=3700, ok=1)
        runner = _PolicyRunner(
            pgrep=CommandResult(rc=127, out="missing"), ps=CommandResult(rc=127, out="missing")
        )

        rc = self._run_policy(cache, runner)

        self.assertIsNone(rc)
        self.assertIn(["sensors"], runner.calls)
        self.assertEqual(cache.finalized[-1]["action"], "REFRESH_HARD_STALE")

    def test_timeout_preserves_previous_valid_cache(self) -> None:
        main_mod = self._main_mod()
        cache = _PolicyCache(has_cache=True, age=700, ok=1, data=GOOD_SENSORS_STDOUT)
        runner = _PolicyRunner(sensors=CommandResult(rc=124, out="", err="", stdout=""))
        delta = SimpleNamespace(max_delta_c=12, comparable_pairs=2, sysfs_missing=0)

        with patch.object(main_mod, "compute_sysfs_vs_sensors_delta", return_value=delta):
            rc = self._run_policy(cache, runner)

        self.assertIsNone(rc)
        self.assertEqual(cache.read_ok("sensors_plain"), 1)
        self.assertEqual(cache.read_data("sensors_plain"), GOOD_SENSORS_STDOUT)
        self.assertEqual(cache.writes, [])
        self.assertEqual(cache.finalized[-1]["action"], "REFRESH_DELTA_TOO_HIGH")
        self.assertEqual(cache.finalized[-1]["source"], "CACHE")

    def test_critical_stderr_still_raises_existing_failsafe_exception(self) -> None:
        main_mod = self._main_mod()
        cache = _PolicyCache(has_cache=False, age=999999, ok=0, data="")
        runner = _PolicyRunner(
            sensors=CommandResult(
                rc=0, out=SENSORS_ALARM_STDERR, err=SENSORS_ALARM_STDERR, stdout=""
            )
        )

        with self.assertRaises(main_mod.SensorsCriticalStderrError):
            self._run_policy(cache, runner)

        self.assertIn(["sensors"], runner.calls)
        self.assertEqual(cache.writes, [])


if __name__ == "__main__":
    unittest.main()
