from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .cache import CacheManager
from .config import AppConfig
from .ipmi import (
    parse_dimm_max_from_ipmi_cache,
    parse_dimms_list_from_ipmi_cache,
    parse_system_temp_from_ipmi_cache,
)
from .logging_de import LoggerDE
from .utils import fmt_secs, now_epoch


@dataclass(slots=True)
class DimmResult:
    dimm_max_c: int = -1
    ram_max: int = -1
    dimm_list: list[tuple[str, str]] | None = None
    ipmi_sys_temp: int = -1


def process_dimm_data(
    logger: LoggerDE,
    cfg: AppConfig,
    cache: CacheManager,
    ipmi_dimms_refreshed: int,
) -> DimmResult:
    result = DimmResult(dimm_list=[])

    if logger.log_level_is_debug():
        age = cache.age("ipmi_dimms")
        ok = cache.read_ok("ipmi_dimms")
        logger.log_dbg(
            f"IPMI DIMM Cache: ok={ok}, age={fmt_secs(age)}, ttl={cfg.ipmi_dimm_ttl}s, "
            f"refreshed={ipmi_dimms_refreshed}"
        )

    raw = cache.read_data("ipmi_dimms")
    if cache.read_ok("ipmi_dimms") == 1:
        result.dimm_max_c = parse_dimm_max_from_ipmi_cache(raw)
        if result.dimm_max_c >= 0:
            result.ram_max = result.dimm_max_c

    logger.log_dbg(f"DIMM_MAX={result.dimm_max_c}°C => RAM_MAX={result.ram_max}")

    if logger.log_level_is_debug():
        dimm_list = parse_dimms_list_from_ipmi_cache(raw)
        result.dimm_list = dimm_list
        logger.log_dbg(f"IPMI DIMM Werte gefunden: {len(dimm_list)}")

        if ipmi_dimms_refreshed == 1 or cfg.debug_dimm_always == 1:
            if not dimm_list:
                logger.log_dbg("IPMI DIMM Einzelwerte: keine Werte (Parser liefert leer).")
            else:
                logger.log_info("IPMI DIMM Einzelwerte:")
                for name, val in dimm_list:
                    if val == "NA":
                        logger.log_info(f"{name}: No Reading")
                    else:
                        logger.log_info(f"{name}: {val}°C")

        result.ipmi_sys_temp = parse_system_temp_from_ipmi_cache(raw)
        if result.ipmi_sys_temp >= 0:
            logger.log_info(f"IPMI System Temp (SDR): {result.ipmi_sys_temp}°C")
        else:
            logger.log_dbg("IPMI System Temp (SDR): n/a")

    if result.dimm_list is None:
        result.dimm_list = parse_dimms_list_from_ipmi_cache(raw)

    return result


def _sanitize_key(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "_", name)


def _load_dimm_state(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    try:
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return {}
    kv: dict[str, str] = {}
    for line in lines:
        if "=" in line:
            k, v = line.split("=", 1)
            kv[k.strip()] = v.strip()
    return kv


def dimm_health_check(logger: LoggerDE, cfg: AppConfig, dimm_list: list[tuple[str, str]]) -> None:
    total = 0
    ok = 0
    na = 0
    max_seen = -1

    now_ts = now_epoch()
    prev = _load_dimm_state(cfg.dimm_state_file)
    prev_ts = int(prev.get("prev_ts", "0") or "0")
    age_s = now_ts - prev_ts

    for name, val in dimm_list:
        if not name:
            continue
        total += 1
        if val.isdigit():
            ok += 1
            v = int(val)
            if v > max_seen:
                max_seen = v
        else:
            na += 1

    logger.log_info(
        f"DIMM Health: total={total}, ok={ok}, na={na}, max={max_seen}°C, state_age={age_s}s"
    )

    if ok < cfg.dimm_alert_min_ok:
        logger.log_warn(
            f"DIMM-Sensoren wirken ausgefallen: ok={ok} < min_ok={cfg.dimm_alert_min_ok} "
            f"(NA={na}, total={total})"
        )

    if max_seen >= cfg.dimm_alert_crit:
        logger.log_warn(f"DIMM-Temp KRITISCH: max={max_seen}°C (>={cfg.dimm_alert_crit}°C)")
    elif max_seen >= cfg.dimm_alert_high:
        logger.log_warn(f"DIMM-Temp hoch: max={max_seen}°C (>={cfg.dimm_alert_high}°C)")

    jumped = 0
    for name, val in dimm_list:
        if not val.isdigit():
            continue
        key = _sanitize_key(name)
        prev_v = prev.get(f"DIMM_{key}", "")
        if prev_v.isdigit():
            delta = abs(int(val) - int(prev_v))
            if delta >= cfg.dimm_alert_jump:
                logger.log_warn(
                    f"DIMM Sprung: {name} {prev_v}°C auf {val}°C "
                    f"(Delta={delta}°C, >={cfg.dimm_alert_jump}°C)"
                )
                jumped = 1

    if jumped == 1:
        logger.log_dbg("DIMM Health: jump-detection hat Spruenge gefunden.")

    tmp = Path(str(cfg.dimm_state_file) + ".tmp")
    lines = [f"prev_ts={now_ts}"]
    for name, val in dimm_list:
        if val.isdigit():
            lines.append(f"DIMM_{_sanitize_key(name)}={val}")

    try:
        tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        try:
            tmp.replace(cfg.dimm_state_file)
        except OSError:
            logger.log_warn(
                f"DIMM State konnte nicht final gespeichert werden: {cfg.dimm_state_file}"
            )
    except OSError:
        logger.log_warn(f"DIMM State tmp konnte nicht geschrieben werden: {tmp}")
