from __future__ import annotations

import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from octo_control.cache import CacheManager
from octo_control.config import AppConfig
from octo_control.ipmi import IPMI_RAM_CMD, parse_ipmi_temp_records, refresh_ipmi_dimms_cache
from octo_control.logging_de import LoggerDE
from octo_control.sensor_debug import SensorDebugLogger, analyze_raw_output
from octo_control.utils import CommandResult

IPMI_CSV_12_DIMMS = "\n".join(
    [
        "System Temp,01h,ok,7.1,35 degrees C",
        "P1-DIMM1A Temp,60h,ok,32.1,44 degrees C",
        "P1-DIMM1B Temp,61h,ok,32.2,45 degrees C",
        "P1-DIMM1C Temp,62h,ok,32.3,46 degrees C",
        "P1-DIMM1D Temp,63h,ok,32.4,47 degrees C",
        "P1-DIMM2A Temp,64h,ok,32.5,48 degrees C",
        "P1-DIMM2B Temp,65h,ok,32.6,49 degrees C",
        "P1-DIMM2C Temp,66h,ok,32.7,50 degrees C",
        "P1-DIMM2D Temp,67h,ok,32.8,51 degrees C",
        "P2-DIMM1A Temp,68h,ok,32.9,52 degrees C",
        "P2-DIMM1B Temp,69h,ok,33.0,53 degrees C",
        "P2-DIMM1C Temp,6ah,ok,33.1,54 degrees C",
        "P2-DIMM1D Temp,6bh,ok,33.2,55 degrees C",
    ]
)

IPMI_CSV_QUOTED_12_DIMMS = "\n".join(
    [
        '"System Temp","01h","ok","7.1","35 degree C","ignored"',
        '"P1-DIMM1A Temp","60h","ok","entity,with,comma","38.5 degree C","extra"',
        '"P1-DIMM1B Temp","61h","ok","entity","39.1 degrees C","extra"',
        '"P1-DIMM1C Temp","62h","ok","entity","40.2 degrees C","extra"',
        '"P1-DIMM1D Temp","63h","ok","entity","41.3 degrees C","extra"',
        '"P1-DIMM2A Temp","64h","ok","entity","42.4 degrees C","extra"',
        '"P1-DIMM2B Temp","65h","ok","entity","43.5 degrees C","extra"',
        '"P1-DIMM2C Temp","66h","ok","entity","44.6 degrees C","extra"',
        '"P1-DIMM2D Temp","67h","ok","entity","45.7 degrees C","extra"',
        '"P2-DIMM1A Temp","68h","ok","entity","46.8 degrees C","extra"',
        '"P2-DIMM1B Temp","69h","ok","entity","47.9 degrees C","extra"',
        '"P2-DIMM1C Temp","6ah","ok","entity","48.1 degrees C","extra"',
        '"P2-DIMM1D Temp","6bh","ok","entity","49.2 degrees C","extra"',
    ]
)

IPMI_CSV_NUMERIC_12_DIMMS = "\n".join(
    [
        "System Temp,01h,ok,35",
        "P1-DIMM1A Temp,60h,ok,38",
        "P1-DIMM1B Temp,61h,ok,38.000",
        "P1-DIMM1C Temp,62h,ok,39",
        "P1-DIMM1D Temp,63h,ok,39.5",
        "P1-DIMM2A Temp,64h,ok,40",
        "P1-DIMM2B Temp,65h,ok,40.000",
        "P1-DIMM2C Temp,66h,ok,41",
        "P1-DIMM2D Temp,67h,ok,41.4",
        "P2-DIMM1A Temp,68h,ok,42",
        "P2-DIMM1B Temp,69h,ok,42.2",
        "P2-DIMM1C Temp,6ah,ok,43",
        "P2-DIMM1D Temp,6bh,ok,43.9",
    ]
)

