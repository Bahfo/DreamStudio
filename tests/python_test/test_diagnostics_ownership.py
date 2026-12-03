"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tests that the Jedi diagnostics manager leaves editors painted by the Problems panel alone.
"""

from __future__ import annotations

import pytest

from editor.Ironica.plugins.python.jedi_worker import DiagnosticManager
from editor.Ironica.process_manager import process_manager


class _RecordingWorker:
    """Worker double that records submitted requests."""

    def __init__(self) -> None:
        self.requests: list[tuple] = []

    def process(self, request_id: int, source: str, file_path: str | None) -> None:
        """Record one submission."""
        self.requests.append((request_id, source, file_path))

    def shutdown(self) -> None:
        """Accept the shutdown call."""


@pytest.fixture
def manager(qapp, fake_editor, monkeypatch):
    """Yield a manager bound to *fake_editor* with a recording worker."""
    monkeypatch.setattr(process_manager, "release", lambda owner_id: None)
    created = DiagnosticManager(editor=fake_editor, file_path="/tmp/module.py")
    worker = _RecordingWorker()
    created._worker = worker
    yield created, worker
    created.shutdown()


class TestProblemsPanelOwnership:
    """The Problems panel is the single squiggle painter for editors it tracks."""

    def test_owned_editor_is_not_submitted(self, manager, fake_editor):
        """No subprocess round-trip is made for an editor the panel paints."""
        diagnostics, worker = manager
        fake_editor._diagnostics_owner = "problems"
        fake_editor.set_source("if x\n")

        diagnostics._on_debounce_fired()

        assert worker.requests == []

    def test_owned_editor_is_not_repainted(self, manager, fake_editor):
        """A late result never overwrites the panel's underlines."""
        diagnostics, _worker = manager
        fake_editor._diagnostics_owner = "problems"

        diagnostics._apply_results(0, [{"line": 1, "start_col": 0, "end_col": 2}])

        assert fake_editor.range_setter_calls == 0

    def test_unowned_editor_is_still_painted(self, manager, fake_editor):
        """Without the panel, the manager keeps painting syntax errors."""
        diagnostics, worker = manager
        fake_editor.set_source("if x\n")

        diagnostics._on_debounce_fired()
        diagnostics._apply_results(
            diagnostics._request_counter,
            [{"line": 1, "start_col": 0, "end_col": 2}],
        )

        assert len(worker.requests) == 1
        assert fake_editor.range_setter_calls == 1
