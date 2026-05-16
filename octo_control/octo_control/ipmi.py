"""IPMI read/parsing helpers for DIMM and system temperature inputs.

This module is intentionally parser-heavy because BMC output differs between
platforms and command modes (`-c` CSV and fallback pipe-separated output).
"""

from __future__ import annotations

import csv
import io
import re
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .cache import CacheManager
from .config import AppConfig
from .logging_de import LoggerDE
from .utils import CommandResult, CommandRunnerLike

if TYPE_CHECKING:
    from .sensor_debug import SensorDebugLogger

IPMI_RAM_CMD = ["ipmitool", "-c", "sdr", "type", "Temperature"]
IPMI_RAM_CMD_TEXT = "ipmitool -c sdr type Temperature"
IPMI_RAM_CMD_FALLBACK = ["ipmitool", "sdr", "type", "Temperature"]
IPMI_RAM_CMD_FALLBACK_TEXT = "ipmitool sdr type Temperature"

_DEGREES_C_RE = re.compile(
    r"([-+]?[0-9]+(?:\.[0-9]+)?)\s+degrees?\s+C\b",
    re.IGNORECASE,
)
_NUMERIC_RE = re.compile(r"^\s*([-+]?[0-9]+(?:\.[0-9]+)?)\s*$")
_SYSTEM_FIELDS = {"systemtemp", "systemtemperature", "systemp"}


@dataclass(slots=True)
class IpmiTempRecord:
    """Normalized temperature record parsed from `ipmitool sdr` output."""

    field: str
    value: str
    status: str
    note: str
    key: str
    override_key: str
    sensor_id: str
    reading_raw: str
    temp_c: int
    is_valid_temp: bool
    is_dimm: bool
    is_system: bool


@dataclass(slots=True)
class _RefreshAttempt:
    """Internal typed container for one IPMI refresh command attempt."""

    cmd_text: str
    res: CommandResult
    records: list[IpmiTempRecord]
    line_count: int
    temperature_row_count: int
    parsed_rows: int
    valid_rows: int
    na_rows: int


