from __future__ import annotations

import unittest
from unittest.mock import patch

from octo_control.config import AppConfig
from octo_control.logging_de import LoggerDE
from octo_control.safety import do_beep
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


class BeepFallbackTest(unittest.TestCase):
    def test_beep_missing_is_logged_but_not_raised(self) -> None:
        cfg = AppConfig(enable_beep=1, beep_mode="beep", dryrun=0)
        logger = _logger()

        with patch(
            "octo_control.safety.safe_run",
            return_value=CommandResult(rc=127, out="beep: not found"),
        ):
            with patch.object(logger, "log_warn") as warn_mock:
                do_beep(cfg, "crit", logger)
                self.assertTrue(warn_mock.called)


if __name__ == "__main__":
    unittest.main()
