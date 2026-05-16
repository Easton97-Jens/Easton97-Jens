from __future__ import annotations

import locale
import os
import sys
import time
import traceback
from pathlib import Path
from typing import Literal, TypeAlias

from .bootstrap import ensure_venv
from .cache import CacheManager, CacheRefreshMeta
from .config import load_config
from .cpu import compute_cpu_values
from .dimm import dimm_health_check, process_dimm_data
from .fan_control import ControlInputs, compute_fan_outputs
from .ipmi import (
    IPMI_RAM_CMD_TEXT,
    parse_ipmi_temp_records,
    refresh_ipmi_dimms_cache,
)
from .labels import LabelOverrides, sysfs_default_name_role
from .lock import FileLock
from .logging_de import LoggerDE
from .octo import ApplyResult, apply_outputs, read_octo_sensors_1_2_c
from .postrun_checks import AuditResult, run_post_run_checks
from .safety import apply_sensor_failures, do_beep, evaluate_critical_and_shutdown
from .sensor_debug import SensorDebugLogger
from .sensors import (
    SensorsCriticalStderrError,
    build_sensors_plain_temp_map,
    compute_w83795_sensors_hint,
    parse_sensors_label_records,
    parse_temp_from_sensors_plain,
    refresh_sensors_plain_cache,
)
from .state import load_state, save_state
from .sysfs import (
    compare_sysfs_vs_sensors_alltemps,
    compute_sysfs_vs_sensors_delta,
    hot_path_read,
    read_sysfs_health_live,
)
from .utils import (
    CommandResult,
    CommandRunner,
    CommandRunnerLike,
    HardwareCallCounter,
    is_plausible_temp_c,
    now_epoch,
    parse_int_round,
    safe_run,
)

ensure_venv(sys.argv[1:])


PHASES = [
    "PHASE 1 STATE",
    "PHASE 2 LOCK",
    "PHASE 2.5 LABEL_OVERRIDE LADEN",
    "PHASE 3 HOT PATH (sysfs + liquidctl)",
    "PHASE 4 KALTPFAD (sensors / ipmi sdr, TTL-basiert)",
    "PHASE 5 PARSING & PRIORITÄTEN",
    "PHASE 6 HEALTHCHECKS",
    "PHASE DELTA ANALYSIS",
    "PHASE 7 ENTSCHEIDUNG & APPLY",
    "PHASE AUDIT (syntax + security + lint + vulnerability)",
]

DeltaPair: TypeAlias = tuple[str, int, int] | tuple[str, int, int, Literal["context"]]


class _SilentLogger:
    icon_ok = ""
    icon_warn = ""
    icon_err = ""
    icon_lock = ""
    icon_cache = ""
    icon_refresh = ""
    icon_rocket = ""
    icon_clock = ""
    icon_info = ""
    icon_dbg = ""

    def log_level_is_debug(self) -> bool:
        return False

    def log_line(self, lvl: str, msg: str) -> None:
        del lvl, msg

    def log_info(self, msg: str) -> None:
        del msg

    def log_warn(self, msg: str) -> None:
        del msg

    def log_err(self, msg: str) -> None:
        del msg

    def log_dbg(self, msg: str) -> None:
        del msg

    def log_dbg_block(self, title: str, body: str) -> None:
        del title, body

    def log_raw_block(self, **kwargs) -> None:
        del kwargs

    def log_info_struct(self, line: str) -> None:
        del line

    def log_error(self, msg: str) -> None:
        del msg

    def log_crit(self, msg: str) -> None:
        del msg

    def log_ok(self, msg: str) -> None:
        del msg

    def phase(self, title: str) -> None:
        del title

    def log_phase(self, title: str) -> None:
        del title


class SensorHardwareLockRunner:
    """Serialize cooperative sensors/ipmitool calls across octo_control processes."""

    def __init__(self, base_runner: CommandRunner, lock_file: Path, logger: LoggerDE) -> None:
        self.base_runner = base_runner
        self.lock_file = lock_file
        self.logger = logger

    def run(
        self,
        cmd,
        timeout_secs: int | None = None,
        capture_stderr: bool = True,
    ) -> CommandResult:
        base = os.path.basename(str(cmd[0])) if cmd else ""
        if base not in ("sensors", "ipmitool"):
            return self.base_runner.run(
                cmd, timeout_secs=timeout_secs, capture_stderr=capture_stderr
            )

        lock = FileLock(self.lock_file)
        if not lock.acquire_nonblocking():
            safety = "true" if base == "sensors" else "false"
            shutdown = "true" if base == "sensors" else "false"
            msg = (
                "ERROR: sensor hardware lock busy "
                f"cmd={' '.join(cmd)} safety_critical={safety} "
                f"shutdown_relevant={shutdown}"
            )
            self.logger.log_warn(msg)
            return CommandResult(rc=125, out=msg, err=msg, stdout="")

        try:
            self.logger.log_dbg(f"SENSOR_HW_LOCK acquired cmd={' '.join(cmd)}")
            return self.base_runner.run(
                cmd, timeout_secs=timeout_secs, capture_stderr=capture_stderr
            )
        finally:
            lock.release()
            self.logger.log_dbg(f"SENSOR_HW_LOCK released cmd={' '.join(cmd)}")


def _set_locale_c() -> None:
    try:
        locale.setlocale(locale.LC_ALL, "C")
    except locale.Error:
        try:
            locale.setlocale(locale.LC_NUMERIC, "C")
        except locale.Error:
            pass


def _log_phase(logger: LoggerDE, phase: str) -> None:
    sep = "=" * 80
    logger.log_phase(sep)
    logger.log_phase(phase)
    logger.log_phase(sep)


def _value_c_text(value: int) -> str:
    if value < 0:
        return "n/a"
    return f"{value}°C"


def _src_label(value: int, src: str) -> str:
    if value < 0:
        return f"n/a({src})"
    return f"{value}({src})"


def _emit_user_anleitung_table(logger: LoggerDE) -> None:
    cols = ["SCHRITT", "AKTION", "BEISPIEL"]
    widths = [8, 60, 80]
    logger.log_table_begin("USER_ANLEITUNG", cols, widths)
    rows = [
        ("1", "Namen ändern", "temp1_input=Mainboard PCH"),
        ("2", "Rolle ändern", "temp1_input ROLE=CHIPSET"),
        (
            "3",
            "sensors Feld umbenennen",
            "SENSORS:w83795adg-i2c-0-2f|SMBus I801 adapter at 0000:00:1f.3|"
            "temp5 DEFAULT_NAME_DE=Gehäuse",
        ),
        ("4", "ipmi DIMM umbenennen", "IPMI:P1-DIMM1A Temp DEFAULT_NAME_DE=RAM A1 ROLE=RAM"),
    ]
    for row in rows:
        logger.log_table_row(list(row), widths)
    logger.log_table_end("USER_ANLEITUNG", len(rows))


def _emit_label_override_summary_table(
    logger: LoggerDE,
    rows: list[tuple[str, int, int, int]],
    *,
    emit_info_lines: bool,
) -> None:
    cols = ["SOURCE", "AUTO", "USER", "EFFEKTIV"]
    widths = [10, 8, 8, 8]
    logger.log_table_begin("LABEL_OVERRIDE_SUMMARY", cols, widths)
    for source, auto, user, total in rows:
        logger.log_table_row([source, str(auto), str(user), str(total)], widths)
        if emit_info_lines:
            logger.log_info(
                f"LABEL_OVERRIDE angewendet source={source} count={total} user={user} auto={auto}"
            )
    logger.log_table_end("LABEL_OVERRIDE_SUMMARY", len(rows))


def _emit_label_keys_index_table(logger: LoggerDE, rows: list[tuple[str, str]]) -> None:
    cols = ["IDX", "KEY", "SOURCE"]
    widths = [6, 120, 10]
    logger.log_table_begin("LABEL_KEYS_INDEX", cols, widths)
    for idx, (key, source) in enumerate(rows, start=1):
        logger.log_table_row([str(idx), key, source], widths)
    logger.log_table_end("LABEL_KEYS_INDEX", len(rows))


def _hint_example_for_key(key: str, source: str) -> tuple[str, str]:
    if source == "SYSFS_ALIAS":
        return f"{key}=Mainboard PCH", "setzt DEFAULT_NAME_DE (und optional ROLE)"
    if source == "SYSFS":
        return f"{key} DEFAULT_NAME_DE=PCH ROLE=CHIPSET", "setzt Name und Rolle für SYSFS"
    if source == "SENSORS":
        return f"{key} DEFAULT_NAME_DE=Gehäuse", "setzt DEFAULT_NAME_DE für sensors Feld"
    if source == "IPMI":
        return f"{key} DEFAULT_NAME_DE=RAM A1 ROLE=RAM", "setzt Name und Rolle für IPMI Feld"
    if source == "OCTO":
        return f"{key} DEFAULT_NAME_DE=Wassertemperatur", "setzt DEFAULT_NAME_DE für OCTO Feld"
    return f"{key}=Neuer Name", "setzt DEFAULT_NAME_DE"


def _emit_label_keys_hint_table(logger: LoggerDE, rows: list[tuple[str, str]]) -> None:
    cols = ["KEY", "BEISPIEL_USER_ZEILE", "ERKLAERUNG"]
    widths = [120, 70, 70]
    logger.log_table_begin("LABEL_KEYS_HINT", cols, widths)
    for key, source in rows:
        example, explanation = _hint_example_for_key(key, source)
        logger.log_table_row([key, example, explanation], widths)
    logger.log_table_end("LABEL_KEYS_HINT", len(rows))


def _emit_ipmi_override_help_table(logger: LoggerDE, ipmi_keys: list[str]) -> None:
    cols = ["BEISPIEL", "ERKLAERUNG"]
    widths = [60, 80]
    logger.log_table_begin("IPMI_OVERRIDE_HELP", cols, widths)
    system_key = "IPMI:System Temp"
    dimm_key = "IPMI:P1-DIMM1A Temp"
    for key in ipmi_keys:
        if "System Temp" in key:
            system_key = key
            break
    for key in ipmi_keys:
        if "DIMM" in key:
            dimm_key = key
            break
    logger.log_table_row(
        [f"{system_key} DEFAULT_NAME_DE=Systemtemperatur", "setzt den Namen der Systemtemperatur"],
        widths,
    )
    logger.log_table_row(
        [
            f"{dimm_key} DEFAULT_NAME_DE=RAM Bank A1 ROLE=RAM",
            "setzt Name und Rolle für DIMM-Sensor",
        ],
        widths,
    )
    logger.log_table_end("IPMI_OVERRIDE_HELP", 2)


