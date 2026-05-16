from __future__ import annotations

from dataclasses import dataclass

from .config import AppConfig
from .logging_de import LoggerDE
from .state import MainState
from .utils import is_temp_ok


@dataclass(slots=True)
class ControlInputs:
    now_epoch: int
    sys_ipmi: int
    ram_max: int
    ram_max_shutdown_relevant: int
    octo_s1: int
    octo_s2: int
    cpu_max: int
    chip_src: int
    dio: int
    fakes: list[str]
    test_mode: int


@dataclass(slots=True)
class FanDecision:
    front: int = 0
    sock: int = 0
    chipset: int = 0
    rear: int = 0

    front_src: int = -1
    sock_src: int = -1
    rear_src: int = -1
    chip_src: int = -1
    dio: int = -1
    octo_s1: int = -1
    octo_s2: int = -1
    ram_max: int = -1
    ram_max_shutdown_relevant: int = 0
    sys_ipmi: int = -1

    front_boost_min: int = 0
    rear_boost_min: int = 0
    chip_force_100: int = 0

    front_fault: int = 0
    sock_fault: int = 0
    chip_fault: int = 0
    rear_fault: int = 0
    sensor_fault: int = 0


def _pick_max_valid(values: list[int]) -> int:
    cur = -1
    for val in values:
        if is_temp_ok(val):
            if cur < 0 or val > cur:
                cur = val
    return cur


def _apply_fakes(
    logger: LoggerDE, decision: FanDecision, cfg: AppConfig, inputs: ControlInputs
) -> None:
    if cfg.test != 1 or not cfg.fakes:
        return

    logger.log_warn("TESTMODUS: Fake-Werte werden angewendet:")
    for kv in cfg.fakes:
        key, _, val = kv.partition("=")
        if not key:
            continue
        logger.log_dbg(f"  set {key} = {val}")
        try:
            ival = int(val)
        except ValueError:
            logger.log_warn(f"Unbekannter Fake-Key: {key}")
            continue

        if key == "SYS_IPMI":
            decision.sys_ipmi = ival
        elif key == "RAM_MAX":
            decision.ram_max = ival
        elif key == "OCTO_S1":
            decision.octo_s1 = ival
        elif key == "OCTO_S2":
            decision.octo_s2 = ival
        elif key == "CPU_MAX":
            inputs.cpu_max = ival
            decision.sock_src = ival
        elif key == "CPU0_MAX":
            pass
        elif key == "CPU1_MAX":
            pass
        elif key == "DIO":
            decision.dio = ival
            decision.chip_src = ival
        elif key == "FRONT_SRC":
            decision.front_src = ival
        elif key == "REAR_SRC":
            decision.rear_src = ival
        elif key == "CHIP_SRC":
            decision.chip_src = ival
        elif key == "SOCK_SRC":
            decision.sock_src = ival
        else:
            logger.log_warn(f"Unbekannter Fake-Key: {key}")


