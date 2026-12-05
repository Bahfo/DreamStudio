"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Source-control worker teardown tests: a changed-files scan runs on a worker thread. Destroying the panel
while that scan is still running (closing a window) must not crash the process, and results must only
reach the panel that asked for them. The scan is slowed down by wrapping ``return_repository`` (a mocked
collection: only the delay is fake, the panel, worker thread and Qt delivery are real).
"""

from __future__ import annotations

import subprocess
import threading
import time
from pathlib import Path

import pytest
from PyQt6.QtCore import QCoreApplication, QEvent

from editor.utils.git_control import git_control
from editor.utils.git_control import source_control


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """Create a repository with one modified tracked file."""
    env = {"GIT_AUTHOR_NAME": "QA", "GIT_AUTHOR_EMAIL": "qa@example.com"}
    env.update({"GIT_COMMITTER_NAME": "QA", "GIT_COMMITTER_EMAIL": "qa@example.com", "HOME": str(tmp_path)})
    path = tmp_path / "repo"
    path.mkdir()
    for args in (["init", "-q"], ["config", "commit.gpgsign", "false"]):
        subprocess.run(["git", *args], cwd=path, env=env, check=True)
    (path / "a.txt").write_text("1\n", encoding="utf-8")
    subprocess.run(["git", "add", "a.txt"], cwd=path, env=env, check=True)
    subprocess.run(["git", "commit", "-qm", "init"], cwd=path, env=env, check=True)
    (path / "a.txt").write_text("1\n2\n", encoding="utf-8")
    return path


def _slow_repository(monkeypatch, started: threading.Event, release: threading.Event) -> None:
    """Make every worker scan wait for *release* after it starts."""
    real = git_control.return_repository

    def slow(path):
        if threading.current_thread().name == "DreamStudio-VcsPanel":
            started.set()
            release.wait(10)
        return real(path)

    monkeypatch.setattr(git_control, "return_repository", slow)


def _pump(qapp, seconds: float) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.01)


def test_destroying_the_panel_during_a_scan_is_safe(qapp, repo: Path, monkeypatch) -> None:
    """The worker finishes after its panel is gone without touching the dead panel."""
    started, release = threading.Event(), threading.Event()
    panel = source_control.GitVersionControl()
    panel._root_path = str(repo)
    _slow_repository(monkeypatch, started, release)

    panel._reload_changed_files()
    assert started.wait(5)
    thread = panel._status_thread
    panel.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    release.set()
    thread.join(10)
    _pump(qapp, 0.3)

    assert not thread.is_alive()


def test_results_only_reach_the_requesting_panel(qapp, repo: Path) -> None:
    """A second panel ignores the payload addressed to the first one."""
    first = source_control.GitVersionControl()
    second = source_control.GitVersionControl()
    received: list[str] = []
    first._on_changed_files_loaded = lambda payload: received.append("first")
    second._on_changed_files_loaded = lambda payload: received.append("second")
    first._root_path = str(repo)

    first._reload_changed_files()
    first._status_thread.join(10)
    _pump(qapp, 0.3)

    assert received == ["first"]
    assert not first._status_reload_running
    for panel in (first, second):
        panel.deleteLater()
    qapp.processEvents()


def test_stale_scan_does_not_overwrite_a_newer_refresh(qapp, repo: Path) -> None:
    """A worker scan that started before a synchronous refresh is dropped when it lands later."""
    panel = source_control.GitVersionControl()
    rendered: list[list] = []
    panel._render_changed_files = lambda files, error="": rendered.append([f["path"] for f in files])
    panel._repo = git_control.return_repository(str(repo))

    stale_load = next(panel._load_counter)
    panel._load_changed_files()
    panel._on_changed_files_loaded({"has_repo": True, "files": [{"path": "stale.txt"}], "load": stale_load})
    newer_load = next(panel._load_counter)
    panel._on_changed_files_loaded({"has_repo": True, "files": [{"path": "fresh.txt"}], "load": newer_load})

    assert rendered == [["a.txt"], ["fresh.txt"]]
    panel.deleteLater()
    qapp.processEvents()
