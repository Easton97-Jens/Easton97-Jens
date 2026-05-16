from __future__ import annotations

import csv
import fcntl
import json
import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Sequence, TextIO

from .temperature_history import (
    DEFAULT_TEMPERATURE_HISTORY_PATH,
    DEFAULT_TEMPERATURE_WIDE_PATH,
    TemperatureHistoryRecord,
    append_temperature_history,
    extract_temperature_history_records,
    normalize_temperature_history_records,
    update_temperature_wide,
)
from .utils import CommandResult, safe_run

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LOG_PATH = PROJECT_ROOT / "logs" / "sensor_debug.log"
DEFAULT_STATE_PATH = PROJECT_ROOT / "logs" / "sensor_debug_state.json"
DEFAULT_ACTIVE_PATH = PROJECT_ROOT / "logs" / "sensor_debug.active"
MAX_LOG_SIZE_MB = 50
LOG_ROTATE_KEEP = 1
MAX_LOG_LINE_CHARS = 300
RAW_REFRESH_BLOCK_SOURCES: set[str] = set()

_TEMP_RE = re.compile(r"([-+]?[0-9]+(?:\.[0-9]+)?)\s*(?:°?\s*C|degrees?\s+C)\b", re.I)
_NUMERIC_TEMP_RE = re.compile(r"^\s*([-+]?[0-9]+(?:\.[0-9]+)?)\s*$")
_RPM_RE = re.compile(r"([-+]?[0-9]+(?:\.[0-9]+)?)\s*RPM\b", re.I)
_VALUE_UNIT_RE = re.compile(r"[-+]?[0-9]+(?:\.[0-9]+)?\s*(?:mV|V|A|W|%)\b", re.I)
_NUMBER_RE = re.compile(r"[-+]?[0-9]+(?:\.[0-9]+)?")
_FIELD_RE = re.compile(r"^\s*([^:|,]+):\s*(.*?)\s*$")
_SENSOR_FIELD_RE = re.compile(
    r"^(temp\d+|fan\d+|in\d+|pwm\d+|core\s+\d+|vcore|avcc|3vsb|vbat|\+3\.3v|"
    r"systin|cputin|auxtin\d*|peci\s+agent\s+\d+|cpu\d+_vid)\b",
    re.I,
)
_NULL_TEXTS = {"", "0", "0.0", "+0", "+0.0", "na", "n/a", "ns", "no reading", "none"}


@dataclass(slots=True)
class RawAnalysis:
    sensor_count: int = 0
    dimm_sensor_count: int = 0
    null_empty_count: int = 0
    temperature_count: int = 0
    fan_count: int = 0
    parse_error_count: int = 0
    parsed_dimm_names: list[str] = field(default_factory=list)
    temperature_values: dict[str, float] = field(default_factory=dict)


def _ts() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _epoch() -> int:
    return int(time.time())


def _cmd_text(cmd: Sequence[str] | str) -> str:
    if isinstance(cmd, str):
        return cmd
    return " ".join(str(part) for part in cmd)


def _safe_int(value: object, default: int = 0) -> int:
    if not isinstance(value, (str, bytes, bytearray, int, float)):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _is_nullish(raw_value: str) -> bool:
    text = (raw_value or "").strip().lower()
    if text in _NULL_TEXTS:
        return True
    if "no reading" in text:
        return True
    return False


def _is_zero_temperature(match: re.Match[str] | None) -> bool:
    if match is None:
        return False
    try:
        return float(match.group(1)) == 0.0
    except ValueError:
        return False


def _analyze_sensors_raw(raw: str) -> RawAnalysis:
    analysis = RawAnalysis()
    section = ""
    for line in (raw or "").splitlines():
        stripped = line.strip()
        if not stripped:
            section = ""
            continue
        if line == stripped and ":" not in stripped and "|" not in stripped:
            section = stripped
            continue
        if stripped.lower().startswith("adapter:"):
            continue

        match = _FIELD_RE.match(line)
        if not match:
            continue
        field_name = match.group(1).strip()
        value = match.group(2).strip()
        temp_match = _TEMP_RE.search(value)
        fan_match = _RPM_RE.search(value)
        has_sensor_unit = bool(temp_match or fan_match or _VALUE_UNIT_RE.search(value))
        if not _SENSOR_FIELD_RE.search(field_name) and not has_sensor_unit:
            continue

        analysis.sensor_count += 1
        key = f"{section}|{field_name}" if section else field_name
        if temp_match:
            analysis.temperature_count += 1
            try:
                analysis.temperature_values[key] = float(temp_match.group(1))
            except ValueError:
                analysis.parse_error_count += 1
        if fan_match or field_name.lower().startswith("fan"):
            analysis.fan_count += 1
        if _is_nullish(value) or _is_zero_temperature(temp_match):
            analysis.null_empty_count += 1

    if raw.strip() and analysis.sensor_count == 0:
        analysis.parse_error_count += 1
    return analysis


def _parse_ipmi_csv_line(line: str) -> tuple[str, str, str]:
    parts = [
        (part or "").strip().strip('"').strip()
        for part in next(csv.reader([line], skipinitialspace=True))
    ]
    if not parts:
        return "", "", ""
    name = parts[0]
    status = _find_ipmi_status(parts[1:])
    reading = _find_ipmi_temperature_reading(parts[1:])
    return name, status, reading


def _parse_ipmi_pipe_line(line: str) -> tuple[str, str, str]:
    parts = [(part or "").strip().strip('"').strip() for part in line.split("|")]
    if not parts:
        return "", "", ""
    name = parts[0]
    status = _find_ipmi_status(parts[1:])
    reading = _find_ipmi_temperature_reading(parts[1:])
    return name, status, reading


