"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Project-scaffold command tests: post-lifecycle steps from a project manifest run as shell commands. A
step that prints more than the pipe buffer must still finish, and cancelling or timing out a step must
stop every process it started, not only the shell.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="blocked: POSIX shell commands")


@pytest.fixture
def worker(qapp, tmp_path: Path):
    """Return a bootstrap worker targeting a temporary project folder."""
    from editor.init.project_bootstrap import ProjectBootstrapWorker

    return ProjectBootstrapWorker(
        manifest_path=str(tmp_path / "unused.yaml"),
        target_path=str(tmp_path),
        requested_project_type="test",
    )


def _python(code: str) -> str:
    """Return a shell command running *code* with the test interpreter."""
    return f'{sys.executable} -c "{code}"'


def _alive(pid: int) -> bool:
    """Return ``True`` while process *pid* exists and is not a zombie."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8") as handle:
            return handle.read().split()[2] != "Z"
    except OSError:
        return True


def _wait_for_pid(pid_file: Path, deadline: float = 10.0) -> int:
    """Return the pid written to *pid_file* by a background step."""
    end = time.monotonic() + deadline
    while time.monotonic() < end:
        text = pid_file.read_text(encoding="utf-8").strip() if pid_file.exists() else ""
        if text:
            return int(text)
        time.sleep(0.05)
    raise AssertionError("the step never started its child process")


def _wait_until_dead(pid: int, deadline: float = 10.0) -> bool:
    """Return ``True`` once process *pid* is gone, ``False`` after *deadline* seconds."""
    end = time.monotonic() + deadline
    while time.monotonic() < end:
        if not _alive(pid):
            return True
        time.sleep(0.05)
    return False


class TestProjectBootstrapCommands:
    """Post-lifecycle commands never deadlock and never leave processes behind."""

    def test_large_output_finishes_and_is_captured(self, worker, tmp_path: Path) -> None:
        """Megabytes on both pipes do not block the step."""
        command = _python("import sys; sys.stdout.write('o' * 2_000_000); sys.stderr.write('e' * 1_000_000)")
        started = time.monotonic()

        stdout, stderr, code = worker._run_cancellable(command, cwd=str(tmp_path), timeout=60)

        assert code == 0
        assert len(stdout) == 2_000_000 and len(stderr) == 1_000_000
        assert time.monotonic() - started < 30

    def test_cancel_stops_the_whole_process_tree(self, worker, tmp_path: Path) -> None:
        """Cancelling stops a grandchild started by the shell command."""
        from editor.init.project_bootstrap import CancellationRequested

        pid_file = tmp_path / "child.pid"
        command = f"sleep 60 & echo $! > {pid_file}; wait"
        threading.Timer(0.5, worker.request_cancel).start()

        with pytest.raises(CancellationRequested):
            worker._run_cancellable(command, cwd=str(tmp_path), timeout=60)

        assert _wait_until_dead(_wait_for_pid(pid_file)), "the step's child kept running after cancel"

    def test_timeout_stops_the_whole_process_tree(self, worker, tmp_path: Path) -> None:
        """A timed-out step leaves no child process running."""
        pid_file = tmp_path / "child.pid"
        command = f"sleep 60 & echo $! > {pid_file}; wait"

        with pytest.raises(TimeoutError):
            worker._run_cancellable(command, cwd=str(tmp_path), timeout=1)

        assert _wait_until_dead(_wait_for_pid(pid_file)), "the step's child kept running after timeout"

    def test_exit_code_and_output_are_reported(self, worker, tmp_path: Path) -> None:
        """A failing step reports its exit code and both streams."""
        stdout, stderr, code = worker._run_cancellable(
            "echo out; echo err 1>&2; exit 3", cwd=str(tmp_path), timeout=30
        )

        assert (stdout.strip(), stderr.strip(), code) == ("out", "err", 3)