def refresh_ipmi_dimms_cache(
    cache: CacheManager,
    runner: CommandRunnerLike,
    cfg: AppConfig,
    logger: LoggerDE | None = None,
    sensor_debug: SensorDebugLogger | None = None,
    *,
    last_real_refresh_ts: int = 0,
    next_allowed_refresh_ts: int = 0,
) -> bool:
    """Refresh the IPMI DIMM cache using primary CSV mode and fallback mode.

    Returns ``True`` only when the newly written cache entry is valid.
    If refresh fails but a previous valid cache exists, the caller can continue
    operating in degraded mode using the older cache.
    """

    prev_cache_usable = 0
    expected_dimm_sensor_count = max(1, int(getattr(cfg, "expected_dimm_sensor_count", 12)))
    prev_dimm_rows = 0
    prev_valid_rows = 0
    if cache.has_cache("ipmi_dimms") and cache.read_ok("ipmi_dimms") == 1:
        prev_records = parse_ipmi_temp_records(cache.read_data("ipmi_dimms"))
        if prev_records:
            prev_dimm_rows = sum(1 for rec in prev_records if rec.is_dimm)
            prev_valid_rows = sum(1 for rec in prev_records if rec.is_dimm and rec.is_valid_temp)
            prev_cache_usable = 1 if prev_valid_rows >= expected_dimm_sensor_count else 0

    def _run_and_parse(cmd: list[str], cmd_text: str) -> _RefreshAttempt:
        started = time.monotonic()
        try:
            res = runner.run(cmd, timeout_secs=cfg.ipmi_timeout_secs)
        except Exception as exc:
            if sensor_debug is not None:
                sensor_debug.record_exception(
                    source="ipmi_sdr_temperature",
                    cmd=cmd,
                    duration_sec=time.monotonic() - started,
                    exc=exc,
                )
            raise
        duration = time.monotonic() - started
        records = parse_ipmi_temp_records(res.out)
        line_count = len([line for line in (res.out or "").splitlines() if line.strip()])
        temperature_row_count = _count_ipmi_temperature_rows(res.out)
        parsed_rows = len(records)
        valid_rows = sum(1 for rec in records if rec.is_dimm and rec.is_valid_temp)
        na_rows = sum(1 for rec in records if rec.is_dimm and not rec.is_valid_temp)
        parsed_dimm_names = [rec.field for rec in records if rec.is_dimm]
        hard_failure = res.rc != 0 or not (res.out or "").strip()
        soft_failure_reuses_cache = prev_cache_usable == 1 and not hard_failure
        if sensor_debug is not None:
            extra_issues: list[str] = []
            if (
                line_count > 0
                and parsed_rows == 0
                and not _looks_like_ipmi_temperature_output(res.out)
            ):
                extra_issues.append("parsing_error")
            if parsed_rows > 0 and valid_rows == 0:
                extra_issues.append("missing_dimm_temperature_values")
            if parsed_rows == 0 and line_count > 0:
                extra_issues.append("missing_dimm_temperature_rows")
            if 0 < valid_rows < expected_dimm_sensor_count:
                extra_issues.append("reduced_dimm_sensor_count")
            sensor_debug.record_command_result(
                source="ipmi_sdr_temperature",
                cmd=cmd,
                result=res,
                duration_sec=duration,
                cache_used=False,
                action="REFRESH",
                extra_issues=extra_issues,
                extra_fields={
                    "dimm_sensor_count": parsed_rows,
                    "valid_dimm_temperature_count": valid_rows,
                    "expected_dimm_sensor_count": expected_dimm_sensor_count,
                    "ipmi_temperature_row_count": temperature_row_count,
                    "parsed_dimm_names": parsed_dimm_names,
                    "parsed_dimm_names_source": "refresh",
                    "ipmi_last_real_refresh_ts": last_real_refresh_ts,
                    "ipmi_next_allowed_refresh_ts": next_allowed_refresh_ts,
                },
                affects_cycle=not soft_failure_reuses_cache,
                affects_source_state=not soft_failure_reuses_cache,
            )
        return _RefreshAttempt(
            cmd_text=cmd_text,
            res=res,
            records=records,
            line_count=line_count,
            temperature_row_count=temperature_row_count,
            parsed_rows=parsed_rows,
            valid_rows=valid_rows,
            na_rows=na_rows,
        )

    chosen = _run_and_parse(IPMI_RAM_CMD, IPMI_RAM_CMD_TEXT)
    fallback_used = 0

    res = chosen.res
    parsed_rows = chosen.parsed_rows
    valid_temp_rows = chosen.valid_rows
    parsed_dimm_names = [rec.field for rec in chosen.records if rec.is_dimm]
    line_count = chosen.line_count
    reduced_valid_rows = (
        prev_cache_usable == 1 and prev_valid_rows > 0 and 0 < valid_temp_rows < prev_valid_rows
    )
    reduced_dimm_rows = (
        prev_cache_usable == 1 and prev_dimm_rows > 0 and 0 < parsed_rows < prev_dimm_rows
    )
    reduced_expected_rows = 0 < valid_temp_rows < expected_dimm_sensor_count
    success = (
        1
        if (
            res.rc == 0
            and valid_temp_rows >= expected_dimm_sensor_count
            and not reduced_valid_rows
            and not reduced_dimm_rows
            and not reduced_expected_rows
        )
        else 0
    )
    ok = 1 if success == 1 else 0

    if logger is not None:
        logger.log_dbg(
            f"IPMI cmd={chosen.cmd_text} exitcode={res.rc} raw_lines={line_count} "
            f"dimm_rows={parsed_rows} parsed_ok={valid_temp_rows} "
            f"expected_dimms={expected_dimm_sensor_count} "
            f"temperature_rows={chosen.temperature_row_count} parsed_na={chosen.na_rows}"
        )
        if line_count > 0 and parsed_rows == 0 and not _looks_like_ipmi_temperature_output(res.out):
            logger.log_err("IPMI Parserfehler: CSV-Spalten unerwartet.")
            sample = [line for line in (res.out or "").splitlines() if line.strip()][:3]
            for line in sample:
                logger.log_dbg(f"IPMI parser_beispiel: {line}")
        if parsed_rows > 0 and valid_temp_rows == 0:
            logger.log_warn(
                "IPMI Refresh erkannte DIMM-Zeilen, aber keine gueltigen DIMM-Temperaturen "
                f"(dimm_rows={parsed_rows}, valid_values=0). "
                "Ein vorhandener DIMM-Cache bleibt aktiv "
                "safety_critical=false shutdown_relevant=false"
            )
        elif chosen.temperature_row_count > 0 and parsed_rows == 0:
            logger.log_warn(
                "IPMI Refresh ohne DIMM-Zeilen; nicht-DIMM-Temperaturen werden ignoriert "
                "und ein vorhandener DIMM-Cache bleibt aktiv "
                "safety_critical=false shutdown_relevant=false"
            )
        if reduced_dimm_rows:
            logger.log_warn(
                "IPMI Refresh ignoriert: reduzierte DIMM-Zeilenanzahl "
                f"dimm_rows_now={parsed_rows} dimm_rows_prev={prev_dimm_rows} "
                "safety_critical=false shutdown_relevant=false"
            )
        if reduced_valid_rows:
            logger.log_warn(
                "IPMI Refresh ignoriert: reduzierte DIMM-Sensoranzahl "
                f"valid_now={valid_temp_rows} valid_prev={prev_valid_rows} "
                "safety_critical=false shutdown_relevant=false"
            )
        if reduced_expected_rows:
            logger.log_warn(
                "IPMI Refresh ignoriert: weniger DIMM-Sensoren als erwartet "
                f"valid_now={valid_temp_rows} expected={expected_dimm_sensor_count} "
                "safety_critical=false shutdown_relevant=false"
            )

    if success != 1 and prev_cache_usable == 1:
        if logger is not None:
            logger.log_warn(
                "IPMI Refresh fehlgeschlagen; letzter gueltiger Cache bleibt aktiv "
                "(degraded_reuse=1, stale=true, safety_critical=false, "
                "shutdown_relevant=false)."
            )
        return False

    cache.write(
        "ipmi_dimms",
        cfg.ipmi_dimm_ttl,
        ok,
        res.out,
        meta={
            "cmd": chosen.cmd_text,
            "rc": res.rc,
            "line_count": line_count,
            "temperature_row_count": chosen.temperature_row_count,
            "parsed_rows": parsed_rows,
            "dimm_sensor_count": parsed_rows,
            "valid_dimm_temperature_count": valid_temp_rows,
            "expected_dimm_sensor_count": expected_dimm_sensor_count,
            "parsed_dimm_names": "|".join(parsed_dimm_names),
            "parsed_dimm_names_source": "refresh",
            "valid_temp_rows": valid_temp_rows,
            "success": success,
            "fallback_used": fallback_used,
            "stale": 0 if success == 1 else 1,
            "safety_critical": 0,
            "shutdown_relevant": 0,
            "ipmi_last_real_refresh_ts": last_real_refresh_ts,
            "ipmi_next_allowed_refresh_ts": next_allowed_refresh_ts,
        },
    )
    return ok == 1