def _find_ipmi_status(fields: list[str]) -> str:
    for item in fields:
        normalized = (item or "").strip().lower()
        if normalized == "ok":
            return "ok"
    for item in fields:
        normalized = (item or "").strip().lower()
        if normalized in {"na", "n/a", "ns", "nr", "cr", "nc", "lnc", "unc", "uc", "unr"}:
            return normalized
    return ""


def _find_ipmi_temperature_reading(fields: list[str]) -> str:
    for item in fields:
        cleaned = (item or "").strip()
        if _TEMP_RE.search(cleaned):
            return cleaned
    status_index = -1
    for idx, item in enumerate(fields):
        if (item or "").strip().lower() == "ok":
            status_index = idx
            break
    candidates = fields[status_index + 1 :] if status_index >= 0 else fields
    for item in candidates:
        cleaned = (item or "").strip()
        if _NUMERIC_TEMP_RE.match(cleaned):
            return cleaned
    for item in fields:
        cleaned = (item or "").strip()
        if _NUMERIC_TEMP_RE.match(cleaned):
            return cleaned
    return ""


def _extract_ipmi_temperature_value(reading: str) -> float | None:
    match = _TEMP_RE.search(reading or "")
    if match is None:
        match = _NUMERIC_TEMP_RE.match(reading or "")
    if match is None:
        return None
    try:
        return float(match.group(1))
    except ValueError:
        return None


def _is_ipmi_dimm_temp_name(name: str) -> bool:
    name_l = (name or "").lower()
    return "dimm" in name_l and "temp" in name_l


def _analyze_ipmi_raw(raw: str) -> RawAnalysis:
    analysis = RawAnalysis()
    parsed_any = False
    for line in (raw or "").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        try:
            if "," in stripped:
                name, status, reading = _parse_ipmi_csv_line(stripped)
            elif "|" in stripped:
                name, status, reading = _parse_ipmi_pipe_line(stripped)
            else:
                continue
        except (csv.Error, ValueError):
            analysis.parse_error_count += 1
            continue
        if not name:
            continue
        parsed_any = True

        value_text = " ".join(part for part in (status, reading) if part)
        temp_value = _extract_ipmi_temperature_value(reading)
        fan_match = _RPM_RE.search(reading)
        has_sensor_value = bool(temp_value is not None or fan_match or "temp" in name.lower())
        if not has_sensor_value:
            continue

        analysis.sensor_count += 1
        if temp_value is not None or "temp" in name.lower():
            analysis.temperature_count += 1
            if temp_value is not None:
                analysis.temperature_values[name] = temp_value
        if _is_ipmi_dimm_temp_name(name):
            analysis.dimm_sensor_count += 1
            analysis.parsed_dimm_names.append(name)
        if fan_match or "fan" in name.lower():
            analysis.fan_count += 1
        if _is_nullish(value_text) or temp_value == 0.0:
            analysis.null_empty_count += 1

    if raw.strip() and not parsed_any:
        analysis.parse_error_count += 1
    return analysis


def analyze_raw_output(source: str, cmd: Sequence[str] | str, raw: str) -> RawAnalysis:
    text = _cmd_text(cmd).lower()
    source_l = source.lower()
    if "sensors" == text.strip() or source_l.startswith("sensors"):
        return _analyze_sensors_raw(raw)
    if "ipmitool" in text or source_l.startswith("ipmi"):
        return _analyze_ipmi_raw(raw)
    non_empty_lines = [line for line in (raw or "").splitlines() if line.strip()]
    return RawAnalysis(sensor_count=len(non_empty_lines))


def _read_key_value_file(path: Path) -> dict[str, str]:
    data: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return data
    for line in lines:
        if ":" not in line:
            continue
        key, val = line.split(":", 1)
        data[key.strip()] = val.strip()
    return data


def _proc_status(pid: str) -> tuple[str, str]:
    status = _read_key_value_file(Path("/proc") / pid / "status")
    return status.get("Name", ""), status.get("State", "")


def _count_processes() -> tuple[int, int, int, int]:
    process_count = 0
    zombie_count = 0
    ipmitool_count = 0
    sensors_count = 0
    proc = Path("/proc")
    try:
        entries = list(proc.iterdir())
    except OSError:
        return 0, 0, 0, 0

    for entry in entries:
        if not entry.name.isdigit():
            continue
        process_count += 1
        name, state = _proc_status(entry.name)
        if state.startswith("Z"):
            zombie_count += 1
        if name == "ipmitool":
            ipmitool_count += 1
        elif name == "sensors":
            sensors_count += 1
    return process_count, zombie_count, ipmitool_count, sensors_count


def collect_system_snapshot() -> dict[str, object]:
    status = _read_key_value_file(Path("/proc/self/status"))
    meminfo = _read_key_value_file(Path("/proc/meminfo"))
    process_count, zombie_count, ipmitool_count, sensors_count = _count_processes()

    fd_count = -1
    try:
        fd_count = len(list(Path("/proc/self/fd").iterdir()))
    except OSError:
        pass

    file_handles_allocated = -1
    try:
        file_nr = Path("/proc/sys/fs/file-nr").read_text(encoding="utf-8").split()
        if file_nr:
            file_handles_allocated = _safe_int(file_nr[0], -1)
    except OSError:
        pass

    load1 = load5 = load15 = -1.0
    try:
        load1, load5, load15 = os.getloadavg()
    except OSError:
        pass

    return {
        "pid": os.getpid(),
        "rss_kb": _safe_int(status.get("VmRSS", "0 kB").split()[0], -1),
        "vms_kb": _safe_int(status.get("VmSize", "0 kB").split()[0], -1),
        "mem_available_kb": _safe_int(meminfo.get("MemAvailable", "0 kB").split()[0], -1),
        "load1": round(load1, 2),
        "load5": round(load5, 2),
        "load15": round(load15, 2),
        "process_open_fds": fd_count,
        "file_handles_allocated": file_handles_allocated,
        "process_count": process_count,
        "zombie_count": zombie_count,
        "zombies_present": 1 if zombie_count > 0 else 0,
        "ipmitool_process_count": ipmitool_count,
        "sensors_process_count": sensors_count,
    }