IPMI_DIMM_ROWS_WITHOUT_VALUES = "\n".join(
    [
        "P1-DIMM1A Temp,60h,ok,entity,no reading",
        "P1-DIMM1B Temp,61h,ok,entity,no reading",
        "P1-DIMM1C Temp,62h,ok,entity,no reading",
        "P1-DIMM1D Temp,63h,ok,entity,no reading",
        "P1-DIMM2A Temp,64h,ok,entity,no reading",
        "P1-DIMM2B Temp,65h,ok,entity,no reading",
        "P1-DIMM2C Temp,66h,ok,entity,no reading",
        "P1-DIMM2D Temp,67h,ok,entity,no reading",
        "P2-DIMM1A Temp,68h,ok,entity,no reading",
        "P2-DIMM1B Temp,69h,ok,entity,no reading",
        "P2-DIMM1C Temp,6ah,ok,entity,no reading",
        "P2-DIMM1D Temp,6bh,ok,entity,no reading",
    ]
)

IPMI_PIPE_12_DIMMS = "\n".join(
    [
        "System Temp | 35 degrees C | ok",
        "P1-DIMM1A Temp | 38 degrees C | ok",
        "P1-DIMM1B Temp | 39 degrees C | ok",
        "P1-DIMM1C Temp | 40 degrees C | ok",
        "P1-DIMM1D Temp | 41 degrees C | ok",
        "P1-DIMM2A Temp | 42 degrees C | ok",
        "P1-DIMM2B Temp | 43 degrees C | ok",
        "P1-DIMM2C Temp | 44 degrees C | ok",
        "P1-DIMM2D Temp | 45 degrees C | ok",
        "P2-DIMM1A Temp | 46 degrees C | ok",
        "P2-DIMM1B Temp | 47 degrees C | ok",
        "P2-DIMM1C Temp | 48 degrees C | ok",
        "P2-DIMM1D Temp | 49 degrees C | ok",
    ]
)

IPMI_NON_DIMM_TEMPS = "\n".join(
    [
        "System Temp,01h,ok,7.1,35 degrees C",
        "Peripheral Temp,02h,ok,7.1,36 degrees C",
        "CPU Temp,03h,ok,7.1,37 degrees C",
    ]
)


class _StaticRunner:
    def __init__(self, result: CommandResult) -> None:
        self.result = result
        self.calls: list[list[str]] = []

    def run(self, cmd, timeout_secs: int = 0):  # noqa: ANN001, ANN201
        del timeout_secs
        self.calls.append(list(cmd))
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


def _age_cache_to_old(cache: CacheManager, name: str = "ipmi_dimms") -> None:
    path = cache.cache_path(name)
    lines = path.read_text(encoding="utf-8").splitlines()
    lines = ["ts=1" if line.startswith("ts=") else line for line in lines]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _json_events(path: Path) -> list[dict[str, object]]:
    text = path.read_text(encoding="utf-8")
    decoder = json.JSONDecoder()
    events: list[dict[str, object]] = []
    offset = 0
    while True:
        start = text.find("{", offset)
        if start < 0:
            break
        try:
            obj, end = decoder.raw_decode(text, start)
        except json.JSONDecodeError:
            offset = start + 1
            continue
        if isinstance(obj, dict):
            events.append(obj)
        offset = end
    return events


def _main_mod():
    os.environ.setdefault("OCTO_CONTROL_VENV_MODE", "off")
    import octo_control.__main__ as main_mod  # noqa: PLC0415

    return main_mod


