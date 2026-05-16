from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from octo_control.sensor_debug import SensorDebugLogger, analyze_raw_output
from octo_control.utils import CommandResult

GOOD_SENSORS = """w83795adg-i2c-0-2f
Adapter: SMBus I801 adapter
temp1:        +40.0 C
temp5:        +42.0 C
fan1:         1200 RPM
fan2:         1300 RPM

coretemp-isa-0000
Adapter: ISA adapter
Core 0:       +37.0 C
"""

BAD_SENSORS_REDUCED = """w83795adg-i2c-0-2f
Adapter: SMBus I801 adapter
temp1:        +0.0 C
"""


def _jsonl_events(log_text: str) -> list[dict[str, object]]:
    decoder = json.JSONDecoder()
    events: list[dict[str, object]] = []
    offset = 0
    while True:
        start = log_text.find("{", offset)
        if start < 0:
            break
        try:
            obj, end = decoder.raw_decode(log_text, start)
        except json.JSONDecodeError:
            offset = start + 1
            continue
        if isinstance(obj, dict):
            events.append(obj)
        offset = end
    return events


def _refresh_block(log_text: str, header: str) -> list[str]:
    lines = log_text.splitlines()
    start = lines.index(header)
    end = next(idx for idx in range(start + 1, len(lines)) if lines[idx].startswith("---"))
    return lines[start : end + 1]


def _assert_no_long_unstructured_lines(test_case: unittest.TestCase, log_text: str) -> None:
    for line in log_text.splitlines():
        if len(line) <= 300:
            continue
        stripped = line.strip()
        test_case.assertTrue(
            stripped.startswith("{"),
            msg=f"unexpected long non-JSON log line: {line[:320]}",
        )
        test_case.assertNotIn("raw_stdout", line)
        test_case.assertNotIn("raw_lines", line)
        test_case.assertNotIn("RAW STDOUT", line)