def _iter_ipmi_data_lines(raw: str):
    """Yield only data lines from raw cache payloads or direct command output."""

    lines = raw.splitlines()
    if "data<<'__CACHE_EOF__'" not in lines:
        yield from lines
        return

    in_data = False
    for line in lines:
        if line == "data<<'__CACHE_EOF__'":
            in_data = True
            continue
        if line == "__CACHE_EOF__":
            in_data = False
            continue
        if in_data:
            yield line


def _ipmi_key_for_field(field: str) -> str:
    """Build a stable key name from the raw IPMI field label."""

    clean = re.sub(r"[^A-Za-z0-9]+", "_", (field or "").strip().upper()).strip("_")
    if not clean:
        clean = "UNKNOWN"
    if clean in ("SYSTEM_TEMP", "SYSTEM_TEMPERATURE", "SYS_TEMP"):
        return "IPMI_SYS"
    if "DIMM" in clean:
        return f"IPMI_DIMM_{clean}"
    return f"IPMI_{clean}"


def _field_normalized(field: str) -> str:
    """Normalize field names for robust comparisons across platforms."""

    return re.sub(r"[^a-z0-9]+", "", (field or "").strip().lower())


def _is_dimm_temp_field(field: str) -> bool:
    """Return true for DIMM temperature labels, independent of socket prefix."""

    field_l = (field or "").lower()
    return "dimm" in field_l and "temp" in field_l


