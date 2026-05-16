from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout

from octo_control.logging_de import LoggerDE


class LoggerRawLimitTest(unittest.TestCase):
    def _logger(self) -> LoggerDE:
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

    def test_log_raw_block_applies_line_limit(self) -> None:
        logger = self._logger()
        out = io.StringIO()
        with redirect_stdout(out):
            logger.log_raw_block(
                cmd="demo",
                source="REFRESH",
                key="k",
                age=0,
                ttl=0,
                body="l1\nl2\nl3\nl4",
                max_lines=2,
                max_chars=1000,
            )
        text = out.getvalue()
        self.assertIn("RAW_BEGIN cmd='demo'", text)
        self.assertIn("l1", text)
        self.assertIn("l2", text)
        self.assertNotIn("l3", text)
        self.assertIn("[gekürzt", text)
        self.assertIn("truncated=1", text)

    def test_log_raw_block_applies_char_limit(self) -> None:
        logger = self._logger()
        out = io.StringIO()
        with redirect_stdout(out):
            logger.log_raw_block(
                cmd="demo2",
                source="REFRESH",
                key="k2",
                age=0,
                ttl=0,
                body="abcdefghijklmnopqrstuvwxyz",
                max_lines=100,
                max_chars=8,
            )
        text = out.getvalue()
        self.assertIn("truncated=1", text)
        self.assertIn("[gekürzt", text)


if __name__ == "__main__":
    unittest.main()
