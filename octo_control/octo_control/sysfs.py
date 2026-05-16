from __future__ import annotations

import re
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from pathlib import Path

from .config import AppConfig
from .logging_de import LoggerDE
from .sensors import chip_match_candidate_identities, normalize_chip_identity, pick_chip_for_hwmon
from .state import read_state_value, write_state_value
from .utils import is_plausible_temp_c, parse_int_round, to_celsius_from_milli

_W83795_RE = re.compile(r"(w83795|w83795adg)", re.IGNORECASE)
_W83795_ZERO_FAULT_FIELDS = ("temp1_input", "temp5_input", "temp7_input", "temp8_input")


@dataclass(slots=True)
class HwmonDiscoveryEntry:
    hwmon: str
    path: str
    hwmon_name: str
    device_name: str
    root_has_temps: int
    device_has_temps: int


@dataclass(slots=True)
class SysfsTempEntry:
    name: str
    value_c: str
    role: str
    label: str
    path: str
    error: str = ""


@dataclass(slots=True)
class SysfsReadResult:
    w83795_hwmon: Path | None = None
    base_path: Path | None = None
    base_kind: str = "root"
    root_has_temps: int = 0
    device_has_temps: int = 0
    discoveries: list[HwmonDiscoveryEntry] = dataclass_field(default_factory=list)
    per_hwmon_summary: dict[str, int] = dataclass_field(default_factory=dict)
    w_t: dict[str, str] = dataclass_field(default_factory=dict)
    temp_paths: dict[str, str] = dataclass_field(default_factory=dict)
    temp_roles: dict[str, str] = dataclass_field(default_factory=dict)
    temp_labels: dict[str, str] = dataclass_field(default_factory=dict)
    read_paths: list[str] = dataclass_field(default_factory=list)
    sensors: list[SysfsTempEntry] = dataclass_field(default_factory=list)
    temps_found: int = 0
    temps_read: int = 0
    errors: int = 0
    chip_c: str = ""
    sys_c: str = ""
    chip_ok: int = 0
    sys_ok: int = 0
    chip_ci: int = -1
    sys_ci: int = -1
    selected_hwmon_name: str = ""
    selected_device_name: str = ""
    sysfs_invalid: int = 0
    sysfs_invalid_reason: str = ""
    sysfs_zero_suspicious_fields: list[str] = dataclass_field(default_factory=list)
    sysfs_zero_suspicious_keys: list[str] = dataclass_field(default_factory=list)
    sysfs_zero_allowlisted_fields: list[str] = dataclass_field(default_factory=list)
    sysfs_zero_allowlisted_keys: list[str] = dataclass_field(default_factory=list)


@dataclass(slots=True)
class SysfsSensorsDeltaResult:
    max_delta_c: int
    comparable_pairs: int
    sysfs_missing: int
    sysfs_invalid: int = 0
    sysfs_invalid_reason: str = ""


@dataclass(slots=True)
class SysfsZeroFaultResult:
    suspicious_fields: list[str] = dataclass_field(default_factory=list)
    suspicious_keys: list[str] = dataclass_field(default_factory=list)
    allowlisted_fields: list[str] = dataclass_field(default_factory=list)
    allowlisted_keys: list[str] = dataclass_field(default_factory=list)

    @property
    def invalid(self) -> int:
        return 1 if len(set(self.suspicious_fields)) >= 2 else 0

    @property
    def reason(self) -> str:
        return "zero_values_w83795adg" if self.invalid == 1 else ""


def _read_text(path: Path) -> str:
    if not path.exists():
        return ""
    try:
        return path.read_text(encoding="utf-8", errors="ignore").strip()
    except OSError:
        return ""


def hwmon_device_name(hw: Path) -> str:
    return _read_text(hw / "device" / "name")


def hwmon_driver_link(hw: Path) -> str:
    drv = hw / "device" / "driver"
    if not drv.exists() or not drv.is_symlink():
        return ""
    try:
        return str(drv.resolve())
    except OSError:
        return ""


