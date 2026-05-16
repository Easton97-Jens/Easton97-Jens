from __future__ import annotations

import compileall
import shutil

# Audit-Runner nutzt explizite Tool-Argumentlisten.
import subprocess  # nosec
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

from .bootstrap import (
    AUDIT_VENV_DIR,
    AUDIT_VENV_PYTHON,
    PROJECT_ROOT,
    preferred_audit_python,
)
from .bootstrap import (
    ensure_audit_venv as bootstrap_ensure_audit_venv,
)
from .config import AppConfig
from .logging_de import LoggerDE
from .utils import CommandResult, build_hardened_env, resolve_executable

TOOLS: list[tuple[str, str, list[str]]] = [
    ("bandit", "bandit", ["-m", "bandit", "-r", "octo_control", "-q"]),
    ("ruff", "ruff", ["-m", "ruff", "check", "octo_control"]),
    ("flake8", "flake8", ["-m", "flake8", "octo_control"]),
    ("pylint", "pylint", ["-m", "pylint", "octo_control"]),
    ("mypy", "mypy", ["-m", "mypy", "octo_control"]),
    ("pyright", "pyright", ["-m", "pyright", "octo_control"]),
    (
        "safety",
        "safety",
        [
            "-m",
            "safety",
            "check",
            "--ignore",
            "85681",  # pip in audit-venv; Toolchain-Risiko, nicht Runtime von octo_control
            "--ignore",
            "79883",  # pip in audit-venv; Toolchain-Risiko, nicht Runtime von octo_control
        ],
    ),
]


@dataclass(slots=True)
class AuditResult:
    status: str
    ok: int
    warn: int
    err: int
    installed: int
    duration_s: float


def _first_line(text: str) -> str:
    for line in (text or "").splitlines():
        clean = line.strip()
        if clean:
            return clean
    return ""


def _run_python(
    python_bin: Path | str,
    args: list[str],
    cfg: AppConfig,
    *,
    timeout_secs: int | None = None,
) -> CommandResult:
    timeout = cfg.audit_tool_timeout_secs if timeout_secs is None else timeout_secs
    python_path = str(python_bin)
    cmd = [python_path, *args]
    try:
        # cmd wird aus festen Modulnamen/Args gebaut, kein shell=True.
        proc = subprocess.run(  # nosec
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            env=build_hardened_env(extra_path_dirs=(Path(python_path).parent,)),
            cwd=str(PROJECT_ROOT),
        )
        return CommandResult(rc=proc.returncode, out=proc.stdout or "")
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout if isinstance(exc.stdout, str) else ""
        return CommandResult(rc=124, out=out)
    except FileNotFoundError as exc:
        return CommandResult(rc=127, out=str(exc))


def _cleanup_audit_artifacts(logger: LoggerDE) -> None:
    targets = [
        AUDIT_VENV_DIR,
        PROJECT_ROOT / ".mypy_cache",
        PROJECT_ROOT / ".ruff_cache",
        PROJECT_ROOT / ".pytest_cache",
    ]
    logger.log_info(f"VENV cleanup start path={AUDIT_VENV_DIR}")
    removed: list[str] = []
    for target in targets:
        if not target.exists():
            continue
        try:
            if target.is_dir():
                shutil.rmtree(target)
            else:
                target.unlink(missing_ok=True)
            removed.append(str(target))
        except OSError as exc:
            logger.log_warn(f"VENV cleanup warn path={target} reason={exc}")
    logger.log_info(f"VENV cleanup ok removed={','.join(removed) if removed else '-'}")


def _resolve_system_python(logger: LoggerDE) -> Path:
    try:
        return Path(resolve_executable("python3"))
    except (FileNotFoundError, PermissionError) as exc:
        logger.log_warn(f"AUDIT python3 nicht gefunden reason={exc}")
        return Path("/usr/bin/python3")


def _ensure_audit_venv(logger: LoggerDE, cfg: AppConfig, system_python: Path) -> tuple[Path, int]:
    preferred_python = preferred_audit_python(cfg.audit_venv_python)
    uses_default_audit_venv = preferred_python == AUDIT_VENV_PYTHON
    if cfg.dryrun == 1 and uses_default_audit_venv:
        _cleanup_audit_artifacts(logger)
    if cfg.dryrun != 1 and preferred_python.exists():
        return preferred_python, 1

    venv_dir = preferred_python.parent.parent
    logger.log_info(f"VENV create start path={venv_dir} python={system_python}")
    try:
        resolved_python = bootstrap_ensure_audit_venv(preferred_python, install_requirements=True)
    except RuntimeError as exc:
        logger.log_err(f"VENV create fail reason={exc}")
        return preferred_python, 0

    logger.log_info("VENV create ok")
    return resolved_python, 1


def _log_venv_info(logger: LoggerDE, cfg: AppConfig, system_python: Path, venv_python: Path) -> int:
    py_ver = _run_python(system_python, ["--version"], cfg, timeout_secs=20)
    pip_ver = _run_python(system_python, ["-m", "pip", "--version"], cfg, timeout_secs=20)
    pip_available = "yes" if pip_ver.rc == 0 else "no"
    logger.log_info(
        f"VENV python={system_python} version={_first_line(py_ver.out) or 'n/a'} "
        f"pip_available={pip_available}"
    )
    if pip_ver.rc != 0:
        logger.log_warn(
            'AUDIT pip fehlt reason="python3 -m pip nicht verfuegbar" '
            'action="muss installiert werden: apt install python3-pip"'
        )
        return 0

    probe = _run_python(
        system_python, ["-m", "pip", "install", "--dry-run", "flake8"], cfg, timeout_secs=60
    )
    probe_out_l = (probe.out or "").lower()
    if "externally-managed-environment" in probe_out_l:
        logger.log_warn("System ist extern verwaltet; Installation per pip in /usr ist blockiert.")
    elif probe.rc == 0:
        logger.log_info(
            "System-pip ist verfuegbar; globale Installation wird aus "
            "Richtliniengruenden nicht genutzt."
        )
    else:
        logger.log_warn(
            f"System-pip Probe fehlgeschlagen reason={_first_line(probe.out) or f'rc={probe.rc}'}"
        )

    venv_pip_ver = _run_python(venv_python, ["-m", "pip", "--version"], cfg, timeout_secs=20)
    if venv_pip_ver.rc != 0:
        reason = _first_line(venv_pip_ver.out) or "venv_pip_nicht_verfuegbar"
        logger.log_err(f"AUDIT INSTALL action=FAIL tool=pip reason={reason}")
        return 0

    return 1


