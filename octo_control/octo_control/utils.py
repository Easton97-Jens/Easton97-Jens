from __future__ import annotations

import math
import os
import shutil

# subprocess ist in safe_run zentral gehaertet.
import subprocess  # nosec
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Mapping, Protocol, Sequence

if TYPE_CHECKING:
    from .logging_de import LoggerDE


SAFE_SUBPROCESS_PATH = "/usr/sbin:/usr/bin:/sbin:/bin:/usr/local/sbin:/usr/local/bin"
DEFAULT_ALLOWED_BIN_DIRS: tuple[Path, ...] = (
    Path("/usr/sbin"),
    Path("/usr/bin"),
    Path("/sbin"),
    Path("/bin"),
    Path("/usr/local/sbin"),
    Path("/usr/local/bin"),
)


@dataclass(slots=True)
class CommandResult:
    rc: int
    out: str
    err: str = ""
    stdout: str = ""

    @property
    def stderr_text(self) -> str:
        return self.err

    @property
    def has_stderr_error(self) -> bool:
        return bool(self.err.strip())


class CommandRunnerLike(Protocol):
    def run(
        self,
        cmd: Sequence[str],
        timeout_secs: int | None = None,
        capture_stderr: bool = True,
    ) -> CommandResult: ...


@dataclass(slots=True)
class HardwareCallCounter:
    sensors: int = 0
    ipmi: int = 0
    liquidctl: int = 0

    def bump(self, tool: str) -> None:
        if tool == "sensors":
            self.sensors += 1
        elif tool == "ipmi":
            self.ipmi += 1
        elif tool == "liquidctl":
            self.liquidctl += 1


def now_epoch() -> int:
    return int(datetime.now(tz=timezone.utc).timestamp())


def fmt_secs(seconds: int) -> str:
    s = max(0, int(seconds))
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m{s % 60}s"
    return f"{s // 3600}h{(s % 3600) // 60}m"


def to_celsius_from_milli(milli: str | int) -> str:
    try:
        val = float(milli) / 1000.0
    except (TypeError, ValueError):
        val = float("nan")
    return f"{val:.1f}"


def parse_int_round(value: str | float | int) -> int:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return -1
    return int(math.floor(f + 0.5))


def is_plausible_temp_c(value: str | int | float | None) -> bool:
    if value is None:
        return False
    try:
        x = float(value)
    except (TypeError, ValueError):
        return False
    return -10 <= x <= 120


def is_temp_ok(value: str | int | None) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        if value.strip() == "":
            return False
        if not value.strip().lstrip("-").isdigit():
            return False
        v = int(value.strip())
    else:
        try:
            v = int(value)
        except (TypeError, ValueError):
            return False
    return v >= 0


def classify_command(cmd: Sequence[str]) -> tuple[str | None, str | None]:
    """
    Liefert (mode, counter_tool):
    - mode: "read" | "write" | None
    - counter_tool: "sensors" | "ipmi" | "liquidctl" | None
    """
    if not cmd:
        return None, None

    base = os.path.basename(cmd[0])

    if base == "liquidctl":
        if any(part == "set" for part in cmd[1:]):
            return "write", None
        if any(part == "status" for part in cmd[1:]):
            return "read", "liquidctl"

    if base == "sensors":
        return "read", "sensors"

    if base == "ipmitool":
        return "read", "ipmi"

    if base in ("shutdown", "poweroff", "reboot"):
        return "write", None

    return None, None


def _is_within(path: Path, base: Path) -> bool:
    try:
        path.relative_to(base)
        return True
    except ValueError:
        return False


def _normalized_allowed_bin_dirs(
    extra_allowed_bin_dirs: Sequence[Path] | None = None,
) -> tuple[Path, ...]:
    out: list[Path] = []
    for raw in DEFAULT_ALLOWED_BIN_DIRS:
        try:
            out.append(raw.resolve(strict=False))
        except OSError:
            continue
    for raw in extra_allowed_bin_dirs or ():
        try:
            out.append(Path(raw).resolve(strict=False))
        except OSError:
            continue
    return tuple(out)


def resolve_executable(
    executable: str,
    *,
    extra_allowed_bin_dirs: Sequence[Path] | None = None,
) -> str:
    name = (executable or "").strip()
    if not name:
        raise FileNotFoundError("Leeres Kommando.")

    if "/" in name:
        candidate = Path(name)
    else:
        search_dirs = [SAFE_SUBPROCESS_PATH]
        for extra in extra_allowed_bin_dirs or ():
            try:
                search_dirs.append(str(Path(extra).resolve(strict=False)))
            except OSError:
                continue
        found = shutil.which(name, path=os.pathsep.join(search_dirs))
        if not found:
            raise FileNotFoundError(f"Kommando nicht gefunden: {name}")
        candidate = Path(found)

    try:
        resolved = candidate.resolve(strict=True)
    except OSError as exc:
        raise FileNotFoundError(f"Kommando nicht nutzbar: {name} ({exc})") from exc

    allowed_dirs = _normalized_allowed_bin_dirs(extra_allowed_bin_dirs)
    if not any(_is_within(resolved, base) for base in allowed_dirs):
        raise PermissionError(f"Kommando außerhalb erlaubter Pfade: {resolved}")
    if not os.access(resolved, os.X_OK):
        raise PermissionError(f"Kommando nicht ausführbar: {resolved}")

    return str(resolved)