def _emit_raw_cache_block(
    logger: LoggerDE,
    cache: CacheManager,
    key: str,
    cmd: str,
    meta: CacheRefreshMeta | None,
    *,
    max_lines: int = 0,
    max_chars: int = 0,
) -> None:
    source = "CACHE"
    age = cache.age(key)
    ttl = 0
    if meta is not None:
        if meta.source in ("CACHE", "REFRESH"):
            source = meta.source
        age = meta.age
        ttl = meta.ttl
    raw = cache.read_data(key)
    logger.log_raw_block(
        cmd=cmd,
        source=source,
        key=key,
        age=age,
        ttl=ttl,
        body=raw,
        max_lines=max_lines,
        max_chars=max_chars,
    )


def _delta_severity(abs_delta: int) -> tuple[str, str]:
    if abs_delta <= 3:
        return "INFO", "OK"
    if abs_delta <= 10:
        return "WARN", "WARN"
    return "ERR", "ERR"


def _emit_delta_table(logger: LoggerDE, pairs: list[DeltaPair]) -> None:
    cols = ["PAIR", "A", "B", "DELTA", "ABS", "SEVERITY"]
    widths = [24, 10, 10, 10, 6, 8]
    logger.log_info("DELTA THRESHOLDS ok<=3 warn<=10 err>10")
    logger.log_table_begin("DELTA_ANALYSIS", cols, widths)

    rows = 0
    for pair in pairs:
        if len(pair) == 3:
            pair_name, left, right = pair
            mode = "compare"
        else:
            pair_name, left, right, mode = pair
        if mode == "context":
            if left < 0 or right < 0:
                logger.log_table_row(
                    [pair_name, _value_c_text(left), _value_c_text(right), "n/a", "n/a", "CONTEXT"],
                    widths,
                    level="INFO",
                )
            else:
                signed = left - right
                abs_delta = abs(signed)
                sign = "+" if signed >= 0 else ""
                logger.log_table_row(
                    [
                        pair_name,
                        f"{left}°C",
                        f"{right}°C",
                        f"{sign}{signed}°C",
                        str(abs_delta),
                        "CONTEXT",
                    ],
                    widths,
                    level="INFO",
                )
            rows += 1
            continue

        if left < 0 or right < 0:
            logger.log_table_row(
                [pair_name, _value_c_text(left), _value_c_text(right), "n/a", "n/a", "WARN"],
                widths,
                level="WARN",
            )
            rows += 1
            continue

        signed = left - right
        abs_delta = abs(signed)
        level, sev = _delta_severity(abs_delta)
        sign = "+" if signed >= 0 else ""
        logger.log_table_row(
            [pair_name, f"{left}°C", f"{right}°C", f"{sign}{signed}°C", str(abs_delta), sev],
            widths,
            level=level,
        )
        rows += 1

    logger.log_table_end("DELTA_ANALYSIS", rows)


def _sysfs_chip_name(sysfs_res) -> str:
    for candidate in (sysfs_res.selected_device_name, sysfs_res.selected_hwmon_name):
        if candidate:
            return candidate
    return "n/a"


def _build_sysfs_alias_map(
    logger: LoggerDE,
    sysfs_res,
) -> tuple[dict[str, list[str]], list[tuple[str, str, str, str]], dict[str, tuple[str, str]]]:
    del logger
    aliases_by_field: dict[str, list[str]] = {}
    alias_rows: list[tuple[str, str, str, str]] = []
    ambiguous_aliases: dict[str, tuple[str, str]] = {}

    if sysfs_res.w83795_hwmon is None:
        return aliases_by_field, alias_rows, ambiguous_aliases

    selected_hwmon = sysfs_res.w83795_hwmon.name
    for entry in sysfs_res.sensors:
        field = entry.name
        if not (field.startswith("temp") and field.endswith("_input")):
            continue

        canonical_key = f"SYSFS:{selected_hwmon}:{field}"
        selected_path = str(Path(entry.path).resolve(strict=False))
        candidates: set[str] = set()
        for hw in sorted(Path("/sys/class/hwmon").glob("hwmon*")):
            for base in (hw, hw / "device"):
                candidate = base / field
                if candidate.exists():
                    candidates.add(str(candidate.resolve(strict=False)))

        if len(candidates) != 1 or selected_path not in candidates:
            if len(candidates) > 1:
                candidates_text = ",".join(sorted(candidates))
                ambiguous_aliases[field] = (candidates_text, canonical_key)
                ambiguous_aliases[f"SYSFS:{field}"] = (candidates_text, canonical_key)
            continue

        aliases = [field, f"SYSFS:{field}"]
        aliases_by_field[field] = aliases
        for alias_key in aliases:
            alias_rows.append(
                (
                    alias_key,
                    canonical_key,
                    entry.path,
                    "Alias für USER-Kurzform",
                )
            )

    return aliases_by_field, alias_rows, ambiguous_aliases


def _warn_user_ambiguous_sysfs_aliases(
    logger: LoggerDE,
    overrides: LabelOverrides,
    ambiguous_aliases: dict[str, tuple[str, str]],
) -> None:
    warned: set[str] = set()
    for user_key in overrides.user_order:
        if user_key in warned:
            continue
        ambiguous = ambiguous_aliases.get(user_key)
        if ambiguous is None:
            continue

        warned.add(user_key)
        candidates_text, canonical_key = ambiguous
        logger.log_warn(
            f"SYSFS Alias nicht eindeutig alias={user_key} kandidaten={candidates_text} "
            f'hint="use canonical key {canonical_key}"'
        )


def _emit_sysfs_label_table(
    logger: LoggerDE,
    overrides: LabelOverrides,
    sysfs_res,
) -> tuple[dict[str, tuple[str, str, str, str]], list[tuple[str, str, str, str]]]:
    cols = ["HWMON", "BASE", "FIELD", "VALUE", "ROLE", "DEFAULT_NAME_DE", "OVERRIDE_KEY", "PATH"]
    widths = [6, 6, 14, 8, 14, 18, 30, 52]
    logger.log_table_begin("SYSFS_LABEL_LIST", cols, widths)

    result: dict[str, tuple[str, str, str, str]] = {}
    rows = 0
    hwmon = sysfs_res.w83795_hwmon.name if sysfs_res.w83795_hwmon is not None else "n/a"
    base = sysfs_res.base_kind if sysfs_res.base_kind else "n/a"
    aliases_by_field, alias_rows, ambiguous_aliases = _build_sysfs_alias_map(logger, sysfs_res)
    _warn_user_ambiguous_sysfs_aliases(logger, overrides, ambiguous_aliases)

    for entry in sysfs_res.sensors:
        default_name, default_role = sysfs_default_name_role(entry.name, entry.label)
        canonical_key = f"SYSFS:{hwmon}:{entry.name}"
        resolved = overrides.resolve_sysfs(
            canonical_key,
            default_name,
            default_role,
            path=entry.path,
            aliases=aliases_by_field.get(entry.name, []),
            note=f"path={entry.path}",
            log_apply=True,
        )

        value = f"{entry.value_c}°C" if entry.value_c else "n/a"
        row = [
            hwmon,
            base,
            entry.name,
            value,
            resolved.role,
            resolved.name,
            resolved.key,
            entry.path,
        ]
        logger.log_table_row(row, widths)
        rows += 1
        result[entry.name] = (resolved.name, resolved.role, value, canonical_key)

    logger.log_table_end("SYSFS_LABEL_LIST", rows)
    return result, alias_rows


def _emit_sysfs_alias_table(logger: LoggerDE, alias_rows: list[tuple[str, str, str, str]]) -> None:
    cols = ["ALIAS_KEY", "REAL_KEY", "PATH", "ERKLAERUNG"]
    widths = [18, 30, 52, 40]
    logger.log_table_begin("SYSFS_ALIAS_LIST", cols, widths)
    for alias_key, real_key, path, explanation in alias_rows:
        logger.log_table_row([alias_key, real_key, path, explanation], widths)
    logger.log_table_end("SYSFS_ALIAS_LIST", len(alias_rows))


def _emit_hot_path_result(
    logger: LoggerDE,
    sysfs_res,
    resolved_rows,
    octo_res,
    *,
    octo1_name: str,
    octo2_name: str,
) -> None:
    selected = sysfs_res.w83795_hwmon.name if sysfs_res.w83795_hwmon is not None else "n/a"
    chip_name = _sysfs_chip_name(sysfs_res)
    logger.log_info(f"SYSFS_SELECTED: {selected} {chip_name} base={sysfs_res.base_kind}")

    for entry in sysfs_res.sensors:
        row = resolved_rows.get(entry.name)
        if row is None:
            continue
        name = row[0]
        value_text = f"{entry.value_c}°C" if entry.value_c else "n/a"
        logger.log_info(f"{selected} {name}={value_text} ({entry.name})")

    logger.log_info(f"{octo1_name}={_value_c_text(octo_res.octo1_ci)}")
    logger.log_info(f"{octo2_name}={_value_c_text(octo_res.octo2_ci)}")


def _emit_octo_label_table(
    logger: LoggerDE, overrides: LabelOverrides, octo_res
) -> tuple[str, str]:
    cols = ["KEY", "FIELD", "VALUE", "ROLE", "DEFAULT_NAME_DE", "OVERRIDE_KEY"]
    widths = [18, 18, 12, 16, 22, 30]
    logger.log_table_begin("OCTO_LABEL_LIST", cols, widths)

    s1 = overrides.resolve_octo(
        "OCTO_S1", "OCTO1", "UNKNOWN", note="liquidctl_sensor_1", log_apply=True
    )
    s2 = overrides.resolve_octo(
        "OCTO_S2", "OCTO2", "UNKNOWN", note="liquidctl_sensor_2", log_apply=True
    )
    rows = [
        ("OCTO_S1", "Sensor 1", _value_c_text(octo_res.octo1_ci), s1.role, s1.name, s1.key),
        ("OCTO_S2", "Sensor 2", _value_c_text(octo_res.octo2_ci), s2.role, s2.name, s2.key),
    ]
    for row in rows:
        logger.log_table_row(list(row), widths)
    logger.log_table_end("OCTO_LABEL_LIST", len(rows))
    return s1.name, s2.name


