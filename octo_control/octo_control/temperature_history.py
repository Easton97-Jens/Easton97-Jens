from __future__ import annotations

import csv
import fcntl
import io
import math
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence, TextIO

from .ipmi import parse_ipmi_temp_records
from .sensors import parse_sensors_label_records

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TEMPERATURE_LONG_PATH = PROJECT_ROOT / "logs" / "temperature_long.csv"
DEFAULT_TEMPERATURE_HISTORY_PATH = DEFAULT_TEMPERATURE_LONG_PATH
DEFAULT_TEMPERATURE_WIDE_PATH = PROJECT_ROOT / "logs" / "temperature_wide.csv"
TEMPERATURE_HISTORY_HEADER = ["timestamp", "poll_id", "source", "sensor", "temp_c"]
TEMPERATURE_WIDE_BASE_HEADER = ["timestamp", "poll_id"]
MIN_VALID_TEMP_C = 0.0
MAX_VALID_TEMP_C = 125.0

_TEMP_C_RE = re.compile(
    r"([-+]?[0-9]+(?:\.[0-9]+)?)\s*(?:°?\s*C|degrees?\s+C)\b",
    re.IGNORECASE,
)
_NUMBER_RE = re.compile(r"[-+]?[0-9]+(?:\.[0-9]+)?")
_LIQUIDCTL_SENSOR_RE = re.compile(r"\b(Sensor\s+[12])\b", re.IGNORECASE)
_TRAILING_TEMP_RE = re.compile(r"\s+Temp(?:erature)?\s*$", re.IGNORECASE)
_WIDE_COLUMN_RE = re.compile(r"[^A-Za-z0-9]+")


@dataclass(frozen=True, slots=True)
class TemperatureHistoryRecord:
    source: str
    sensor: str
    temp_c: float


def _cmd_text(cmd: Sequence[str] | str) -> str:
    if isinstance(cmd, str):
        return cmd
    return " ".join(str(part) for part in cmd)


def _history_source_label(source: str, cmd: Sequence[str] | str) -> str:
    source_l = (source or "").lower()
    cmd_l = _cmd_text(cmd).lower()
    if source_l.startswith("ipmi") or "ipmitool" in cmd_l:
        return "ipmi"
    if source_l.startswith("sensors") or cmd_l.strip() == "sensors":
        return "sensors"
    if source_l.startswith("liquidctl") or "liquidctl" in cmd_l:
        return "liquidctl"
    return source or "unknown"


def _valid_temp(value: object) -> float | None:
    if not isinstance(value, (str, bytes, bytearray, int, float)):
        return None
    try:
        temp = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(temp) or temp < MIN_VALID_TEMP_C or temp > MAX_VALID_TEMP_C:
        return None
    return temp


def _format_temp(value: float) -> str:
    return f"{value:.3f}".rstrip("0").rstrip(".")


def _normalize_ipmi_sensor_name(name: str) -> str:
    return _TRAILING_TEMP_RE.sub("", (name or "").strip()) or "unknown"


def _extract_liquidctl_temp(line: str, label_match: re.Match[str]) -> float | None:
    after_label = line[label_match.end() :]
    match = _TEMP_C_RE.search(after_label) or _TEMP_C_RE.search(line)
    if match is not None:
        return _valid_temp(match.group(1))

    number_match = _NUMBER_RE.search(after_label)
    if number_match is None:
        return None
    return _valid_temp(number_match.group(0))


def _extract_liquidctl_records(raw: str) -> list[TemperatureHistoryRecord]:
    records: list[TemperatureHistoryRecord] = []
    for line in (raw or "").splitlines():
        label_match = _LIQUIDCTL_SENSOR_RE.search(line)
        if label_match is None:
            continue
        temp = _extract_liquidctl_temp(line, label_match)
        if temp is None:
            continue
        sensor = " ".join(label_match.group(1).split()).title()
        records.append(TemperatureHistoryRecord(source="liquidctl", sensor=sensor, temp_c=temp))
    return records


def _extract_ipmi_records(raw: str) -> list[TemperatureHistoryRecord]:
    records: list[TemperatureHistoryRecord] = []
    for rec in parse_ipmi_temp_records(raw or ""):
        if not rec.is_valid_temp:
            continue
        temp = _valid_temp(rec.temp_c)
        if temp is None:
            continue
        records.append(
            TemperatureHistoryRecord(
                source="ipmi",
                sensor=_normalize_ipmi_sensor_name(rec.field),
                temp_c=temp,
            )
        )
    return records


def _extract_sensors_records(raw: str) -> list[TemperatureHistoryRecord]:
    records: list[TemperatureHistoryRecord] = []
    for rec in parse_sensors_label_records(raw or ""):
        match = _TEMP_C_RE.search(rec.value)
        if match is None:
            continue
        temp = _valid_temp(match.group(1))
        if temp is None:
            continue
        sensor = rec.canonical_key.removeprefix("SENSORS:")
        records.append(TemperatureHistoryRecord(source="sensors", sensor=sensor, temp_c=temp))
    return records


def extract_temperature_history_records(
    source: str,
    cmd: Sequence[str] | str,
    raw_stdout: str,
) -> list[TemperatureHistoryRecord]:
    label = _history_source_label(source, cmd)
    if label == "ipmi":
        return _extract_ipmi_records(raw_stdout)
    if label == "sensors":
        return _extract_sensors_records(raw_stdout)
    if label == "liquidctl":
        return _extract_liquidctl_records(raw_stdout)
    return []