def _looks_like_ipmi_temperature_output(raw: str) -> bool:
    """Detect parseable-looking IPMI temperature output for diagnostic gating."""

    return bool(_DEGREES_C_RE.search(raw or "") or "dimm" in (raw or "").lower())


def _clean_ipmi_field(value: str) -> str:
    return (value or "").strip().strip('"').strip()


def _find_status_field(fields: list[str]) -> str:
    for field in fields:
        normalized = _clean_ipmi_field(field).lower()
        if normalized == "ok":
            return "ok"
    for field in fields:
        normalized = _clean_ipmi_field(field).lower()
        if normalized in {"na", "n/a", "ns", "nr", "cr", "nc", "lnc", "unc", "uc", "unr"}:
            return normalized
    return ""


def _find_temperature_reading(fields: list[str]) -> str:
    for field in fields:
        cleaned = _clean_ipmi_field(field)
        if _DEGREES_C_RE.search(cleaned):
            return cleaned
    status_index = -1
    for idx, field in enumerate(fields):
        if _clean_ipmi_field(field).lower() == "ok":
            status_index = idx
            break
    candidates = fields[status_index + 1 :] if status_index >= 0 else fields
    for field in candidates:
        cleaned = _clean_ipmi_field(field)
        if _NUMERIC_RE.match(cleaned):
            return cleaned
    for field in fields:
        cleaned = _clean_ipmi_field(field)
        if _NUMERIC_RE.match(cleaned):
            return cleaned
    return ""


def _count_ipmi_temperature_rows(raw: str) -> int:
    count = 0
    for line in _iter_ipmi_data_lines(raw or ""):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            if "," in stripped:
                field, _status, reading, _note, _sensor_id = _parse_csv_line(stripped)
            elif "|" in stripped:
                field, _status, reading, _note, _sensor_id = _parse_pipe_line(stripped)
            else:
                continue
        except (csv.Error, ValueError):
            continue
        if "temp" in field.lower() or _reading_to_value(reading)[1] >= 0:
            count += 1
    return count


def _reading_to_value(reading_raw: str) -> tuple[str, int]:
    """Convert a raw IPMI reading to display text and integer Celsius value."""

    reading = (reading_raw or "").strip()
    if not reading:
        return "No Reading", -1
    reading_l = reading.lower()
    if reading_l in {"ns", "na", "n/a", "no reading"}:
        return "No Reading", -1
    m = _DEGREES_C_RE.search(reading)
    if not m:
        m = _NUMERIC_RE.match(reading)
    if not m:
        return reading, -1
    try:
        temp_c = int(float(m.group(1)) + 0.5)
    except ValueError:
        return "No Reading", -1
    return f"{temp_c}°C", temp_c


def _parse_csv_line(line: str) -> tuple[str, str, str, str, str]:
    """Parse one CSV line produced by ``ipmitool -c``."""

    parts = [
        _clean_ipmi_field(part)
        for part in next(csv.reader(io.StringIO(line), skipinitialspace=True))
    ]
    if not parts:
        return "", "", "", "", ""
    field = parts[0]
    sensor_id = parts[1] if len(parts) > 1 else ""
    status = _find_status_field(parts[1:])
    reading = _find_temperature_reading(parts[1:])
    note = " | ".join(part for part in parts[1:] if part and part not in {status, reading})
    return field, status, reading, note, sensor_id


