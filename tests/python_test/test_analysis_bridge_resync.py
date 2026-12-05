"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Analysis IPC resynchronisation tests: a real child process speaking the analysis wire protocol replies
late or with the wrong request id, and the client must never hand such a reply to a later request.
"""

from __future__ import annotations

import sys
import textwrap
from pathlib import Path

import pytest

from editor.Ironica.analysis_bridge import AnalysisProcess, AnalysisProcessError

_FAKE_SERVER = textwrap.dedent(
    """
    import pickle, struct, sys, time
    header = struct.Struct("<Q")
    stdin, stdout = sys.stdin.buffer, sys.stdout.buffer

    def read_exact(n):
        data = b""
        while len(data) < n:
            chunk = stdin.read(n - len(data))
            if not chunk:
                sys.exit(0)
            data += chunk
        return data

    while True:
        (size,) = header.unpack(read_exact(header.size))
        if size == 0:
            sys.exit(0)
        kind, request_id = pickle.loads(read_exact(size))[:2]
        if kind == "slow":
            time.sleep(1.5)
        if kind == "wrong_id":
            request_id = -1
        reply = pickle.dumps((kind, request_id, "ok"))
        stdout.write(header.pack(len(reply)) + reply)
        stdout.flush()
    """
)


@pytest.fixture
def process(tmp_path: Path, monkeypatch):
    """Return an ``AnalysisProcess`` whose child is the fake server above."""
    script = tmp_path / "fake_server.py"
    script.write_text(_FAKE_SERVER, encoding="utf-8")
    client = AnalysisProcess()
    monkeypatch.setattr(client, "_server_cmd", lambda: [sys.executable, str(script)])
    yield client
    client.shutdown()


class TestAnalysisBridgeResync:
    """Late or mismatched replies never reach a later request."""

    def test_late_reply_is_not_delivered_to_the_next_request(self, process) -> None:
        """After a timeout the next request gets its own reply, not the late one."""
        with pytest.raises(AnalysisProcessError):
            process.request(("slow", 1), timeout=0.3)

        assert process.request(("fast", 2), timeout=5) == ("fast", 2, "ok")

    def test_timeout_restarts_the_child(self, process) -> None:
        """The child that timed out is replaced by a fresh one."""
        process.request(("fast", 1), timeout=5)
        first_pid = process._proc.pid

        with pytest.raises(AnalysisProcessError):
            process.request(("slow", 2), timeout=0.3)

        assert process._proc is None
        process.request(("fast", 3), timeout=5)
        assert process._proc.pid != first_pid

    def test_reply_with_another_request_id_is_rejected(self, process) -> None:
        """A reply carrying a different request id raises and resets the child."""
        with pytest.raises(AnalysisProcessError, match="received for request 7"):
            process.request(("wrong_id", 7), timeout=5)

        assert process._proc is None
        assert process.request(("fast", 8), timeout=5) == ("fast", 8, "ok")
