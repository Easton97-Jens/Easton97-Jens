from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from .config import AppConfig
from .logging_de import LoggerDE
from .utils import CommandRunnerLike, is_plausible_temp_c, parse_int_round

if TYPE_CHECKING:
    from .sensor_debug import SensorDebugLogger

_TEMP_BEFORE_C_RE = re.compile(r"(-?[0-9]+(?:\.[0-9]+)?)\s*°C")


@dataclass(slots=True)
class OctoReadResult:
    octo1_c: str = ""
    octo2_c: str = ""
    octo1_ci: int = -1
    octo2_ci: int = -1
    octo_ok: int = 0


@dataclass(slots=True)
class ApplyResult:
    ok: bool
    first_rc: int
    failed_commands: list[str]
    executed_commands: int
    recovered: bool = False
    recovery_failed_commands: list[str] = field(default_factory=list)


def _extract_temp_from_line(line: str) -> str:
    last = ""
    for match in _TEMP_BEFORE_C_RE.finditer(line):
        last = match.group(1)
    return last


def read_octo_sensors_1_2_c(
    runner: CommandRunnerLike,
    cfg: AppConfig,
    logger: LoggerDE | None = None,
    sensor_debug: "SensorDebugLogger | None" = None,
) -> OctoReadResult:
    result = OctoReadResult()
    started = time.monotonic()
    res = runner.run(["liquidctl", "status"], timeout_secs=cfg.sensors_timeout_secs)
    duration = time.monotonic() - started
    if sensor_debug is not None:
        sensor_debug.record_refresh_raw(
            source="liquidctl",
            cmd=["liquidctl", "status"],
            result=res,
            duration_sec=duration,
        )
    if logger is not None:
        logger.log_raw_block(
            cmd="liquidctl status",
            source="REFRESH",
            key="liquidctl_status",
            age=0,
            ttl=0,
            body=res.out or "",
            max_lines=cfg.raw_max_lines,
            max_chars=cfg.raw_max_chars,
        )
    if res.rc != 0:
        if logger is not None:
            logger.log_err(f"liquidctl status fehlgeschlagen (rc={res.rc}).")
        return result

    line1 = ""
    line2 = ""
    for line in (res.out or "").splitlines():
        if not line1 and cfg.octo_sensor1_label.lower() in line.lower():
            line1 = line
        if not line2 and cfg.octo_sensor2_label.lower() in line.lower():
            line2 = line

    t1 = _extract_temp_from_line(line1) if line1 else ""
    t2 = _extract_temp_from_line(line2) if line2 else ""

    if t1 and is_plausible_temp_c(t1):
        result.octo1_c = t1
        result.octo1_ci = parse_int_round(t1)
    if t2 and is_plausible_temp_c(t2):
        result.octo2_c = t2
        result.octo2_ci = parse_int_round(t2)

    if result.octo1_c or result.octo2_c:
        result.octo_ok = 1
    elif logger is not None:
        logger.log_err(
            "OCTO parsing fehlgeschlagen: Sensor 1/2 nicht extrahierbar. "
            f"line1='{line1 or 'n/a'}' line2='{line2 or 'n/a'}'"
        )
    return result


def _run_cmd(
    logger: LoggerDE, runner: CommandRunnerLike, cmd: list[str], timeout_secs: int = 5
) -> int:
    text_cmd = " ".join(cmd)
    res = runner.run(cmd, timeout_secs=timeout_secs)
    if res.rc != 0:
        logger.log_warn(f"Kommando fehlgeschlagen (rc={res.rc}): {text_cmd} | {res.out.strip()}")
        return res.rc

    logger.log_dbg(f"Kommando OK: {text_cmd}")
    return 0


def apply_outputs(
    logger: LoggerDE,
    runner: CommandRunnerLike,
    dryrun: int,
    front: int,
    sock: int,
    chipset: int,
    rear: int,
    timeout_secs: int = 5,
) -> ApplyResult:
    commands: list[list[str]] = []
    for i in (1, 2, 3):
        commands.append(["liquidctl", "set", f"fan{i}", "speed", str(front)])
    for i in (7, 8):
        commands.append(["liquidctl", "set", f"fan{i}", "speed", str(sock)])
    commands.append(["liquidctl", "set", "fan4", "speed", str(chipset)])
    for i in (5, 6):
        commands.append(["liquidctl", "set", f"fan{i}", "speed", str(rear)])

    if dryrun == 1:
        logger.log_info("APPLY mode=DRYRUN writes_blocked=1")
        for cmd in commands:
            logger.log_dbg(f"DRYRUN: wuerde ausfuehren: {' '.join(cmd)}")
        logger.log_info("DRYRUN: keine Lüfterwerte gesendet (nur geplante Befehle).")
        return ApplyResult(ok=True, first_rc=0, failed_commands=[], executed_commands=len(commands))

    rc = 0
    failed_commands: list[str] = []
    logger.log_info("APPLY mode=LIVE writes_blocked=0")
    for cmd in commands:
        r = _run_cmd(logger, runner, cmd, timeout_secs=timeout_secs)
        if r != 0:
            if rc == 0:
                rc = r
            failed_commands.append(" ".join(cmd))

    if failed_commands:
        logger.log_err(
            "APPLY_FAIL "
            f"failed={len(failed_commands)}/{len(commands)} first_rc={rc} "
            f"cmds={';'.join(failed_commands)}"
        )
        recovery_failed: list[str] = []
        recovery_commands: list[list[str]] = [
            ["liquidctl", "set", f"fan{i}", "speed", "100"] for i in (1, 2, 3, 4, 5, 6, 7, 8)
        ]
        logger.log_warn("APPLY_RECOVERY fallback=FULL_SPEED action=START")
        for cmd in recovery_commands:
            rr = _run_cmd(logger, runner, cmd, timeout_secs=timeout_secs)
            if rr != 0:
                recovery_failed.append(" ".join(cmd))

        recovered = len(recovery_failed) == 0
        if recovered:
            logger.log_warn("APPLY_RECOVERY fallback=FULL_SPEED status=OK")
        else:
            logger.log_err(
                "APPLY_RECOVERY fallback=FULL_SPEED status=FAIL "
                f"failed={len(recovery_failed)}/{len(recovery_commands)} "
                f"cmds={';'.join(recovery_failed)}"
            )
        return ApplyResult(
            ok=False,
            first_rc=rc,
            failed_commands=failed_commands,
            executed_commands=len(commands),
            recovered=recovered,
            recovery_failed_commands=recovery_failed,
        )

    logger.log_ok(
        "APPLY OK "
        f"Front={front}% Sock={sock}% Chipset={chipset}% Rear={rear}% commands={len(commands)}"
    )
    return ApplyResult(ok=True, first_rc=0, failed_commands=[], executed_commands=len(commands))