def build_hardened_env(
    extra_env: Mapping[str, str] | None = None,
    *,
    extra_path_dirs: Sequence[Path] | None = None,
) -> dict[str, str]:
    path_parts: list[str] = []
    for extra in extra_path_dirs or ():
        try:
            path_parts.append(str(Path(extra).resolve(strict=False)))
        except OSError:
            continue
    path_parts.append(SAFE_SUBPROCESS_PATH)
    hardened_path = os.pathsep.join(path_parts)

    env: dict[str, str] = {
        "PATH": hardened_path,
        "LANG": "C",
        "LC_ALL": "C",
        "LC_NUMERIC": "C",
    }
    for key in ("HOME", "USER", "LOGNAME", "TZ", "TERM"):
        val = os.environ.get(key)
        if val:
            env[key] = val

    if extra_env:
        for key, val in extra_env.items():
            env[key] = str(val)

    # PATH wird absichtlich immer erzwungen.
    env["PATH"] = hardened_path
    return env


def _subprocess_text(value: object) -> str:
    return value if isinstance(value, str) else ""


def safe_run(
    cmd: Sequence[str],
    *,
    timeout_secs: int | None = None,
    capture_stderr: bool = True,
    check: bool = False,
    extra_allowed_bin_dirs: Sequence[Path] | None = None,
    extra_env: Mapping[str, str] | None = None,
    cwd: Path | None = None,
) -> CommandResult:
    if not cmd:
        return CommandResult(rc=2, out="Leeres Kommando.")

    try:
        exe = resolve_executable(cmd[0], extra_allowed_bin_dirs=extra_allowed_bin_dirs)
    except (FileNotFoundError, PermissionError) as exc:
        return CommandResult(rc=127, out=str(exc))

    resolved_cmd = [exe, *list(cmd[1:])]
    stderr = subprocess.PIPE
    try:
        # Kommando wird vorab via resolve_executable auf erlaubte Binaries eingeschraenkt.
        proc = subprocess.run(  # nosec
            resolved_cmd,
            stdout=subprocess.PIPE,
            stderr=stderr,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_secs,
            check=check,
            env=build_hardened_env(extra_env, extra_path_dirs=extra_allowed_bin_dirs),
            cwd=str(cwd) if cwd is not None else None,
        )
        stdout_text = proc.stdout or ""
        stderr_text = proc.stderr or ""
        out = stdout_text
        if capture_stderr and stderr_text:
            out = stdout_text + stderr_text
        return CommandResult(rc=proc.returncode, out=out, err=stderr_text, stdout=stdout_text)
    except subprocess.CalledProcessError as exc:
        stdout_text = exc.stdout if isinstance(exc.stdout, str) else ""
        stderr_text = exc.stderr if isinstance(exc.stderr, str) else ""
        out = stdout_text
        if capture_stderr and stderr_text:
            out = stdout_text + stderr_text
        return CommandResult(rc=exc.returncode, out=out, err=stderr_text, stdout=stdout_text)
    except subprocess.TimeoutExpired as exc:
        timeout_stdout = _subprocess_text(exc.stdout)
        timeout_stderr = _subprocess_text(exc.stderr)
        timeout_out = timeout_stdout
        if capture_stderr and timeout_stderr:
            timeout_out = timeout_stdout + timeout_stderr
        return CommandResult(rc=124, out=timeout_out, err=timeout_stderr, stdout=timeout_stdout)
    except FileNotFoundError as exc:
        return CommandResult(rc=127, out=str(exc))


class CommandRunner:
    """Einheitlicher Subprocess-Runner ohne zusätzliche Hardwarezugriffe."""

    def __init__(
        self,
        counters: HardwareCallCounter,
        block_writes: bool = False,
        logger: "LoggerDE | None" = None,
        extra_allowed_bin_dirs: Sequence[Path] | None = None,
    ) -> None:
        self.counters = counters
        self.block_writes = bool(block_writes)
        self.logger = logger
        self.extra_allowed_bin_dirs = tuple(extra_allowed_bin_dirs or ())

    def run(
        self,
        cmd: Sequence[str],
        timeout_secs: int | None = None,
        capture_stderr: bool = True,
    ) -> CommandResult:
        mode, counter_tool = classify_command(cmd)
        if mode == "write" and self.block_writes:
            if self.logger is not None:
                self.logger.log_dbg(f"DRYRUN: blockiere WRITE: {' '.join(cmd)}")
            return CommandResult(rc=0, out="")

        if mode == "read" and counter_tool:
            self.counters.bump(counter_tool)

        return safe_run(
            cmd,
            timeout_secs=timeout_secs,
            capture_stderr=capture_stderr,
            check=False,
            extra_allowed_bin_dirs=self.extra_allowed_bin_dirs,
        )


def parse_iso_to_epoch(iso_value: str) -> int:
    """Best-Effort ISO->Epoch wie `date -d` im Bash-Skript."""
    val = (iso_value or "").strip()
    if not val:
        return 0
    try:
        return int(datetime.fromisoformat(val).timestamp())
    except ValueError:
        try:
            return int(datetime.fromisoformat(val.replace("Z", "+00:00")).timestamp())
        except ValueError:
            return 0


def truncate_debug_output(raw: str, max_chars: int = 4000, max_lines: int = 80) -> str:
    """Begrenzt RAW-Dumps für Debug-Logs."""
    text = raw or ""
    lines = text.splitlines()
    truncated_lines = False
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        truncated_lines = True
    joined = "\n".join(lines)
    truncated_chars = False
    if len(joined) > max_chars:
        joined = joined[:max_chars]
        truncated_chars = True

    suffix: list[str] = []
    if truncated_lines:
        suffix.append(f"[gekürzt: max_lines={max_lines}]")
    if truncated_chars:
        suffix.append(f"[gekürzt: max_chars={max_chars}]")
    if suffix:
        joined = (joined + "\n" if joined else "") + " ".join(suffix)
    return joined
