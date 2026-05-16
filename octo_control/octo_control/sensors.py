from __future__ import annotations

import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from .cache import CacheManager
from .config import AppConfig
from .logging_de import LoggerDE
from .utils import CommandRunnerLike, parse_int_round

if TYPE_CHECKING:
    from .sensor_debug import SensorDebugLogger

_TEMP_NUM_RE = re.compile(r"[-+]?[0-9]+(?:\.[0-9]+)?")
_TEMP_LINE_RE = re.compile(
    r"^\s*temp([0-9]+):\s*([+-]?[0-9]+(?:\.[0-9]+)?)\s*°?\s*C\b", re.IGNORECASE
)
_CORE_LINE_RE = re.compile(
    r"^\s*(Core\s+[0-9]+):\s*([+-]?[0-9]+(?:\.[0-9]+)?)\s*°?\s*C\b", re.IGNORECASE
)
_GENERIC_LINE_RE = re.compile(r"^\s*([^:]+):\s*(.+?)\s*$")
_VALUE_UNIT_RE = re.compile(
    r"([+-]?[0-9]+(?:\.[0-9]+)?)\s*(°?\s*C|RPM|mV|V|A|W|%)\b", re.IGNORECASE
)
_SENSORS_CHIP_SUFFIX_RE = re.compile(
    r"(-(mdio|isa)-[0-9a-f]+|-i2c-[0-9]+-[0-9a-f]+)$", re.IGNORECASE
)
_MDIO_SUFFIX_RE = re.compile(r"-mdio-\d+$", re.IGNORECASE)
_R8169_ID_RE = re.compile(r"\br8169[-_]([0-9]+)[-_]([0-9a-f]+:[0-9a-f]+)", re.IGNORECASE)
_SENSOR_FIELD_LINE_RE = re.compile(
    r"^\s*(?:temp\d+|fan\d+|in\d+|pwm\d+|intrusion\d*|beep_enable|cpu\d+_vid|"
    r"vcore|avcc|3vsb|vbat|\+3\.3v|core\s+\d+|systin|cputin|auxtin\d*|peci\s+agent\s+\d+)\s*:",
    re.IGNORECASE,
)
_W83795_RE = re.compile(r"(w83795|w83795adg)", re.IGNORECASE)


class SensorsCriticalStderrError(RuntimeError):
    def __init__(self, stderr_text: str, stdout_text: str, rc: int) -> None:
        super().__init__("sensors returned critical stderr without usable stdout measurements")
        self.stderr_text = stderr_text
        self.stdout_text = stdout_text
        self.rc = rc


@dataclass(slots=True)
class SensorsTempRecord:
    chip: str
    adapter: str
    temp_no: str
    value: str

    @property
    def key(self) -> str:
        return f"{self.chip}|{self.adapter}|temp{self.temp_no}"


@dataclass(slots=True)
class SensorsLabelRecord:
    section: str
    adapter: str
    field: str
    value: str
    canonical_key: str
    role: str
    default_name_de: str