def _count_temp_inputs(base: Path) -> int:
    if not base.is_dir():
        return 0
    return len(list(base.glob("temp*_input")))


def _role_for_temp_input(name: str) -> str:
    if name == "temp1_input":
        return "CHIPSET"
    if name == "temp5_input":
        return "SYS"
    if name in ("temp7_input", "temp8_input"):
        return "PECI_HINT"
    return "UNKNOWN"


def _temp_name_sort_key(name: str) -> tuple[int, str]:
    num = name.replace("temp", "").replace("_input", "")
    if num.isdigit():
        return int(num), name
    return 9999, name


def _temp_sort_key(path: Path) -> tuple[int, str]:
    return _temp_name_sort_key(path.name)


def _hwmon_index(hw: Path) -> str:
    return hw.name.replace("hwmon", "")


def _select_base(hwmon_path: Path) -> tuple[Path, str, int, int, str]:
    root_count = _count_temp_inputs(hwmon_path)
    dev = hwmon_path / "device"
    dev_count = _count_temp_inputs(dev)
    if root_count > 0:
        return hwmon_path, "root", root_count, dev_count, "root_has_temps"
    if dev_count > 0:
        return dev, "device", root_count, dev_count, "device_has_temps"
    return hwmon_path, "root", root_count, dev_count, "no_temp_inputs_detected"


def _has(path: Path, name: str) -> int:
    return 1 if (path / name).exists() else 0


def _match_w83795(hw_name: str, dev_name: str) -> bool:
    return bool(_W83795_RE.search(hw_name or "") or _W83795_RE.search(dev_name or ""))


def _is_w83795_hwmon(hw: Path | None) -> bool:
    if hw is None:
        return False
    return _match_w83795(_read_text(hw / "name"), hwmon_device_name(hw))


def _canonical_sysfs_key(hw: Path, field: str) -> str:
    return f"SYSFS:{hw.name}:{field}"


def _zero_allowlist_sets(cfg: AppConfig | None) -> tuple[set[str], set[str]]:
    raw = (getattr(cfg, "sysfs_w83795_zero_allowlist", "") or "").strip()
    canonical: set[str] = set()
    fields: set[str] = set()
    if not raw:
        return canonical, fields

    for part in raw.split(","):
        token = part.strip()
        if not token:
            continue
        norm = token.lower()
        if norm.startswith("sysfs:"):
            canonical.add(norm)
        else:
            fields.add(norm)
    return canonical, fields


def _is_zero_allowlisted(cfg: AppConfig | None, canonical_key: str, field: str) -> bool:
    canonical, fields = _zero_allowlist_sets(cfg)
    if canonical_key.lower() in canonical:
        return True
    return field.lower() in fields


def _is_relevant_w83795_zero(field: str, value_c: str) -> bool:
    if field not in _W83795_ZERO_FAULT_FIELDS:
        return False
    try:
        return float(value_c) == 0.0
    except (TypeError, ValueError):
        return False


def _detect_w83795_zero_fault(
    cfg: AppConfig | None,
    hw: Path,
    entries: list[SysfsTempEntry],
) -> SysfsZeroFaultResult:
    result = SysfsZeroFaultResult()
    if not _is_w83795_hwmon(hw):
        return result

    for entry in entries:
        if entry.error or not _is_relevant_w83795_zero(entry.name, entry.value_c):
            continue

        key = _canonical_sysfs_key(hw, entry.name)
        if _is_zero_allowlisted(cfg, key, entry.name):
            result.allowlisted_fields.append(entry.name)
            result.allowlisted_keys.append(key)
            continue

        result.suspicious_fields.append(entry.name)
        result.suspicious_keys.append(key)

    return result


def _read_temp_label(base: Path, name: str) -> str:
    num = name.replace("temp", "").replace("_input", "")
    if not num.isdigit():
        return ""
    return _read_text(base / f"temp{num}_label")


def _read_all_temps_for_base(base: Path | None) -> tuple[list[SysfsTempEntry], int, int, int]:
    if base is None or not base.is_dir():
        return [], 0, 0, 0

    sensors: list[SysfsTempEntry] = []
    temps_found = 0
    temps_read = 0
    errors = 0
    for temp_file in sorted(base.glob("temp*_input"), key=_temp_sort_key):
        temps_found += 1
        name = temp_file.name
        label = _read_temp_label(base, name)
        role = _role_for_temp_input(name)
        value_c = ""
        err = ""
        try:
            raw = temp_file.read_text(encoding="utf-8", errors="ignore").strip()
        except OSError:
            raw = ""
            err = "read_failed"

        if not err:
            if raw.lstrip("-").isdigit():
                value_c = to_celsius_from_milli(raw)
                temps_read += 1
            else:
                err = "not_numeric"

        if err:
            errors += 1

        sensors.append(
            SysfsTempEntry(
                name=name,
                value_c=value_c,
                role=role,
                label=label,
                path=str(temp_file),
                error=err,
            )
        )

    return sensors, temps_found, temps_read, errors


def _discover_hwmons(logger: LoggerDE) -> list[tuple[Path, HwmonDiscoveryEntry]]:
    out: list[tuple[Path, HwmonDiscoveryEntry]] = []
    for hw in sorted(Path("/sys/class/hwmon").glob("hwmon*")):
        hw_name = _read_text(hw / "name") or "n/a"
        dev_name = hwmon_device_name(hw) or "n/a"
        root_has = _count_temp_inputs(hw)
        dev_has = _count_temp_inputs(hw / "device")
        info = HwmonDiscoveryEntry(
            hwmon=hw.name,
            path=str(hw),
            hwmon_name=hw_name,
            device_name=dev_name,
            root_has_temps=root_has,
            device_has_temps=dev_has,
        )
        out.append((hw, info))
        logger.log_info(
            f"HWMON_DISCOVERY hwmon={info.hwmon} path={info.path} hwmon_name={info.hwmon_name} "
            f"device_name={info.device_name} root_has_temps={info.root_has_temps} "
            f"device_has_temps={info.device_has_temps}"
        )
    return out


def _score_candidate(hw: Path) -> tuple[int, int, int, int]:
    base, _, root_count, dev_count, _ = _select_base(hw)
    total = root_count if root_count > 0 else dev_count
    t1 = _has(base, "temp1_input")
    t5 = _has(base, "temp5_input")
    wanted = t1 + t5
    num = int(_hwmon_index(hw)) if _hwmon_index(hw).isdigit() else 9999
    return wanted, total, -num, int(_has(base, "pwm1") == 1)


def _select_w83795_hwmon(
    cfg: AppConfig,
    discovered: list[tuple[Path, HwmonDiscoveryEntry]],
) -> tuple[Path | None, str]:
    if cfg.sysfs_w83795_hwmon_override:
        override = Path(cfg.sysfs_w83795_hwmon_override)
        if override.is_dir():
            if override.name == "device" and override.parent.name.startswith("hwmon"):
                return override.parent, "override_device_path"
            return override, "override_path"
        return None, "override_not_usable"

    for hw, info in discovered:
        if _match_w83795(info.hwmon_name, info.device_name):
            return hw, "name_regex_match"

    if not discovered:
        return None, "not_found"

    best_hw: Path | None = None
    best_score: tuple[int, int, int, int] | None = None
    for hw, _ in discovered:
        score = _score_candidate(hw)
        if best_score is None or score > best_score:
            best_score = score
            best_hw = hw

    if best_hw is None:
        return None, "not_found"
    return best_hw, "fallback_best_candidate"