def _is_safety_critical_source(source: str) -> bool:
    return source.lower().startswith("sensors")


def _refresh_source_label(source: str, cmd: Sequence[str] | str) -> str:
    source_l = source.lower()
    cmd_l = _cmd_text(cmd).lower()
    if source_l.startswith("ipmi") or "ipmitool" in cmd_l:
        return "ipmi"
    if source_l.startswith("sensors") or cmd_l.strip() == "sensors":
        return "sensors"
    if source_l.startswith("liquidctl") or "liquidctl" in cmd_l:
        return "liquidctl"
    if source_l.startswith("sysfs"):
        return "sysfs"
    return ""


def _should_log_raw_for_real_refresh(
    *,
    source: str,
    cmd: Sequence[str] | str,
    action: str,
    cache_used: bool,
) -> bool:
    if action != "REFRESH" or cache_used:
        return False
    return _refresh_source_label(source, cmd) in RAW_REFRESH_BLOCK_SOURCES


def _raw_refresh_fields(
    *,
    source: str,
    cmd: Sequence[str] | str,
    stdout_text: str,
    stderr_text: str,
) -> dict[str, object]:
    return {
        "refresh_epoch": _epoch(),
        "refresh_iso": _ts(),
        "refresh_source": _refresh_source_label(source, cmd),
        "raw_logging": "multiline_block",
        "raw_stdout_len": len(stdout_text),
        "raw_stderr_len": len(stderr_text),
        "raw_line_count": len(stdout_text.splitlines()),
    }


def _bounded_line(line: str, *, indent: str = "") -> list[str]:
    text = str(line)
    width = max(1, MAX_LOG_LINE_CHARS - len(indent))
    if not text:
        return [indent]
    return [indent + text[i : i + width] for i in range(0, len(text), width)]


def _append_key_value(lines: list[str], key: str, value: object) -> None:
    for line in _bounded_line(f"{key}={value}"):
        lines.append(line)


def _append_raw_section(lines: list[str], heading: str, raw_text: str) -> None:
    lines.append(heading)
    raw_lines = raw_text.splitlines()
    if not raw_lines:
        lines.append("  <empty>")
        return
    for raw_line in raw_lines:
        lines.extend(_bounded_line(raw_line, indent="  "))


def _format_refresh_block(
    *,
    event: dict[str, object],
    stdout_text: str,
    stderr_text: str,
) -> str:
    source_label = str(event.get("refresh_source") or event.get("source") or "sensor").upper()
    lines = [f"[{source_label} REFRESH]"]
    for key in (
        "refresh_iso",
        "refresh_epoch",
        "poll_id",
        "source",
        "cmd",
        "duration_sec",
        "exit_code",
        "sensor_count",
        "temperature_count",
        "dimm_sensor_count",
        "valid_dimm_temperature_count",
        "expected_dimm_sensor_count",
        "issues",
    ):
        if key in event:
            label = "time" if key == "refresh_iso" else key
            _append_key_value(lines, label, event[key])
    lines.append("")
    _append_raw_section(lines, "RAW STDOUT:", stdout_text)
    lines.append("")
    _append_raw_section(lines, "RAW STDERR:", stderr_text)
    lines.append("-" * 48)
    return "\n".join(lines) + "\n"


def _should_request_diagnostics(source: str, issues: Sequence[str]) -> bool:
    if not issues:
        return False
    if not source.lower().startswith("ipmi"):
        return True
    serious_ipmi_issues = {
        "empty_output",
        "timeout",
        "nonzero_exit",
    }
    return any(issue in serious_ipmi_issues for issue in issues)