def _value_text_to_int(value: str) -> int:
    if value.endswith("°C"):
        try:
            return parse_int_round(value.replace("°C", ""))
        except ValueError:
            return -1
    return -1


def _emit_sensors_label_table(
    logger: LoggerDE,
    overrides: LabelOverrides,
    sensors_plain_raw: str,
) -> tuple[int, list[str]]:
    cols = ["SECTION", "ADAPTER", "FIELD", "VALUE", "ROLE", "DEFAULT_NAME_DE", "OVERRIDE_KEY"]
    widths = [24, 30, 18, 12, 14, 22, 120]
    logger.log_table_begin("SENSORS_LABEL_LIST", cols, widths)

    rows = 0
    keys: list[str] = []
    sensors_sys = -1

    for rec in parse_sensors_label_records(sensors_plain_raw):
        resolved = overrides.resolve_sensors(
            rec.canonical_key,
            rec.default_name_de,
            rec.role,
            section=rec.section,
            note=f"adapter={rec.adapter}",
            log_apply=True,
        )
        row = [
            rec.section,
            rec.adapter or "n/a",
            rec.field,
            rec.value,
            resolved.role,
            resolved.name,
            resolved.key,
        ]
        logger.log_table_row(row, widths)
        rows += 1
        keys.append(resolved.key)

        if rec.role == "SYS" and sensors_sys < 0:
            sensors_sys = _value_text_to_int(rec.value)

    logger.log_table_end("SENSORS_LABEL_LIST", rows)
    return sensors_sys, keys


def _emit_ipmi_temp_table(
    logger: LoggerDE,
    overrides: LabelOverrides,
    ipmi_raw: str,
) -> tuple[int, list[tuple[str, str]], int, int, list[str]]:
    cols = ["FIELD", "VALUE", "STATUS", "NOTE", "OVERRIDE_KEY"]
    widths = [28, 12, 10, 24, 40]
    logger.log_table_begin("IPMI_TEMP_LIST", cols, widths)

    ipmi_sys = -1
    dimm_list: list[tuple[str, str]] = []
    ipmi_keys: list[str] = []
    rows = 0
    valid_dimm_rows = 0

    for rec in parse_ipmi_temp_records(ipmi_raw):
        role = "UNKNOWN"
        if rec.is_system:
            role = "SYS"
        elif rec.is_dimm:
            role = "RAM_DIMM"

        resolved = overrides.resolve_ipmi(
            rec.override_key,
            rec.field,
            role,
            note=f"status={rec.status}",
            unique_id=rec.field,
            log_apply=True,
        )
        logger.log_table_row([rec.field, rec.value, rec.status, rec.note, resolved.key], widths)
        rows += 1
        ipmi_keys.append(resolved.key)

        if rec.is_system and rec.is_valid_temp and ipmi_sys < 0:
            ipmi_sys = rec.temp_c
        if rec.is_dimm:
            if rec.is_valid_temp:
                dimm_list.append((resolved.name, str(rec.temp_c)))
                valid_dimm_rows += 1
            else:
                dimm_list.append((resolved.name, "NA"))

    logger.log_table_end("IPMI_TEMP_LIST", rows)
    return ipmi_sys, dimm_list, rows, valid_dimm_rows, ipmi_keys


def _emit_calls(logger: LoggerDE, counters: HardwareCallCounter) -> None:
    logger.log_info(
        f"CALLS=sensors:{counters.sensors} ipmi:{counters.ipmi} liquidctl:{counters.liquidctl}"
    )


def _audit_phase(logger: LoggerDE, cfg) -> AuditResult:
    _log_phase(logger, PHASES[9])
    return run_post_run_checks(logger, cfg)


def _audit_exit_code(base_rc: int, audit: AuditResult) -> int:
    if base_rc != 0:
        return base_rc
    if audit.status == "FAIL":
        return 3
    return 0


def _choose_sys_priority(
    sys_sysfs: int,
    ipmi_sys: int,
    sensors_sys: int,
    *,
    sysfs_invalid_reason: str = "",
) -> tuple[int, str, str]:
    if sys_sysfs >= 0:
        return sys_sysfs, "sysfs", "sysfs ist verfuegbar und wird bevorzugt"
    sysfs_skip = (
        f"sysfs ungueltig ({sysfs_invalid_reason})"
        if sysfs_invalid_reason
        else "sysfs fehlt/ungueltig"
    )
    if ipmi_sys >= 0:
        return ipmi_sys, "ipmi", f"{sysfs_skip}, daher ipmi als zweite Prioritaet"
    if sensors_sys >= 0:
        return sensors_sys, "sensors", f"{sysfs_skip}, ipmi fehlt, daher sensors"
    return -1, "none", "keine gueltige Systemtemperatur verfuegbar"


def _choose_chip_source(
    sysfs_chip: int, sensors_chip: int, *, sysfs_invalid_reason: str = ""
) -> tuple[int, str, str]:
    if sysfs_chip >= 0:
        return sysfs_chip, "sysfs", "sysfs CHIP ist verfuegbar und wird bevorzugt"
    sysfs_skip = (
        f"sysfs ungueltig ({sysfs_invalid_reason})"
        if sysfs_invalid_reason
        else "sysfs CHIP fehlt/ungueltig"
    )
    if sensors_chip >= 0:
        return sensors_chip, "sensors", f"{sysfs_skip}, daher sensors CHIP"
    return -1, "none", "keine gueltige Chipsatztemperatur verfuegbar"


def _meta_age_ttl(meta: CacheRefreshMeta | None) -> tuple[str, str]:
    if meta is None:
        return "n/a", "n/a"
    return str(meta.age), str(meta.ttl)


def _ipmi_control_freshness(
    cfg, cache: CacheManager, ipmi_meta: CacheRefreshMeta | None
) -> tuple[str, int]:
    age = cache.age("ipmi_dimms")
    if ipmi_meta is not None and ipmi_meta.age >= 0:
        age = ipmi_meta.age

    if age >= cfg.ipmi_hard_stale_secs:
        return "HARD_STALE", age
    if age >= cfg.ipmi_soft_stale_secs:
        return "SOFT_STALE", age
    return "FRESH", age


def _command_stdout_text(res) -> str:
    stdout = getattr(res, "stdout", "")
    if stdout:
        return stdout
    if getattr(res, "err", ""):
        return ""
    return getattr(res, "out", "") or ""


def _sensors_process_status(runner: CommandRunnerLike) -> tuple[str, str]:
    pgrep_res = runner.run(["pgrep", "-x", "sensors"], timeout_secs=1)
    if pgrep_res.rc == 0:
        return "running", "pgrep"
    if pgrep_res.rc == 1:
        return "not_running", "pgrep"

    ps_res = runner.run(["ps", "-eo", "comm="], timeout_secs=1)
    if ps_res.rc != 0:
        return "unavailable", f"pgrep_rc={pgrep_res.rc},ps_rc={ps_res.rc}"

    stdout = _command_stdout_text(ps_res)
    for line in stdout.splitlines():
        if line.strip() == "sensors":
            return "running", "ps"
    return "not_running", "ps"


def _sensors_cache_state(cache: CacheManager) -> tuple[bool, int, int, str, bool]:
    name = "sensors_plain"
    has_cache = cache.has_cache(name)
    age = cache.age(name) if has_cache else 999999
    ok = cache.read_ok(name) if has_cache else 0
    raw = cache.read_data(name) if has_cache else ""
    valid = has_cache and ok == 1 and bool(raw.strip())
    return has_cache, age, ok, raw, valid


def _finalize_sensors_policy(
    cache: CacheManager,
    cfg,
    *,
    action: str,
    source: str,
    ok: int,
    age: int,
    refreshed: int,
    next_refresh_in: int,
) -> None:
    cache.finalize_meta(
        name="sensors_plain",
        action=action,
        source=source,
        ok=ok,
        age=age,
        ttl=cfg.sensors_refresh_min_interval_secs,
        refreshed=refreshed,
        next_refresh_in=next_refresh_in,
    )


def _handle_sensors_already_running_without_cache(
    logger: LoggerDE, cfg, counters: HardwareCallCounter
) -> int:
    logger.log_crit("SENSORS_POLICY action=SKIP_ALREADY_RUNNING cache_ok=0 reason=no_valid_cache")
    logger.log_crit(
        "sensors läuft bereits und kein gültiger sensors_plain Cache ist verfügbar "
        "-> Zyklus wird abgebrochen."
    )
    try:
        do_beep(cfg, "error", logger)
    except Exception as beep_exc:  # noqa: BLE001  # pylint: disable=broad-exception-caught
        logger.log_warn(f"sensors already-running beep fehlgeschlagen exception={beep_exc}")
    _emit_calls(logger, counters)
    return 1


def _refresh_sensors_plain_attempt(
    logger: LoggerDE,
    cache: CacheManager,
    runner: CommandRunnerLike,
    cfg,
    *,
    action: str,
    sensor_debug: SensorDebugLogger | None = None,
) -> bool:
    age = cache.age("sensors_plain") if cache.has_cache("sensors_plain") else 999999
    logger.log_info(
        f"SENSORS_POLICY action={action} age={age} "
        f"hard_stale={cfg.sensors_plain_hard_stale_secs} "
        f"min_interval={cfg.sensors_refresh_min_interval_secs}"
    )
    if sensor_debug is None:
        refresh_ok = refresh_sensors_plain_cache(cache, runner, cfg, logger=logger)
    else:
        refresh_ok = refresh_sensors_plain_cache(
            cache, runner, cfg, logger=logger, sensor_debug=sensor_debug
        )
    has_cache, age_after, ok_after, _raw_after, valid_after = _sensors_cache_state(cache)
    source = "REFRESH" if refresh_ok else ("CACHE" if has_cache else "REFRESH")
    next_refresh_in = (
        cache.next_in("sensors_plain", cfg.sensors_refresh_min_interval_secs) if has_cache else 0
    )
    _finalize_sensors_policy(
        cache,
        cfg,
        action=action,
        source=source,
        ok=ok_after if has_cache else 0,
        age=age_after,
        refreshed=1 if refresh_ok else 0,
        next_refresh_in=next_refresh_in,
    )
    if sensor_debug is not None and not refresh_ok and has_cache:
        sensor_debug.record_cache_use(
            source="sensors",
            cmd=["sensors"],
            raw=_raw_after,
            ok=ok_after,
            age=age_after,
            ttl=cfg.sensors_refresh_min_interval_secs,
            action=f"{action}_REUSE_CACHE",
        )
    return bool(refresh_ok or valid_after)