class IpmiParsingTest(unittest.TestCase):
    def test_csv_ipmi_output_parses_12_dimm_sensors(self) -> None:
        records = parse_ipmi_temp_records(IPMI_CSV_12_DIMMS)

        self.assertEqual(len(records), 12)
        self.assertEqual(records[0].field, "P1-DIMM1A Temp")
        self.assertTrue(all(rec.is_dimm for rec in records))
        self.assertTrue(all(rec.is_valid_temp for rec in records))
        self.assertNotIn("System Temp", [rec.field for rec in records])

    def test_sensor_debug_counts_dimm_names_and_ignores_system_temp(self) -> None:
        analysis = analyze_raw_output("ipmi_sdr_temperature", IPMI_RAM_CMD, IPMI_CSV_12_DIMMS)

        self.assertEqual(analysis.sensor_count, 13)
        self.assertEqual(analysis.dimm_sensor_count, 12)
        self.assertEqual(analysis.temperature_count, 13)
        self.assertEqual(analysis.parse_error_count, 0)
        self.assertNotIn("System Temp", analysis.parsed_dimm_names)

    def test_csv_with_quoted_fields_and_decimal_temperatures_parses(self) -> None:
        records = parse_ipmi_temp_records(IPMI_CSV_QUOTED_12_DIMMS)

        self.assertEqual(len(records), 12)
        self.assertEqual(records[0].field, "P1-DIMM1A Temp")
        self.assertEqual(records[0].temp_c, 39)
        self.assertTrue(all(rec.is_valid_temp for rec in records))

    def test_csv_with_numeric_temperature_fields_parses(self) -> None:
        records = parse_ipmi_temp_records(IPMI_CSV_NUMERIC_12_DIMMS)

        self.assertEqual(len(records), 12)
        self.assertEqual(records[0].field, "P1-DIMM1A Temp")
        self.assertEqual(records[0].temp_c, 38)
        self.assertEqual(records[-1].temp_c, 44)
        self.assertTrue(all(rec.is_valid_temp for rec in records))

    def test_pipe_format_remains_supported(self) -> None:
        records = parse_ipmi_temp_records(IPMI_PIPE_12_DIMMS)

        self.assertEqual(len(records), 12)
        self.assertEqual(records[0].field, "P1-DIMM1A Temp")
        self.assertEqual(records[0].temp_c, 38)
        self.assertTrue(all(rec.is_valid_temp for rec in records))

    def test_valid_csv_does_not_set_parsing_error_and_resets_error_counter(self) -> None:
        with TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            log_path = base / "sensor_debug.log"
            state_path = base / "sensor_debug_state.json"
            active_path = base / "sensor_debug.active"

            logger = SensorDebugLogger(
                log_path=log_path,
                state_path=state_path,
                active_path=active_path,
            )
            logger.start_poll()
            logger.record_command_result(
                source="ipmi_sdr_temperature",
                cmd=IPMI_RAM_CMD,
                result=CommandResult(rc=1, out="", err="ipmi failed", stdout=""),
                duration_sec=0.1,
                cache_used=False,
                action="REFRESH",
            )
            logger.end_poll(exit_code=0)

            logger2 = SensorDebugLogger(
                log_path=log_path,
                state_path=state_path,
                active_path=active_path,
            )
            logger2.start_poll()
            issues = logger2.record_command_result(
                source="ipmi_sdr_temperature",
                cmd=IPMI_RAM_CMD,
                result=CommandResult(
                    rc=0,
                    out=IPMI_CSV_12_DIMMS,
                    stdout=IPMI_CSV_12_DIMMS,
                ),
                duration_sec=0.1,
                cache_used=False,
                action="REFRESH",
                extra_fields={"expected_dimm_sensor_count": 12},
            )
            logger2.end_poll(exit_code=0)

            self.assertEqual(issues, [])
            state = json.loads(state_path.read_text(encoding="utf-8"))
            source_state = state["sources"]["ipmi_sdr_temperature"]
            self.assertEqual(source_state["consecutive_errors"], 0)
            self.assertEqual(source_state["last_valid_sensor_count"], 13)

    def test_successful_full_refresh_clears_prior_ipmi_error_stats(self) -> None:
        with TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            cache = CacheManager(base / "cache", stale_secs=60, logger=_logger())
            log_path = base / "sensor_debug.log"
            state_path = base / "sensor_debug_state.json"
            active_path = base / "sensor_debug.active"

            logger = SensorDebugLogger(
                log_path=log_path,
                state_path=state_path,
                active_path=active_path,
            )
            logger.start_poll()
            refresh_ipmi_dimms_cache(
                cache,
                _StaticRunner(
                    CommandResult(rc=0, out=IPMI_NON_DIMM_TEMPS, stdout=IPMI_NON_DIMM_TEMPS)
                ),
                AppConfig(expected_dimm_sensor_count=12),
                logger=_logger(),
                sensor_debug=logger,
                last_real_refresh_ts=100,
                next_allowed_refresh_ts=700,
            )
            logger.end_poll(exit_code=0)

            failed_state = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertGreater(
                failed_state["sources"]["ipmi_sdr_temperature"]["consecutive_errors"], 0
            )
            self.assertGreater(len(failed_state["stats"]["error_events"]), 0)

            logger2 = SensorDebugLogger(
                log_path=log_path,
                state_path=state_path,
                active_path=active_path,
            )
            logger2.start_poll()
            ok = refresh_ipmi_dimms_cache(
                cache,
                _StaticRunner(CommandResult(rc=0, out=IPMI_CSV_12_DIMMS, stdout=IPMI_CSV_12_DIMMS)),
                AppConfig(expected_dimm_sensor_count=12),
                logger=_logger(),
                sensor_debug=logger2,
                last_real_refresh_ts=800,
                next_allowed_refresh_ts=1400,
            )
            logger2.end_poll(exit_code=0)

            self.assertTrue(ok)
            state = json.loads(state_path.read_text(encoding="utf-8"))
            source_state = state["sources"]["ipmi_sdr_temperature"]
            self.assertEqual(source_state["consecutive_errors"], 0)
            self.assertEqual(state["stats"]["error_events"], [])

            events = _json_events(log_path)
            success_event = [
                event
                for event in events
                if event["event"] == "command"
                and event["source"] == "ipmi_sdr_temperature"
                and event["action"] == "REFRESH"
                and event["issues"] == []
            ][-1]
            self.assertEqual(success_event["consecutive_errors"], 0)
            self.assertEqual(success_event["valid_dimm_temperature_count"], 12)
            self.assertEqual(success_event["expected_dimm_sensor_count"], 12)
            self.assertEqual(success_event["ipmi_error_history_reset"], 1)
            self.assertGreaterEqual(success_event["ipmi_error_count_removed"], 1)
            stats_event = [event for event in events if event["event"] == "stats"][-1]
            self.assertEqual(stats_event["errors_per_hour"], 0)

    def test_refresh_updates_cache_and_marks_dimm_values_fresh(self) -> None:
        with TemporaryDirectory() as tmpdir:
            cache = CacheManager(Path(tmpdir), stale_secs=60, logger=_logger())
            runner = _StaticRunner(
                CommandResult(rc=0, out=IPMI_CSV_12_DIMMS, stdout=IPMI_CSV_12_DIMMS)
            )
            cfg = AppConfig(expected_dimm_sensor_count=12)

            ok = refresh_ipmi_dimms_cache(
                cache,
                runner,
                cfg,
                logger=_logger(),
                last_real_refresh_ts=100,
                next_allowed_refresh_ts=700,
            )

            self.assertTrue(ok)
            self.assertEqual(runner.calls, [IPMI_RAM_CMD])
            self.assertEqual(cache.read_ok("ipmi_dimms"), 1)
            meta = cache.read_meta("ipmi_dimms")
            self.assertEqual(meta["success"], "1")
            self.assertEqual(meta["stale"], "0")
            self.assertEqual(meta["dimm_sensor_count"], "12")
            self.assertEqual(meta["valid_dimm_temperature_count"], "12")
            self.assertEqual(meta["expected_dimm_sensor_count"], "12")
            self.assertEqual(meta["temperature_row_count"], "13")
            self.assertEqual(meta["parsed_dimm_names_source"], "refresh")

    def test_refresh_logs_names_from_current_stdout_not_cache(self) -> None:
        with TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            cache = CacheManager(base / "cache", stale_secs=60, logger=_logger())
            cache.write(
                "ipmi_dimms",
                600,
                1,
                IPMI_CSV_12_DIMMS,
                meta={
                    "success": 1,
                    "dimm_sensor_count": 12,
                    "valid_dimm_temperature_count": 12,
                    "expected_dimm_sensor_count": 12,
                },
            )
            runner = _StaticRunner(
                CommandResult(rc=0, out=IPMI_NON_DIMM_TEMPS, stdout=IPMI_NON_DIMM_TEMPS)
            )
            logger = SensorDebugLogger(
                log_path=base / "sensor_debug.log",
                state_path=base / "sensor_debug_state.json",
                active_path=base / "sensor_debug.active",
            )
            logger.start_poll()

            ok = refresh_ipmi_dimms_cache(
                cache,
                runner,
                AppConfig(expected_dimm_sensor_count=12),
                logger=_logger(),
                sensor_debug=logger,
                last_real_refresh_ts=100,
                next_allowed_refresh_ts=700,
            )
            logger.end_poll(exit_code=0)

            self.assertFalse(ok)
            events = _json_events(base / "sensor_debug.log")
            command_event = next(event for event in events if event["event"] == "command")
            self.assertEqual(command_event["parsed_dimm_names"], [])
            self.assertEqual(command_event["parsed_dimm_names_source"], "refresh")
            self.assertEqual(command_event["ipmi_temperature_row_count"], 3)
            self.assertIn("missing_dimm_temperature_rows", command_event["issues"])
            self.assertNotIn("missing_dimm_temperature_values", command_event["issues"])

    def test_refresh_distinguishes_missing_dimm_rows_from_missing_values(self) -> None:
        with TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            cache = CacheManager(base / "cache", stale_secs=60, logger=_logger())
            logger = SensorDebugLogger(
                log_path=base / "sensor_debug.log",
                state_path=base / "sensor_debug_state.json",
                active_path=base / "sensor_debug.active",
            )
            logger.start_poll()

            refresh_ipmi_dimms_cache(
                cache,
                _StaticRunner(
                    CommandResult(
                        rc=0,
                        out=IPMI_DIMM_ROWS_WITHOUT_VALUES,
                        stdout=IPMI_DIMM_ROWS_WITHOUT_VALUES,
                    )
                ),
                AppConfig(expected_dimm_sensor_count=12),
                logger=_logger(),
                sensor_debug=logger,
                last_real_refresh_ts=100,
                next_allowed_refresh_ts=700,
            )
            logger.end_poll(exit_code=0)

            events = _json_events(base / "sensor_debug.log")
            command_event = next(event for event in events if event["event"] == "command")
            self.assertEqual(command_event["dimm_sensor_count"], 12)
            self.assertEqual(command_event["valid_dimm_temperature_count"], 0)
            self.assertIn("missing_dimm_temperature_values", command_event["issues"])
            self.assertNotIn("missing_dimm_temperature_rows", command_event["issues"])

    def test_reduced_dimm_count_not_reported_when_full_cache_is_reused(self) -> None:
        with TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            cache = CacheManager(base / "cache", stale_secs=60, logger=_logger())
            cache.write(
                "ipmi_dimms",
                600,
                1,
                IPMI_CSV_12_DIMMS,
                meta={
                    "success": 1,
                    "dimm_sensor_count": 12,
                    "expected_dimm_sensor_count": 12,
                },
            )
            runner = _StaticRunner(
                CommandResult(rc=0, out=IPMI_NON_DIMM_TEMPS, stdout=IPMI_NON_DIMM_TEMPS)
            )
            logger = SensorDebugLogger(
                log_path=base / "sensor_debug.log",
                state_path=base / "sensor_debug_state.json",
                active_path=base / "sensor_debug.active",
            )
            logger.start_poll()

            ok = refresh_ipmi_dimms_cache(
                cache,
                runner,
                AppConfig(expected_dimm_sensor_count=12),
                logger=_logger(),
                sensor_debug=logger,
                last_real_refresh_ts=100,
                next_allowed_refresh_ts=700,
            )
            logger.end_poll(exit_code=0)

            self.assertFalse(ok)
            self.assertFalse(logger.diagnostics_requested)
            self.assertEqual(cache.read_data("ipmi_dimms"), IPMI_CSV_12_DIMMS)
            events = _json_events(base / "sensor_debug.log")
            command_event = next(event for event in events if event["event"] == "command")
            self.assertEqual(command_event["temperature_count"], 3)
            self.assertEqual(command_event["dimm_sensor_count"], 0)
            self.assertEqual(command_event["parsed_dimm_names"], [])
            self.assertEqual(command_event["parsed_dimm_names_source"], "refresh")
            self.assertEqual(command_event["ipmi_temperature_row_count"], 3)
            self.assertEqual(command_event["affects_cycle"], 0)
            self.assertNotIn("reduced_dimm_sensor_count", command_event["issues"])
            self.assertIn("missing_dimm_temperature_rows", command_event["issues"])
            self.assertFalse(any(event["event"] == "diagnostic_start" for event in events))
            poll_end_event = next(event for event in events if event["event"] == "poll_end")
            self.assertEqual(poll_end_event["cycle_issue_count"], 0)

    def test_refresh_fail_reuse_cache_event_does_not_mark_poll_as_failed(self) -> None:
        main_mod = _main_mod()
        with TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            cache = CacheManager(base / "cache", stale_secs=60, logger=_logger())
            cache.write(
                "ipmi_dimms",
                600,
                1,
                IPMI_CSV_12_DIMMS,
                meta={
                    "success": 1,
                    "dimm_sensor_count": 12,
                    "valid_dimm_temperature_count": 12,
                    "expected_dimm_sensor_count": 12,
                },
            )
            _age_cache_to_old(cache)
            runner = _StaticRunner(
                CommandResult(rc=0, out=IPMI_NON_DIMM_TEMPS, stdout=IPMI_NON_DIMM_TEMPS)
            )
            logger = SensorDebugLogger(
                log_path=base / "sensor_debug.log",
                state_path=base / "sensor_debug_state.json",
                active_path=base / "sensor_debug.active",
            )
            logger.start_poll()

            ok = main_mod._refresh_ipmi_dimms_with_policy(
                _logger(),
                cache,
                runner,
                AppConfig(
                    expected_dimm_sensor_count=12,
                    ipmi_min_refresh_interval_secs=600,
                    ipmi_soft_stale_secs=300,
                    ipmi_hard_stale_secs=900,
                ),
                sensor_debug=logger,
            )
            logger.end_poll(exit_code=0)

            self.assertTrue(ok)
            events = _json_events(base / "sensor_debug.log")
            command_event = next(event for event in events if event["event"] == "command")
            self.assertEqual(command_event["affects_cycle"], 0)
            self.assertEqual(command_event["parsed_dimm_names"], [])
            self.assertEqual(command_event["parsed_dimm_names_source"], "refresh")
            cache_event = next(
                event
                for event in events
                if event["event"] == "cache" and event["action"] == "REFRESH_FAIL_REUSE_CACHE"
            )
            self.assertEqual(cache_event["issues"], [])
            self.assertEqual(cache_event["dimm_sensor_count"], 12)
            self.assertEqual(cache_event["parsed_dimm_names_source"], "cache")
            poll_end_event = next(event for event in events if event["event"] == "poll_end")
            self.assertEqual(poll_end_event["cycle_issue_count"], 0)


if __name__ == "__main__":
    unittest.main()