class SensorDebugLogger:
    def __init__(
        self,
        log_path: Path | None = None,
        state_path: Path | None = None,
        active_path: Path | None = None,
        temperature_history_path: Path | None = None,
        temperature_wide_path: Path | None = None,
    ) -> None:
        env_log = os.environ.get("SENSOR_DEBUG_LOG_FILE", "").strip()
        env_state = os.environ.get("SENSOR_DEBUG_STATE_FILE", "").strip()
        env_temperature_history = (
            os.environ.get("TEMPERATURE_LONG_FILE", "").strip()
            or os.environ.get("TEMPERATURE_HISTORY_FILE", "").strip()
        )
        env_temperature_wide = os.environ.get("TEMPERATURE_WIDE_FILE", "").strip()
        self.log_path = log_path or (Path(env_log) if env_log else DEFAULT_LOG_PATH)
        self.state_path = state_path or (Path(env_state) if env_state else DEFAULT_STATE_PATH)
        self.active_path = active_path or DEFAULT_ACTIVE_PATH
        if temperature_history_path is not None:
            self.temperature_history_path = temperature_history_path
        elif env_temperature_history:
            self.temperature_history_path = Path(env_temperature_history)
        else:
            self.temperature_history_path = (
                self.log_path.parent / DEFAULT_TEMPERATURE_HISTORY_PATH.name
            )
        if temperature_wide_path is not None:
            self.temperature_wide_path = temperature_wide_path
        elif env_temperature_wide:
            self.temperature_wide_path = Path(env_temperature_wide)
        else:
            self.temperature_wide_path = self.log_path.parent / DEFAULT_TEMPERATURE_WIDE_PATH.name
        self.poll_id = ""
        self.poll_started_monotonic = 0.0
        self.poll_started_epoch = 0
        self.diagnostics_requested = False
        self.diagnostics_emitted = False
        self.cycle_issue_count = 0
        self.cycle_empty_count = 0
        self.cycle_error_sources: list[str] = []
        self.cycle_error_issues: list[str] = []
        self._temperature_history_seen: set[tuple[str, str, str]] = set()
        self._temperature_poll_records: list[TemperatureHistoryRecord] = []
        self._temperature_poll_timestamp = ""
        self._ended = False
        self.safe_run = safe_run
        self.state = self._load_state()

    def start_poll(self) -> None:
        self._ended = False
        self.poll_started_monotonic = time.monotonic()
        self.poll_started_epoch = _epoch()
        self.poll_id = f"{self.poll_started_epoch}-{os.getpid()}"
        self.cycle_error_sources = []
        self.cycle_error_issues = []
        self._temperature_history_seen = set()
        self._temperature_poll_records = []
        self._temperature_poll_timestamp = ""
        overlap, previous = self._mark_active()
        self._write_event(
            "poll_start",
            {
                "poll_id": self.poll_id,
                "overlap_detected": 1 if overlap else 0,
                "previous_active_poll": previous,
                "system": collect_system_snapshot(),
            },
        )

    def end_poll(self, *, exit_code: int | None = None, status: str = "finished") -> None:
        if self._ended or not self.poll_id:
            return
        self._ended = True
        duration = max(0.0, time.monotonic() - self.poll_started_monotonic)
        self._update_poll_stats(duration)
        self._write_event(
            "poll_end",
            {
                "poll_id": self.poll_id,
                "status": status,
                "exit_code": exit_code,
                "duration_sec": round(duration, 3),
                "cycle_issue_count": self.cycle_issue_count,
                "cycle_empty_response_count": self.cycle_empty_count,
                "system": collect_system_snapshot(),
            },
        )
        self._write_stats_event()
        self._write_temperature_wide(timestamp=self._temperature_poll_timestamp or _ts())
        self._clear_active()
        self._save_state()

    def record_exception(
        self,
        *,
        source: str,
        cmd: Sequence[str] | str,
        duration_sec: float,
        exc: BaseException,
    ) -> None:
        self.cycle_issue_count += 1
        self._remember_cycle_errors(source, ["exception"])
        self.diagnostics_requested = True
        self._update_source_state(source, RawAnalysis(), success=False)
        self._write_event(
            "exception",
            {
                "poll_id": self.poll_id,
                "source": source,
                "cmd": _cmd_text(cmd),
                "duration_sec": round(duration_sec, 3),
                "exception_type": type(exc).__name__,
                "exception": str(exc),
                "system": collect_system_snapshot(),
            },
        )

    def record_command_result(
        self,
        *,
        source: str,
        cmd: Sequence[str] | str,
        result: CommandResult,
        duration_sec: float,
        cache_used: bool,
        action: str,
        diagnostic: bool = False,
        extra_issues: Sequence[str] | None = None,
        extra_fields: dict[str, object] | None = None,
        affects_cycle: bool = True,
        affects_source_state: bool = True,
    ) -> list[str]:
        stdout_text = result.stdout if (result.stdout or result.err) else (result.out or "")
        stderr_text = result.err or ""
        combined_out = result.out or ""
        analysis = analyze_raw_output(source, cmd, stdout_text)
        issues = self._detect_issues(
            source=source,
            stdout_text=stdout_text,
            stderr_text=stderr_text,
            rc=result.rc,
            analysis=analysis,
            extra_issues=extra_issues,
        )
        success = result.rc == 0 and not issues
        if affects_source_state:
            self._update_source_state(source, analysis, success=success)
        reset_stats = self._maybe_reset_ipmi_error_history(
            source=source,
            action=action,
            cache_used=cache_used,
            rc=result.rc,
            issues=issues,
            extra_fields=extra_fields,
        )
        if issues and affects_cycle:
            self.cycle_issue_count += len(issues)
            self._remember_cycle_errors(source, issues)
            if _should_request_diagnostics(source, issues):
                self.diagnostics_requested = True
        if "empty_output" in issues and affects_cycle:
            self.cycle_empty_count += 1
        safety_critical = 1 if _is_safety_critical_source(source) else 0
        shutdown_relevant = 1 if safety_critical == 1 and issues else 0

        event = {
            "poll_id": self.poll_id,
            "source": source,
            "action": action,
            "cmd": _cmd_text(cmd),
            "duration_sec": round(duration_sec, 3),
            "cache_used": 1 if cache_used else 0,
            "exit_code": result.rc,
            "stdout_len": len(stdout_text),
            "stderr_len": len(stderr_text),
            "combined_out_len": len(combined_out),
            "sensor_count": analysis.sensor_count,
            "dimm_sensor_count": analysis.dimm_sensor_count,
            "temperature_count": analysis.temperature_count,
            "fan_count": analysis.fan_count,
            "null_empty_count": analysis.null_empty_count,
            "parse_error_count": analysis.parse_error_count,
            "parsed_dimm_names": analysis.parsed_dimm_names,
            "safety_critical": safety_critical,
            "shutdown_relevant": shutdown_relevant,
            "issues": issues,
            "affects_cycle": 1 if affects_cycle else 0,
            "affects_source_state": 1 if affects_source_state else 0,
            "consecutive_errors": self._source_state(source).get("consecutive_errors", 0),
            "system": collect_system_snapshot(),
        }
        if action == "REFRESH" and not cache_used:
            event.update({"refresh_epoch": _epoch(), "refresh_iso": _ts()})
        event.update(extra_fields or {})
        if _should_log_raw_for_real_refresh(
            source=source,
            cmd=cmd,
            action=action,
            cache_used=cache_used,
        ):
            event.update(
                _raw_refresh_fields(
                    source=source,
                    cmd=cmd,
                    stdout_text=stdout_text,
                    stderr_text=stderr_text,
                )
            )
        event.update(reset_stats)
        refresh_block = ""
        multiline = False
        if event.get("raw_logging") == "multiline_block":
            multiline = True
            refresh_block = _format_refresh_block(
                event=event,
                stdout_text=stdout_text,
                stderr_text=stderr_text,
            )
        self._write_event("command", event, multiline=multiline, extra_text=refresh_block)
        if action == "REFRESH" and not cache_used:
            self._record_temperature_history(
                source=source,
                cmd=cmd,
                stdout_text=stdout_text,
                timestamp=str(event.get("refresh_iso") or _ts()),
            )
        if diagnostic:
            self._write_raw_block(source=source, cmd=cmd, result=result, reason="diagnostic")
        return issues

    def record_refresh_raw(
        self,
        *,
        source: str,
        cmd: Sequence[str] | str,
        result: CommandResult,
        duration_sec: float,
        extra_fields: dict[str, object] | None = None,
    ) -> None:
        stdout_text = result.stdout if (result.stdout or result.err) else (result.out or "")
        stderr_text = result.err or ""
        combined_out = result.out or ""
        event: dict[str, object] = {
            "poll_id": self.poll_id,
            "source": source,
            "action": "REFRESH",
            "cmd": _cmd_text(cmd),
            "duration_sec": round(duration_sec, 3),
            "cache_used": 0,
            "exit_code": result.rc,
            "stdout_len": len(stdout_text),
            "stderr_len": len(stderr_text),
            "combined_out_len": len(combined_out),
            "system": collect_system_snapshot(),
        }
        event.update({"refresh_epoch": _epoch(), "refresh_iso": _ts()})
        multiline = False
        refresh_block = ""
        if _should_log_raw_for_real_refresh(
            source=source,
            cmd=cmd,
            action="REFRESH",
            cache_used=False,
        ):
            event.update(
                _raw_refresh_fields(
                    source=source,
                    cmd=cmd,
                    stdout_text=stdout_text,
                    stderr_text=stderr_text,
                )
            )
            multiline = True
            refresh_block = _format_refresh_block(
                event=event,
                stdout_text=stdout_text,
                stderr_text=stderr_text,
            )
        event.update(extra_fields or {})
        self._write_event(
            "command",
            event,
            multiline=multiline,
            extra_text=refresh_block,
        )
        self._record_temperature_history(
            source=source,
            cmd=cmd,
            stdout_text=stdout_text,
            timestamp=str(event.get("refresh_iso") or _ts()),
        )

    def _record_temperature_history(
        self,
        *,
        source: str,
        cmd: Sequence[str] | str,
        stdout_text: str,
        timestamp: str,
    ) -> None:
        try:
            records = normalize_temperature_history_records(
                poll_id=self.poll_id,
                records=extract_temperature_history_records(source, cmd, stdout_text),
                seen_keys=self._temperature_history_seen,
            )
            if records:
                if not self._temperature_poll_timestamp:
                    self._temperature_poll_timestamp = timestamp
                self._temperature_poll_records.extend(records)
            rows_written = append_temperature_history(
                self.temperature_history_path,
                timestamp=timestamp,
                poll_id=self.poll_id,
                records=records,
            )
        except Exception as exc:  # noqa: BLE001  # pylint: disable=broad-exception-caught
            self._write_event(
                "temperature_history",
                {
                    "level": "WARNING",
                    "poll_id": self.poll_id,
                    "source": source,
                    "path": str(self.temperature_history_path),
                    "error": str(exc),
                },
            )
            return

        if rows_written > 0:
            self._write_event(
                "temperature_history",
                {
                    "level": "DEBUG",
                    "poll_id": self.poll_id,
                    "source": source,
                    "path": str(self.temperature_history_path),
                    "rows": rows_written,
                },
            )

    def _write_temperature_wide(self, *, timestamp: str) -> None:
        try:
            sensor_columns = update_temperature_wide(
                self.temperature_wide_path,
                timestamp=timestamp,
                poll_id=self.poll_id,
                records=self._temperature_poll_records,
            )
        except Exception as exc:  # noqa: BLE001  # pylint: disable=broad-exception-caught
            self._write_event(
                "temperature_wide",
                {
                    "level": "WARNING",
                    "poll_id": self.poll_id,
                    "path": str(self.temperature_wide_path),
                    "error": str(exc),
                },
            )
            return

        self._write_event(
            "temperature_wide",
            {
                "level": "DEBUG",
                "poll_id": self.poll_id,
                "path": str(self.temperature_wide_path),
                "sensor_columns": sensor_columns,
            },
        )

    def record_cache_use(
        self,
        *,
        source: str,
        cmd: Sequence[str] | str,
        raw: str,
        ok: int,
        age: int,
        ttl: int,
        action: str,
        extra_fields: dict[str, object] | None = None,
    ) -> list[str]:
        analysis = analyze_raw_output(source, cmd, raw)
        issues = self._detect_issues(
            source=source,
            stdout_text=raw,
            stderr_text="",
            rc=0 if ok == 1 else 1,
            analysis=analysis,
            extra_issues=[] if ok == 1 else ["cache_not_ok"],
        )
        if issues:
            self.cycle_issue_count += len(issues)
            self._remember_cycle_errors(source, issues)
            if _should_request_diagnostics(source, issues):
                self.diagnostics_requested = True
        safety_critical = 1 if _is_safety_critical_source(source) else 0
        shutdown_relevant = 1 if safety_critical == 1 and issues else 0
        event = {
            "poll_id": self.poll_id,
            "source": source,
            "action": action,
            "cmd": _cmd_text(cmd),
            "cache_used": 1,
            "cache_ok": ok,
            "cache_age_sec": age,
            "cache_ttl_sec": ttl,
            "stdout_len": len(raw or ""),
            "stderr_len": 0,
            "combined_out_len": len(raw or ""),
            "exit_code": "cache",
            "sensor_count": analysis.sensor_count,
            "dimm_sensor_count": analysis.dimm_sensor_count,
            "temperature_count": analysis.temperature_count,
            "fan_count": analysis.fan_count,
            "null_empty_count": analysis.null_empty_count,
            "parse_error_count": analysis.parse_error_count,
            "parsed_dimm_names": analysis.parsed_dimm_names,
            "safety_critical": safety_critical,
            "shutdown_relevant": shutdown_relevant,
            "issues": issues,
            "system": collect_system_snapshot(),
        }
        event.update(extra_fields or {})
        self._write_event("cache", event)
        return issues

    def run_failure_diagnostics(
        self,
        cfg,
        runner=None,
        *,
        include_ipmi: bool = False,  # noqa: ANN001
    ) -> None:
        if self.diagnostics_emitted or not self.diagnostics_requested:
            return
        self.diagnostics_emitted = True
        self._write_event(
            "diagnostic_start",
            {"poll_id": self.poll_id, "reason": "error_or_reduced_sensor_count"},
        )
        commands: list[tuple[str, list[str], int]] = []
        if include_ipmi:
            commands.extend(
                [
                    (
                        "ipmi_sensor_list",
                        ["ipmitool", "sensor", "list"],
                        getattr(cfg, "ipmi_timeout_secs", 2),
                    ),
                    ("ipmi_sdr", ["ipmitool", "sdr"], getattr(cfg, "ipmi_timeout_secs", 2)),
                ]
            )
        commands.append(("sensors", ["sensors"], getattr(cfg, "sensors_timeout_secs", 2)))
        for source, cmd, timeout_secs in commands:
            start = time.monotonic()
            if runner is not None:
                res = runner.run(cmd, timeout_secs=timeout_secs)
            else:
                res = self.safe_run(cmd, timeout_secs=timeout_secs, check=False)
            duration = time.monotonic() - start
            self.record_command_result(
                source=source,
                cmd=cmd,
                result=res,
                duration_sec=duration,
                cache_used=False,
                action="DIAGNOSTIC_RAW_DUMP",
                diagnostic=True,
            )
        self._log_dmesg_errors(runner=runner)
        self._write_event("diagnostic_end", {"poll_id": self.poll_id})

    def _detect_issues(
        self,
        *,
        source: str,
        stdout_text: str,
        stderr_text: str,
        rc: int,
        analysis: RawAnalysis,
        extra_issues: Sequence[str] | None,
    ) -> list[str]:
        issues: list[str] = []
        if rc == 124:
            issues.append("timeout")
        elif rc != 0:
            issues.append("nonzero_exit")
        if not (stdout_text or "").strip():
            issues.append("empty_output")
        if stderr_text.strip():
            issues.append("stderr_present")
        if analysis.null_empty_count > 0:
            issues.append("null_or_empty_values")
        if analysis.parse_error_count > 0:
            issues.append("parsing_error")
        if analysis.temperature_count == 0:
            issues.append("missing_temperature_values")
        if self._normal_fan_count(source) > 0 and analysis.fan_count == 0:
            issues.append("missing_fan_values")

        normal_count = self._normal_sensor_count(source)
        if (
            normal_count > 0
            and analysis.sensor_count > 0
            and analysis.sensor_count < max(1, int(normal_count * 0.8))
            and normal_count - analysis.sensor_count >= 3
        ):
            issues.append("reduced_sensor_count")

        for issue in extra_issues or ():
            if issue and issue not in issues:
                issues.append(str(issue))
        return issues

    def _source_state(self, source: str) -> dict[str, object]:
        sources = self.state.setdefault("sources", {})
        if not isinstance(sources, dict):
            sources = {}
            self.state["sources"] = sources
        current = sources.get(source)
        if not isinstance(current, dict):
            current = {
                "last_valid_sensor_count": 0,
                "max_valid_sensor_count": 0,
                "last_valid_temperatures": {},
                "last_valid_fan_count": 0,
                "max_valid_fan_count": 0,
                "last_success_ts": 0,
                "consecutive_errors": 0,
            }
            sources[source] = current
        return current

    def _normal_sensor_count(self, source: str) -> int:
        current = self._source_state(source)
        return max(
            _safe_int(current.get("last_valid_sensor_count"), 0),
            _safe_int(current.get("max_valid_sensor_count"), 0),
        )

    def _normal_fan_count(self, source: str) -> int:
        current = self._source_state(source)
        return max(
            _safe_int(current.get("last_valid_fan_count"), 0),
            _safe_int(current.get("max_valid_fan_count"), 0),
        )

    def _update_source_state(self, source: str, analysis: RawAnalysis, *, success: bool) -> None:
        current = self._source_state(source)
        if success and analysis.sensor_count > 0:
            current["last_valid_sensor_count"] = analysis.sensor_count
            current["max_valid_sensor_count"] = max(
                _safe_int(current.get("max_valid_sensor_count"), 0), analysis.sensor_count
            )
            current["last_valid_fan_count"] = analysis.fan_count
            current["max_valid_fan_count"] = max(
                _safe_int(current.get("max_valid_fan_count"), 0), analysis.fan_count
            )
            current["last_valid_temperatures"] = analysis.temperature_values
            current["last_success_ts"] = _epoch()
            current["consecutive_errors"] = 0
            return
        if not success:
            current["consecutive_errors"] = _safe_int(current.get("consecutive_errors"), 0) + 1

    def _remember_cycle_errors(self, source: str, issues: Sequence[str]) -> None:
        if source not in self.cycle_error_sources:
            self.cycle_error_sources.append(source)
        for issue in issues:
            issue_text = str(issue)
            if issue_text and issue_text not in self.cycle_error_issues:
                self.cycle_error_issues.append(issue_text)

    def _is_successful_full_ipmi_refresh(
        self,
        *,
        source: str,
        action: str,
        cache_used: bool,
        rc: int,
        issues: Sequence[str],
        extra_fields: dict[str, object] | None,
    ) -> bool:
        if not source.lower().startswith("ipmi"):
            return False
        if action != "REFRESH" or cache_used:
            return False
        if rc != 0 or issues:
            return False
        fields = extra_fields or {}
        valid = _safe_int(fields.get("valid_dimm_temperature_count"), -1)
        expected = _safe_int(fields.get("expected_dimm_sensor_count"), -1)
        return expected > 0 and valid >= expected

    def _reset_error_history_for_source(
        self,
        source: str,
        *,
        include_legacy_without_source: bool,
    ) -> tuple[int, int]:
        stats = self.state.setdefault("stats", {})
        if not isinstance(stats, dict):
            stats = {}
            self.state["stats"] = stats
        errors = stats.get("error_events", [])
        if not isinstance(errors, list):
            stats["error_events"] = []
            return 0, 0

        source_l = source.lower()
        kept: list[object] = []
        removed_events = 0
        removed_count = 0
        for item in errors:
            if not isinstance(item, dict):
                kept.append(item)
                continue
            item_source = item.get("source")
            item_sources = item.get("sources")
            has_source_metadata = bool(item_source or item_sources)
            remove = False
            if isinstance(item_source, str) and item_source.lower().startswith(source_l):
                remove = True
            elif isinstance(item_sources, list) and any(
                isinstance(entry, str) and entry.lower().startswith(source_l)
                for entry in item_sources
            ):
                remove = True
            elif include_legacy_without_source and not has_source_metadata:
                remove = True

            if remove:
                removed_events += 1
                removed_count += _safe_int(item.get("count"), 0)
                continue
            kept.append(item)

        stats["error_events"] = kept
        return removed_events, removed_count

    def _maybe_reset_ipmi_error_history(
        self,
        *,
        source: str,
        action: str,
        cache_used: bool,
        rc: int,
        issues: Sequence[str],
        extra_fields: dict[str, object] | None,
    ) -> dict[str, object]:
        if not self._is_successful_full_ipmi_refresh(
            source=source,
            action=action,
            cache_used=cache_used,
            rc=rc,
            issues=issues,
            extra_fields=extra_fields,
        ):
            return {}
        removed_events, removed_count = self._reset_error_history_for_source(
            source,
            include_legacy_without_source=self.cycle_issue_count == 0,
        )
        return {
            "ipmi_error_history_reset": 1,
            "ipmi_error_events_removed": removed_events,
            "ipmi_error_count_removed": removed_count,
        }

    def _update_poll_stats(self, duration: float) -> None:
        now = _epoch()
        stats = self.state.setdefault("stats", {})
        if not isinstance(stats, dict):
            stats = {}
            self.state["stats"] = stats
        durations = stats.get("poll_durations", [])
        if not isinstance(durations, list):
            durations = []
        durations.append({"ts": now, "duration": round(duration, 3)})
        stats["poll_durations"] = [
            item for item in durations if now - _safe_int(item.get("ts")) <= 3600
        ]

        errors = stats.get("error_events", [])
        if not isinstance(errors, list):
            errors = []
        if self.cycle_issue_count > 0:
            errors.append(
                {
                    "ts": now,
                    "count": self.cycle_issue_count,
                    "sources": list(self.cycle_error_sources),
                    "issues": list(self.cycle_error_issues),
                }
            )
        stats["error_events"] = [item for item in errors if now - _safe_int(item.get("ts")) <= 3600]
        stats["successful_polls"] = _safe_int(stats.get("successful_polls"), 0) + (
            1 if self.cycle_issue_count == 0 else 0
        )
        stats["empty_responses"] = (
            _safe_int(stats.get("empty_responses"), 0) + self.cycle_empty_count
        )

    def _write_stats_event(self) -> None:
        stats = self.state.get("stats", {})
        durations = stats.get("poll_durations", []) if isinstance(stats, dict) else []
        duration_values = [
            float(item.get("duration", 0.0))
            for item in durations
            if isinstance(item, dict) and item.get("duration") is not None
        ]
        error_events = stats.get("error_events", []) if isinstance(stats, dict) else []
        errors_per_hour = sum(
            _safe_int(item.get("count"), 0) for item in error_events if isinstance(item, dict)
        )
        avg_duration = sum(duration_values) / len(duration_values) if duration_values else 0.0
        max_duration = max(duration_values) if duration_values else 0.0
        self._write_event(
            "stats",
            {
                "poll_id": self.poll_id,
                "avg_poll_duration_sec_1h": round(avg_duration, 3),
                "max_poll_duration_sec_1h": round(max_duration, 3),
                "errors_per_hour": errors_per_hour,
                "successful_polls_total": _safe_int(stats.get("successful_polls"), 0)
                if isinstance(stats, dict)
                else 0,
                "empty_responses_total": _safe_int(stats.get("empty_responses"), 0)
                if isinstance(stats, dict)
                else 0,
            },
        )

    def _log_dmesg_errors(self, runner=None) -> None:  # noqa: ANN001
        start = time.monotonic()
        cmd = ["dmesg", "--ctime", "--level=err,crit,alert,emerg"]
        if runner is not None:
            res = runner.run(cmd, timeout_secs=2)
        else:
            res = self.safe_run(cmd, timeout_secs=2, check=False)
        duration = time.monotonic() - start
        stdout_text = res.stdout if (res.stdout or res.err) else (res.out or "")
        lines = [line for line in stdout_text.splitlines() if line.strip()]
        self._write_event(
            "dmesg",
            {
                "poll_id": self.poll_id,
                "cmd": "dmesg --ctime --level=err,crit,alert,emerg",
                "duration_sec": round(duration, 3),
                "exit_code": res.rc,
                "stdout_len": len(stdout_text),
                "stderr_len": len(res.err or ""),
                "error_lines": len(lines),
                "available": 1 if res.rc == 0 else 0,
            },
        )
        if res.rc == 0 and stdout_text.strip():
            tail = "\n".join(lines[-50:])
            self._write_raw_block(
                source="dmesg",
                cmd="dmesg --ctime --level=err,crit,alert,emerg",
                result=CommandResult(rc=res.rc, out=tail, err=res.err, stdout=tail),
                reason="kernel_errors",
            )

    def _write_event(
        self,
        event: str,
        payload: dict[str, object],
        *,
        multiline: bool = False,
        extra_text: str = "",
    ) -> None:
        data: dict[str, object] = {"ts": _ts(), "event": event}
        data.update(payload)
        line = json.dumps(
            data,
            ensure_ascii=False,
            sort_keys=True,
            indent=2 if multiline else None,
        )
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        lock_fh = self._acquire_log_write_lock()
        try:
            rotation_payload = self._rotate_log_if_needed(
                incoming_bytes=len(line.encode("utf-8")) + len(extra_text.encode("utf-8")) + 1
            )
            with self.log_path.open("a", encoding="utf-8") as fh:
                if rotation_payload is not None:
                    rotation_data: dict[str, object] = {"ts": _ts(), "event": "log_rotation"}
                    rotation_data.update(rotation_payload)
                    fh.write(json.dumps(rotation_data, ensure_ascii=False, sort_keys=True) + "\n")
                fh.write(line + "\n")
                if extra_text:
                    fh.write(extra_text)
        except OSError:
            pass
        finally:
            self._release_log_write_lock(lock_fh)

    def _acquire_log_write_lock(self) -> TextIO | None:
        lock_path = Path(f"{self.log_path}.lock")
        try:
            lock_path.parent.mkdir(parents=True, exist_ok=True)
            lock_fh = lock_path.open("a", encoding="utf-8")
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
            return lock_fh
        except OSError:
            return None

    def _release_log_write_lock(self, lock_fh: TextIO | None) -> None:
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

    def _rotate_log_if_needed(self, *, incoming_bytes: int = 0) -> dict[str, object] | None:
        max_size_bytes = max(0, int(MAX_LOG_SIZE_MB)) * 1024 * 1024
        try:
            old_size = os.path.getsize(self.log_path)
        except FileNotFoundError:
            return None
        except OSError as exc:
            return {
                "reason": "size_check_failed",
                "max_size_mb": MAX_LOG_SIZE_MB,
                "action": "warning",
                "new_file": self.log_path.name,
                "error": str(exc),
            }

        if old_size + max(0, incoming_bytes) <= max_size_bytes:
            return None

        old_size_mb = round(old_size / (1024 * 1024), 3)
        try:
            keep = max(0, int(LOG_ROTATE_KEEP))
            if keep <= 0:
                self.log_path.unlink(missing_ok=True)
                action = "delete"
            else:
                oldest = Path(f"{self.log_path}.{keep}")
                oldest.unlink(missing_ok=True)
                for idx in range(keep, 1, -1):
                    src = Path(f"{self.log_path}.{idx - 1}")
                    dst = Path(f"{self.log_path}.{idx}")
                    if src.exists():
                        src.replace(dst)
                self.log_path.replace(Path(f"{self.log_path}.1"))
                action = "rotate"
            return {
                "reason": "max_size_exceeded",
                "old_size_mb": old_size_mb,
                "max_size_mb": MAX_LOG_SIZE_MB,
                "action": action,
                "new_file": self.log_path.name,
                "rotate_keep": keep,
            }
        except OSError as exc:
            return {
                "reason": "rotation_failed",
                "old_size_mb": old_size_mb,
                "max_size_mb": MAX_LOG_SIZE_MB,
                "action": "warning",
                "new_file": self.log_path.name,
                "error": str(exc),
            }

    def _write_raw_block(
        self,
        *,
        source: str,
        cmd: Sequence[str] | str,
        result: CommandResult,
        reason: str,
    ) -> None:
        stdout_text = result.stdout if (result.stdout or result.err) else (result.out or "")
        stderr_text = result.err or ""
        self._write_event(
            "raw_output_suppressed",
            {
                "poll_id": self.poll_id,
                "source": source,
                "cmd": _cmd_text(cmd),
                "reason": reason,
                "exit_code": result.rc,
                "stdout_len": len(stdout_text),
                "stderr_len": len(stderr_text),
                "raw_output_saved": 0,
            },
        )

    def _load_state(self) -> dict[str, object]:
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except (OSError, json.JSONDecodeError):
            pass
        return {"sources": {}, "stats": {}}

    def _save_state(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(".json.tmp")
        try:
            tmp.write_text(json.dumps(self.state, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.state_path)
        except OSError:
            pass

    def _mark_active(self) -> tuple[bool, dict[str, object]]:
        previous: dict[str, object] = {}
        overlap = False
        try:
            previous_raw = self.active_path.read_text(encoding="utf-8")
            previous_data = json.loads(previous_raw)
            if isinstance(previous_data, dict):
                previous = previous_data
                prev_pid = _safe_int(previous.get("pid"), 0)
                if prev_pid > 0 and (Path("/proc") / str(prev_pid)).exists():
                    overlap = prev_pid != os.getpid()
        except (OSError, json.JSONDecodeError):
            previous = {}

        payload = {
            "poll_id": self.poll_id,
            "pid": os.getpid(),
            "started_ts": self.poll_started_epoch,
            "started_iso": _ts(),
        }
        self.active_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.active_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
        return overlap, previous

    def _clear_active(self) -> None:
        try:
            raw = self.active_path.read_text(encoding="utf-8")
            current = json.loads(raw)
        except (OSError, json.JSONDecodeError):
            return
        if isinstance(current, dict) and current.get("poll_id") == self.poll_id:
            try:
                self.active_path.unlink(missing_ok=True)
            except OSError:
                pass