def _refresh_sensors_plain_with_policy(
    logger: LoggerDE,
    cache: CacheManager,
    runner: CommandRunnerLike,
    cfg,
    sysfs_res,
    counters: HardwareCallCounter,
    sensor_debug: SensorDebugLogger | None = None,
) -> int | None:
    process_status, process_source = _sensors_process_status(runner)
    has_cache, age_before, ok_before, raw_before, valid_cache = _sensors_cache_state(cache)
    hard_stale = valid_cache and age_before >= cfg.sensors_plain_hard_stale_secs

    if process_status == "running":
        logger.log_warn(
            f"SENSORS_POLICY action=SKIP_ALREADY_RUNNING source={process_source} "
            f"cache_ok={1 if valid_cache else 0} age={age_before}"
        )
        _finalize_sensors_policy(
            cache,
            cfg,
            action="SKIP_ALREADY_RUNNING",
            source="CACHE",
            ok=ok_before if has_cache else 0,
            age=age_before,
            refreshed=0,
            next_refresh_in=0
            if not valid_cache
            else max(0, cfg.sensors_plain_hard_stale_secs - age_before),
        )
        if sensor_debug is not None:
            sensor_debug.record_cache_use(
                source="sensors",
                cmd=["sensors"],
                raw=raw_before,
                ok=ok_before if has_cache else 0,
                age=age_before,
                ttl=cfg.sensors_refresh_min_interval_secs,
                action="SKIP_ALREADY_RUNNING",
            )
        if not valid_cache:
            return _handle_sensors_already_running_without_cache(logger, cfg, counters)
        return None

    if process_status == "unavailable":
        logger.log_warn(
            f"SENSORS_POLICY action=PROCESS_CHECK_UNAVAILABLE reason={process_source} "
            f"cache_ok={1 if valid_cache else 0} age={age_before}"
        )
        if not valid_cache:
            _refresh_sensors_plain_attempt(
                logger,
                cache,
                runner,
                cfg,
                action="REFRESH_SYSFS_MISSING",
                sensor_debug=sensor_debug,
            )
            return None
        if hard_stale:
            _refresh_sensors_plain_attempt(
                logger,
                cache,
                runner,
                cfg,
                action="REFRESH_HARD_STALE",
                sensor_debug=sensor_debug,
            )
            return None
        _finalize_sensors_policy(
            cache,
            cfg,
            action="PROCESS_CHECK_UNAVAILABLE",
            source="CACHE",
            ok=ok_before,
            age=age_before,
            refreshed=0,
            next_refresh_in=max(0, cfg.sensors_plain_hard_stale_secs - age_before),
        )
        if sensor_debug is not None:
            sensor_debug.record_cache_use(
                source="sensors",
                cmd=["sensors"],
                raw=raw_before,
                ok=ok_before,
                age=age_before,
                ttl=cfg.sensors_refresh_min_interval_secs,
                action="PROCESS_CHECK_UNAVAILABLE",
            )
        return None

    if valid_cache and age_before < cfg.sensors_refresh_min_interval_secs:
        next_refresh_in = max(0, cfg.sensors_refresh_min_interval_secs - age_before)
        logger.log_info(
            f"SENSORS_POLICY action=SKIP_MIN_INTERVAL age={age_before} "
            f"min_interval={cfg.sensors_refresh_min_interval_secs} "
            f"next_refresh_in={next_refresh_in}"
        )
        _finalize_sensors_policy(
            cache,
            cfg,
            action="SKIP_MIN_INTERVAL",
            source="CACHE",
            ok=ok_before,
            age=age_before,
            refreshed=0,
            next_refresh_in=next_refresh_in,
        )
        if sensor_debug is not None:
            sensor_debug.record_cache_use(
                source="sensors",
                cmd=["sensors"],
                raw=raw_before,
                ok=ok_before,
                age=age_before,
                ttl=cfg.sensors_refresh_min_interval_secs,
                action="SKIP_MIN_INTERVAL",
            )
        return None

    if not valid_cache:
        _refresh_sensors_plain_attempt(
            logger,
            cache,
            runner,
            cfg,
            action="REFRESH_SYSFS_MISSING",
            sensor_debug=sensor_debug,
        )
        return None

    if hard_stale:
        _refresh_sensors_plain_attempt(
            logger,
            cache,
            runner,
            cfg,
            action="REFRESH_HARD_STALE",
            sensor_debug=sensor_debug,
        )
        return None

    if cfg.sensors_sysfs_compare_enabled != 1:
        next_refresh_in = max(0, cfg.sensors_plain_hard_stale_secs - age_before)
        logger.log_info(
            f"SENSORS_POLICY action=SKIP_SYSFS_COMPARE_DISABLED age={age_before} "
            f"next_refresh_in={next_refresh_in}"
        )
        _finalize_sensors_policy(
            cache,
            cfg,
            action="SKIP_SYSFS_COMPARE_DISABLED",
            source="CACHE",
            ok=ok_before,
            age=age_before,
            refreshed=0,
            next_refresh_in=next_refresh_in,
        )
        if sensor_debug is not None:
            sensor_debug.record_cache_use(
                source="sensors",
                cmd=["sensors"],
                raw=raw_before,
                ok=ok_before,
                age=age_before,
                ttl=cfg.sensors_refresh_min_interval_secs,
                action="SKIP_SYSFS_COMPARE_DISABLED",
            )
        return None

    if getattr(sysfs_res, "sysfs_invalid", 0) == 1:
        reason = getattr(sysfs_res, "sysfs_invalid_reason", "sysfs_invalid") or "sysfs_invalid"
        logger.log_warn(f"SENSORS_POLICY action=REFRESH_SYSFS_INVALID reason={reason}")
        _refresh_sensors_plain_attempt(
            logger,
            cache,
            runner,
            cfg,
            action="REFRESH_SYSFS_INVALID",
            sensor_debug=sensor_debug,
        )
        return None

    sensors_hint = compute_w83795_sensors_hint(cfg, getattr(sysfs_res, "w83795_hwmon", None))
    sensors_map = build_sensors_plain_temp_map(raw_before)
    delta_res = compute_sysfs_vs_sensors_delta(
        ok_before, sensors_map, sensors_hint, cfg, allow_sysfs=True
    )
    if getattr(delta_res, "sysfs_invalid", 0) == 1:
        reason = getattr(delta_res, "sysfs_invalid_reason", "sysfs_invalid") or "sysfs_invalid"
        logger.log_warn(f"SENSORS_POLICY action=REFRESH_SYSFS_INVALID reason={reason}")
        _refresh_sensors_plain_attempt(
            logger,
            cache,
            runner,
            cfg,
            action="REFRESH_SYSFS_INVALID",
            sensor_debug=sensor_debug,
        )
        return None
    if delta_res.sysfs_missing == 1:
        _refresh_sensors_plain_attempt(
            logger,
            cache,
            runner,
            cfg,
            action="REFRESH_SYSFS_MISSING",
            sensor_debug=sensor_debug,
        )
        return None

    if delta_res.max_delta_c > cfg.sensors_sysfs_max_delta_c:
        logger.log_warn(
            f"SENSORS_POLICY action=REFRESH_DELTA_TOO_HIGH delta={delta_res.max_delta_c} "
            f"limit={cfg.sensors_sysfs_max_delta_c} pairs={delta_res.comparable_pairs}"
        )
        _refresh_sensors_plain_attempt(
            logger,
            cache,
            runner,
            cfg,
            action="REFRESH_DELTA_TOO_HIGH",
            sensor_debug=sensor_debug,
        )
        return None

    next_refresh_in = max(0, cfg.sensors_plain_hard_stale_secs - age_before)
    logger.log_info(
        f"SENSORS_POLICY action=SKIP_SYSFS_OK delta={delta_res.max_delta_c} "
        f"pairs={delta_res.comparable_pairs} next_refresh_in={next_refresh_in}"
    )
    _finalize_sensors_policy(
        cache,
        cfg,
        action="SKIP_SYSFS_OK",
        source="CACHE",
        ok=ok_before,
        age=age_before,
        refreshed=0,
        next_refresh_in=next_refresh_in,
    )
    if sensor_debug is not None:
        sensor_debug.record_cache_use(
            source="sensors",
            cmd=["sensors"],
            raw=raw_before,
            ok=ok_before,
            age=age_before,
            ttl=cfg.sensors_refresh_min_interval_secs,
            action="SKIP_SYSFS_OK",
        )
    return None