def _log_sysfs_dump_for_hwmon(logger: LoggerDE, hw: Path) -> tuple[str, int, list[SysfsTempEntry]]:
    base, base_kind, _, _, _ = _select_base(hw)
    entries, temps_found, _, _ = _read_all_temps_for_base(base)
    index = _hwmon_index(hw)

    for entry in entries:
        value_text = f"{entry.value_c}C" if entry.value_c else "n/a"
        label_text = entry.label or "n/a"
        role_text = entry.role or "n/a"
        msg = (
            f"SYSFS hwmon={index} base={base_kind} {entry.name}={value_text} "
            f"label={label_text} role={role_text} path={entry.path}"
        )
        if entry.error:
            msg += f" error={entry.error}"
        logger.log_info(msg)

    logger.log_info(f"SYSFS_SUMMARY hwmon{index} temps_found={temps_found} base={base_kind}")
    return base_kind, temps_found, entries


def hot_path_read(cfg: AppConfig, logger: LoggerDE, allow_sysfs: bool = True) -> SysfsReadResult:
    del allow_sysfs
    res = SysfsReadResult()

    discovered = _discover_hwmons(logger)
    res.discoveries = [info for _, info in discovered]

    selected_hw, select_reason = _select_w83795_hwmon(cfg, discovered)
    if selected_hw is None or not selected_hw.is_dir():
        logger.log_warn("w83795 hwmon nicht gefunden.")
        logger.log_info_struct(f"DECISION=W83795_SELECT chosen=n/a reason={select_reason}")
        return res

    selected_base, selected_base_kind, root_count, dev_count, base_reason = _select_base(
        selected_hw
    )
    res.w83795_hwmon = selected_hw
    res.base_path = selected_base
    res.base_kind = selected_base_kind
    res.root_has_temps = root_count
    res.device_has_temps = dev_count
    res.selected_hwmon_name = _read_text(selected_hw / "name")
    res.selected_device_name = hwmon_device_name(selected_hw)

    logger.log_info_struct(f"DECISION=W83795_SELECT chosen={selected_hw} reason={select_reason}")
    logger.log_info_struct(
        f"DECISION=HWMON_BASE chosen={selected_hw.name} base={selected_base_kind} "
        f"reason={base_reason}"
    )

    for hw, _ in discovered:
        base_kind, temps_found, entries = _log_sysfs_dump_for_hwmon(logger, hw)
        res.per_hwmon_summary[hw.name] = temps_found
        if hw != selected_hw:
            continue

        res.sensors = entries
        res.temps_found = temps_found
        res.temps_read = 0
        res.errors = 0
        res.read_paths = []
        res.temp_paths = {}
        res.temp_roles = {}
        res.temp_labels = {}
        res.w_t = {}

        zero_fault = _detect_w83795_zero_fault(cfg, selected_hw, entries)
        res.sysfs_zero_suspicious_fields = list(zero_fault.suspicious_fields)
        res.sysfs_zero_suspicious_keys = list(zero_fault.suspicious_keys)
        res.sysfs_zero_allowlisted_fields = list(zero_fault.allowlisted_fields)
        res.sysfs_zero_allowlisted_keys = list(zero_fault.allowlisted_keys)
        res.sysfs_invalid = zero_fault.invalid
        res.sysfs_invalid_reason = zero_fault.reason

        for zero_field, key in zip(
            zero_fault.suspicious_fields, zero_fault.suspicious_keys, strict=False
        ):
            logger.log_warn(
                f"SYSFS_ZERO_SUSPICIOUS key={key} field={zero_field} value=0.0 "
                "reason=zero_values_w83795adg"
            )
        for zero_field, key in zip(
            zero_fault.allowlisted_fields, zero_fault.allowlisted_keys, strict=False
        ):
            logger.log_dbg(f"SYSFS_ZERO_ALLOWLISTED key={key} field={zero_field} value=0.0")
        if res.sysfs_invalid == 1:
            fields = ",".join(zero_fault.suspicious_fields)
            keys = ",".join(zero_fault.suspicious_keys)
            logger.log_warn(
                f"SYSFS_INVALID reason={res.sysfs_invalid_reason} fields={fields} keys={keys}"
            )

        suspicious_fields = set(zero_fault.suspicious_fields)
        for entry in entries:
            res.read_paths.append(entry.path)
            res.temp_paths[entry.name] = entry.path
            res.temp_roles[entry.name] = entry.role
            res.temp_labels[entry.name] = entry.label
            if entry.error:
                res.errors += 1
            elif (
                res.sysfs_invalid != 1
                and entry.name not in suspicious_fields
                and entry.value_c
                and is_plausible_temp_c(entry.value_c)
            ):
                res.w_t[entry.name] = entry.value_c
                res.temps_read += 1

        logger.log_dbg(
            f"SYSFS_SELECTED hwmon={_hwmon_index(selected_hw)} base={base_kind} "
            f"temps_found={res.temps_found} temps_read={res.temps_read} errors={res.errors}"
        )

    res.chip_c = res.w_t.get("temp1_input", "")
    res.sys_c = res.w_t.get("temp5_input", "")
    if res.chip_c and is_plausible_temp_c(res.chip_c):
        res.chip_ok = 1
        res.chip_ci = parse_int_round(res.chip_c)
    if res.sys_c and is_plausible_temp_c(res.sys_c):
        res.sys_ok = 1
        res.sys_ci = parse_int_round(res.sys_c)

    return res


