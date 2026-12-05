"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Crash-guard tests: an exception escaping a Qt slot makes PyQt6 abort the process unless an exception
hook is installed. Every scenario runs in a child process so the hooks never leak into the test run.
"""

from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[2]

_SLOT_SCRIPT = textwrap.dedent(
    """
    import sys
    if sys.argv[1] == "guard":
        from editor.utils.crash_guard import install
        assert install() is True
        assert install() is False
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QApplication

    app = QApplication(sys.argv)

    def broken_slot():
        raise ValueError("slot exploded")

    QTimer.singleShot(0, broken_slot)
    QTimer.singleShot(200, lambda: (print("STILL-RUNNING", flush=True), app.quit()))
    app.exec()
    print("CLEAN-EXIT", flush=True)
    """
)

_THREAD_SCRIPT = textwrap.dedent(
    """
    import threading
    from editor.utils.crash_guard import install

    install()

    def worker():
        raise RuntimeError("worker exploded")

    thread = threading.Thread(target=worker, name="qa-worker")
    thread.start()
    thread.join()
    print("CLEAN-EXIT", flush=True)
    """
)


def _run(script: str, tmp_path: Path, *args: str) -> subprocess.CompletedProcess:
    """Run *script* in a fresh interpreter with an isolated ``DREAMSTUDIO_HOME``."""
    path = tmp_path / "scenario.py"
    path.write_text(script, encoding="utf-8")
    env = {
        "QT_QPA_PLATFORM": "offscreen",
        "PYTHONPATH": str(_PROJECT_ROOT),
        "PYTHONDONTWRITEBYTECODE": "1",
        "DREAMSTUDIO_HOME": str(tmp_path / "home"),
        "HOME": str(tmp_path),
        "PATH": "/usr/bin:/bin",
    }
    return subprocess.run(
        [sys.executable, str(path), *args],
        cwd=_PROJECT_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


class TestCrashGuard:
    """Uncaught exceptions are reported instead of killing the IDE."""

    def test_without_guard_pyqt_aborts_on_a_slot_exception(self, tmp_path: Path) -> None:
        """Control case: the failure mode the guard exists for is real."""
        result = _run(_SLOT_SCRIPT, tmp_path, "none")

        assert result.returncode != 0
        assert "STILL-RUNNING" not in result.stdout

    def test_guard_keeps_the_application_running(self, tmp_path: Path) -> None:
        """With the guard the event loop survives, and the error is logged and kept in the crash log."""
        result = _run(_SLOT_SCRIPT, tmp_path, "guard")

        assert result.returncode == 0, result.stderr[-2000:]
        assert "STILL-RUNNING" in result.stdout and "CLEAN-EXIT" in result.stdout
        assert "slot exploded" in result.stderr
        crash_log = tmp_path / "home" / "logs" / "crash.log"
        assert "ValueError: slot exploded" in crash_log.read_text(encoding="utf-8")

    def test_worker_thread_exceptions_are_recorded(self, tmp_path: Path) -> None:
        """An exception escaping a worker thread lands in the crash log with the thread name."""
        result = _run(_THREAD_SCRIPT, tmp_path)

        assert result.returncode == 0, result.stderr[-2000:]
        log = (tmp_path / "home" / "logs" / "crash.log").read_text(encoding="utf-8")
        assert "thread 'qa-worker'" in log
        assert "RuntimeError: worker exploded" in log


def test_startup_installs_the_guard_before_qt() -> None:
    """``startup.main`` installs the guard before it creates the QApplication."""
    source = (_PROJECT_ROOT / "startup.py").read_text(encoding="utf-8")
    body = source[source.index("def main()") :]

    assert body.index("install_crash_guard()") < body.index("QApplication(sys.argv)")