def _refresh_ipmi_dimms_with_policy(
    logger: LoggerDE,
    cache: CacheManager,
    runner: CommandRunnerLike,
    cfg,
    sensor_debug: SensorDebugLogger | None = None,
    sensors_hardware_busy: bool = False,
) -> bool:
    name = "ipmi_dimms"
    ttl = max(cfg.ipmi_dimm_ttl, 600)
    min_refresh = max(cfg.ipmi_min_refresh_interval_secs, 600)
    failure_backoff = max(cfg.ipmi_failure_backoff_secs, min_refresh)
    expected_dimm_sensor_count = parse_int_round(getattr(cfg, "expected_dimm_sensor_count", 12))
    if expected_dimm_sensor_count < 1:
        expected_dimm_sensor_count = 12
    has_cache = cache.has_cache(name)
    age_before = cache.age(name) if has_cache else 999999
    ok_before = cache.read_ok(name) if has_cache else 0
    raw_before = cache.read_data(name) if has_cache else ""
    meta_before = cache.read_meta(name) if has_cache else {}
    records_before = parse_ipmi_temp_records(raw_before) if has_cache and raw_before else []
    parsed_dimm_names_before = [rec.field for rec in records_before if rec.is_dimm]
    valid_dimm_temperature_count_before = sum(
        1 for rec in records_before if rec.is_dimm and rec.is_valid_temp
    )
    parsed_rows_before = 0
    if has_cache:
        raw_count = meta_before.get(
            "dimm_sensor_count",
            meta_before.get("parsed_rows", ""),
        ).strip()
        if raw_count.isdigit():
            parsed_rows_before = int(raw_count)
        else:
            parsed_rows_before = len(parsed_dimm_names_before)

    last_success = meta_before.get("success", "1")
    has_invalid_cache = ok_before != 1 or parsed_rows_before == 0 or last_success != "1"
    now = now_epoch()
    read_sidecar_int = getattr(cache, "read_sidecar_int", None)
    sidecar_value = read_sidecar_int(name, "last_real_refresh") if callable(read_sidecar_int) else 0
    last_real_refresh_ts = (
        parse_int_round(sidecar_value) if isinstance(sidecar_value, (str, int, float)) else 0
    )
    if last_real_refresh_ts <= 0:
        last_real_refresh_ts = parse_int_round(meta_before.get("ipmi_last_real_refresh_ts", 0))
        if last_real_refresh_ts < 0:
            last_real_refresh_ts = 0
    next_allowed_refresh_ts = last_real_refresh_ts + min_refresh if last_real_refresh_ts > 0 else 0
    force_refresh = parse_int_round(getattr(cfg, "ipmi_force_refresh", 0)) == 1

    def _debug_fields(skip_reason: str = "") -> dict[str, object]:
        fields: dict[str, object] = {
            "dimm_sensor_count": parsed_rows_before,
            "valid_dimm_temperature_count": valid_dimm_temperature_count_before,
            "expected_dimm_sensor_count": expected_dimm_sensor_count,
            "parsed_dimm_names": parsed_dimm_names_before,
            "parsed_dimm_names_source": "cache",
            "ipmi_last_real_refresh_ts": last_real_refresh_ts,
            "ipmi_next_allowed_refresh_ts": next_allowed_refresh_ts,
        }
        if skip_reason:
            fields["skip_reason"] = skip_reason
        return fields

    if sensors_hardware_busy:
        next_refresh_in = (
            max(0, next_allowed_refresh_ts - now) if next_allowed_refresh_ts > 0 else min_refresh
        )
        logger.log_info(
            f"IPMI_POLICY action=SKIP_SENSORS_PRIORITY key={name} age={age_before} "
            f"last_real_refresh_ts={last_real_refresh_ts} "
            f"next_allowed_refresh_ts={next_allowed_refresh_ts} "
            "skip_reason=sensors_priority safety_critical=false shutdown_relevant=false stale=true"
        )
        cache.finalize_meta(
            name=name,
            action="SKIP_SENSORS_PRIORITY",
            source="CACHE",
            ok=ok_before,
            age=age_before,
            ttl=ttl,
            refreshed=0,
            next_refresh_in=next_refresh_in,
        )
        if sensor_debug is not None:
            sensor_debug.record_cache_use(
                source="ipmi_sdr_temperature",
                cmd=meta_before.get("cmd", IPMI_RAM_CMD_TEXT),
                raw=raw_before,
                ok=ok_before,
                age=age_before,
                ttl=ttl,
                action="SKIP_SENSORS_PRIORITY",
                extra_fields=_debug_fields("sensors_priority"),
            )
        return ok_before == 1 and parsed_rows_before > 0

    if last_real_refresh_ts > 0 and now < next_allowed_refresh_ts and not force_refresh:
        reason = "min_refresh_interval_guard"
        next_refresh_in = max(0, next_allowed_refresh_ts - now)
        stale = 1 if has_invalid_cache or age_before >= min_refresh else 0
        logger.log_info(
            f"IPMI_POLICY action=SKIP_NOT_DUE key={name} ttl={ttl} age={age_before} "
            f"ok={ok_before} reason={reason} stale={stale} "
            f"last_real_refresh_ts={last_real_refresh_ts} "
            f"next_allowed_refresh_ts={next_allowed_refresh_ts} "
            "safety_critical=false shutdown_relevant=false"
        )
        logger.log_info(
            f"{name}: Last-Known-Good Cache wird genutzt; next_ipmi_refresh_in={next_refresh_in}s."
        )
        cache.finalize_meta(
            name=name,
            action="SKIP_NOT_DUE",
            source="CACHE",
            ok=ok_before,
            age=age_before,
            ttl=ttl,
            refreshed=0,
            next_refresh_in=next_refresh_in,
        )
        if sensor_debug is not None:
            sensor_debug.record_cache_use(
                source="ipmi_sdr_temperature",
                cmd=meta_before.get("cmd", IPMI_RAM_CMD_TEXT),
                raw=raw_before,
                ok=ok_before,
                age=age_before,
                ttl=ttl,
                action=f"SKIP_NOT_DUE:{reason}",
                extra_fields=_debug_fields(reason),
            )
        return ok_before == 1 and parsed_rows_before > 0

    if has_cache is False:
        should_refresh = True
        reason = "cache_missing"
    elif age_before < min_refresh:
        should_refresh = False
        reason = "min_refresh_interval_guard"
    elif has_invalid_cache:
        should_refresh = True
        reason = "invalid_cache_retry"
    else:
        should_refresh = True
        reason = "min_refresh_due"

    if not should_refresh:
        next_refresh_in = max(0, min_refresh - age_before)
        stale = 1 if has_invalid_cache or age_before >= min_refresh else 0
        logger.log_info(
            f"IPMI_POLICY action=SKIP_NOT_DUE key={name} ttl={ttl} age={age_before} "
            f"ok={ok_before} reason={reason} stale={stale} "
            "safety_critical=false shutdown_relevant=false"
        )
        logger.log_info(
            f"{name}: Last-Known-Good Cache wird genutzt; next_ipmi_refresh_in={next_refresh_in}s."
        )
        cache.finalize_meta(
            name=name,
            action="SKIP_NOT_DUE",
            source="CACHE",
            ok=ok_before,
            age=age_before,
            ttl=ttl,
            refreshed=0,
            next_refresh_in=next_refresh_in,
        )
        if sensor_debug is not None:
            sensor_debug.record_cache_use(
                source="ipmi_sdr_temperature",
                cmd=meta_before.get("cmd", IPMI_RAM_CMD_TEXT),
                raw=raw_before,
                ok=ok_before,
                age=age_before,
                ttl=ttl,
                action=f"SKIP_NOT_DUE:{reason}",
                extra_fields=_debug_fields(reason),
            )
        return ok_before == 1 and parsed_rows_before > 0

    logger.log_info(
        f"IPMI_POLICY action=REFRESH key={name} ttl={ttl} age={age_before} "
        f"ok={ok_before} reason={reason} last_real_refresh_ts={last_real_refresh_ts} "
        f"next_allowed_refresh_ts={next_allowed_refresh_ts} "
        f"force_refresh={1 if force_refresh else 0} safety_critical=false "
        "shutdown_relevant=false"
    )
    logger.log_info(
        f"{name}: Nichtkritischer IPMI-Refresh wird jetzt ausgefuehrt (min_refresh={min_refresh}s)."
    )
    real_refresh_ts = now_epoch()
    next_allowed_after_refresh_ts = real_refresh_ts + min_refresh
    write_sidecar_int = getattr(cache, "write_sidecar_int", None)
    if callable(write_sidecar_int):
        write_sidecar_int(name, "last_real_refresh", real_refresh_ts)
    if sensor_debug is None:
        refresh_ok = refresh_ipmi_dimms_cache(
            cache,
            runner,
            cfg,
            logger=logger,
            last_real_refresh_ts=real_refresh_ts,
            next_allowed_refresh_ts=next_allowed_after_refresh_ts,
        )
    else:
        refresh_ok = refresh_ipmi_dimms_cache(
            cache,
            runner,
            cfg,
            logger=logger,
            sensor_debug=sensor_debug,
            last_real_refresh_ts=real_refresh_ts,
            next_allowed_refresh_ts=next_allowed_after_refresh_ts,
        )
    age_after = cache.age(name)
    ok_after = cache.read_ok(name)
    next_refresh_in = max(0, next_allowed_after_refresh_ts - now_epoch())

    if refresh_ok:
        logger.log_info(
            f"{name}: Refresh erfolgreich; stale=false safety_critical=false "
            f"shutdown_relevant=false next_refresh_in={next_refresh_in}s."
        )
        cache.finalize_meta(
            name=name,
            action="REFRESH",
            source="REFRESH",
            ok=ok_after,
            age=age_after,
            ttl=ttl,
            refreshed=1,
            next_refresh_in=next_refresh_in,
        )
        return True

    had_usable_cache = ok_before == 1 and parsed_rows_before > 0
    if had_usable_cache:
        logger.log_warn(
            f"{name}: Refresh fehlgeschlagen; letzter gueltiger Cache wird weiterverwendet "
            f"(degraded_reuse=1, stale=true, age={age_before}s, "
            f"next_refresh_in={next_refresh_in}s, safety_critical=false, "
            "shutdown_relevant=false)."
        )
        cache.finalize_meta(
            name=name,
            action="REFRESH_FAIL_REUSE",
            source="CACHE",
            ok=ok_before,
            age=age_before,
            ttl=ttl,
            refreshed=0,
            next_refresh_in=next_refresh_in,
        )
        if sensor_debug is not None:
            sensor_debug.record_cache_use(
                source="ipmi_sdr_temperature",
                cmd=meta_before.get("cmd", IPMI_RAM_CMD_TEXT),
                raw=raw_before,
                ok=ok_before,
                age=age_before,
                ttl=ttl,
                action="REFRESH_FAIL_REUSE_CACHE",
                extra_fields={
                    "dimm_sensor_count": parsed_rows_before,
                    "valid_dimm_temperature_count": valid_dimm_temperature_count_before,
                    "expected_dimm_sensor_count": expected_dimm_sensor_count,
                    "parsed_dimm_names": parsed_dimm_names_before,
                    "parsed_dimm_names_source": "cache",
                    "ipmi_last_real_refresh_ts": real_refresh_ts,
                    "ipmi_next_allowed_refresh_ts": next_allowed_after_refresh_ts,
                },
            )
        return True

    logger.log_warn(
        f"{name}: Refresh lieferte keinen gueltigen Datensatz und es gibt keinen "
        "brauchbaren Cache. "
        f"Neuer Versuch frühestens in {max(failure_backoff, next_refresh_in)}s. "
        "safety_critical=false shutdown_relevant=false"
    )
    cache.finalize_meta(
        name=name,
        action="REFRESH_FAIL_EMPTY",
        source="REFRESH",
        ok=ok_after,
        age=age_after,
        ttl=ttl,
        refreshed=0,
        next_refresh_in=max(failure_backoff, next_refresh_in),
    )
    return False