def compute_fan_outputs(
    cfg: AppConfig, logger: LoggerDE, state: MainState, inputs: ControlInputs
) -> FanDecision:
    d = FanDecision()
    d.sys_ipmi = inputs.sys_ipmi
    d.ram_max = inputs.ram_max
    d.ram_max_shutdown_relevant = inputs.ram_max_shutdown_relevant
    d.octo_s1 = inputs.octo_s1
    d.octo_s2 = inputs.octo_s2
    d.sock_src = inputs.cpu_max
    d.chip_src = inputs.chip_src
    d.dio = inputs.dio

    # 7) Boost-Logik
    boost_src = d.chip_src
    if is_temp_ok(boost_src):
        if boost_src >= cfg.boost3:
            logger.log_warn(
                f"SCHUTZ: Chipsatz {boost_src}C (>={cfg.boost3}) -> Fan4=100%, "
                "Abluft=100%, Front-Boost!"
            )
            d.chip_force_100 = 1
            d.rear_boost_min = 100
            d.front_boost_min = 70
        elif boost_src >= cfg.boost2:
            logger.log_warn(
                f"WARNSTUFE 2: Chipsatz {boost_src}C (>={cfg.boost2}) -> "
                "Abluft + Front werden angehoben."
            )
            d.rear_boost_min = 85
            d.front_boost_min = 55
        elif boost_src >= cfg.boost1:
            logger.log_warn(
                f"WARNSTUFE 1: Chipsatz {boost_src}C (>={cfg.boost1}) -> Abluft wird angehoben."
            )
            d.rear_boost_min = 70

    # 8) Quellen für Regelung
    d.front_src = _pick_max_valid([d.sys_ipmi, d.ram_max, d.octo_s2])
    d.sock_src = inputs.cpu_max
    d.rear_src = _pick_max_valid([d.sys_ipmi, d.ram_max, d.octo_s2])

    # 9) TEST-Fakes
    _apply_fakes(logger, d, cfg, inputs)

    # 10) Kurven
    if not is_temp_ok(d.front_src):
        d.front = cfg.front_min
    else:
        if d.front_src < 50:
            d.front = cfg.front_min
        elif d.front_src < 55:
            d.front = 55
        elif d.front_src < 60:
            d.front = 65
        elif d.front_src < 65:
            d.front = 75
        else:
            d.front = 100
    if d.front_boost_min > d.front:
        d.front = d.front_boost_min
    if d.front < cfg.front_min:
        d.front = cfg.front_min

    if not is_temp_ok(d.sock_src):
        d.sock = cfg.sock_min
    else:
        if d.sock_src < 40:
            d.sock = cfg.sock_min
        elif d.sock_src < 50:
            d.sock = 30
        elif d.sock_src < 60:
            d.sock = 50
        elif d.sock_src < 70:
            d.sock = 70
        else:
            d.sock = 100
    if d.sock < cfg.sock_min:
        d.sock = cfg.sock_min

    if d.chip_force_100 == 1:
        d.chipset = 100
        state.chipset_last = d.chipset
        state.chipset_last_ts = inputs.now_epoch
    else:
        if state.chipset_last <= 0:
            state.chipset_last = cfg.chip_min
            state.chipset_last_ts = inputs.now_epoch

        if not is_temp_ok(d.chip_src):
            d.chipset = cfg.chip_min
        else:
            if d.chip_src < 45:
                target = cfg.chip_min
            elif d.chip_src < 55:
                target = 50
            elif d.chip_src < 65:
                target = 75
            else:
                target = 100

            last = state.chipset_last
            age = inputs.now_epoch - state.chipset_last_ts
            new = last

            if target > last:
                if target == 50:
                    if d.chip_src >= (45 + cfg.chip_hyst):
                        new = 50
                elif target == 75:
                    if d.chip_src >= (55 + cfg.chip_hyst):
                        new = 75
                elif target == 100:
                    if d.chip_src >= (65 + cfg.chip_hyst):
                        new = 100
                else:
                    new = target
            elif target < last:
                if age >= cfg.chip_down_hold:
                    if last == 100:
                        if d.chip_src <= (65 - cfg.chip_hyst):
                            new = target
                    elif last == 75:
                        if d.chip_src <= (55 - cfg.chip_hyst):
                            new = target
                    elif last == 50:
                        if d.chip_src <= (45 - cfg.chip_hyst):
                            new = target
                    else:
                        new = target
                else:
                    new = last

            d.chipset = new
            if d.chipset != state.chipset_last:
                logger.log_info(
                    f"Fan4 stabilisiert: {state.chipset_last}% auf {d.chipset}% "
                    f"(Chip={d.chip_src}C, Ziel={target}%, Hold={cfg.chip_down_hold}s, "
                    f"Alter={age}s)"
                )
                state.chipset_last = d.chipset
                state.chipset_last_ts = inputs.now_epoch
            else:
                if cfg.debug == 1:
                    logger.log_dbg(
                        f"Fan4 haelt: {d.chipset}% (Chip={d.chip_src}C, "
                        f"Ziel={target}%, Alter={age}s)"
                    )

        if d.chipset < cfg.chip_min:
            d.chipset = cfg.chip_min

    if is_temp_ok(d.rear_src):
        if state.rear_on == 0 and d.rear_src >= cfg.rear_on_th:
            state.rear_on = 1
            logger.log_warn(f"Abluft-Hysterese: EIN (Quelle={d.rear_src}C >= {cfg.rear_on_th}C)")
        elif state.rear_on == 1 and d.rear_src <= cfg.rear_off_th:
            state.rear_on = 0
            logger.log_warn(f"Abluft-Hysterese: AUS (Quelle={d.rear_src}C <= {cfg.rear_off_th}C)")

    if state.rear_on == 0:
        d.rear = 0
    else:
        if not is_temp_ok(d.rear_src):
            d.rear = cfg.rear_min
        else:
            if d.rear_src < 60:
                d.rear = 40
            elif d.rear_src < 65:
                d.rear = 50
            elif d.rear_src < 70:
                d.rear = 70
            else:
                d.rear = 100
        if d.rear < cfg.rear_min:
            d.rear = cfg.rear_min

    if d.rear_boost_min > d.rear:
        d.rear = d.rear_boost_min

    return d
