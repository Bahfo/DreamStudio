"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Shutdown tests for the outdated-package scanner's ``pip`` processes: quitting the IDE or destroying the
shared cache while ``pip list --outdated`` is still running must not raise
``RuntimeError: wrapped C/C++ object of type QProcess has been deleted`` from the ``finished``
callback. A stand-in ``pip`` shell script that sleeps is really executed (only the delay is fake).
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest
from PyQt6 import sip
from PyQt6.QtCore import QProcess

from editor.Ironica.plugins.python import package_scanner as ps

_REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def slow_pip(tmp_path: Path) -> Path:
    """Create a ``pip`` stand-in that sleeps long enough to still be running at shutdown."""
    script = tmp_path / "pip"
    script.write_text("#!/bin/sh\nsleep 30\necho '[]'\n", encoding="utf-8")
    script.chmod(0o755)
    return script


def _pump(qapp, until, timeout: float = 5.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        qapp.processEvents()
        if until():
            return True
        time.sleep(0.01)
    return until()


def test_stop_processes_kills_running_pip_without_callbacks(qapp, slow_pip, monkeypatch) -> None:
    """The quit hook kills the run and no result is published for it."""
    monkeypatch.setitem(ps._QUIT_HOOK, "quitting", False)
    cache = ps.outdated_cache()
    pip = str(slow_pip)
    published = []
    monkeypatch.setattr(cache, "set_result", lambda *args, **kwargs: published.append(args))

    cache.refresh(pip)
    process = cache._running[pip]
    assert process in ps._PROCESSES
    assert process.waitForStarted(5000)

    begin = time.monotonic()
    ps.stop_processes()
    elapsed = time.monotonic() - begin
    qapp.processEvents()

    assert elapsed < 5.0
    assert process.state() == QProcess.ProcessState.NotRunning
    assert process not in ps._PROCESSES
    assert published == []
    cache._running.pop(pip, None)


def test_refresh_is_a_no_op_while_quitting(qapp, slow_pip, monkeypatch) -> None:
    """No new ``pip`` run starts once the application is quitting."""
    monkeypatch.setitem(ps._QUIT_HOOK, "quitting", True)
    cache = ps.outdated_cache()

    cache.refresh(str(slow_pip))

    assert str(slow_pip) not in cache._running


def test_read_output_returns_none_for_a_deleted_process(qapp) -> None:
    """Reading a destroyed process reports ``None`` instead of raising."""
    process = QProcess()
    sip.delete(process)

    assert ps._read_output(process) is None
    assert ps._read_output(process, merged=True) is None


def test_finished_run_is_released(qapp, tmp_path, monkeypatch) -> None:
    """A normally finished run leaves the process registry."""
    monkeypatch.setitem(ps._QUIT_HOOK, "quitting", False)
    quick = tmp_path / "pip"
    quick.write_text("#!/bin/sh\necho '[]'\n", encoding="utf-8")
    quick.chmod(0o755)
    cache = ps.outdated_cache()
    pip = str(quick)

    cache.refresh(pip)
    process = cache._running[pip]

    assert _pump(qapp, lambda: pip not in cache._running)
    assert process not in ps._PROCESSES
    cache._results.pop(pip, None)


_SCRIPT = """
import gc, sys
sys.path.insert(0, {root!r})
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication
app = QApplication(sys.argv)
from editor.Ironica.plugins.python import package_scanner as ps
cache = ps.outdated_cache()
cache.refresh({pip!r})
cache._running[{pip!r}].waitForStarted(5000)
if {mode!r} == "destroy":
    ps._CACHE = None
    del cache
    gc.collect()
    print("DESTROYED")
else:
    QTimer.singleShot(100, app.quit)
    app.exec()
    print("QUIT")
"""


@pytest.mark.parametrize("mode", ["quit", "destroy"])
def test_shutdown_with_a_running_pip_is_clean(slow_pip, mode: str) -> None:
    """Regression: quitting, or destroying the cache, mid-run raises nothing from ``finished``."""
    script = textwrap.dedent(_SCRIPT.format(root=str(_REPO_ROOT), pip=str(slow_pip), mode=mode))
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(_REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr[-2000:]
    assert ("QUIT" if mode == "quit" else "DESTROYED") in result.stdout
    assert "RuntimeError" not in result.stderr
    assert "has been deleted" not in result.stderr
