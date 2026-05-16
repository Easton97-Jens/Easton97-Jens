from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from octo_control.config import AppConfig
from octo_control.fan_control import FanDecision
from octo_control.logging_de import LoggerDE
from octo_control.safety import evaluate_critical_and_shutdown
from octo_control.state import MainState, load_state, save_state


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


class StatePersistenceTest(unittest.TestCase):
    def test_sensorfault_counter_fields_are_persisted(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            state_path = Path(tmpdir) / "state"
            state = MainState(
                sys_ipmi=42,
                ram_max=55,
                last_apply_recovered=1,
                sensorfault_critical_count=2,
                sensorfault_critical_last_ts=123456,
                shutdown_armed=1,
            )
            save_state(state_path, state, state.sys_ipmi, state.ram_max)
            loaded = load_state(state_path, stale_secs=3600, logger=_logger())
            self.assertEqual(loaded.sensorfault_critical_count, 2)
            self.assertEqual(loaded.sensorfault_critical_last_ts, 123456)
            self.assertEqual(loaded.shutdown_armed, 1)
            self.assertEqual(loaded.last_apply_recovered, 1)

    def test_loaded_sensorfault_counter_continues_escalation_logic(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            state_path = Path(tmpdir) / "state"
            state = MainState(sensorfault_critical_count=2, shutdown_armed=1)
            save_state(state_path, state, state.sys_ipmi, state.ram_max)
            loaded = load_state(state_path, stale_secs=3600, logger=_logger())

            cfg = AppConfig(
                enable_beep=0,
                enable_shutdown=0,
                dryrun=1,
                sensorfault_shutdown_runs=3,
                sensorfault_decay_step=1,
            )
            decision = FanDecision(
                front=40,
                sock=30,
                chipset=35,
                rear=0,
                sensor_fault=1,
                sock_src=90,
                chip_src=-1,
                front_src=-1,
                ram_max=-1,
            )
            evaluate_critical_and_shutdown(_logger(), cfg, loaded, decision)
            self.assertEqual(loaded.sensorfault_critical_count, 3)
            self.assertEqual(loaded.shutdown_armed, 1)

    def test_sensorfault_fields_survive_stale_state_ttl(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            state_path = Path(tmpdir) / "state"
            state = MainState(
                sys_ipmi=42,
                ram_max=55,
                front_last=66,
                sensorfault_critical_count=2,
                sensorfault_critical_last_ts=123456,
                shutdown_armed=1,
            )
            save_state(state_path, state, state.sys_ipmi, state.ram_max)
            lines = state_path.read_text(encoding="utf-8").splitlines()
            old_ts = (datetime.now(tz=timezone.utc) - timedelta(hours=2)).isoformat(
                timespec="seconds"
            )
            patched = []
            for line in lines:
                if line.startswith("TS="):
                    patched.append(f"TS={old_ts}")
                else:
                    patched.append(line)
            state_path.write_text("\n".join(patched) + "\n", encoding="utf-8")

            loaded = load_state(state_path, stale_secs=1, logger=_logger())
            # volatile Felder werden wegen stale verworfen
            self.assertEqual(loaded.front_last, -1)
            self.assertEqual(loaded.sys_ipmi, -1)
            # safety-kritische Countdown-Felder bleiben erhalten
            self.assertEqual(loaded.sensorfault_critical_count, 2)
            self.assertEqual(loaded.sensorfault_critical_last_ts, 123456)
            self.assertEqual(loaded.shutdown_armed, 1)


if __name__ == "__main__":
    unittest.main()