def _ensure_tool_installed(
    logger: LoggerDE, cfg: AppConfig, venv_python: Path, tool: str, module: str
) -> int:
    version_check = _run_python(venv_python, ["-m", module, "--version"], cfg, timeout_secs=30)
    if version_check.rc == 0:
        version = _first_line(version_check.out) or "n/a"
        logger.log_info(
            f"AUDIT INSTALL tool={tool} action=INSTALL_OK version={version} python={venv_python}"
        )
        return 0

    if cfg.audit_auto_install != 1:
        logger.log_err(
            f"AUDIT INSTALL tool={tool} action=FAIL reason=not_installed_and_auto_install_disabled"
        )
        return 1

    logger.log_info(f"AUDIT INSTALL tool={tool} action=INSTALL_START python={venv_python}")
    pip_cmd = ["-m", "pip", "install"]
    if cfg.audit_pip_upgrade == 1:
        pip_cmd.append("--upgrade")
    pip_cmd.append(tool)
    install = _run_python(
        venv_python,
        pip_cmd,
        cfg,
        timeout_secs=max(180, cfg.audit_tool_timeout_secs),
    )
    if install.rc != 0:
        reason = _first_line(install.out) or f"rc={install.rc}"
        logger.log_err(f"AUDIT INSTALL tool={tool} action=FAIL reason={reason}")
        return 1

    version_after = _run_python(venv_python, ["-m", module, "--version"], cfg, timeout_secs=30)
    if version_after.rc != 0:
        reason = _first_line(version_after.out) or "version_pruefung_fehlgeschlagen"
        logger.log_err(f"AUDIT INSTALL tool={tool} action=FAIL reason={reason}")
        return 1

    version = _first_line(version_after.out) or "n/a"
    logger.log_info(
        f"AUDIT INSTALL tool={tool} action=INSTALL_OK version={version} python={venv_python}"
    )
    return 0


def _run_compileall_check(logger: LoggerDE, package_dir: Path) -> int:
    logger.log_info("CHECK tool=compileall status=RUN")
    ok = compileall.compile_dir(str(package_dir), quiet=1, force=False)
    if ok:
        logger.log_info("CHECK tool=compileall status=OK")
        return 0
    logger.log_err("CHECK tool=compileall status=FAIL reason=compile_failed")
    return 1


def _run_tool_check(
    logger: LoggerDE,
    cfg: AppConfig,
    *,
    tool: str,
    args: list[str],
    python_bin: Path,
) -> int:
    logger.log_info(f"CHECK tool={tool} status=RUN")
    res = _run_python(python_bin, args, cfg)
    if res.rc == 0:
        logger.log_info(f"CHECK tool={tool} status=OK")
        return 0

    reason = _first_line(res.out) or f"rc={res.rc}"
    logger.log_err(f"CHECK tool={tool} status=FAIL reason={reason}")
    return 1


def run_post_run_checks(logger: LoggerDE, cfg: AppConfig) -> AuditResult:
    package_dir = Path(__file__).resolve().parent
    start = perf_counter()

    ok = 0
    err = 0
    installed = 0

    system_python = _resolve_system_python(logger)
    venv_python, venv_ready = _ensure_audit_venv(logger, cfg, system_python)

    if venv_ready == 0:
        err += 1

    pip_ready = _log_venv_info(logger, cfg, system_python, venv_python) if venv_ready == 1 else 0
    if pip_ready == 0:
        err += 1

    install_failures: set[str] = set()
    if venv_ready == 1 and pip_ready == 1:
        for tool, module, _ in TOOLS:
            fail = _ensure_tool_installed(logger, cfg, venv_python, tool, module)
            if fail == 0:
                installed += 1
            else:
                install_failures.add(tool)

    compile_fail = _run_compileall_check(logger, package_dir)
    err += compile_fail
    if compile_fail == 0:
        ok += 1

    for tool, _module, args in TOOLS:
        if tool in install_failures or venv_ready == 0 or pip_ready == 0:
            logger.log_err(f"CHECK tool={tool} status=FAIL reason=tool_nicht_installiert")
            err += 1
            continue
        check_fail = _run_tool_check(logger, cfg, tool=tool, args=args, python_bin=venv_python)
        if check_fail == 0:
            ok += 1
        else:
            err += 1

    duration_s = perf_counter() - start
    logger.log_info(
        f"AUDIT SUMMARY ok={ok} warn=0 err={err} installed={installed} duration_s={duration_s:.3f}"
    )

    status = "PASS" if err == 0 else "FAIL"
    if status == "PASS":
        logger.log_info("AUDIT RESULT PASS")
    else:
        logger.log_err("AUDIT RESULT FAIL")

    return AuditResult(
        status=status,
        ok=ok,
        warn=0,
        err=err,
        installed=installed,
        duration_s=duration_s,
    )