def _emit_ipmi_rammax_diagnostic(
    logger: LoggerDE,
    cache: CacheManager,
    ipmi_meta: CacheRefreshMeta | None,
    parsed_rows: int,
    valid_dimm_rows: int,
) -> None:
    if parsed_rows > 0 and valid_dimm_rows > 0:
        return

    header_meta = cache.read_meta("ipmi_dimms")
    cmd = header_meta.get("cmd", IPMI_RAM_CMD_TEXT)
    if ipmi_meta is not None and ipmi_meta.source == "CACHE" and not header_meta:
        exit_code = "unbekannt(cache_altformat)"
    else:
        exit_code = header_meta.get("rc", "unbekannt")

    parsed_meta = header_meta.get("parsed_rows", str(parsed_rows))
    valid_meta = header_meta.get("valid_temp_rows", str(valid_dimm_rows))
    if parsed_rows <= 0:
        parsing = f"parsed_rows={parsed_meta};valid_temp_rows={valid_meta};grund=0_zeilen"
    else:
        parsing = (
            f"parsed_rows={parsed_meta};valid_temp_rows={valid_meta};grund=kein_status_ok_dimm"
        )

    logger.log_warn(
        "IPMI: Keine Temperaturwerte geliefert (RAM_MAX nicht verfügbar) "
        f"grund=command:{cmd} exitcode:{exit_code} parsing:{parsing}"
    )


def _emit_sysfs_health(logger: LoggerDE, cfg, sysfs_res) -> None:
    sysfs_health_ok, sysfs_live = read_sysfs_health_live(sysfs_res.base_path, cfg=cfg)
    if getattr(sysfs_res, "sysfs_invalid", 0) == 1:
        fields = ",".join(getattr(sysfs_res, "sysfs_zero_suspicious_fields", [])) or "n/a"
        keys = ",".join(getattr(sysfs_res, "sysfs_zero_suspicious_keys", [])) or "n/a"
        reason = getattr(sysfs_res, "sysfs_invalid_reason", "") or "sysfs_invalid"
        logger.log_warn(f"HEALTH sysfs=INVALID reason={reason} fields={fields} keys={keys}")
    elif sysfs_health_ok == 1:
        temp1 = sysfs_live.get("temp1_input", "n/a")
        temp5 = sysfs_live.get("temp5_input", "n/a")
        logger.log_info(f"HEALTH sysfs=OK temp1={temp1} temp5={temp5}")
    else:
        logger.log_warn("HEALTH sysfs=ERR reason=read_failed")


def _emit_fan_detail_logs(
    logger: LoggerDE,
    cfg,
    decision,
    *,
    prev_front: int,
    prev_sock: int,
    prev_chip: int,
    prev_rear: int,
    ram_max: int,
    cpu_max: int,
    chip_src: int,
    chip_src_source: str,
    ipmi_meta: CacheRefreshMeta | None,
    sensors_meta: CacheRefreshMeta | None,
) -> None:
    ipmi_age, ipmi_ttl = _meta_age_ttl(ipmi_meta)
    sens_age, sens_ttl = _meta_age_ttl(sensors_meta)

    front_delta = decision.front - (prev_front if prev_front >= 0 else decision.front)
    sock_delta = decision.sock - (prev_sock if prev_sock >= 0 else decision.sock)
    chip_delta = decision.chipset - (prev_chip if prev_chip >= 0 else decision.chipset)
    rear_delta = decision.rear - (prev_rear if prev_rear >= 0 else decision.rear)

    logger.log_info(
        "FAN_DETAIL FRONT "
        f"quelle=RAM_MAX wert={_value_c_text(ram_max)} herkunft=ipmi age={ipmi_age} ttl={ipmi_ttl} "
        f"regel=front_curve vorher={prev_front if prev_front >= 0 else 'n/a'} "
        f"nachher={decision.front} "
        f"delta={front_delta} hold_hyst=none"
    )
    logger.log_info(
        "FAN_DETAIL SOCK "
        f"quelle=CPU_MAX wert={_value_c_text(cpu_max)} herkunft=sysfs_coretemp age=0 ttl=0 "
        f"regel=sock_curve vorher={prev_sock if prev_sock >= 0 else 'n/a'} nachher={decision.sock} "
        f"delta={sock_delta} hold_hyst=none"
    )
    logger.log_info(
        "FAN_DETAIL CHIP "
        f"quelle=CHIP wert={_value_c_text(chip_src)} herkunft={chip_src_source} age=0 ttl=0 "
        f"regel=chip_curve vorher={prev_chip if prev_chip >= 0 else 'n/a'} "
        f"nachher={decision.chipset} "
        f"delta={chip_delta} hold_hyst=chip_hyst:{cfg.chip_hyst},"
        f"chip_down_hold:{cfg.chip_down_hold}"
    )
    logger.log_info(
        "FAN_DETAIL REAR "
        f"quelle=RAM_MAX wert={_value_c_text(ram_max)} herkunft=ipmi age={ipmi_age} ttl={ipmi_ttl} "
        f"regel=rear_curve vorher={prev_rear if prev_rear >= 0 else 'n/a'} nachher={decision.rear} "
        f"delta={rear_delta} hold_hyst=rear_on:{cfg.rear_on_th},rear_off:{cfg.rear_off_th}"
    )
    logger.log_dbg(
        f"FAN_DETAIL TRACE sensors_cache age={sens_age} ttl={sens_ttl} "
        f"ipmi_cache age={ipmi_age} ttl={ipmi_ttl}"
    )


def _apply_cycle_runtime_guards(
    logger: LoggerDE,
    cfg,
    runner: CommandRunnerLike,
    decision,
    apply_result: ApplyResult,
    *,
    cycle_start_monotonic: float,
) -> tuple[ApplyResult, float]:
    elapsed = max(0.0, time.monotonic() - cycle_start_monotonic)
    if cfg.debug == 1:
        logger.log_dbg(
            "DEBUG CONTROL_TIMING "
            f"duration={elapsed:.3f}s warn={cfg.max_cycle_time_warn}s "
            f"critical={cfg.max_cycle_time_critical}s"
        )

    if elapsed > cfg.max_cycle_time_critical:
        logger.log_error(
            "CONTROL_OVERRUN "
            f"duration={elapsed:.3f}s critical={cfg.max_cycle_time_critical}s action=FULL_SPEED"
        )
        try:
            overrun_result = apply_outputs(
                logger,
                runner,
                cfg.dryrun,
                100,
                100,
                100,
                100,
                timeout_secs=cfg.sensors_timeout_secs,
            )
            if overrun_result.ok:
                decision.front = 100
                decision.sock = 100
                decision.chipset = 100
                decision.rear = 100
                logger.log_warn("CONTROL_OVERRUN_FALLSAFE status=OK outputs=100,100,100,100")
            else:
                logger.log_err(
                    "CONTROL_OVERRUN_FALLSAFE status=FAIL "
                    f"first_rc={overrun_result.first_rc} "
                    f"failed={len(overrun_result.failed_commands)}"
                )
            return overrun_result, elapsed
        except Exception as exc:  # noqa: BLE001  # pylint: disable=broad-exception-caught
            logger.log_err(f"CONTROL_OVERRUN_FALLSAFE exception={exc}")
            return apply_result, elapsed

    if elapsed > cfg.max_cycle_time_warn:
        logger.log_warn(
            "CONTROL_SLOW "
            f"duration={elapsed:.3f}s warn={cfg.max_cycle_time_warn}s "
            f"critical={cfg.max_cycle_time_critical}s"
        )
    return apply_result, elapsed


def _persist_apply_outcome(
    logger: LoggerDE,
    cfg,
    state,
    decision,
    apply_result: ApplyResult,
    now: int,
) -> int:
    if apply_result.ok:
        state.sys_ipmi = decision.sys_ipmi
        state.ram_max = decision.ram_max
        state.front_last = decision.front
        state.sock_last = decision.sock
        state.rear_last = decision.rear
        state.outputs_last_ts = now
        state.last_apply_ok = 1
        state.last_apply_rc = 0
        state.last_apply_recovered = 0
        save_state(cfg.state_file, state, decision.sys_ipmi, decision.ram_max)
        return 0

    state.last_apply_ok = 0
    state.last_apply_rc = apply_result.first_rc if apply_result.first_rc != 0 else 1
    state.last_apply_recovered = 1 if apply_result.recovered else 0
    save_state(cfg.state_file, state, state.sys_ipmi, state.ram_max)
    logger.log_err(
        "STATE not updated with new outputs because apply failed "
        f"first_rc={state.last_apply_rc} failed={len(apply_result.failed_commands)} "
        f"recovered={state.last_apply_recovered}"
    )
    return state.last_apply_rc