def read_sysfs_health_live(
    base: Path | None, cfg: AppConfig | None = None
) -> tuple[int, dict[str, int]]:
    out: dict[str, int] = {}
    if base is None or not base.is_dir():
        return 0, out

    hw = base.parent if base.name == "device" else base
    apply_w83795_zero_rules = _is_w83795_hwmon(hw)
    for key in ("temp1_input", "temp5_input"):
        path = base / key
        if not path.exists():
            continue
        raw = _read_text(path)
        if not raw or not raw.lstrip("-").isdigit():
            continue
        c = to_celsius_from_milli(raw)
        canonical_key = _canonical_sysfs_key(hw, key)
        if (
            apply_w83795_zero_rules
            and _is_relevant_w83795_zero(key, c)
            and not _is_zero_allowlisted(cfg, canonical_key, key)
        ):
            continue
        if is_plausible_temp_c(c):
            out[key] = parse_int_round(c)

    return (1 if out else 0), out


def check_sysfs_health_transition(
    logger: LoggerDE, cfg: AppConfig, chip_ok: int, sys_ok: int
) -> None:
    current = "OK" if (chip_ok == 1 or sys_ok == 1) else "FAIL"
    prev = read_state_value(cfg.sysfs_state_file)

    if not prev:
        logger.log_info(f"SYSFS initial status: {current}")
    elif prev != current:
        if current == "OK":
            logger.log_info("SYSFS recovered (Temperaturdaten wieder verfügbar).")
        else:
            logger.log_warn("SYSFS failure (Temperaturdaten nicht mehr lesbar).")
    else:
        logger.log_info(f"SYSFS status unverändert: {current}")

    write_state_value(cfg.sysfs_state_file, current)


def log_sysfs_detail_info(logger: LoggerDE, result: SysfsReadResult) -> None:
    if not result.w83795_hwmon:
        logger.log_warn("SYSFS: kein hwmon Gerät erkannt.")
        return
    logger.log_info(f"SYSFS hwmon path: {result.w83795_hwmon}")
    logger.log_info(f"SYSFS base path: {result.base_path or 'n/a'}")
    logger.log_info(f"SYSFS CHIP_C={result.chip_c or 'n/a'}C SYS_C={result.sys_c or 'n/a'}C")
    logger.log_info(
        f"SYSFS temps_found={result.temps_found} temps_read={result.temps_read} "
        f"errors={result.errors}"
    )