class SensorDebugTest(unittest.TestCase):
    def test_analyze_sensors_counts_temps_fans_and_null_values(self) -> None:
        analysis = analyze_raw_output("sensors", ["sensors"], GOOD_SENSORS)

        self.assertEqual(analysis.sensor_count, 5)
        self.assertEqual(analysis.temperature_count, 3)
        self.assertEqual(analysis.fan_count, 2)
        self.assertEqual(analysis.null_empty_count, 0)

    def test_logger_persists_baseline_and_detects_reduced_sensor_count(self) -> None:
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
            issues = logger.record_command_result(
                source="sensors",
                cmd=["sensors"],
                result=CommandResult(rc=0, out=GOOD_SENSORS, stdout=GOOD_SENSORS),
                duration_sec=0.1,
                cache_used=False,
                action="REFRESH",
            )
            logger.end_poll(exit_code=0)
            self.assertEqual(issues, [])

            state = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual(state["sources"]["sensors"]["last_valid_sensor_count"], 5)
            self.assertEqual(state["sources"]["sensors"]["last_valid_fan_count"], 2)

            logger2 = SensorDebugLogger(
                log_path=log_path,
                state_path=state_path,
                active_path=active_path,
            )
            logger2.start_poll()
            issues2 = logger2.record_command_result(
                source="sensors",
                cmd=["sensors"],
                result=CommandResult(
                    rc=0,
                    out=BAD_SENSORS_REDUCED,
                    stdout=BAD_SENSORS_REDUCED,
                ),
                duration_sec=0.1,
                cache_used=False,
                action="REFRESH",
            )
            logger2.end_poll(exit_code=0)

            self.assertIn("reduced_sensor_count", issues2)
            self.assertIn("null_or_empty_values", issues2)
            self.assertIn("missing_fan_values", issues2)
            self.assertTrue(logger2.diagnostics_requested)
            log_text = log_path.read_text(encoding="utf-8")
            self.assertIn('"event": "command"', log_text)
            self.assertIn('"event": "stats"', log_text)

    def test_real_refresh_events_do_not_write_raw_blocks_for_sensors_and_ipmi(self) -> None:
        ipmi_raw = "\n".join(
            [
                "P1-DIMM1A Temp,60h,ok,38 degrees C",
                "P1-DIMM1B Temp,61h,ok,39 degrees C",
            ]
        )
        with TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            log_path = base / "sensor_debug.log"
            history_path = base / "temperature_history.csv"
            logger = SensorDebugLogger(
                log_path=log_path,
                state_path=base / "sensor_debug_state.json",
                active_path=base / "sensor_debug.active",
                temperature_history_path=history_path,
            )
            logger.start_poll()
            logger.record_command_result(
                source="sensors",
                cmd=["sensors"],
                result=CommandResult(
                    rc=0,
                    out=GOOD_SENSORS,
                    err="sensors warning\nsecond line",
                    stdout=GOOD_SENSORS,
                ),
                duration_sec=0.123,
                cache_used=False,
                action="REFRESH",
            )
            logger.record_command_result(
                source="ipmi_sdr_temperature",
                cmd=["ipmitool", "-c", "sdr", "type", "Temperature"],
                result=CommandResult(rc=0, out=ipmi_raw, stdout=ipmi_raw),
                duration_sec=1.42,
                cache_used=False,
                action="REFRESH",
            )
            logger.record_cache_use(
                source="ipmi_sdr_temperature",
                cmd=["ipmitool", "-c", "sdr", "type", "Temperature"],
                raw=ipmi_raw,
                ok=1,
                age=10,
                ttl=600,
                action="SKIP_NOT_DUE",
            )
            logger.end_poll(exit_code=0)

            log_text = log_path.read_text(encoding="utf-8")
            events = _jsonl_events(log_text)
            cache_event = next(event for event in events if event["event"] == "cache")
            sensors_event = next(
                event
                for event in events
                if event.get("source") == "sensors" and event.get("action") == "REFRESH"
            )
            ipmi_event = next(
                event
                for event in events
                if event.get("source") == "ipmi_sdr_temperature"
                and event.get("action") == "REFRESH"
            )

            self.assertNotIn('"raw_stdout"', log_text)
            self.assertNotIn('"raw_stderr"', log_text)
            self.assertNotIn('"raw_lines"', log_text)
            self.assertEqual(sensors_event["event"], "command")
            self.assertEqual(ipmi_event["event"], "command")
            self.assertNotIn("raw_logging", sensors_event)
            self.assertNotIn("raw_logging", ipmi_event)
            self.assertNotIn('"raw_logging": "multiline_block"', log_text)
            self.assertNotIn("[SENSORS REFRESH]", log_text)
            self.assertNotIn("[IPMI REFRESH]", log_text)
            self.assertNotIn("RAW STDOUT:", log_text)
            self.assertNotIn("RAW STDERR:", log_text)
            self.assertNotIn("  temp1:        +40.0 C", log_text)
            self.assertNotIn("  sensors warning", log_text)
            self.assertNotIn("  second line", log_text)
            self.assertNotIn("  P1-DIMM1A Temp,60h,ok,38 degrees C", log_text)
            _assert_no_long_unstructured_lines(self, log_text)
            self.assertNotIn("raw_stdout", cache_event)
            self.assertNotIn("raw_lines", cache_event)
            history_text = history_path.read_text(encoding="utf-8")
            self.assertIn("timestamp,poll_id,source,sensor,temp_c", history_text)
            self.assertIn(",ipmi,P1-DIMM1A,38", history_text)
            self.assertIn(",sensors,w83795adg-i2c-0-2f|SMBus I801 adapter|temp1,40", history_text)

    def test_empty_real_refresh_does_not_write_raw_sections_or_history(self) -> None:
        with TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            log_path = base / "sensor_debug.log"
            history_path = base / "temperature_history.csv"
            logger = SensorDebugLogger(
                log_path=log_path,
                state_path=base / "sensor_debug_state.json",
                active_path=base / "sensor_debug.active",
                temperature_history_path=history_path,
            )
            logger.start_poll()
            logger.record_command_result(
                source="sensors",
                cmd=["sensors"],
                result=CommandResult(rc=0, out="", stdout=""),
                duration_sec=0.02,
                cache_used=False,
                action="REFRESH",
            )
            logger.end_poll(exit_code=0)

            log_text = log_path.read_text(encoding="utf-8")
            self.assertIn('"action": "REFRESH"', log_text)
            self.assertNotIn("[SENSORS REFRESH]", log_text)
            self.assertNotIn('"raw_line_count"', log_text)
            self.assertNotIn('"raw_stdout_len"', log_text)
            self.assertNotIn('"raw_stderr_len"', log_text)
            self.assertNotIn('"raw_stdout"', log_text)
            self.assertNotIn("RAW STDOUT:", log_text)
            self.assertFalse(history_path.exists())

    def test_liquidctl_refresh_writes_compact_event_without_raw_block(self) -> None:
        long_line = "Aquacomputer Octo " + ("0123456789" * 40)
        with TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            log_path = base / "sensor_debug.log"
            logger = SensorDebugLogger(
                log_path=log_path,
                state_path=base / "sensor_debug_state.json",
                active_path=base / "sensor_debug.active",
            )
            logger.start_poll()
            logger.record_refresh_raw(
                source="liquidctl",
                cmd=["liquidctl", "status"],
                result=CommandResult(
                    rc=0,
                    out=long_line,
                    err="warning from liquidctl",
                    stdout=long_line,
                ),
                duration_sec=0.5,
            )
            logger.end_poll(exit_code=0)

            self.assertEqual(logger.cycle_issue_count, 0)
            log_text = log_path.read_text(encoding="utf-8")
            events = _jsonl_events(log_text)
            liquidctl_event = next(event for event in events if event.get("source") == "liquidctl")

            self.assertEqual(liquidctl_event["event"], "command")
            self.assertNotEqual(liquidctl_event["event"], "raw_refresh")
            self.assertEqual(liquidctl_event["action"], "REFRESH")
            self.assertEqual(liquidctl_event["cmd"], "liquidctl status")
            self.assertEqual(liquidctl_event["exit_code"], 0)
            self.assertEqual(liquidctl_event["stdout_len"], len(long_line))
            self.assertEqual(liquidctl_event["stderr_len"], len("warning from liquidctl"))
            self.assertIn("duration_sec", liquidctl_event)
            self.assertNotIn("raw_logging", liquidctl_event)
            self.assertNotIn("raw_stdout_len", liquidctl_event)
            self.assertNotIn("raw_stderr_len", liquidctl_event)
            self.assertNotIn("raw_line_count", liquidctl_event)
            self.assertNotIn("raw_stdout", liquidctl_event)
            self.assertNotIn("raw_lines", liquidctl_event)
            self.assertNotIn("[LIQUIDCTL REFRESH]", log_text)
            self.assertNotIn("RAW STDOUT", log_text)
            self.assertNotIn(long_line, log_text)
            self.assertNotIn("warning from liquidctl", log_text)
            _assert_no_long_unstructured_lines(self, log_text)

    def test_sensor_cache_events_do_not_embed_raw_output(self) -> None:
        with TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            log_path = base / "sensor_debug.log"
            logger = SensorDebugLogger(
                log_path=log_path,
                state_path=base / "sensor_debug_state.json",
                active_path=base / "sensor_debug.active",
            )
            logger.start_poll()
            logger.record_cache_use(
                source="sensors",
                cmd=["sensors"],
                raw=GOOD_SENSORS,
                ok=1,
                age=42,
                ttl=600,
                action="SKIP_SYSFS_OK",
            )
            logger.end_poll(exit_code=0)

            events = _jsonl_events(log_path.read_text(encoding="utf-8"))
            cache_event = next(event for event in events if event["event"] == "cache")
            self.assertEqual(cache_event["action"], "SKIP_SYSFS_OK")
            self.assertNotIn("raw_stdout", cache_event)
            self.assertNotIn("raw_stderr", cache_event)
            self.assertNotIn("raw_lines", cache_event)

    def test_sensor_debug_log_rotates_before_next_write(self) -> None:
        with TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            log_path = base / "sensor_debug.log"
            log_path.write_text("old log data\n", encoding="utf-8")
            (base / "sensor_debug.log.1").write_text("previous one\n", encoding="utf-8")

            logger = SensorDebugLogger(
                log_path=log_path,
                state_path=base / "sensor_debug_state.json",
                active_path=base / "sensor_debug.active",
            )

            with patch("octo_control.sensor_debug.MAX_LOG_SIZE_MB", 0):
                logger._write_event("test_event", {"value": 1})

            rotated = base / "sensor_debug.log.1"
            self.assertTrue(log_path.exists())
            self.assertEqual(rotated.read_text(encoding="utf-8"), "old log data\n")
            self.assertFalse((base / "sensor_debug.log.2").exists())

            events = [
                json.loads(line)
                for line in log_path.read_text(encoding="utf-8").splitlines()
                if line.startswith("{")
            ]
            self.assertEqual(events[0]["event"], "log_rotation")
            self.assertEqual(events[0]["reason"], "max_size_exceeded")
            self.assertEqual(events[0]["action"], "rotate")
            self.assertEqual(events[0]["new_file"], "sensor_debug.log")
            self.assertEqual(events[0]["max_size_mb"], 0)
            self.assertEqual(events[1]["event"], "test_event")

    def test_sensor_debug_log_write_handles_missing_empty_and_nested_paths(self) -> None:
        with TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            nested_log_path = base / "nested" / "logs" / "sensor_debug.log"
            logger = SensorDebugLogger(
                log_path=nested_log_path,
                state_path=base / "nested" / "logs" / "sensor_debug_state.json",
                active_path=base / "nested" / "logs" / "sensor_debug.active",
            )
            logger._write_event("missing_file_ok", {"value": 1})

            nested_events = [
                json.loads(line)
                for line in nested_log_path.read_text(encoding="utf-8").splitlines()
                if line.startswith("{")
            ]
            self.assertEqual(nested_events[0]["event"], "missing_file_ok")

            empty_log_path = base / "empty.log"
            empty_log_path.write_text("", encoding="utf-8")
            empty_logger = SensorDebugLogger(
                log_path=empty_log_path,
                state_path=base / "empty_state.json",
                active_path=base / "empty.active",
            )
            with patch("octo_control.sensor_debug.MAX_LOG_SIZE_MB", 0):
                empty_logger._write_event("empty_file_ok", {"value": 2})

            empty_events = [
                json.loads(line)
                for line in empty_log_path.read_text(encoding="utf-8").splitlines()
                if line.startswith("{")
            ]
            self.assertEqual(empty_events[0]["event"], "log_rotation")
            self.assertEqual(empty_events[1]["event"], "empty_file_ok")


if __name__ == "__main__":
    unittest.main()
