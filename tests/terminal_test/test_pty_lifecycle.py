"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

PTY lifecycle tests: the shell starts as its own session leader without ``preexec_fn`` (unsafe in a
multithreaded process), and on POSIX the master descriptor is only ever closed by the reader thread, so
it can never be closed underneath a running ``select``/``read``.
"""

from __future__ import annotations

import os
import sys
import threading

import pytest

from editor.terminal.Emulator.emulator import PtyReader, UnixPty

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="blocked: POSIX PTY backend")


@pytest.fixture
def pty(tmp_path):
    """Spawn ``sleep`` behind a PTY and clean it up afterwards."""
    backend = UnixPty()
    backend.spawn(["/bin/sh", "-c", "sleep 30"], str(tmp_path), dict(os.environ))
    yield backend
    backend.killpg()
    backend.close()


def test_child_is_its_own_session_leader(pty) -> None:
    """The child runs in a new session (``start_new_session``), like ``os.setsid`` did."""
    assert os.getsid(pty.pid) == pty.pid
    assert os.getpgid(pty.pid) == pty.pid


def test_spawn_does_not_use_preexec_fn(tmp_path, monkeypatch) -> None:
    """``preexec_fn`` is never passed to ``subprocess.Popen``."""
    import subprocess

    seen: dict = {}
    real_popen = subprocess.Popen

    def recording_popen(*args, **kwargs):
        seen.update(kwargs)
        return real_popen(*args, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", recording_popen)
    backend = UnixPty()
    backend.spawn(["/bin/sh", "-c", "exit 0"], str(tmp_path), dict(os.environ))
    backend.killpg()
    backend.close()

    assert "preexec_fn" not in seen
    assert seen.get("start_new_session") is True


def test_reader_closes_the_descriptor_itself(qapp, pty, monkeypatch) -> None:
    """Stopping the reader never closes the descriptor from the calling thread."""
    closers: list[str] = []
    real_close = pty.close

    def recording_close() -> None:
        closers.append(threading.current_thread().name)
        real_close()

    monkeypatch.setattr(pty, "close", recording_close)
    reader = PtyReader(pty)
    reader.start()

    reader.stop()
    assert all(name == "pty_reader" for name in closers), closers
    assert reader.wait(timeout=5)

    assert closers and set(closers) == {"pty_reader"}
    assert pty.fd == -1


def test_close_is_idempotent_across_threads(pty) -> None:
    """Concurrent ``close`` calls close the descriptor exactly once and never raise."""
    errors: list[BaseException] = []

    def close() -> None:
        try:
            pty.close()
        except BaseException as exc:  # noqa: BLE001 - recorded for the assertion
            errors.append(exc)

    threads = [threading.Thread(target=close) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    assert pty.fd == -1