def normalize_temperature_history_records(
    *,
    poll_id: str,
    records: Sequence[TemperatureHistoryRecord],
    seen_keys: set[tuple[str, str, str]] | None = None,
) -> list[TemperatureHistoryRecord]:
    normalized: list[TemperatureHistoryRecord] = []
    local_seen: set[tuple[str, str, str]] = set()
    for rec in records:
        sensor = (rec.sensor or "").strip()
        source = (rec.source or "").strip()
        temp = _valid_temp(rec.temp_c)
        if not poll_id or not sensor or not source or temp is None:
            continue
        key = (poll_id, source, sensor)
        if key in local_seen or (seen_keys is not None and key in seen_keys):
            continue
        local_seen.add(key)
        normalized.append(TemperatureHistoryRecord(source=source, sensor=sensor, temp_c=temp))
    if seen_keys is not None:
        seen_keys.update(local_seen)
    return normalized


def temperature_wide_column_name(source: str, sensor: str) -> str:
    base = f"{source}_{sensor}"
    column = _WIDE_COLUMN_RE.sub("_", base).strip("_")
    return column or "sensor"


def _acquire_lock(path: Path) -> TextIO | None:
    lock_path = Path(f"{path}.lock")
    try:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock_fh = lock_path.open("a", encoding="utf-8")
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        return lock_fh
    except OSError:
        return None


def _release_lock(lock_fh: TextIO | None) -> None:
    if lock_fh is None:
        return
    try:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass
    try:
        lock_fh.close()
    except OSError:
        pass


def append_temperature_history(
    path: Path,
    *,
    timestamp: str,
    poll_id: str,
    records: Sequence[TemperatureHistoryRecord],
    seen_keys: set[tuple[str, str, str]] | None = None,
) -> int:
    normalized = normalize_temperature_history_records(
        poll_id=poll_id,
        records=records,
        seen_keys=seen_keys,
    )
    rows = [
        [timestamp, poll_id, rec.source, rec.sensor, _format_temp(rec.temp_c)] for rec in normalized
    ]

    if not rows:
        return 0

    path.parent.mkdir(parents=True, exist_ok=True)
    lock_fh = _acquire_lock(path)
    try:
        try:
            needs_header = os.path.getsize(path) == 0
        except FileNotFoundError:
            needs_header = True

        with path.open("a", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh)
            if needs_header:
                writer.writerow(TEMPERATURE_HISTORY_HEADER)
            writer.writerows(rows)
            fh.flush()
            os.fsync(fh.fileno())
        return len(rows)
    finally:
        _release_lock(lock_fh)


def _read_wide_rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    try:
        with path.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            fieldnames = list(reader.fieldnames or [])
            rows = [dict(row) for row in reader]
    except FileNotFoundError:
        return [], []
    if not fieldnames:
        return [], []
    return fieldnames, rows


def _write_wide_rows_atomically(
    path: Path,
    *,
    fieldnames: Sequence[str],
    rows: Sequence[dict[str, str]],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with tmp_path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            for row in rows:
                writer.writerow({name: row.get(name, "") for name in fieldnames})
            fh.flush()
            os.fsync(fh.fileno())
        tmp_path.replace(path)
    except Exception:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise


def _wide_row_text(*, fieldnames: Sequence[str], row: dict[str, str]) -> str:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=fieldnames, extrasaction="ignore")
    writer.writerow({name: row.get(name, "") for name in fieldnames})
    return buffer.getvalue()


def _append_wide_row(path: Path, *, fieldnames: Sequence[str], row: dict[str, str]) -> None:
    data = _wide_row_text(fieldnames=fieldnames, row=row).encode("utf-8")
    fd = os.open(path, os.O_WRONLY | os.O_APPEND)
    try:
        written = os.write(fd, data)
        if written != len(data):
            raise OSError(f"short write while appending {path}: {written}/{len(data)} bytes")
        os.fsync(fd)
    finally:
        os.close(fd)


def update_temperature_wide(
    path: Path,
    *,
    timestamp: str,
    poll_id: str,
    records: Sequence[TemperatureHistoryRecord],
) -> int:
    row: dict[str, str] = {"timestamp": timestamp, "poll_id": poll_id}
    new_columns: list[str] = []
    for rec in normalize_temperature_history_records(poll_id=poll_id, records=records):
        column = temperature_wide_column_name(rec.source, rec.sensor)
        if column in TEMPERATURE_WIDE_BASE_HEADER:
            column = f"sensor_{column}"
        if column not in new_columns:
            new_columns.append(column)
        row[column] = _format_temp(rec.temp_c)

    lock_fh = _acquire_lock(path)
    try:
        existing_header, existing_rows = _read_wide_rows(path)
        fieldnames = [name for name in existing_header if name]
        for base_column in TEMPERATURE_WIDE_BASE_HEADER:
            if base_column not in fieldnames:
                fieldnames.append(base_column)
        missing_columns: list[str] = []
        for column in new_columns:
            if column not in fieldnames:
                fieldnames.append(column)
                missing_columns.append(column)

        if (
            existing_header
            and not missing_columns
            and not any(existing_row.get("poll_id") == poll_id for existing_row in existing_rows)
        ):
            _append_wide_row(path, fieldnames=fieldnames, row=row)
        else:
            rows = [
                existing_row
                for existing_row in existing_rows
                if existing_row.get("poll_id") != poll_id
            ]
            rows.append(row)
            _write_wide_rows_atomically(path, fieldnames=fieldnames, rows=rows)
        return len(new_columns)
    finally:
        _release_lock(lock_fh)