def _run_hardware_check(logger: LoggerDE, cfg, runner: CommandRunnerLike) -> int:
    _log_phase(logger, "PHASE HARDWARE CHECK (read-only)")
    ok = 0
    fail = 0

    sysfs_res = hot_path_read(cfg, logger, allow_sysfs=True)
    if sysfs_res.w83795_hwmon is not None:
        logger.log_info(
            "HW_CHECK source=sysfs status=OK "
            f"hwmon={sysfs_res.w83795_hwmon} chip={_value_c_text(sysfs_res.chip_ci)} "
            f"sys={_value_c_text(sysfs_res.sys_ci)}"
        )
        ok += 1
    else:
        logger.log_warn("HW_CHECK source=sysfs status=ERR reason=no_hwmon_match")
        fail += 1

    sensors_res = runner.run(["sensors"], timeout_secs=cfg.sensors_timeout_secs)
    sensors_lines = len([line for line in (sensors_res.out or "").splitlines() if line.strip()])
    if sensors_res.rc == 0 and sensors_lines > 0:
        logger.log_info(f"HW_CHECK source=sensors status=OK lines={sensors_lines}")
        ok += 1
    else:
        logger.log_warn(
            f"HW_CHECK source=sensors status=ERR rc={sensors_res.rc} lines={sensors_lines}"
        )
        fail += 1

    logger.log_info(
        "HW_CHECK source=ipmi status=SKIP reason=ipmi_noncritical_cached_only "
        "safety_critical=false shutdown_relevant=false"
    )

    octo_res = read_octo_sensors_1_2_c(runner, cfg, logger=logger)
    if octo_res.octo_ok == 1:
        logger.log_info(
            "HW_CHECK source=liquidctl status=OK "
            f"octo1={_value_c_text(octo_res.octo1_ci)} octo2={_value_c_text(octo_res.octo2_ci)}"
        )
        ok += 1
    else:
        logger.log_warn("HW_CHECK source=liquidctl status=ERR reason=status_or_parse_failed")
        fail += 1

    logger.log_info(f"HW_CHECK SUMMARY ok={ok} fail={fail}")
    return 0 if fail == 0 else 4


def _handle_sensors_critical_stderr(
    logger: LoggerDE,
    cfg,
    counters: HardwareCallCounter,
    exc: SensorsCriticalStderrError,
) -> int:
    logger.log_crit("sensors stderr detected -> entering FAILSAFE")
    logger.log_crit(
        f"sensors stderr rc={exc.rc} stdout_len={len(exc.stdout_text)} "
        f"stderr_len={len(exc.stderr_text)}"
    )

    try:
        do_beep(cfg, "error", logger)
    except Exception as beep_exc:  # noqa: BLE001  # pylint: disable=broad-exception-caught
        logger.log_warn(f"sensors stderr beep fehlgeschlagen exception={beep_exc}")

    if cfg.sensors_stderr_triggers_shutdown == 1:
        if cfg.enable_shutdown == 1:
            logger.log_error("Shutdown jetzt (shutdown -h now).")
            if cfg.dryrun == 1:
                logger.log_warn("DRYRUN: Shutdown würde ausgelöst (unterdrückt)")
            else:
                shutdown_res = safe_run(
                    ["/sbin/shutdown", "-h", "now", "Notabschaltung: sensors stderr kritisch"],
                    timeout_secs=15,
                    check=False,
                )
                if shutdown_res.rc != 0:
                    logger.log_error(
                        f"Shutdown-Kommando fehlgeschlagen (rc={shutdown_res.rc}): "
                        f"{shutdown_res.out.strip()}"
                    )
        else:
            logger.log_crit("ENABLE_SHUTDOWN=0 -> sensors stderr kritisch, Shutdown blockiert.")

    _emit_calls(logger, counters)
    return 1