def compare_sysfs_vs_sensors_alltemps(
    logger: LoggerDE,
    sensors_ok: int,
    sensors_temp_map: list[tuple[str, str, str]],
    sensors_hint: str,
    warn_diff: int,
    cfg: AppConfig | None = None,
    allow_sysfs: bool = True,
) -> None:
    del allow_sysfs
    if sensors_ok != 1:
        logger.log_dbg("sysfs vs sensors: übersprungen (kein gültiger sensors_plain Cache).")
        return

    if not sensors_temp_map:
        logger.log_dbg("sysfs vs sensors: keine tempN-Daten im sensors Output gefunden.")
        return

    hwmons = sorted(Path("/sys/class/hwmon").glob("hwmon*"))
    for hw in hwmons:
        name = _read_text(hw / "name") or "unknown"
        if name in ("coretemp", "jc42"):
            continue
        is_w83795 = _is_w83795_hwmon(hw)
        selected_base, _, _, _, _ = _select_base(hw)
        selected_entries, _, _, _ = _read_all_temps_for_base(selected_base)
        zero_fault = _detect_w83795_zero_fault(cfg, hw, selected_entries)
        if zero_fault.invalid == 1:
            logger.log_dbg(
                f"sysfs vs sensors: übersprungen hwmon={hw.name} reason={zero_fault.reason} "
                f"fields={','.join(zero_fault.suspicious_fields)}"
            )
            continue
        suspicious_fields = set(zero_fault.suspicious_fields)

        debug_matching = cfg is not None and cfg.debug_matching == 1
        if debug_matching:
            _log_sysfs_sensors_match_candidates(logger, sensors_temp_map, hw.name, name)
        chip = pick_chip_for_hwmon(sensors_temp_map, hw, name, sensors_hint)
        if not chip:
            logger.log_dbg(
                f"sysfs vs sensors: no matching sensors section hwmon={hw.name} name={name}"
            )
            continue

        for base in (hw, hw / "device"):
            if not base.is_dir():
                continue
            for tfile in sorted(base.glob("temp*_input"), key=_temp_sort_key):
                n = tfile.name.replace("temp", "").replace("_input", "")
                if not n.isdigit():
                    continue
                raw = _read_text(tfile)
                if not raw or not raw.lstrip("-").isdigit():
                    continue

                val_c = to_celsius_from_milli(raw)
                if not is_plausible_temp_c(val_c):
                    continue
                canonical_key = _canonical_sysfs_key(hw, tfile.name)
                if (
                    is_w83795
                    and tfile.name in suspicious_fields
                    and _is_relevant_w83795_zero(tfile.name, val_c)
                    and not _is_zero_allowlisted(cfg, canonical_key, tfile.name)
                ):
                    logger.log_dbg(
                        f"DELTA temp{n}: sysfs=0C sensors=n/a delta=n/a "
                        f"reason=zero_suspicious key={canonical_key}"
                    )
                    continue

                s_val = ""
                for c_chip, c_n, c_v in sensors_temp_map:
                    if c_chip == chip and c_n == n:
                        s_val = c_v
                        break
                if not s_val or not is_plausible_temp_c(s_val):
                    logger.log_dbg(
                        f"DELTA temp{n}: sysfs={parse_int_round(val_c)}C sensors=n/a delta=n/a "
                        "reason=sensors_missing"
                    )
                    continue

                sys_i = parse_int_round(val_c)
                sens_i = parse_int_round(s_val)
                absd = abs(sys_i - sens_i)
                if absd >= warn_diff:
                    logger.log_warn(
                        f"sysfs vs sensors Abweichung: {name}({tfile.name})={sys_i}C vs "
                        f"{chip}(temp{n})={sens_i}C |delta|={absd}C"
                    )
                else:
                    logger.log_dbg(
                        f"sysfs vs sensors ok: {name}({tfile.name})={sys_i}C ~ "
                        f"{chip}(temp{n})={sens_i}C delta={absd}C"
                    )


