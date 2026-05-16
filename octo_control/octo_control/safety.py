from __future__ import annotations

import sys

from .config import AppConfig
from .fan_control import FanDecision
from .logging_de import LoggerDE
from .state import MainState
from .utils import is_temp_ok, now_epoch, safe_run


def do_beep(cfg: AppConfig, level: str, logger: LoggerDE | None = None) -> None:
    if cfg.dryrun == 1:
        if logger is not None:
            logger.log_dbg(f"DRYRUN: beep '{level}' unterdrückt")
        return

    if cfg.enable_beep != 1:
        return

    if cfg.beep_mode == "bell":
        print("\a", end="", file=sys.stderr, flush=True)
        return

    if cfg.beep_mode == "beep":
        if level == "warn":
            cmd = ["beep", "-f", "880", "-l", "80"]
        elif level == "crit":
            cmd = ["beep", "-f", "880", "-l", "120", "-n", "-f", "660", "-l", "120"]
        elif level == "error":
            cmd = ["beep", "-f", "440", "-l", "200", "-n", "-f", "440", "-l", "200"]
        else:
            cmd = ["beep", "-f", "880", "-l", "80"]
        beep_res = safe_run(cmd, timeout_secs=2, capture_stderr=False, check=False)
        if beep_res.rc != 0 and logger is not None:
            hint = beep_res.out.strip() or f"rc={beep_res.rc}"
            logger.log_warn(f"Akustischer Alarm fehlgeschlagen (beep nicht verfuegbar?): {hint}")


def _force_notlauf(decision: FanDecision, state: MainState) -> None:
    decision.front = 100
    decision.sock = 100
    decision.chipset = 100
    decision.rear = 100
    state.rear_on = 1


def _blind_flight_missing_sources(decision: FanDecision) -> list[str]:
    missing: list[str] = []
    if not is_temp_ok(decision.sock_src):
        missing.append("CPU_MAX")

    chip_domain_ok = (
        is_temp_ok(decision.chip_src) or is_temp_ok(decision.dio) or is_temp_ok(decision.octo_s1)
    )
    if not chip_domain_ok:
        missing.append("CHIP_DOMAIN")

    sys_domain_ok = (
        is_temp_ok(decision.sys_ipmi)
        or is_temp_ok(decision.ram_max)
        or is_temp_ok(decision.octo_s2)
        or is_temp_ok(decision.front_src)
        or is_temp_ok(decision.rear_src)
    )
    if not sys_domain_ok:
        missing.append("SYS_RAM_DOMAIN")
    return missing


def apply_sensor_fail_boost(
    logger: LoggerDE, state: MainState, decision: FanDecision, group: str, safe: int, reason: str
) -> None:
    if group == "FRONT":
        decision.front = safe
        decision.front_fault = 1
        logger.log_warn(
            f"Sensorfehler FRONT -> setze FRONT={decision.front}% (SAFE_FRONT). Grund: {reason}"
        )
    elif group == "SOCK":
        decision.sock = safe
        decision.sock_fault = 1
        logger.log_warn(
            f"Sensorfehler SOCK -> setze SOCK={decision.sock}% (SAFE_SOCK). Grund: {reason}"
        )
    elif group == "CHIP":
        decision.chipset = safe
        decision.chip_fault = 1
        logger.log_warn(
            f"Sensorfehler CHIP -> setze Fan4(CHIPSET)={decision.chipset}% "
            f"(SAFE_CHIP). Grund: {reason}"
        )
    elif group == "REAR":
        decision.rear = safe
        decision.rear_fault = 1
        state.rear_on = 1
        logger.log_warn(
            f"Sensorfehler REAR -> setze REAR={decision.rear}% (SAFE_REAR) "
            f"und REAR_ON=1. Grund: {reason}"
        )
    else:
        logger.log_warn(f"apply_sensor_fail_boost: unbekannte Gruppe '{group}' (ignoriert).")