def main(argv: list[str]) -> int:
    cfg = load_config(argv)
    _set_locale_c()

    os.umask(0o077)
    cfg.cache_dir.mkdir(parents=True, exist_ok=True)

    logger = LoggerDE(
        debug=cfg.debug,
        log_level=cfg.log_level,
        log_file=cfg.log_file,
        log_color_mode=cfg.log_color_mode,
        log_color_file=cfg.log_color_file,
        icons_enabled=cfg.icons_enabled,
        log_max_width=cfg.log_max_width,
        force_color=cfg.force_color,
    )
    sensor_debug = SensorDebugLogger()
    sensor_debug.safe_run = safe_run
    sensor_debug.start_poll()

    counters = HardwareCallCounter()
    base_runner = CommandRunner(
        counters,
        block_writes=(cfg.dryrun == 1),
        logger=logger,
        extra_allowed_bin_dirs=(Path(sys.executable).parent,),
    )
    runner = SensorHardwareLockRunner(base_runner, cfg.sensor_hw_lock_file, logger)

    if cfg.audit_only == 1:
        logger.log_info("MODE audit_only=1 control_cycle=0")
        audit = _audit_phase(logger, cfg)
        _emit_calls(logger, counters)
        rc = _audit_exit_code(0, audit)
        sensor_debug.end_poll(exit_code=rc, status="audit_only")
        return rc

    if cfg.hardware_check == 1:
        logger.log_info("MODE hardware_check=1 control_cycle=0")
        rc = _run_hardware_check(logger, cfg, runner)
        _emit_calls(logger, counters)
        sensor_debug.end_poll(exit_code=rc, status="hardware_check")
        return rc

    cycle_start_monotonic = time.monotonic()

    _log_phase(logger, PHASES[0])
    state = load_state(cfg.state_file, cfg.stale_secs, logger)
    logger.log_info(
        f"STATE path={cfg.state_file} stale_secs={cfg.stale_secs} rear_on={state.rear_on} "
        f"over_count={state.over_count} panic_count={state.panic_count} "
        f"last_apply_ok={state.last_apply_ok} last_apply_rc={state.last_apply_rc} "
        f"last_apply_recovered={state.last_apply_recovered} "
        f"sensorfault_critical_count={state.sensorfault_critical_count} "
        f"shutdown_armed={state.shutdown_armed}"
    )

    _log_phase(logger, PHASES[1])
    lock = FileLock(cfg.lock_file)
    if not lock.acquire_nonblocking():
        logger.log_warn(f"LOCK collision file={cfg.lock_file}")
        for phase in PHASES[2:9]:
            _log_phase(logger, phase)
            logger.log_info("SKIP reason=lock_collision")
        _emit_calls(logger, counters)
        sensor_debug.end_poll(exit_code=0, status="lock_collision")
        return 0

    logger.log_info(f"LOCK acquired file={cfg.lock_file}")

    try:
        cache = CacheManager(cfg.cache_dir, cfg.stale_secs, logger)
        overrides = LabelOverrides(cfg.label_overrides_file, logger)
        _log_phase(logger, PHASES[2])
        overrides.load(seed_auto=cfg.seed_auto == 1)
        _emit_label_override_summary_table(
            logger, overrides.get_loaded_summary_rows(), emit_info_lines=False
        )
        _emit_user_anleitung_table(logger)

        _log_phase(logger, PHASES[3])
        sysfs_res = hot_path_read(cfg, logger, allow_sysfs=True)
        octo_res = read_octo_sensors_1_2_c(
            runner,
            cfg,
            logger=logger,
            sensor_debug=sensor_debug,
        )

        sysfs_rows, sysfs_alias_rows = _emit_sysfs_label_table(logger, overrides, sysfs_res)
        _emit_sysfs_alias_table(logger, sysfs_alias_rows)
        octo1_name, octo2_name = _emit_octo_label_table(logger, overrides, octo_res)
        _emit_hot_path_result(
            logger,
            sysfs_res,
            sysfs_rows,
            octo_res,
            octo1_name=octo1_name,
            octo2_name=octo2_name,
        )

        _log_phase(logger, PHASES[4])

        try:
            sensors_policy_abort = _refresh_sensors_plain_with_policy(
                logger,
                cache,
                runner,
                cfg,
                sysfs_res,
                counters,
                sensor_debug=sensor_debug,
            )
        except SensorsCriticalStderrError as exc:
            sensor_debug.run_failure_diagnostics(cfg, runner=runner, include_ipmi=False)
            return _handle_sensors_critical_stderr(logger, cfg, counters, exc)
        if sensors_policy_abort is not None:
            sensor_debug.run_failure_diagnostics(cfg, runner=runner, include_ipmi=False)
            return sensors_policy_abort
        sensors_meta_for_ipmi = cache.get_last_meta("sensors_plain")
        sensors_hardware_busy = sensors_meta_for_ipmi is not None and (
            sensors_meta_for_ipmi.action.startswith("REFRESH")
            or sensors_meta_for_ipmi.action == "SKIP_ALREADY_RUNNING"
        )
        _refresh_ipmi_dimms_with_policy(
            logger,
            cache,
            runner,
            cfg,
            sensor_debug=sensor_debug,
            sensors_hardware_busy=sensors_hardware_busy,
        )
        sensor_debug.run_failure_diagnostics(cfg, runner=runner, include_ipmi=False)

        sensors_meta = cache.get_last_meta("sensors_plain")
        ipmi_dimms_meta = cache.get_last_meta("ipmi_dimms")
        _emit_raw_cache_block(
            logger,
            cache,
            "sensors_plain",
            "sensors",
            sensors_meta,
            max_lines=cfg.raw_max_lines,
            max_chars=cfg.raw_max_chars,
        )
        ipmi_header_meta = cache.read_meta("ipmi_dimms")
        ipmi_cmd_for_raw = ipmi_header_meta.get("cmd", IPMI_RAM_CMD_TEXT)
        _emit_raw_cache_block(
            logger,
            cache,
            "ipmi_dimms",
            ipmi_cmd_for_raw,
            ipmi_dimms_meta,
            max_lines=cfg.raw_max_lines,
            max_chars=cfg.raw_max_chars,
        )

        ipmi_dimms_refreshed = 1 if (ipmi_dimms_meta and ipmi_dimms_meta.refreshed == 1) else 0

        sensors_plain_raw = cache.read_data("sensors_plain")
        ipmi_dimms_raw = cache.read_data("ipmi_dimms")
        sensors_hint = compute_w83795_sensors_hint(cfg, sysfs_res.w83795_hwmon)

        sensors_sys_from_table, _ = _emit_sensors_label_table(logger, overrides, sensors_plain_raw)
        ipmi_sys_from_table, ipmi_dimm_list, ipmi_parsed_rows, ipmi_valid_dimm_rows, ipmi_keys = (
            _emit_ipmi_temp_table(logger, overrides, ipmi_dimms_raw)
        )
        _emit_ipmi_override_help_table(logger, ipmi_keys)
        key_rows = overrides.get_key_index_rows()
        _emit_label_keys_index_table(logger, key_rows)
        _emit_label_keys_hint_table(logger, key_rows)
        _emit_label_override_summary_table(
            logger, overrides.get_applied_summary_rows(), emit_info_lines=True
        )
        _emit_user_anleitung_table(logger)
        _emit_ipmi_rammax_diagnostic(
            logger, cache, ipmi_dimms_meta, ipmi_parsed_rows, ipmi_valid_dimm_rows
        )

        dimm_res = process_dimm_data(logger, cfg, cache, ipmi_dimms_refreshed)
        if dimm_res.dimm_list:
            dimm_health_check(logger, cfg, dimm_res.dimm_list)
        elif ipmi_dimm_list:
            dimm_health_check(logger, cfg, ipmi_dimm_list)
        else:
            dimm_health_check(logger, cfg, [])

        overrides.rebuild_auto_file(seed_auto=cfg.seed_auto == 1)

        _log_phase(logger, PHASES[5])
        ipmi_mode, ipmi_age = _ipmi_control_freshness(cfg, cache, ipmi_dimms_meta)
        ipmi_control_ok = cache.read_ok("ipmi_dimms") == 1
        ipmi_dimms_stale = 1 if ipmi_mode != "FRESH" else 0
        if ipmi_dimms_meta is not None and ipmi_dimms_meta.action.startswith("REFRESH_FAIL"):
            ipmi_dimms_stale = 1
        if ipmi_dimms_meta is not None and ipmi_dimms_meta.action == "SKIP_SENSORS_PRIORITY":
            ipmi_dimms_stale = 1
        if ipmi_dimms_stale == 1:
            logger.log_warn(
                f"IPMI_CONTROL mode={ipmi_mode} stale=true age={ipmi_age}s "
                "safety_critical=false shutdown_relevant=false "
                "-> Last-Known-Good DIMM-Werte werden nur als Zusatzdaten genutzt."
            )
        else:
            logger.log_info(
                "IPMI_CONTROL mode=FRESH stale=false safety_critical=false "
                f"shutdown_relevant=false age={ipmi_age}s"
            )

        ram_max = -1
        if (
            ipmi_control_ok
            and dimm_res.dimm_max_c >= 0
            and is_plausible_temp_c(dimm_res.dimm_max_c)
        ):
            ram_max = parse_int_round(dimm_res.dimm_max_c)

        sysfs_invalid_reason = (
            sysfs_res.sysfs_invalid_reason if getattr(sysfs_res, "sysfs_invalid", 0) == 1 else ""
        )
        sys_sysfs = sysfs_res.sys_ci if sysfs_res.sys_ci >= 0 and not sysfs_invalid_reason else -1
        del ipmi_sys_from_table
        ipmi_sys_i = -1
        sens_sys_i = sensors_sys_from_table
        if sens_sys_i < 0:
            sens_temp5 = parse_temp_from_sensors_plain(sensors_plain_raw, 5, sensors_hint)
            if is_plausible_temp_c(sens_temp5):
                sens_sys_i = parse_int_round(sens_temp5)
        sens_chip_i = -1
        sens_temp1 = parse_temp_from_sensors_plain(sensors_plain_raw, 1, sensors_hint)
        if is_plausible_temp_c(sens_temp1):
            sens_chip_i = parse_int_round(sens_temp1)

        logger.log_info(
            f"SYS Vergleich: sysfs={_value_c_text(sys_sysfs)} ipmi={_value_c_text(ipmi_sys_i)} "
            f"sensors={_value_c_text(sens_sys_i)}"
        )
        sys_ipmi, sys_ipmi_src, sys_reason = _choose_sys_priority(
            sys_sysfs,
            ipmi_sys_i,
            sens_sys_i,
            sysfs_invalid_reason=sysfs_invalid_reason,
        )
        logger.log_info(
            f"Prioritaetsentscheidung: gewaehlt SYS_IPMI={_value_c_text(sys_ipmi)} "
            f"(Quelle={sys_ipmi_src}) begruendung={sys_reason}"
        )

        sysfs_chip_i = (
            sysfs_res.chip_ci if sysfs_res.chip_ci >= 0 and not sysfs_invalid_reason else -1
        )
        chip_src, chip_src_source, chip_reason = _choose_chip_source(
            sysfs_chip_i,
            sens_chip_i,
            sysfs_invalid_reason=sysfs_invalid_reason,
        )
        logger.log_info(
            f"Prioritaetsentscheidung: gewaehlt CHIP={_value_c_text(chip_src)} "
            f"(Quelle={chip_src_source}) begruendung={chip_reason}"
        )

        sensors_map = build_sensors_plain_temp_map(sensors_plain_raw)
        compare_sysfs_vs_sensors_alltemps(
            logger,
            cache.read_ok("sensors_plain"),
            sensors_map,
            sensors_hint,
            cfg.sysfs_sensors_diff_warn,
            cfg=cfg,
            allow_sysfs=True,
        )

        _log_phase(logger, PHASES[6])
        _emit_sysfs_health(logger, cfg, sysfs_res)

        logger.log_info(
            "HEALTH bmc=SKIP reason=ipmi_noncritical_no_extra_probe "
            "safety_critical=false shutdown_relevant=false"
        )

        dio = chip_src
        octo_s1 = octo_res.octo1_ci if octo_res.octo1_ci >= 0 else -1
        octo_s2 = octo_res.octo2_ci if octo_res.octo2_ci >= 0 else -1

        cpu_res = compute_cpu_values(
            logger,
            sensors_plain_raw,
            lambda lvl: do_beep(cfg, lvl, logger),
            allow_sysfs=True,
        )

        _log_phase(logger, PHASES[7])
        delta_pairs: list[DeltaPair] = [
            ("SYSFS_SYS vs IPMI_SYS", sys_sysfs, ipmi_sys_i),
            ("SYSFS_SYS vs SENS_SYS", sys_sysfs, sens_sys_i),
            ("SYSFS_CHIP vs SENS_CHIP", sysfs_chip_i, sens_chip_i),
            ("CHIP vs SYSFS_SYS", chip_src, sys_sysfs, "context"),
            ("OCTO1 vs SYSFS_SYS", octo_s1, sys_sysfs, "context"),
            ("OCTO2 vs SYSFS_SYS", octo_s2, sys_sysfs, "context"),
            ("RAM_MAX vs SYSFS_SYS", ram_max, sys_sysfs, "context"),
            ("CHIP vs IPMI_SYS", chip_src, ipmi_sys_i, "context"),
            ("RAM_MAX vs IPMI_SYS", ram_max, ipmi_sys_i, "context"),
        ]
        _emit_delta_table(logger, delta_pairs)

        now = now_epoch()
        control_inputs = ControlInputs(
            now_epoch=now,
            sys_ipmi=sys_ipmi,
            ram_max=ram_max,
            ram_max_shutdown_relevant=0,
            octo_s1=octo_s1,
            octo_s2=octo_s2,
            cpu_max=cpu_res.cpu_max,
            chip_src=chip_src,
            dio=dio,
            fakes=cfg.fakes,
            test_mode=cfg.test,
        )

        _log_phase(logger, PHASES[8])
        prev_front = state.front_last
        prev_sock = state.sock_last
        prev_chip = state.chipset_last
        prev_rear = state.rear_last
        decision = compute_fan_outputs(cfg, logger, state, control_inputs)
        apply_sensor_failures(logger, cfg, state, decision)
        evaluate_critical_and_shutdown(logger, cfg, state, decision)

        logger.log_info(
            "DECISION=FAN FRONT_SRC=RAM_MAX SOCK_SRC=CPU_MAX CHIP_SRC=CHIP REAR_SRC=RAM_MAX"
        )
        logger.log_info(
            f"DECISION_VALUES FRONT={decision.front} SOCK={decision.sock} "
            f"CHIP={decision.chipset} REAR={decision.rear}"
        )
        _emit_fan_detail_logs(
            logger,
            cfg,
            decision,
            prev_front=prev_front,
            prev_sock=prev_sock,
            prev_chip=prev_chip,
            prev_rear=prev_rear,
            ram_max=ram_max,
            cpu_max=cpu_res.cpu_max,
            chip_src=chip_src,
            chip_src_source=chip_src_source,
            ipmi_meta=ipmi_dimms_meta,
            sensors_meta=sensors_meta,
        )

        apply_result = apply_outputs(
            logger,
            runner,
            cfg.dryrun,
            decision.front,
            decision.sock,
            decision.chipset,
            decision.rear,
            timeout_secs=cfg.sensors_timeout_secs,
        )
        apply_result, cycle_duration = _apply_cycle_runtime_guards(
            logger,
            cfg,
            runner,
            decision,
            apply_result,
            cycle_start_monotonic=cycle_start_monotonic,
        )

        apply_state_rc = _persist_apply_outcome(
            logger,
            cfg,
            state,
            decision,
            apply_result,
            now,
        )

        cpu_src_label = "sysfs_coretemp" if cpu_res.used_fallback == 0 else "sensors_fallback"
        logger.log_info(
            "SUMMARY_IN "
            f"SYS_IPMI={_src_label(sys_ipmi, sys_ipmi_src)} "
            f"CPU_MAX={_src_label(cpu_res.cpu_max, cpu_src_label)} "
            f"RAM_MAX={_src_label(ram_max, 'ipmi_dimms' if ram_max >= 0 else 'none')} "
            f"CHIP={_src_label(chip_src, chip_src_source)} "
            f"OCTO1={_src_label(octo_s1, 'liquidctl' if octo_s1 >= 0 else 'none')} "
            f"OCTO2={_src_label(octo_s2, 'liquidctl' if octo_s2 >= 0 else 'none')}"
        )
        logger.log_info(
            f"SUMMARY OUT FRONT={decision.front} SOCK={decision.sock} "
            f"CHIP={decision.chipset} REAR={decision.rear}"
        )
        if cfg.debug == 1:
            logger.log_dbg(f"DEBUG CONTROL_CYCLE duration={cycle_duration:.3f}s")

        _emit_calls(logger, counters)
        if cfg.enable_postrun_audit == 1:
            audit_result = _audit_phase(logger, cfg)
            base_rc = 0 if apply_result.ok else apply_state_rc
            return _audit_exit_code(base_rc, audit_result)

        logger.log_info("AUDIT skipped mode=control enable_postrun_audit=0")
        return 0 if apply_result.ok else apply_state_rc

    except Exception as exc:  # noqa: BLE001  # pylint: disable=broad-exception-caught
        logger.log_err(f"FATAL exception={exc}")
        if cfg.debug == 1:
            traceback.print_exc()
        _emit_calls(logger, counters)
        return 2
    finally:
        lock.release()
        sensor_debug.end_poll(status="control_cycle")


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