def refresh_sensors_plain_cache(
    cache: CacheManager,
    runner: CommandRunnerLike,
    cfg: AppConfig,
    logger: LoggerDE | None = None,
    sensor_debug: SensorDebugLogger | None = None,
) -> bool:
    started = time.monotonic()
    try:
        res = runner.run(["sensors"], timeout_secs=cfg.sensors_timeout_secs)
    except Exception as exc:
        if sensor_debug is not None:
            sensor_debug.record_exception(
                source="sensors",
                cmd=["sensors"],
                duration_sec=time.monotonic() - started,
                exc=exc,
            )
        raise
    duration = time.monotonic() - started
    raw_stdout = _stdout_from_command_result(res)
    raw_stderr = getattr(res, "err", "") or ""
    stdout_usable = _sensors_plain_has_usable_data(raw_stdout)
    stderr_critical = _sensors_stderr_is_critical(raw_stderr, raw_stdout)
    ok = 1 if res.rc == 0 and stdout_usable else 0
    stderr_lines = len([line for line in raw_stderr.splitlines() if line.strip()])
    stdout_lines = len([line for line in raw_stdout.splitlines() if line.strip()])
    if sensor_debug is not None:
        extra_issues: list[str] = []
        if stderr_critical and not stdout_usable:
            extra_issues.append("critical_stderr")
        if res.rc == 0 and not stdout_usable:
            extra_issues.append("stdout_not_usable")
        sensor_debug.record_command_result(
            source="sensors",
            cmd=["sensors"],
            result=res,
            duration_sec=duration,
            cache_used=False,
            action="REFRESH",
            extra_issues=extra_issues,
        )

    if raw_stderr and logger is not None:
        first_stderr = next((line.strip() for line in raw_stderr.splitlines() if line.strip()), "")
        logger.log_warn(
            "sensors stderr vorhanden "
            f"(rc={res.rc}, stderr_lines={stderr_lines}, stdout_lines={stdout_lines}, "
            f"ok={ok}, first='{first_stderr}')"
        )
        logger.log_raw_block(
            cmd="sensors stderr",
            source="REFRESH",
            key="sensors_stderr",
            age=0,
            ttl=0,
            body=raw_stderr,
        )

    if cfg.sensors_stderr_is_critical == 1 and stderr_critical and not stdout_usable:
        if logger is not None:
            logger.log_crit(
                "sensors stderr kritisch: keine gueltigen stdout-Messwerte; "
                f"rc={res.rc} stderr_lines={stderr_lines}"
            )
        raise SensorsCriticalStderrError(raw_stderr, raw_stdout, res.rc)

    if ok != 1 and cache.has_cache("sensors_plain") and cache.read_ok("sensors_plain") == 1:
        if logger is not None:
            logger.log_warn(
                "sensors_plain: Refresh lieferte keine nutzbaren stdout-Messdaten; "
                "letzter gueltiger Cache bleibt aktiv."
            )
        return False

    cache.write(
        "sensors_plain",
        cfg.sensors_plain_ttl,
        ok,
        raw_stdout,
        meta={
            "rc": res.rc,
            "stdout_lines": stdout_lines,
            "stderr_lines": stderr_lines,
            "usable": ok,
        },
    )
    return ok == 1


def _stdout_from_command_result(res) -> str:
    stdout = getattr(res, "stdout", "")
    stderr = getattr(res, "err", "")
    if stdout or stderr:
        return stdout or ""
    return res.out or ""


def _sensors_plain_has_usable_data(raw: str) -> bool:
    if not raw.strip():
        return False
    if parse_sensors_label_records(raw):
        return True
    if build_sensors_plain_records(raw):
        return True
    return bool(parse_cpu_cores_from_sensors_plain(raw))


def _sensors_stderr_is_critical(stderr_text: str, stdout_text: str) -> bool:
    stderr_clean = (stderr_text or "").strip()
    if not stderr_clean:
        return False
    if "Can't read" in stderr_text:
        return True
    if "ERROR:" in stderr_text:
        return True
    return not (stdout_text or "").strip()