def _log_sysfs_sensors_match_candidates(
    logger: LoggerDE,
    sensors_temp_map: list[tuple[str, str, str]],
    hwmon_name: str,
    raw_name: str,
) -> None:
    candidates = ",".join(chip_match_candidate_identities(sensors_temp_map)) or "n/a"
    logger.log_dbg(
        f"sysfs vs sensors match candidates hwmon={hwmon_name} raw={raw_name} "
        f"normalized={normalize_chip_identity(raw_name) or 'n/a'} candidates={candidates}"
    )


def compute_sysfs_vs_sensors_delta(
    sensors_ok: int,
    sensors_temp_map: list[tuple[str, str, str]],
    sensors_hint: str,
    cfg: AppConfig | None = None,
    *,
    allow_sysfs: bool = True,
    hwmon_root: Path | None = None,
) -> SysfsSensorsDeltaResult:
    if not allow_sysfs or sensors_ok != 1 or not sensors_temp_map:
        return SysfsSensorsDeltaResult(max_delta_c=-1, comparable_pairs=0, sysfs_missing=1)

    root = hwmon_root or Path("/sys/class/hwmon")
    try:
        hwmons = sorted(root.glob("hwmon*"))
    except OSError:
        hwmons = []

    max_delta = -1
    comparable_pairs = 0
    sysfs_values_seen = 0
    sysfs_invalid = 0
    sysfs_invalid_reason = ""

    for hw in hwmons:
        name = _read_text(hw / "name") or "unknown"
        if name in ("coretemp", "jc42"):
            continue

        selected_base, _, _, _, _ = _select_base(hw)
        selected_entries, _, _, _ = _read_all_temps_for_base(selected_base)
        zero_fault = _detect_w83795_zero_fault(cfg, hw, selected_entries)
        if zero_fault.invalid == 1:
            sysfs_invalid = 1
            sysfs_invalid_reason = zero_fault.reason
            continue
        suspicious_fields = set(zero_fault.suspicious_fields)
        is_w83795 = _is_w83795_hwmon(hw)

        chip = pick_chip_for_hwmon(sensors_temp_map, hw, name, sensors_hint)
        if not chip:
            continue

        for base in (hw, hw / "device"):
            if not base.is_dir():
                continue
            for tfile in sorted(base.glob("temp*_input"), key=_temp_sort_key):
                n = tfile.name.replace("temp", "").replace("_input", "")
                if not n.isdigit():
                    continue
                raw = _read_text(tfile)
                if not raw or not raw.lstrip("-").isdigit():
                    continue

                val_c = to_celsius_from_milli(raw)
                if not is_plausible_temp_c(val_c):
                    continue
                canonical_key = _canonical_sysfs_key(hw, tfile.name)
                if (
                    is_w83795
                    and tfile.name in suspicious_fields
                    and _is_relevant_w83795_zero(tfile.name, val_c)
                    and not _is_zero_allowlisted(cfg, canonical_key, tfile.name)
                ):
                    continue
                sysfs_values_seen += 1

                s_val = ""
                for c_chip, c_n, c_v in sensors_temp_map:
                    if c_chip == chip and c_n == n:
                        s_val = c_v
                        break
                if not s_val or not is_plausible_temp_c(s_val):
                    continue

                absd = abs(parse_int_round(val_c) - parse_int_round(s_val))
                max_delta = absd if max_delta < 0 else max(max_delta, absd)
                comparable_pairs += 1

    sysfs_missing = 1 if sysfs_values_seen == 0 or comparable_pairs == 0 else 0
    return SysfsSensorsDeltaResult(
        max_delta_c=max_delta,
        comparable_pairs=comparable_pairs,
        sysfs_missing=sysfs_missing,
        sysfs_invalid=sysfs_invalid,
        sysfs_invalid_reason=sysfs_invalid_reason,
    )
