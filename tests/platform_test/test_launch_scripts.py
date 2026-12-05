"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Launcher script tests: ``clear.sh`` must only clean this repository (never the caller's folder or the
virtual environment), and ``run.sh`` must install the dependencies into a fresh virtual environment.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_PROJECT_ROOT = Path(__file__).resolve().parents[2]

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="blocked: bash scripts")


def test_clear_script_only_cleans_its_own_repository(tmp_path: Path) -> None:
    """Run from another folder, the script removes caches in its repository but not elsewhere."""
    repo = tmp_path / "repo"
    (repo / "pkg" / "__pycache__").mkdir(parents=True)
    (repo / "venv" / "lib" / "__pycache__").mkdir(parents=True)
    shutil.copy2(_PROJECT_ROOT / "clear.sh", repo / "clear.sh")
    outsider = tmp_path / "elsewhere" / "__pycache__"
    outsider.mkdir(parents=True)

    subprocess.run(["bash", str(repo / "clear.sh")], cwd=outsider.parent, check=True, timeout=30)

    assert not (repo / "pkg" / "__pycache__").exists()
    assert (repo / "venv" / "lib" / "__pycache__").exists(), "the virtual environment must be left alone"
    assert outsider.exists(), "the caller's folder must not be cleaned"


def test_run_script_installs_requirements_when_missing() -> None:
    """``run.sh`` installs ``requirements.txt`` when PyQt6 is not importable from the venv."""
    script = (_PROJECT_ROOT / "run.sh").read_text(encoding="utf-8")

    check = script.index('"$PYTHON" -c "import PyQt6.QtWidgets, PyQt6.Qsci"')
    install = script.index('"$PYTHON" -m pip install -r "${ROOT_DIR}/requirements.txt"')
    launch = script.index('"$PYTHON" "${ROOT_DIR}/startup.py"')
    assert check < install < launch