def _parse_pipe_line(line: str) -> tuple[str, str, str, str, str]:
    """Parse one pipe-separated line produced by fallback IPMI output mode."""

    parts = [_clean_ipmi_field(part) for part in line.split("|")]
    if not parts:
        return "", "", "", "", ""
    field = parts[0]
    sensor_id = parts[1] if len(parts) > 1 else ""
    status = _find_status_field(parts[1:])
    reading = _find_temperature_reading(parts[1:])
    note = " | ".join(part for part in parts[1:] if part and part not in {status, reading})
    return field, status, reading, note, sensor_id


def _assign_override_keys(records: list[IpmiTempRecord]) -> None:
    """Assign stable override keys and disambiguate duplicate field names."""

    by_field: dict[str, int] = {}
    for rec in records:
        by_field[rec.field] = by_field.get(rec.field, 0) + 1

    seen: dict[str, int] = {}
    for rec in records:
        if by_field.get(rec.field, 0) <= 1:
            rec.override_key = f"IPMI:{rec.field}"
            continue

        seen[rec.field] = seen.get(rec.field, 0) + 1
        idx = seen[rec.field]
        if rec.sensor_id:
            rec.override_key = f"IPMI:{rec.sensor_id}|{rec.field}"
        else:
            rec.override_key = f"IPMI:{idx}|{rec.field}"


def parse_ipmi_temp_records(raw: str) -> list[IpmiTempRecord]:
    """Parse raw IPMI output into normalized records for control decisions."""

    records: list[IpmiTempRecord] = []
    for line in _iter_ipmi_data_lines(raw):
        if not line.strip():
            continue

        try:
            if "," in line:
                field, status, reading_raw, note, sensor_id = _parse_csv_line(line)
            elif "|" in line:
                field, status, reading_raw, note, sensor_id = _parse_pipe_line(line)
            else:
                continue
        except (csv.Error, ValueError):
            continue

        if not field:
            continue
        if not _is_dimm_temp_field(field):
            continue

        status_norm = (status or "").strip().lower()
        value, temp_c = _reading_to_value(reading_raw)
        is_valid_temp = status_norm == "ok" and temp_c >= 0
        records.append(
            IpmiTempRecord(
                field=field,
                value=value,
                status=status_norm or "n/a",
                note=note,
                key=_ipmi_key_for_field(field),
                override_key=f"IPMI:{field}",
                sensor_id=sensor_id,
                reading_raw=reading_raw,
                temp_c=temp_c,
                is_valid_temp=is_valid_temp,
                is_dimm=True,
                is_system=False,
            )
        )
    _assign_override_keys(records)
    return records


def parse_dimms_list_from_ipmi_cache(raw: str) -> list[tuple[str, str]]:
    """Return DIMM rows as ``(name, temp-or-NA)`` from cached raw IPMI output."""

    out: list[tuple[str, str]] = []
    for rec in parse_ipmi_temp_records(raw):
        if not rec.is_dimm:
            continue
        if rec.is_valid_temp:
            out.append((rec.field, str(rec.temp_c)))
            continue
        out.append((rec.field, "NA"))
    return out


def parse_dimm_max_from_ipmi_cache(raw: str) -> int:
    """Return the maximum valid DIMM temperature or ``-1`` if unavailable."""

    max_v = -1
    for rec in parse_ipmi_temp_records(raw):
        if not rec.is_dimm or not rec.is_valid_temp:
            continue
        max_v = max(max_v, rec.temp_c)
    return max_v


def parse_system_temp_from_ipmi_cache(raw: str) -> int:
    """Return first valid system temperature from IPMI records or ``-1``."""

    for rec in parse_ipmi_temp_records(raw):
        if not rec.is_system:
            continue
        if rec.is_valid_temp:
            return rec.temp_c
    return -1
