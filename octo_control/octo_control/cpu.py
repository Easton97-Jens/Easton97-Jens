from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .logging_de import LoggerDE
from .sensors import detect_bad_sensor_temps, parse_cpu_cores_from_sensors_plain
from .utils import parse_int_round, to_celsius_from_milli


@dataclass(slots=True)
class CpuResult:
    cpu0_max: int = -1
    cpu1_max: int = -1
    cpu_max: int = -1
    used_fallback: int = 0


def read_coretemp_hwmon_maxima_sysfs(allow_sysfs: bool = True) -> list[tuple[str, int]]:
    out: list[tuple[str, int]] = []
    if not allow_sysfs:
        return out

    for hw in sorted(Path("/sys/class/hwmon").glob("hwmon*")):
        namef = hw / "name"
        if not namef.exists():
            continue
        try:
            name = namef.read_text(encoding="utf-8", errors="ignore").strip()
        except OSError:
            continue
        if name != "coretemp":
            continue

        max_temp = -1
        for base in (hw, hw / "device"):
            if not base.is_dir():
                continue
            for f in base.glob("temp*_input"):
                try:
                    raw = f.read_text(encoding="utf-8", errors="ignore").strip()
                except OSError:
                    continue
                if not raw.lstrip("-").isdigit():
                    continue
                c = to_celsius_from_milli(raw)
                ci = parse_int_round(c)
                if -10 <= ci <= 120 and ci > max_temp:
                    max_temp = ci
        if max_temp >= 0:
            out.append((hw.name, max_temp))

    out.sort(key=lambda x: x[1], reverse=True)
    return out


def compute_cpu_values(
    logger: LoggerDE,
    sensors_plain_raw: str,
    beep_error_cb,
    allow_sysfs: bool = True,
) -> CpuResult:
    result = CpuResult()

    sysfs_list: list[tuple[str, int]] = []
    sysfs_list = read_coretemp_hwmon_maxima_sysfs(allow_sysfs=allow_sysfs)
    if sysfs_list:
        result.cpu0_max = sysfs_list[0][1]
        if len(sysfs_list) > 1:
            result.cpu1_max = sysfs_list[1][1]

        vals = [x for x in (result.cpu0_max, result.cpu1_max) if x >= 0]
        if vals:
            result.cpu_max = max(vals)

    if logger.log_level_is_debug():
        list_text = "|".join(f"{k}|{v}" for k, v in sysfs_list) if sysfs_list else "<leer>"
        logger.log_dbg(f"CPU(sysfs coretemp) Liste: {list_text}")
        logger.log_dbg(
            f"CPU(sysfs): CPU0_MAX={result.cpu0_max}°C, "
            f"CPU1_MAX={result.cpu1_max}°C, CPU_MAX={result.cpu_max}°C"
        )

    if result.cpu_max >= 0:
        return result

    result.used_fallback = 1

    if not sensors_plain_raw:
        logger.log_warn("CPU Fallback: sensors(plain) Cache leer -> CPU_MAX bleibt -1")
        return result

    cpu_cores = parse_cpu_cores_from_sensors_plain(sensors_plain_raw)
    cpu0_vals = [t for chip, _, t in cpu_cores if chip == "coretemp-isa-0000"]
    cpu1_vals = [t for chip, _, t in cpu_cores if chip == "coretemp-isa-0001"]
    all_vals = [t for _, _, t in cpu_cores]

    result.cpu0_max = max(cpu0_vals) if cpu0_vals else -1
    result.cpu1_max = max(cpu1_vals) if cpu1_vals else -1
    result.cpu_max = max(all_vals) if all_vals else -1

    if result.cpu_max <= 0:
        logger.log_error("CPU-Temperaturen konnten nicht gelesen werden (coretemp, sensors-cache).")
        beep_error_cb("error")
        result.cpu0_max = -1
        result.cpu1_max = -1
        result.cpu_max = -1

    if logger.log_level_is_debug():
        logger.log_info(
            "CPU-Kern-Temperaturen aus sensors(plain Cache) (getrennt nach Sockel/Device):"
        )
        logger.log_dbg("Sockel 1 (coretemp-isa-0000):")
        for chip, core, temp in cpu_cores:
            if chip == "coretemp-isa-0000":
                logger.log_dbg(f"  {core} = {temp} C")
        if result.cpu0_max >= 0:
            logger.log_info(f"Hoechster Core-Wert Sockel 1 (CPU0_MAX) = {result.cpu0_max} C")
        else:
            logger.log_warn("CPU0_MAX nicht verfuegbar")

        logger.log_dbg("Sockel 2 (coretemp-isa-0001):")
        for chip, core, temp in cpu_cores:
            if chip == "coretemp-isa-0001":
                logger.log_dbg(f"  {core} = {temp} C")
        if result.cpu1_max >= 0:
            logger.log_info(f"Hoechster Core-Wert Sockel 2 (CPU1_MAX) = {result.cpu1_max} C")
        else:
            logger.log_warn("CPU1_MAX nicht verfuegbar")

        if result.cpu_max >= 0:
            logger.log_info(f"Hoechster Core-Wert gesamt (CPU_MAX) = {result.cpu_max} C")
        else:
            logger.log_warn("CPU_MAX nicht verfuegbar")

    bad = detect_bad_sensor_temps(sensors_plain_raw)
    if bad:
        logger.log_warn(
            "sensors(plain Cache): Unplausible Temperaturwerte erkannt "
            "(Sensor evtl. nicht angeschlossen):"
        )
        for line in bad:
            logger.log_dbg(f"  {line}")

    return result
