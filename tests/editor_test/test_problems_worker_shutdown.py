"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Problems panel worker shutdown tests: destroying the panel or quitting the application while a
workspace index is still walking must not abort the process ("QThread: Destroyed while thread is
still running"), and a cancelled worker must stop early and publish nothing. The walk is slowed down by
wrapping ``index_python_files`` (only the delay is fake; the panel, worker thread and Qt delivery are
real).
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest
from PyQt6.QtCore import QCoreApplication, QEvent, Qt

from editor.analysis import walker
from editor.debugger.problems import workers
from editor.debugger.problems.workers import _IndexThread

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _slow_index(
    monkeypatch, started: threading.Event, release: threading.Event
) -> None:
    """Make the worker walk block until *release* or until the worker is interrupted."""
    real = walker.index_python_files

    def slow(root, known=None, seen=None, project_root=None, cancelled=None):
        started.set()
        while not release.is_set():
            if cancelled is not None and cancelled():
                return [], 0
            time.sleep(0.01)
        return real(root, known, seen, project_root=project_root, cancelled=cancelled)

    monkeypatch.setattr(walker, "index_python_files", slow)


def _pump(qapp, seconds: float) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.01)


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    """Create a tiny Python workspace."""
    root = tmp_path / "ws"
    root.mkdir()
    (root / "a.py").write_text("x = 1\n", encoding="utf-8")
    return root


def _start_index(widget, root: Path) -> _IndexThread:
    widget._scan_root = str(root)
    widget._pending_index = (str(root), widget._scan_gen, False)
    widget._start_pending_index()
    return widget._index_thread


def test_workers_are_created_without_a_qt_parent(qapp, workspace, monkeypatch) -> None:
    """A worker never belongs to the panel, so destroying the panel cannot destroy it."""
    from editor.debugger.problems import ProblemsWidget

    started, release = threading.Event(), threading.Event()
    _slow_index(monkeypatch, started, release)
    widget = ProblemsWidget()
    thread = _start_index(widget, workspace)
    try:
        assert started.wait(5)
        assert thread.parent() is None
        assert thread in workers._reaper().workers(widget)
    finally:
        release.set()
        widget.stop_scanning()


def test_stop_scanning_interrupts_a_running_index(qapp, workspace, monkeypatch) -> None:
    """``stop_scanning`` cancels the walk instead of timing out on it."""
    from editor.debugger.problems import ProblemsWidget

    started, release = threading.Event(), threading.Event()
    _slow_index(monkeypatch, started, release)
    widget = ProblemsWidget()
    thread = _start_index(widget, workspace)
    received = []
    thread.indexed.connect(lambda *args: received.append(args))
    assert started.wait(5)

    begin = time.monotonic()
    widget.stop_scanning()
    elapsed = time.monotonic() - begin
    _pump(qapp, 0.2)

    assert elapsed < 2.0
    assert workers._reaper().workers(widget) == []
    assert received == []
    release.set()


def test_destroying_the_panel_during_an_index_is_safe(
    qapp, workspace, monkeypatch
) -> None:
    """The worker finishes after its panel is gone and its late emit is dropped."""
    from editor.debugger.problems import ProblemsWidget

    started, release = threading.Event(), threading.Event()
    _slow_index(monkeypatch, started, release)
    widget = ProblemsWidget()
    thread = _start_index(widget, workspace)
    assert started.wait(5)

    widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    release.set()
    assert thread.wait(5000)
    _pump(qapp, 0.3)

    assert thread not in workers._reaper().workers()


class _InterruptedIndex(_IndexThread):
    """Index worker that is interrupted while running, then tries to publish."""

    def run(self) -> None:
        self.requestInterruption()
        self._safe_emit("indexed", self._gen, [], 0, set())


def test_safe_emit_drops_results_after_interruption(qapp) -> None:
    """An interrupted worker publishes nothing."""
    thread = _InterruptedIndex("", None, 1)
    received = []
    thread.indexed.connect(
        lambda *args: received.append(args), type=Qt.ConnectionType.DirectConnection
    )
    thread.start()
    assert thread.wait(5000)
    _pump(qapp, 0.1)

    assert received == []


def test_index_python_files_stops_when_cancelled(workspace: Path) -> None:
    """A cancelled walk returns before visiting any directory."""
    entries, skipped = walker.index_python_files(str(workspace), cancelled=lambda: True)

    assert (entries, skipped) == ([], 0)


def test_index_python_files_without_cancel_still_indexes(workspace: Path) -> None:
    """The default walk is unchanged."""
    entries, _skipped = walker.index_python_files(str(workspace))

    assert [os.path.basename(path) for path, _m, _s in entries] == ["a.py"]


def test_quitting_during_an_index_does_not_abort(workspace: Path) -> None:
    """Regression for crash.log: quitting mid-walk exits cleanly instead of ``Aborted (core dumped)``."""
    script = textwrap.dedent(f"""
        import sys, threading, time
        sys.path.insert(0, {str(_REPO_ROOT)!r})
        from PyQt6.QtCore import QTimer
        from PyQt6.QtWidgets import QApplication, QWidget
        app = QApplication(sys.argv)
        from editor.analysis import walker
        started = threading.Event()

        def slow(root, known=None, seen=None, project_root=None, cancelled=None):
            started.set()
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                if cancelled is not None and cancelled():
                    break
                time.sleep(0.01)
            return [], 0

        walker.index_python_files = slow
        from editor.debugger.problems import ProblemsWidget
        window = QWidget()
        widget = ProblemsWidget(window)
        widget._scan_root = {str(workspace)!r}
        widget._pending_index = ({str(workspace)!r}, 1, False)
        widget._start_pending_index()

        def finish():
            started.wait(5)
            window.deleteLater()
            QTimer.singleShot(50, app.quit)

        QTimer.singleShot(50, finish)
        app.exec()
        del window, widget
        print("CLEAN-EXIT")
        """)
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
    assert "CLEAN-EXIT" in result.stdout
    assert "Destroyed while thread" not in result.stderr
