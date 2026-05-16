from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@dataclass(slots=True)
class IconSet:
    ok: str
    warn: str
    err: str
    lock: str
    cache: str
    refresh: str
    rocket: str
    clock: str
    info: str
    dbg: str


class LoggerDE:
    """Structured logger for octo_control FINAL contract."""

    VALID_LEVELS = {"PHASE", "ERR", "WARN", "INFO", "DBG"}

    RESET = "\x1b[0m"
    STYLE_INFO = "\x1b[1;32m"
    STYLE_WARN = "\x1b[1;33m"
    STYLE_ERR = "\x1b[1;31m"
    STYLE_DBG = "\x1b[1;38;5;208m"
    STYLE_PHASE = "\x1b[1;34m"

    def __init__(
        self,
        debug: int,
        log_level: str,
        log_file: str,
        log_color_mode: str,
        log_color_file: int,
        icons_enabled: int,
        log_max_width: int = 120,
        force_color: int = 0,
    ) -> None:
        self.debug = int(debug)
        self.log_level = (log_level or "INFO").upper()
        self.log_file = log_file or ""
        self.log_color_mode = (log_color_mode or "auto").lower()
        self.log_color_file = int(log_color_file)
        self.log_max_width = int(log_max_width)
        self.force_color = int(force_color)
        self.icons = self._build_icons(int(icons_enabled))

    @staticmethod
    def _build_icons(enabled: int) -> IconSet:
        del enabled
        return IconSet(
            ok="",
            warn="",
            err="",
            lock="",
            cache="",
            refresh="",
            rocket="",
            clock="",
            info="",
            dbg="",
        )

    @property
    def icon_ok(self) -> str:
        return self.icons.ok

    @property
    def icon_warn(self) -> str:
        return self.icons.warn

    @property
    def icon_err(self) -> str:
        return self.icons.err

    @property
    def icon_lock(self) -> str:
        return self.icons.lock

    @property
    def icon_cache(self) -> str:
        return self.icons.cache

    @property
    def icon_refresh(self) -> str:
        return self.icons.refresh

    @property
    def icon_rocket(self) -> str:
        return self.icons.rocket

    @property
    def icon_clock(self) -> str:
        return self.icons.clock

    @property
    def icon_info(self) -> str:
        return self.icons.info

    @property
    def icon_dbg(self) -> str:
        return self.icons.dbg

    def log_level_is_debug(self) -> bool:
        return self.debug == 1 or self.log_level == "DEBUG"

    def _timestamp(self) -> str:
        return datetime.now().astimezone().isoformat(timespec="seconds")

    @staticmethod
    def _no_color_requested() -> bool:
        val = os.environ.get("NO_COLOR")
        return val is not None and val != ""

    def _color_console_enabled(self) -> bool:
        if self._no_color_requested():
            return False
        if self.force_color == 1:
            return True
        if self.log_color_mode in ("never", "off"):
            return False
        if self.log_color_mode in ("always", "on"):
            return True
        return os.isatty(1)

    def _style_for_level(self, lvl: str) -> str:
        if lvl == "INFO":
            return self.STYLE_INFO
        if lvl == "WARN":
            return self.STYLE_WARN
        if lvl == "ERR":
            return self.STYLE_ERR
        if lvl == "DBG":
            return self.STYLE_DBG
        if lvl == "PHASE":
            return self.STYLE_PHASE
        return ""

    def _write_line(self, line: str, *, style: str = "", use_color: bool = True) -> None:
        if use_color and self._color_console_enabled() and style:
            print(f"{style}{line}{self.RESET}")
        else:
            print(line)

        if not self.log_file:
            return
        try:
            with Path(self.log_file).open("a", encoding="utf-8") as fh:
                # File output must never contain ANSI colors.
                fh.write(line + "\n")
        except OSError:
            pass

    def _emit_level_line(self, lvl: str, msg: str) -> None:
        level = lvl if lvl in self.VALID_LEVELS else "INFO"
        ts = self._timestamp()
        line = f"{ts} [{level}] {msg}"
        self._write_line(line, style=self._style_for_level(level), use_color=True)

    def log_line(self, lvl: str, msg: str) -> None:
        level = lvl.strip().upper()
        if level not in self.VALID_LEVELS:
            level = "INFO"
        lines = (msg or "").splitlines() or [""]
        for line in lines:
            self._emit_level_line(level, line.lstrip())

    def log_info(self, msg: str) -> None:
        self.log_line("INFO", msg)

    def log_warn(self, msg: str) -> None:
        self.log_line("WARN", msg)

    def log_err(self, msg: str) -> None:
        self.log_line("ERR", msg)

    def log_dbg(self, msg: str) -> None:
        if self.log_level_is_debug():
            self.log_line("DBG", msg)

    def log_dbg_block(self, title: str, body: str) -> None:
        if not self.log_level_is_debug():
            return
        if body:
            self.log_dbg(title)
            for line in body.splitlines():
                self.log_dbg(line)
            return
        self.log_dbg(title)

    def log_phase(self, title: str) -> None:
        self.log_line("PHASE", title)

    def phase(self, title: str) -> None:
        self.log_phase(title)

    def log_raw_begin(
        self,
        cmd: str,
        source: str,
        key: str,
        age: int,
        ttl: int,
    ) -> None:
        self._write_line(
            f"RAW_BEGIN cmd='{cmd}' source={source} key={key} age={age} ttl={ttl}",
            use_color=False,
        )

    def log_raw_line(self, line: str) -> None:
        self._write_line(line, use_color=False)

    def log_raw_end(self, cmd: str, lines: int, truncated: int) -> None:
        self._write_line(
            f"RAW_END cmd='{cmd}' lines={lines} truncated={truncated}", use_color=False
        )

    def log_raw_block(
        self,
        *,
        cmd: str,
        source: str,
        key: str,
        age: int,
        ttl: int,
        body: str,
        max_lines: int = 0,
        max_chars: int = 0,
    ) -> None:
        text = body or ""
        lines = text.splitlines()
        truncated = 0

        if max_lines > 0 and len(lines) > max_lines:
            lines = lines[:max_lines]
            truncated = 1

        clipped = "\n".join(lines)
        if max_chars > 0 and len(clipped) > max_chars:
            clipped = clipped[:max_chars]
            truncated = 1

        if truncated == 1:
            suffix = (
                f"[gekürzt max_lines={max_lines if max_lines > 0 else 'off'} "
                f"max_chars={max_chars if max_chars > 0 else 'off'}]"
            )
            clipped = (clipped + "\n" if clipped else "") + suffix

        out_lines = clipped.splitlines()
        self.log_raw_begin(cmd, source, key, age, ttl)
        for line in out_lines:
            self.log_raw_line(line)
        self.log_raw_end(cmd, len(out_lines), truncated)

    @staticmethod
    def _clip_cell(value: str, width: int) -> str:
        text = value if value is not None else ""
        if width <= 0:
            return text
        if len(text) > width:
            return text[:width]
        return text.ljust(width)

    def log_table_begin(self, name: str, cols: list[str], widths: list[int]) -> None:
        widths_text = ",".join(str(w) for w in widths)
        self.log_info(f"TABLE_BEGIN name={name} cols={','.join(cols)} widths={widths_text}")
        self.log_info(self._format_table_row(cols, widths))

    def _format_table_row(self, values: list[str], widths: list[int]) -> str:
        cells = []
        for idx, width in enumerate(widths):
            val = values[idx] if idx < len(values) else ""
            cells.append(self._clip_cell(val, width))
        return " | ".join(cells)

    def log_table_row(self, values: list[str], widths: list[int], *, level: str = "INFO") -> None:
        self.log_line(level, self._format_table_row(values, widths))

    def log_table_end(self, name: str, rows: int) -> None:
        self.log_info(f"TABLE_END name={name} rows={rows}")

    # Compatibility aliases
    def log_error(self, msg: str) -> None:
        self.log_err(msg)

    def log_crit(self, msg: str) -> None:
        self.log_err(msg)

    def log_ok(self, msg: str) -> None:
        self.log_info(msg)

    def log_info_struct(self, line: str) -> None:
        self.log_info(line)