def apply_sensor_failures(
    logger: LoggerDE, cfg: AppConfig, state: MainState, decision: FanDecision
) -> None:
    decision.front_fault = 0
    decision.sock_fault = 0
    decision.chip_fault = 0
    decision.rear_fault = 0

    if not is_temp_ok(decision.front_src):
        apply_sensor_fail_boost(
            logger, state, decision, "FRONT", cfg.safe_front, "Front-Quelle unplausibel/na"
        )

    if not is_temp_ok(decision.sock_src):
        apply_sensor_fail_boost(
            logger, state, decision, "SOCK", cfg.safe_sock, "CPU_MAX unplausibel/na"
        )

    dio_ok = 1 if is_temp_ok(decision.dio) else 0
    s1_ok = 1 if is_temp_ok(decision.octo_s1) else 0
    if dio_ok == 0 and s1_ok == 0:
        apply_sensor_fail_boost(
            logger, state, decision, "CHIP", cfg.safe_chip, "Diode und OCTO Sensor1 ungueltig"
        )

    if not is_temp_ok(decision.rear_src):
        apply_sensor_fail_boost(
            logger, state, decision, "REAR", cfg.safe_rear, "Abluft-Quelle unplausibel/na"
        )

    decision.sensor_fault = 0
    if decision.front_fault or decision.sock_fault or decision.chip_fault or decision.rear_fault:
        decision.sensor_fault = 1
        logger.log_warn(
            "Mindestens ein Sensor ist fehlerhaft -> Sicherheitsbetrieb aktiv "
            "(PANIC_MODE/Shutdown nur bei kritischen Zusatzbedingungen)."
        )


def evaluate_critical_and_shutdown(
    logger: LoggerDE, cfg: AppConfig, state: MainState, decision: FanDecision
) -> None:
    now = now_epoch()
    if cfg.sensorfault_reset_after_secs > 0 and state.sensorfault_critical_count > 0:
        last_ts = state.sensorfault_critical_last_ts
        if last_ts > 0 and (now - last_ts) > cfg.sensorfault_reset_after_secs:
            logger.log_warn(
                "SENSORFAULT-ALARM: Countdown wegen Zeitfenster-Reset verworfen "
                f"(age={now - last_ts}s > reset_after={cfg.sensorfault_reset_after_secs}s)."
            )
            state.sensorfault_critical_count = 0
            state.shutdown_armed = 0

    critical_reasons: list[str] = []
    if is_temp_ok(decision.sock_src) and decision.sock_src >= cfg.cpu_over_c:
        critical_reasons.append(f"CPU_MAX {decision.sock_src}C >= {cfg.cpu_over_c}C")
    if is_temp_ok(decision.chip_src) and decision.chip_src >= cfg.chip_over_c:
        critical_reasons.append(f"Chipsatz {decision.chip_src}C >= {cfg.chip_over_c}C")
    if is_temp_ok(decision.front_src) and decision.front_src >= cfg.front_over_c:
        critical_reasons.append(f"Front-Quelle {decision.front_src}C >= {cfg.front_over_c}C")
    ram_shutdown_relevant = getattr(decision, "ram_max_shutdown_relevant", 1) == 1
    if (
        ram_shutdown_relevant
        and is_temp_ok(decision.ram_max)
        and decision.ram_max >= cfg.ram_over_c
    ):
        critical_reasons.append(f"RAM_MAX {decision.ram_max}C >= {cfg.ram_over_c}C")

    missing_sources = _blind_flight_missing_sources(decision)
    blind_flight = len(missing_sources) >= cfg.blindflight_missing_sources_threshold
    if blind_flight and decision.sensor_fault != 1:
        decision.sensor_fault = 1

    if decision.sensor_fault == 1:
        panic_reasons = list(critical_reasons)
        if blind_flight:
            panic_reasons.append(f"BLIND_FLIGHT({','.join(missing_sources)})")
            logger.log_crit(
                f"PANIC_MODE reason=BLIND_FLIGHT sources_missing={','.join(missing_sources)}"
            )
            _force_notlauf(decision, state)
            do_beep(cfg, "error", logger)

        if panic_reasons:
            state.sensorfault_critical_count = min(
                cfg.sensorfault_shutdown_runs,
                state.sensorfault_critical_count + 1,
            )
            state.sensorfault_critical_last_ts = now
            state.shutdown_armed = 1
            logger.log_crit(
                "SENSORFAULT-ALARM: Sensorfault + kritische Bedingungen: "
                f"{'; '.join(panic_reasons)} "
                f"(lauf={state.sensorfault_critical_count}/{cfg.sensorfault_shutdown_runs})"
            )
            do_beep(cfg, "crit", logger)
            _force_notlauf(decision, state)

            remaining = cfg.sensorfault_shutdown_runs - state.sensorfault_critical_count
            if remaining > 0:
                if remaining == 1:
                    logger.log_crit("SENSORFAULT-ALARM: noch 1 Lauf bis automatischer Shutdown.")
                else:
                    logger.log_warn(
                        f"SENSORFAULT-ALARM: noch {remaining} Läufe bis automatischer Shutdown."
                    )
                return

            logger.log_error(
                "SENSORFAULT-ALARM: "
                f"{cfg.sensorfault_shutdown_runs} aufeinanderfolgende Läufe kritisch "
                "-> Shutdown wird ausgelöst."
            )
            do_beep(cfg, "error", logger)
            if cfg.enable_shutdown == 1:
                logger.log_error("Shutdown jetzt (shutdown -h now).")
                if cfg.dryrun == 1:
                    logger.log_warn("DRYRUN: Shutdown würde ausgelöst (unterdrückt)")
                else:
                    shutdown_res = safe_run(
                        [
                            "/sbin/shutdown",
                            "-h",
                            "now",
                            "Notabschaltung: Sensorfault + kritische Temperaturen",
                        ],
                        timeout_secs=15,
                        check=False,
                    )
                    if shutdown_res.rc != 0:
                        logger.log_error(
                            f"Shutdown-Kommando fehlgeschlagen (rc={shutdown_res.rc}): "
                            f"{shutdown_res.out.strip()}"
                        )
            else:
                logger.log_warn("ENABLE_SHUTDOWN=0 -> nur Warnung, kein Shutdown.")
        else:
            if state.over_count > 0:
                state.over_count = max(0, state.over_count - cfg.sensorfault_decay_step)
            if state.panic_count > 0:
                state.panic_count = max(0, state.panic_count - cfg.sensorfault_decay_step)
            if state.sensorfault_critical_count > 0:
                old = state.sensorfault_critical_count
                state.sensorfault_critical_count = max(
                    0,
                    state.sensorfault_critical_count - cfg.sensorfault_decay_step,
                )
                logger.log_warn(
                    "SENSORFAULT-ALARM: Sensorfault ohne harte Kritikalitaetsindikatoren; "
                    f"Counter abgebaut {old}->{state.sensorfault_critical_count}."
                )
            else:
                logger.log_warn(
                    "SENSORFAULT: keine harten Kritikalitaetsindikatoren; "
                    "kein Shutdown-Counter-Anstieg."
                )
            if state.sensorfault_critical_count == 0:
                state.shutdown_armed = 0
        return

    if state.sensorfault_critical_count > 0:
        old = state.sensorfault_critical_count
        state.sensorfault_critical_count = max(0, old - cfg.sensorfault_decay_step)
        logger.log_info(
            f"SENSORFAULT-ALARM entspannt: Counter {old}->{state.sensorfault_critical_count}."
        )
        if state.sensorfault_critical_count == 0:
            state.shutdown_armed = 0

    if critical_reasons:
        state.over_count += 1
        logger.log_crit(
            f"Temperatur kritisch: {critical_reasons[-1]} "
            f"(Zaehler: {state.over_count}/{cfg.over_limit_count})"
        )
        do_beep(cfg, "crit", logger)
    else:
        if state.over_count > 0:
            logger.log_info("Temperaturen wieder OK -> Kritisch-Zaehler wird zurueckgesetzt.")
        state.over_count = 0
        state.panic_count = 0

    if state.over_count >= cfg.over_limit_count:
        state.panic_count += 1
        logger.log_crit(
            f"NOTLAUF aktiv: alle Luefter auf 100% (Notlauf-Zaehler: {state.panic_count})"
        )
        do_beep(cfg, "crit", logger)

        decision.front = 100
        decision.sock = 100
        decision.chipset = 100
        decision.rear = 100
        state.rear_on = 1

        if state.panic_count >= (cfg.shutdown_after_extra + 1):
            logger.log_error(
                "TEMPERATUR bleibt kritisch trotz Notlauf -> Abschaltung wird ausgeloest!"
            )
            do_beep(cfg, "error", logger)
            if cfg.enable_shutdown == 1:
                logger.log_error("Shutdown jetzt (shutdown -h now).")
                if cfg.dryrun == 1:
                    logger.log_warn("DRYRUN: Shutdown würde ausgelöst (unterdrückt)")
                else:
                    shutdown_res = safe_run(
                        [
                            "/sbin/shutdown",
                            "-h",
                            "now",
                            "Notabschaltung: Temperaturen zu hoch (OCTO-Control)",
                        ],
                        timeout_secs=15,
                        check=False,
                    )
                    if shutdown_res.rc != 0:
                        logger.log_error(
                            f"Shutdown-Kommando fehlgeschlagen (rc={shutdown_res.rc}): "
                            f"{shutdown_res.out.strip()}"
                        )
            else:
                logger.log_warn("ENABLE_SHUTDOWN=0 -> nur Warnung, kein Shutdown.")
