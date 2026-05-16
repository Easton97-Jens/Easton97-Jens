from __future__ import annotations

import csv
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from octo_control.sensor_debug import SensorDebugLogger
from octo_control.utils import CommandResult

IPMI_REFRESH = """System Temp,32,degrees C,ok
P1-DIMM1A Temp,60h,ok,38 degrees C
P1-DIMM1A Temp,60h,ok,39 degrees C
P1-DIMM1B Temp,61h,ok,40 degrees C
"""

LIQUIDCTL_REFRESH = """Aquacomputer Octo
Sensor 1 temperature: 43.2 C
Sensor 2 temperature: 44.0 C
"""

SENSORS_REFRESH = """w83795adg-i2c-0-2f
Adapter: SMBus I801 adapter
temp1:        +40.0 C
temp2:        -56.0 C
fan1:         1200 RPM

coretemp-isa-0000
Adapter: ISA adapter
Core 0:       +37.0 C
"""


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _json_events(path: Path) -> list[dict[str, object]]:
    events: list[dict[str, object]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("{"):
            events.append(json.loads(line))
    return events


def _contains_row(
    rows: list[dict[str, str]],
    *,
    poll_id: str,
    source: str,
    sensor: str,
    temp_c: str,
) -> bool:
    return any(
        row.get("poll_id") == poll_id
        and row.get("source") == source
        and row.get("sensor") == sensor
        and row.get("temp_c") == temp_c
        for row in rows
    )


class TemperatureHistoryTest(unittest.TestCase):
    def test_default_temperature_archive_paths_use_long_and_wide_names(self) -> None:
        with TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            logger = SensorDebugLogger(
                log_path=base / "sensor_debug.log",
                state_path=base / "sensor_debug_state.json",
                active_path=base / "sensor_debug.active",
            )
            logger.start_poll()
            logger.record_refresh_raw(
                source="liquidctl",
                cmd=["liquidctl", "status"],
                result=CommandResult(rc=0, out=LIQUIDCTL_REFRESH, stdout=LIQUIDCTL_REFRESH),
                duration_sec=0.2,
            )
            logger.end_poll(exit_code=0)

            self.assertTrue((base / "temperature_long.csv").exists())
            self.assertTrue((base / "temperature_wide.csv").exists())
            self.assertFalse((base / "temperature_history.csv").exists())

    def test_real_refreshes_append_normalized_temperature_history(self) -> None:
        with TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            history_path = base / "temperature_long.csv"
            wide_path = base / "temperature_wide.csv"
            logger = SensorDebugLogger(
                log_path=base / "sensor_debug.log",
                state_path=base / "sensor_debug_state.json",
                active_path=base / "sensor_debug.active",
                temperature_history_path=history_path,
                temperature_wide_path=wide_path,
            )
            logger.start_poll()
            poll_id = logger.poll_id
            logger.record_refresh_raw(
                source="liquidctl",
                cmd=["liquidctl", "status"],
                result=CommandResult(rc=0, out=LIQUIDCTL_REFRESH, stdout=LIQUIDCTL_REFRESH),
                duration_sec=0.2,
            )
            logger.record_command_result(
                source="ipmi_sdr_temperature",
                cmd=["ipmitool", "-c", "sdr", "type", "Temperature"],
                result=CommandResult(rc=0, out=IPMI_REFRESH, stdout=IPMI_REFRESH),
                duration_sec=1.0,
                cache_used=False,
                action="REFRESH",
            )
            logger.record_command_result(
                source="sensors",
                cmd=["sensors"],
                result=CommandResult(rc=0, out=SENSORS_REFRESH, stdout=SENSORS_REFRESH),
                duration_sec=0.1,
                cache_used=False,
                action="REFRESH",
            )
            logger.record_cache_use(
                source="ipmi_sdr_temperature",
                cmd=["ipmitool", "-c", "sdr", "type", "Temperature"],
                raw=IPMI_REFRESH,
                ok=1,
                age=10,
                ttl=600,
                action="SKIP_NOT_DUE",
            )
            logger.end_poll(exit_code=0)

            rows = _rows(history_path)
            self.assertEqual(
                history_path.read_text(encoding="utf-8").splitlines()[0],
                "timestamp,poll_id,source,sensor,temp_c",
            )
            self.assertTrue(
                _contains_row(
                    rows,
                    poll_id=poll_id,
                    source="liquidctl",
                    sensor="Sensor 1",
                    temp_c="43.2",
                )
            )
            self.assertTrue(
                _contains_row(
                    rows,
                    poll_id=poll_id,
                    source="ipmi",
                    sensor="P1-DIMM1A",
                    temp_c="38",
                )
            )
            self.assertTrue(
                _contains_row(
                    rows,
                    poll_id=poll_id,
                    source="sensors",
                    sensor="coretemp-isa-0000|ISA adapter|Core 0",
                    temp_c="37",
                )
            )
            keys = {(row["poll_id"], row["source"], row["sensor"]) for row in rows}
            self.assertEqual(len(keys), len(rows))
            dimm1a_rows = [
                row for row in rows if row["source"] == "ipmi" and row["sensor"] == "P1-DIMM1A"
            ]
            self.assertEqual(len(dimm1a_rows), 1)
            self.assertEqual(dimm1a_rows[0]["temp_c"], "38")
            self.assertFalse(any(row["temp_c"] == "-56" for row in rows))

            wide_rows = _rows(wide_path)
            self.assertEqual(len(wide_rows), 1)
            wide_row = wide_rows[0]
            self.assertEqual(wide_row["poll_id"], poll_id)
            self.assertEqual(wide_row["liquidctl_Sensor_1"], "43.2")
            self.assertEqual(wide_row["ipmi_P1_DIMM1A"], "38")
            self.assertEqual(wide_row["sensors_coretemp_isa_0000_ISA_adapter_Core_0"], "37")
            self.assertNotIn(
                "sensors_w83795adg_i2c_0_2f_SMBus_I801_adapter_temp2",
                wide_row,
            )

            log_text = (base / "sensor_debug.log").read_text(encoding="utf-8")
            self.assertNotIn("RAW STDOUT", log_text)
            self.assertNotIn("[IPMI REFRESH]", log_text)
            self.assertNotIn("[SENSORS REFRESH]", log_text)

    def test_skip_and_cache_events_do_not_create_temperature_history(self) -> None:
        with TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            history_path = base / "temperature_long.csv"
            wide_path = base / "temperature_wide.csv"
            logger = SensorDebugLogger(
                log_path=base / "sensor_debug.log",
                state_path=base / "sensor_debug_state.json",
                active_path=base / "sensor_debug.active",
                temperature_history_path=history_path,
                temperature_wide_path=wide_path,
            )
            logger.start_poll()
            logger.record_cache_use(
                source="sensors",
                cmd=["sensors"],
                raw=SENSORS_REFRESH,
                ok=1,
                age=30,
                ttl=600,
                action="SKIP_SYSFS_OK",
            )
            logger.end_poll(exit_code=0)

            self.assertFalse(history_path.exists())
            wide_rows = _rows(wide_path)
            self.assertEqual(len(wide_rows), 1)
            self.assertEqual(set(wide_rows[0]), {"timestamp", "poll_id"})

    def test_temperature_history_write_errors_are_logged_as_warnings(self) -> None:
        with TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            bad_history_path = base / "history_as_directory"
            bad_history_path.mkdir()
            log_path = base / "sensor_debug.log"
            logger = SensorDebugLogger(
                log_path=log_path,
                state_path=base / "sensor_debug_state.json",
                active_path=base / "sensor_debug.active",
                temperature_history_path=bad_history_path,
            )
            logger.start_poll()
            logger.record_refresh_raw(
                source="liquidctl",
                cmd=["liquidctl", "status"],
                result=CommandResult(rc=0, out=LIQUIDCTL_REFRESH, stdout=LIQUIDCTL_REFRESH),
                duration_sec=0.2,
            )
            logger.end_poll(exit_code=0)

            warning = next(
                event
                for event in _json_events(log_path)
                if event.get("event") == "temperature_history" and event.get("level") == "WARNING"
            )
            self.assertEqual(warning["source"], "liquidctl")


if __name__ == "__main__":
    unittest.main()
