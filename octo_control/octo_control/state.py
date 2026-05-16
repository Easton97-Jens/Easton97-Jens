from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .logging_de import LoggerDE
from .utils import fmt_secs, now_epoch, parse_iso_to_epoch


@dataclass(slots=True)
class MainState:
    sys_ipmi: int = -1
    ram_max: int = -1
    rear_on: int = 0
    over_count: int = 0
    panic_count: int = 0
    chipset_last: int = 0
    chipset_last_ts: int = 0
    front_last: int = -1
    sock_last: int = -1
    rear_last: int = -1
    outputs_last_ts: int = 0
    last_apply_ok: int = -1
    last_apply_rc: int = 0
    last_apply_recovered: int = 0
    sensorfault_critical_count: int = 0
    sensorfault_critical_last_ts: int = 0
    shutdown_armed: int = 0


def load_state(path: Path, stale_secs: int, logger: LoggerDE) -> MainState:
    state = MainState()
    if not path.exists():
        return state

    content: list[str]
    try:
        content = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return state

    kv: dict[str, str] = {}
    for line in content:
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        kv[key.strip()] = val.strip()

    def _ival(name: str, default: int) -> int:
        try:
            return int(kv.get(name, str(default)))
        except ValueError:
            return default

    # TTL-unabhaengige Safety-Felder immer laden (auch bei stale State-Datei),
    # damit der Sensorfault-Countdown bei Scheduler-Jitter/Neustarts erhalten bleibt.
    state.sensorfault_critical_count = _ival("SENSORFAULT_CRITICAL_COUNT", 0)
    state.sensorfault_critical_last_ts = _ival("SENSORFAULT_CRITICAL_LAST_TS", 0)
    state.shutdown_armed = _ival("SHUTDOWN_ARMED", 0)

    ts_line = kv.get("TS", "")
    if not ts_line:
        return state

    ts_epoch = parse_iso_to_epoch(ts_line)
    now = now_epoch()
    age = now - ts_epoch
    if ts_epoch <= 0 or age > stale_secs:
        logger.log_warn(
            f"State ist stale/ungueltig (Alter={fmt_secs(age)} > {stale_secs}s) "
            f"-> ignoriere volatile Felder aus {path}"
        )
        return state

    state.sys_ipmi = _ival("SYS_IPMI", -1)
    state.ram_max = _ival("RAM_MAX", -1)
    state.rear_on = _ival("REAR_ON", 0)
    state.over_count = _ival("OVER_COUNT", 0)
    state.panic_count = _ival("PANIC_COUNT", 0)
    state.chipset_last = _ival("CHIPSET_LAST", 0)
    state.chipset_last_ts = _ival("CHIPSET_LAST_TS", 0)
    state.front_last = _ival("FRONT_LAST", -1)
    state.sock_last = _ival("SOCK_LAST", -1)
    state.rear_last = _ival("REAR_LAST", -1)
    state.outputs_last_ts = _ival("OUTPUTS_LAST_TS", 0)
    state.last_apply_ok = _ival("LAST_APPLY_OK", -1)
    state.last_apply_rc = _ival("LAST_APPLY_RC", 0)
    state.last_apply_recovered = _ival("LAST_APPLY_RECOVERED", 0)

    logger.log_dbg(
        f"State geladen: REAR_ON={state.rear_on}, OVER_COUNT={state.over_count}, "
        f"PANIC_COUNT={state.panic_count}, CHIPSET_LAST={state.chipset_last}, "
        f"CHIPSET_LAST_TS={state.chipset_last_ts}, "
        f"SENSORFAULT_CRITICAL_COUNT={state.sensorfault_critical_count}, "
        f"LAST_APPLY_RECOVERED={state.last_apply_recovered}"
    )
    return state


def save_state(path: Path, state: MainState, sys_ipmi: int, ram_max: int) -> None:
    ts = datetime.now().astimezone().isoformat(timespec="seconds")
    lines = [
        f"TS={ts}",
        f"SYS_IPMI={sys_ipmi}",
        f"RAM_MAX={ram_max}",
        f"REAR_ON={state.rear_on}",
        f"OVER_COUNT={state.over_count}",
        f"PANIC_COUNT={state.panic_count}",
        f"CHIPSET_LAST={state.chipset_last}",
        f"CHIPSET_LAST_TS={state.chipset_last_ts}",
        f"FRONT_LAST={state.front_last}",
        f"SOCK_LAST={state.sock_last}",
        f"REAR_LAST={state.rear_last}",
        f"OUTPUTS_LAST_TS={state.outputs_last_ts}",
        f"LAST_APPLY_OK={state.last_apply_ok}",
        f"LAST_APPLY_RC={state.last_apply_rc}",
        f"LAST_APPLY_RECOVERED={state.last_apply_recovered}",
        f"SENSORFAULT_CRITICAL_COUNT={state.sensorfault_critical_count}",
        f"SENSORFAULT_CRITICAL_LAST_TS={state.sensorfault_critical_last_ts}",
        f"SHUTDOWN_ARMED={state.shutdown_armed}",
    ]
    tmp = path.with_suffix(path.suffix + ".tmp")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    tmp.replace(path)


def read_state_value(path: Path) -> str:
    if not path.exists():
        return ""
    try:
        return path.read_text(encoding="utf-8", errors="ignore").strip()
    except OSError:
        return ""


def write_state_value(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(path) + ".tmp")
    try:
        tmp.write_text(value, encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass
