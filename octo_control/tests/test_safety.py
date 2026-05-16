from __future__ import annotations

import unittest
from unittest.mock import patch

from octo_control.config import AppConfig
from octo_control.fan_control import FanDecision
from octo_control.logging_de import LoggerDE
from octo_control.safety import evaluate_critical_and_shutdown
from octo_control.state import MainState
from octo_control.utils import CommandResult


def _logger() -> LoggerDE:
    return LoggerDE(
        debug=1,
        log_level="DEBUG",
        log_file="",
        log_color_mode="never",
        log_color_file=0,
        icons_enabled=0,
        log_max_width=120,
        force_color=0,
    )


class SafetyDegradedModeTest(unittest.TestCase):
    def test_sensor_fault_critical_triggers_shutdown_counter_after_three_runs(self) -> None:
        cfg = AppConfig(
            enable_beep=0,
            enable_shutdown=0,
            dryrun=1,
            sensorfault_shutdown_runs=3,
            sensorfault_decay_step=1,
        )
        state = MainState(sensorfault_critical_count=0)

        for _ in range(3):
            decision = FanDecision(
                front=40,
                sock=30,
                chipset=35,
                rear=0,
                sensor_fault=1,
                sock_src=90,  # CPU hard indicator
                chip_src=-1,
                front_src=-1,
                ram_max=-1,
            )
            evaluate_critical_and_shutdown(_logger(), cfg, state, decision)
            self.assertEqual(decision.front, 100)
            self.assertEqual(decision.sock, 100)
            self.assertEqual(decision.chipset, 100)
            self.assertEqual(decision.rear, 100)

        self.assertEqual(state.sensorfault_critical_count, 3)
        self.assertEqual(state.shutdown_armed, 1)

    def test_sensor_fault_without_hard_indicators_decays_sensorfault_counter(self) -> None:
        cfg = AppConfig(enable_beep=0, enable_shutdown=0, dryrun=1, sensorfault_decay_step=1)
        state = MainState(sensorfault_critical_count=2, shutdown_armed=1)
        decision = FanDecision(
            front=40,
            sock=30,
            chipset=35,
            rear=0,
            sensor_fault=1,
            sock_src=-1,
            chip_src=-1,
            front_src=40,
            rear_src=40,
            sys_ipmi=40,
            ram_max=40,
        )

        evaluate_critical_and_shutdown(_logger(), cfg, state, decision)

        self.assertEqual(state.sensorfault_critical_count, 1)
        self.assertEqual(state.shutdown_armed, 1)

    def test_ipmi_ram_max_is_not_shutdown_relevant_when_marked_noncritical(self) -> None:
        cfg = AppConfig(enable_beep=0, enable_shutdown=0, dryrun=1, sensorfault_decay_step=1)
        state = MainState(sensorfault_critical_count=0, shutdown_armed=0)
        decision = FanDecision(
            front=40,
            sock=30,
            chipset=35,
            rear=40,
            sensor_fault=1,
            sock_src=40,
            chip_src=40,
            front_src=40,
            rear_src=40,
            sys_ipmi=40,
            ram_max=99,
            ram_max_shutdown_relevant=0,
        )

        evaluate_critical_and_shutdown(_logger(), cfg, state, decision)

        self.assertEqual(state.sensorfault_critical_count, 0)
        self.assertEqual(state.shutdown_armed, 0)

    def test_sensorfault_counter_decays_when_sensorfault_clears(self) -> None:
        cfg = AppConfig(enable_beep=0, enable_shutdown=0, dryrun=1, sensorfault_decay_step=1)
        state = MainState(sensorfault_critical_count=1, shutdown_armed=1)
        decision = FanDecision(
            front=40,
            sock=30,
            chipset=35,
            rear=0,
            sensor_fault=0,
            sock_src=40,
            chip_src=40,
            front_src=40,
            ram_max=40,
        )

        evaluate_critical_and_shutdown(_logger(), cfg, state, decision)
        self.assertEqual(state.sensorfault_critical_count, 0)
        self.assertEqual(state.shutdown_armed, 0)

    def test_shutdown_command_is_triggered_only_on_third_critical_sensorfault_run(self) -> None:
        cfg = AppConfig(
            enable_beep=1,
            beep_mode="beep",
            enable_shutdown=1,
            dryrun=0,
            sensorfault_shutdown_runs=3,
            sensorfault_decay_step=1,
        )
        state = MainState()
        logger = _logger()
        observed_cmds: list[list[str]] = []

        def _fake_safe_run(cmd, **kwargs):  # noqa: ANN001, ANN202
            del kwargs
            observed_cmds.append(list(cmd))
            return CommandResult(rc=0, out="")

        with patch("octo_control.safety.safe_run", side_effect=_fake_safe_run):
            for run_idx in range(1, 4):
                decision = FanDecision(
                    front=45,
                    sock=35,
                    chipset=40,
                    rear=0,
                    sensor_fault=1,
                    sock_src=90,
                    chip_src=-1,
                    front_src=-1,
                    ram_max=-1,
                )
                evaluate_critical_and_shutdown(logger, cfg, state, decision)
                shutdown_calls = [
                    cmd for cmd in observed_cmds if cmd and cmd[0] == "/sbin/shutdown"
                ]
                if run_idx < 3:
                    self.assertEqual(shutdown_calls, [])

        shutdown_calls = [cmd for cmd in observed_cmds if cmd and cmd[0] == "/sbin/shutdown"]
        self.assertEqual(len(shutdown_calls), 1)
        self.assertEqual(state.sensorfault_critical_count, 3)
        self.assertEqual(state.shutdown_armed, 1)

    def test_blind_flight_forces_global_notlauf(self) -> None:
        cfg = AppConfig(
            enable_beep=0,
            enable_shutdown=0,
            dryrun=1,
            sensorfault_shutdown_runs=3,
            blindflight_missing_sources_threshold=3,
        )
        state = MainState()
        decision = FanDecision(
            front=30,
            sock=30,
            chipset=30,
            rear=0,
            sensor_fault=0,
            sock_src=-1,
            chip_src=-1,
            dio=-1,
            octo_s1=-1,
            octo_s2=-1,
            sys_ipmi=-1,
            ram_max=-1,
            front_src=-1,
            rear_src=-1,
        )

        evaluate_critical_and_shutdown(_logger(), cfg, state, decision)

        self.assertEqual(decision.front, 100)
        self.assertEqual(decision.sock, 100)
        self.assertEqual(decision.chipset, 100)
        self.assertEqual(decision.rear, 100)
        self.assertEqual(state.sensorfault_critical_count, 1)
        self.assertEqual(state.shutdown_armed, 1)


if __name__ == "__main__":
    unittest.main()