def _is_chip_section_header(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    if line != stripped:
        return False
    if stripped == "Adapter" or stripped.lower().startswith("adapter:"):
        return False
    if _TEMP_LINE_RE.match(stripped) or _CORE_LINE_RE.match(stripped):
        return False
    if _SENSOR_FIELD_LINE_RE.match(stripped):
        return False
    if re.search(r":\s+", stripped):
        return False
    return True


def compute_w83795_sensors_hint(cfg: AppConfig, w83795_hwmon: Path | None) -> str:
    if cfg.sensors_w83795_block_hint:
        return cfg.sensors_w83795_block_hint

    if w83795_hwmon and w83795_hwmon.exists():
        dev_name = w83795_hwmon / "device" / "name"
        if dev_name.exists():
            try:
                hint = dev_name.read_text(encoding="utf-8", errors="ignore").strip()
                if hint:
                    return hint
            except OSError:
                pass

        try:
            devpath = (w83795_hwmon / "device").resolve()
            match = re.search(r"/i2c-([0-9]+)/([0-9]+)-00([0-9a-fA-F]{2})", str(devpath))
            if match:
                bus = match.group(1)
                addr = match.group(3).lower().lstrip("0") or "0"
                return f"i2c-{bus}-{addr}"
        except OSError:
            pass

    return "w83795"


def extract_sensors_block(raw: str, hint: str) -> str:
    lines = raw.splitlines()
    lower_hint = hint.lower()
    start = -1
    for idx, line in enumerate(lines):
        if lower_hint in line.lower():
            start = idx
            break

    if start < 0:
        return raw

    out: list[str] = []
    for idx in range(start, len(lines)):
        line = lines[idx]
        if idx > start and not line.strip():
            break
        out.append(line)
    return "\n".join(out)


def _normalize_value_with_unit(raw_value: str) -> str:
    text = (raw_value or "").strip()
    if not text:
        return "n/a"

    match = _VALUE_UNIT_RE.search(text)
    if not match:
        first = text.split()[0] if text.split() else text
        return first or "n/a"

    num = match.group(1).replace("+", "")
    unit = match.group(2).replace(" ", "").upper()
    if unit in ("C", "°C"):
        return f"{num}°C"
    if unit == "RPM":
        return f"{num}rpm"
    if unit == "MV":
        try:
            return f"{float(num) / 1000.0:.2f}V"
        except ValueError:
            return f"{num}mV"
    if unit in ("V", "A", "W", "%"):
        return f"{num}{unit}"
    return f"{num}{unit}"


def _role_and_name_for_field(section: str, field: str) -> tuple[str, str]:
    sec_l = section.lower()
    fld_l = field.lower()

    if "w83795" in sec_l and fld_l == "temp1":
        return "CHIPSET", "PCH"
    if "w83795" in sec_l and fld_l == "temp5":
        return "SYS", "SYS"
    if "w83795" in sec_l and fld_l in ("temp7", "temp8"):
        return "PECI_HINT", "PECI"
    if fld_l.startswith("core "):
        return "CPU_CORE", field
    if fld_l.startswith("temp"):
        return "UNKNOWN", field
    if fld_l.startswith("fan"):
        return "FAN", field
    if fld_l.startswith("pwm"):
        return "PWM", field
    if fld_l.startswith("intrusion"):
        return "INTRUSION", field
    if fld_l == "beep_enable":
        return "BEEP", field
    if fld_l.startswith("in") or fld_l in ("vcore", "avcc", "3vsb", "vbat", "+3.3v"):
        return "VOLTAGE", field
    return "UNKNOWN", field


def parse_sensors_label_records(raw: str) -> list[SensorsLabelRecord]:
    section = ""
    adapter = ""
    records: list[SensorsLabelRecord] = []

    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            section = ""
            adapter = ""
            continue

        if _is_chip_section_header(line):
            section = stripped
            adapter = ""
            continue

        if stripped.lower().startswith("adapter:"):
            adapter = stripped.split(":", 1)[1].strip()
            continue

        if not section:
            continue

        match = _GENERIC_LINE_RE.match(line)
        if not match:
            continue
        field = match.group(1).strip()
        raw_value = match.group(2).strip()

        value = _normalize_value_with_unit(raw_value)
        role, default_name_de = _role_and_name_for_field(section, field)
        canonical_key = f"SENSORS:{section}|{adapter}|{field}"

        records.append(
            SensorsLabelRecord(
                section=section,
                adapter=adapter,
                field=field,
                value=value,
                canonical_key=canonical_key,
                role=role,
                default_name_de=default_name_de,
            )
        )

    return records


def build_sensors_plain_records(raw: str) -> list[SensorsTempRecord]:
    records: list[SensorsTempRecord] = []
    chip = ""
    adapter = ""

    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            chip = ""
            adapter = ""
            continue

        if _is_chip_section_header(line):
            chip = stripped
            adapter = ""
            continue

        if stripped.lower().startswith("adapter:"):
            adapter = stripped.split(":", 1)[1].strip()
            continue

        m = _TEMP_LINE_RE.match(line)
        if not m:
            continue
        if not chip:
            continue

        temp_no = m.group(1)
        value = m.group(2).replace("+", "")
        records.append(
            SensorsTempRecord(
                chip=chip,
                adapter=adapter,
                temp_no=temp_no,
                value=value,
            )
        )

    return records


def parse_temp_from_sensors_plain(raw: str, want: int, hint: str) -> str:
    records = build_sensors_plain_records(raw)
    want_key = str(want)
    lower_hint = (hint or "").lower()

    for rec in records:
        if rec.temp_no != want_key:
            continue
        if not lower_hint:
            return rec.value
        if lower_hint in rec.chip.lower() or lower_hint in rec.adapter.lower():
            return rec.value

    for rec in records:
        if rec.temp_no == want_key:
            return rec.value
    return ""


def build_sensors_plain_temp_map(raw: str) -> list[tuple[str, str, str]]:
    return [(rec.chip, rec.temp_no, rec.value) for rec in build_sensors_plain_records(raw)]


def _normalize_chip_identity(name: str) -> str:
    text = (name or "").strip().lower()
    if not text or text in {"unknown", "n/a"}:
        return ""
    text = _MDIO_SUFFIX_RE.sub("", text)
    r8169_match = _R8169_ID_RE.search(text)
    if r8169_match:
        return f"r8169_{r8169_match.group(1)}_{r8169_match.group(2)}"
    return _SENSORS_CHIP_SUFFIX_RE.sub("", text)


def normalize_chip_identity(name: str) -> str:
    return _normalize_chip_identity(name)


def _is_w83795_identity(name: str) -> bool:
    return bool(_W83795_RE.search(name or ""))


def _unique_chips(temp_map: list[tuple[str, str, str]]) -> list[str]:
    chips: list[str] = []
    seen: set[str] = set()
    for chip, _, _ in temp_map:
        if chip in seen:
            continue
        seen.add(chip)
        chips.append(chip)
    return chips


def chip_match_candidate_identities(temp_map: list[tuple[str, str, str]]) -> list[str]:
    candidates: list[str] = []
    seen: set[str] = set()
    for chip in _unique_chips(temp_map):
        identity = _normalize_chip_identity(chip)
        if not identity or identity in seen:
            continue
        seen.add(identity)
        candidates.append(identity)
    return candidates


def _hwmon_path_identities(hwpath: Path) -> set[str]:
    identities: set[str] = set()
    for candidate_path in (hwpath, hwpath / "device"):
        try:
            parts = candidate_path.resolve().parts
        except OSError:
            parts = candidate_path.parts
        for part in parts:
            identity = _normalize_chip_identity(part)
            if identity.startswith("r8169_"):
                identities.add(identity)
    return identities


def parse_cpu_cores_from_sensors_plain(raw: str) -> list[tuple[str, str, int]]:
    chip = ""
    out: list[tuple[str, str, int]] = []
    for line in raw.splitlines():
        line = line.rstrip("\n")
        if re.match(r"^coretemp-isa-[0-9]+", line):
            chip = line.strip()
            continue

        m = _CORE_LINE_RE.match(line)
        if chip and m:
            core_label = m.group(1).strip()
            temp = parse_int_round(m.group(2))
            out.append((chip, core_label, temp))
    return out


def detect_bad_sensor_temps(raw: str) -> list[str]:
    bad: list[str] = []
    for line in raw.splitlines():
        if not re.match(r"^[ \t]*temp[0-9]+:", line):
            continue
        m = _TEMP_NUM_RE.search(line)
        if not m:
            continue
        try:
            num = float(m.group(0))
        except ValueError:
            continue
        if num < -10 or num > 120:
            bad.append(line)
    return bad


def pick_chip_for_hwmon(
    temp_map: list[tuple[str, str, str]],
    hwpath: Path,
    hwname: str,
    sensors_hint: str,
) -> str:
    chips = _unique_chips(temp_map)
    identities = {_normalize_chip_identity(hwname)}
    raw_names = [hwname]
    identities.update(_hwmon_path_identities(hwpath))

    dev_name = hwpath / "device" / "name"
    if dev_name.exists():
        try:
            pfx = dev_name.read_text(encoding="utf-8", errors="ignore").strip()
            if pfx:
                raw_names.append(pfx)
                identities.add(_normalize_chip_identity(pfx))
        except OSError:
            pass

    identities.discard("")
    for chip in chips:
        if _normalize_chip_identity(chip) in identities:
            return chip

    is_w83795_hwmon = any(_is_w83795_identity(name) for name in raw_names)
    try:
        devpath = (hwpath / "device").resolve()
        match = re.search(r"/i2c-([0-9]+)/([0-9]+)-00([0-9a-fA-F]{2})", str(devpath))
        if is_w83795_hwmon and match:
            bus = match.group(1)
            addr = match.group(3).lower().lstrip("0") or "0"
            hint = f"i2c-{bus}-{addr}"
            for chip in chips:
                if hint in chip:
                    return chip
    except OSError:
        pass

    if is_w83795_hwmon and sensors_hint:
        low = sensors_hint.lower()
        for chip in chips:
            if low in chip.lower() and _is_w83795_identity(chip):
                return chip

    return ""
