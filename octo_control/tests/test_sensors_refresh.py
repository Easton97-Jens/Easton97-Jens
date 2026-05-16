from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from octo_control.cache import CacheManager
from octo_control.config import AppConfig
from octo_control.logging_de import LoggerDE
from octo_control.sensors import SensorsCriticalStderrError, refresh_sensors_plain_cache
from octo_control.utils import CommandResult, now_epoch

GOOD_SENSORS_STDOUT = """w83795adg-i2c-0-2f
Adapter: SMBus I801 adapter at 0000:00:1f.3
temp5:        +42.0 C

coretemp-isa-0000
Adapter: ISA adapter
Core 0:       +37.0 C
"""

SENSORS_ALARM_STDERR = (
    "ERROR: Can't get value of subfeature temp1_min_alarm: Can't read\n"
    "ERROR: Can't get value of subfeature temp1_max_alarm: Can't read\n"
)


class _CacheStub:
    def __init__(self, *, has_cache: bool = False, ok: int = 0) -> None:
        self._has_cache = has_cache
        self._ok = ok
        self.writes: list[dict[str, object]] = []

    def has_cache(self, name: str) -> bool:
        del name
        return self._has_cache

    def read_ok(self, name: str) -> int:
        del name
        return self._ok

    def write(self, name: str, ttl: int, ok: int, data: str, *, meta=None) -> None:  # noqa: ANN001
        self.writes.append(
            {"name": name, "ttl": ttl, "ok": ok, "data": data, "meta": dict(meta or {})}
        )
        self._has_cache = True
        self._ok = ok


class _RunnerStub:
    def __init__(self, result: CommandResult) -> None:
        self.result = result
        self.calls: list[tuple[list[str], int | None]] = []

    def run(self, cmd, timeout_secs=None, capture_stderr=True):  # noqa: ANN001, D401
        del capture_stderr
        self.calls.append((list(cmd), timeout_secs))
        return self.result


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


def _age_cache_file(cache_file: Path, age_secs: int) -> None:
    old_ts = now_epoch() - age_secs
    lines = cache_file.read_text(encoding="utf-8").splitlines()
    aged = [f"ts={old_ts}" if line.startswith("ts=") else line for line in lines]
    cache_file.write_text("\n".join(aged) + "\n", encoding="utf-8")


class SensorsRefreshTest(unittest.TestCase):
    def test_stderr_alarm_is_logged_but_not_cached_when_stdout_is_usable(self) -> None:
        res = CommandResult(
            rc=0,
            out=GOOD_SENSORS_STDOUT + SENSORS_ALARM_STDERR,
            err=SENSORS_ALARM_STDERR,
            stdout=GOOD_SENSORS_STDOUT,
        )
        cache = _CacheStub()
        runner = _RunnerStub(res)

        with redirect_stdout(io.StringIO()):
            ok = refresh_sensors_plain_cache(cache, runner, AppConfig(), logger=_logger())

        self.assertTrue(ok)
        self.assertEqual(runner.calls, [(["sensors"], AppConfig().sensors_timeout_secs)])
        self.assertEqual(len(cache.writes), 1)
        self.assertEqual(cache.writes[0]["ok"], 1)
        self.assertEqual(cache.writes[0]["data"], GOOD_SENSORS_STDOUT)
        self.assertEqual(cache.writes[0]["meta"]["stderr_lines"], 2)

    def test_stderr_only_sensors_output_is_not_marked_ok(self) -> None:
        res = CommandResult(rc=0, out=SENSORS_ALARM_STDERR, err=SENSORS_ALARM_STDERR, stdout="")
        cache = _CacheStub()

        with redirect_stdout(io.StringIO()):
            with self.assertRaises(SensorsCriticalStderrError) as caught:
                refresh_sensors_plain_cache(cache, _RunnerStub(res), AppConfig(), logger=_logger())

        self.assertIn("Can't read", caught.exception.stderr_text)
        self.assertEqual(len(cache.writes), 0)

    def test_stderr_only_can_be_downgraded_by_config(self) -> None:
        res = CommandResult(rc=0, out=SENSORS_ALARM_STDERR, err=SENSORS_ALARM_STDERR, stdout="")
        cache = _CacheStub()
        cfg = AppConfig(sensors_stderr_is_critical=0)

        with redirect_stdout(io.StringIO()):
            ok = refresh_sensors_plain_cache(cache, _RunnerStub(res), cfg, logger=_logger())

        self.assertFalse(ok)
        self.assertEqual(len(cache.writes), 1)
        self.assertEqual(cache.writes[0]["ok"], 0)
        self.assertEqual(cache.writes[0]["data"], "")

    def test_critical_stderr_does_not_reuse_previous_cache(self) -> None:
        res = CommandResult(rc=0, out=SENSORS_ALARM_STDERR, err=SENSORS_ALARM_STDERR, stdout="")
        cache = _CacheStub(has_cache=True, ok=1)

        with redirect_stdout(io.StringIO()):
            with self.assertRaises(SensorsCriticalStderrError):
                refresh_sensors_plain_cache(cache, _RunnerStub(res), AppConfig(), logger=_logger())

        self.assertEqual(len(cache.writes), 0)

    def test_timeout_preserves_previous_valid_cache_during_maybe_refresh(self) -> None:
        cfg = AppConfig(sensors_plain_ttl=300, sensors_timeout_secs=2)
        res = CommandResult(rc=124, out="", err="", stdout="")

        with TemporaryDirectory() as tmpdir:
            cache = CacheManager(Path(tmpdir), stale_secs=60, logger=_logger())
            cache.write("sensors_plain", cfg.sensors_plain_ttl, 1, GOOD_SENSORS_STDOUT)
            _age_cache_file(cache.cache_path("sensors_plain"), age_secs=400)

            with redirect_stdout(io.StringIO()):
                ok = cache.maybe_refresh(
                    "sensors_plain",
                    cfg.sensors_plain_ttl,
                    "sensors_plain",
                    lambda: refresh_sensors_plain_cache(
                        cache, _RunnerStub(res), cfg, logger=_logger()
                    ),
                )

            self.assertTrue(ok)
            self.assertEqual(cache.read_ok("sensors_plain"), 1)
            self.assertEqual(cache.read_data("sensors_plain"), GOOD_SENSORS_STDOUT)
            meta = cache.get_last_meta("sensors_plain")
            self.assertIsNotNone(meta)
            self.assertEqual(meta.source, "CACHE")
            self.assertEqual(meta.action, "REFRESH")

    def test_command_result_exposes_stderr_properties(self) -> None:
        res = CommandResult(rc=0, out="stdoutstderr", err="stderr", stdout="stdout")
        self.assertEqual(res.stderr_text, "stderr")
        self.assertTrue(res.has_stderr_error)


if __name__ == "__main__":
    unittest.main()
