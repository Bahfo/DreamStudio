"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Commit-statistics loader tests: sweeping the mouse across many history rows must not start one thread
and one ``git`` process per row. The statistics function is replaced by a slow recorder (a mocked
collection: only ``git`` is fake, the loader's threading and Qt signal delivery are real).
"""

from __future__ import annotations

import threading
import time

from editor.utils.git_control import commit_popup
from editor.utils.git_control.commit_popup import CommitStatsLoader


def _info(index: int) -> dict:
    return {"sha": f"{index:040x}", "parents": []}


def _pump_until(qapp, condition, timeout: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if condition():
            return True
        time.sleep(0.01)
    return False


def test_many_requests_use_one_thread_and_a_bounded_queue(qapp, monkeypatch) -> None:
    """Twenty quick requests run one at a time, drop stale ones and still answer the newest."""
    computed: list[str] = []
    threads: set[str] = set()
    running = {"now": 0, "max": 0}
    lock = threading.Lock()

    def slow_stats(_root, sha, _parents):
        with lock:
            running["now"] += 1
            running["max"] = max(running["max"], running["now"])
            threads.add(threading.current_thread().name)
        time.sleep(0.05)
        with lock:
            running["now"] -= 1
            computed.append(sha)
        return {"files": 1, "added": 1, "removed": 0}

    monkeypatch.setattr(commit_popup, "compute_commit_stats", slow_stats)
    loader = CommitStatsLoader()
    before = threading.active_count()

    for index in range(20):
        assert loader.request("/repo", _info(index)) is None
    assert threading.active_count() <= before + 1

    newest = _info(19)["sha"]
    assert _pump_until(qapp, lambda: loader.cached(newest) is not None)
    _pump_until(qapp, lambda: not loader._queue.items and running["now"] == 0, timeout=2)

    assert running["max"] == 1
    assert threads == {"DreamStudio-CommitStats"}
    assert len(computed) <= 1 + CommitStatsLoader.MAX_QUEUED
    assert loader.request("/repo", _info(19)) == {"files": 1, "added": 1, "removed": 0}
    loader.deleteLater()
    qapp.processEvents()


def test_worker_stops_when_the_loader_is_destroyed(qapp, monkeypatch) -> None:
    """Deleting the loader ends its worker thread."""
    monkeypatch.setattr(
        commit_popup, "compute_commit_stats", lambda *_args: {"files": 0, "added": 0, "removed": 0}
    )
    loader = CommitStatsLoader()
    loader.request("/repo", _info(1))
    worker = loader._worker
    _pump_until(qapp, lambda: loader.cached(_info(1)["sha"]) is not None)

    loader.deleteLater()
    from PyQt6.QtCore import QCoreApplication, QEvent

    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    worker.join(timeout=5)

    assert not worker.is_alive()
