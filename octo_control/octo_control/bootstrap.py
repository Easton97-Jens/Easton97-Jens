from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Sequence

from .utils import SAFE_SUBPROCESS_PATH, resolve_executable, safe_run

PROJECT_ROOT = Path(__file__).resolve().parent.parent
VENV_DIR = PROJECT_ROOT / ".venv"
LEGACY_VENV_DIR = PROJECT_ROOT / "venv"
AUDIT_VENV_DIR = PROJECT_ROOT / ".audit_venv"
VENV_PYTHON = VENV_DIR / "bin" / "python"
LEGACY_VENV_PYTHON = LEGACY_VENV_DIR / "bin" / "python"
AUDIT_VENV_PYTHON = AUDIT_VENV_DIR / "bin" / "python"
REQUIREMENTS_FILE = PROJECT_ROOT / "requirements.txt"
REQUIREMENTS_DEV_FILE = PROJECT_ROOT / "requirements-dev.txt"
BOOTSTRAP_ENV_MARKER = "OCTO_CONTROL_VENV_BOOTSTRAPPED"
VENV_MODE_ENV = "OCTO_CONTROL_VENV_MODE"


def _resolved(path: Path) -> Path:
    try:
        return path.resolve()
    except OSError:
        return path


def _target_venv_python() -> Path:
    if VENV_PYTHON.exists():
        return VENV_PYTHON
    if LEGACY_VENV_PYTHON.exists():
        return LEGACY_VENV_PYTHON
    return VENV_PYTHON


def _looks_like_venv_python(path: Path) -> bool:
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path
    if resolved.name != "python" or resolved.parent.name != "bin":
        return False
    return (resolved.parent.parent / "pyvenv.cfg").exists()


def _venv_python_in_use() -> bool:
    return _resolved(Path(sys.executable)) == _resolved(_target_venv_python())


def _ensure_python3() -> str:
    try:
        return resolve_executable("python3")
    except (FileNotFoundError, PermissionError):
        return str(_resolved(Path(sys.executable)))


def _ensure_venv_exists() -> None:
    if _target_venv_python().exists():
        return

    py3 = _ensure_python3()
    create_res = safe_run([py3, "-m", "venv", str(VENV_DIR)], timeout_secs=300, check=False)
    if create_res.rc != 0:
        msg = create_res.out.strip() or "Unbekannter Fehler."
        raise RuntimeError(f"Konnte .venv nicht erstellen ({py3} -m venv): {msg}")

    if REQUIREMENTS_FILE.exists():
        pip_res = safe_run(
            [str(_target_venv_python()), "-m", "pip", "install", "-r", str(REQUIREMENTS_FILE)],
            timeout_secs=600,
            check=True,
            extra_allowed_bin_dirs=(VENV_DIR / "bin", LEGACY_VENV_DIR / "bin"),
        )
        if pip_res.rc != 0:
            msg = pip_res.out.strip() or "Unbekannter Fehler."
            raise RuntimeError(f"Konnte requirements nicht installieren: {msg}")


def preferred_audit_python(override: str = "") -> Path:
    if override:
        return Path(override)

    current = _resolved(Path(sys.executable))
    if _looks_like_venv_python(current):
        return current

    if VENV_PYTHON.exists():
        return VENV_PYTHON
    if LEGACY_VENV_PYTHON.exists():
        return LEGACY_VENV_PYTHON
    return VENV_PYTHON


def ensure_audit_venv(
    preferred_python: Path,
    *,
    install_requirements: bool = True,
) -> Path:
    target_python = _resolved(preferred_python)
    if target_python.exists():
        return target_python

    venv_dir = target_python.parent.parent
    py3 = _ensure_python3()
    create_res = safe_run([py3, "-m", "venv", str(venv_dir)], timeout_secs=300, check=False)
    if create_res.rc != 0:
        msg = create_res.out.strip() or "Unbekannter Fehler."
        raise RuntimeError(f"Konnte venv nicht erstellen ({py3} -m venv): {msg}")

    if not install_requirements:
        return target_python

    for req in (REQUIREMENTS_FILE, REQUIREMENTS_DEV_FILE):
        if not req.exists():
            continue
        pip_res = safe_run(
            [str(target_python), "-m", "pip", "install", "-r", str(req)],
            timeout_secs=600,
            check=False,
            extra_allowed_bin_dirs=(target_python.parent,),
        )
        if pip_res.rc != 0:
            msg = pip_res.out.strip() or "Unbekannter Fehler."
            raise RuntimeError(f"Konnte requirements nicht installieren ({req.name}): {msg}")

    return target_python


def _reexec_into_venv(argv: Sequence[str]) -> None:
    venv_python = _target_venv_python()
    env = os.environ.copy()
    env[BOOTSTRAP_ENV_MARKER] = "1"
    env["PATH"] = SAFE_SUBPROCESS_PATH

    current_pythonpath = env.get("PYTHONPATH", "")
    project = str(PROJECT_ROOT)
    if current_pythonpath:
        paths = current_pythonpath.split(os.pathsep)
        if project not in paths:
            env["PYTHONPATH"] = project + os.pathsep + current_pythonpath
    else:
        env["PYTHONPATH"] = project

    cmd = [str(venv_python), "-m", "octo_control", *list(argv)]
    # Re-Exec in festes venv-python.
    os.execvpe(str(venv_python), cmd, env)  # nosec


def ensure_venv(argv: Sequence[str]) -> None:
    """
    Stellt sicher, dass das Programm aus <repo>/.venv läuft.
    Idempotent: mehrfaches Ausführen lässt bestehende Installation unverändert.
    """
    mode = os.environ.get(VENV_MODE_ENV, "auto").strip().lower()
    if mode == "off":
        return

    _ensure_venv_exists()

    if _venv_python_in_use():
        return

    if mode == "require":
        raise SystemExit(
            f"Dieses Programm muss aus der virtuellen Umgebung gestartet werden: "
            f"{_target_venv_python()} -m octo_control ..."
        )

    if os.environ.get(BOOTSTRAP_ENV_MARKER) == "1":
        return

    _reexec_into_venv(argv)
