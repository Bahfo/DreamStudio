"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tests for while-typing (unsaved buffer) diagnostics in the Problems panel.
"""

from __future__ import annotations

import pytest

from editor.analysis.router import DiagnosticRouter
from editor.analysis.types import Problem

_SUFFIX = ".livetest"


def _problem(path: str, message: str, line: int = 1) -> Problem:
    """Return one error-level problem for *path*."""
    return Problem(
        file_path=path,
        severity="error",
        message=message,
        line=line,
        column=1,
        source="test",
        code="T1",
        end_line=line,
        end_column=4,
    )


class _FastOnlyBackend:
    """Backend with only the fast buffer pass."""

    def supported_extensions(self) -> tuple[str, ...]:
        """Handle the test suffix only."""
        return (_SUFFIX,)

    def analyze_file(self, path, content, root):
        """Analyze a saved file."""
        return []

    def analyze_buffer(self, path, content, root):
        """Report one problem per buffer containing ``bad``."""
        return [_problem(path, "fast")] if "bad" in content else []

    def scan_workspace(self, root):
        """No workspace results."""
        return []


class _SemanticBackend(_FastOnlyBackend):
    """Backend that also offers the slow semantic pass."""

    def analyze_buffer_semantic(self, path, content, root):
        """Report one semantic problem."""
        return [_problem(path, "semantic", line=2)]


@pytest.fixture
def backend_slot():
    """Register a test backend and restore the router afterwards."""
    saved = dict(DiagnosticRouter._backends)

    def install(backend):
        DiagnosticRouter._backends.pop(_SUFFIX, None)
        DiagnosticRouter.register(backend)

    yield install
    DiagnosticRouter._backends.clear()
    DiagnosticRouter._backends.update(saved)


class TestRouterSemanticPass:
    """Tests for :meth:`DiagnosticRouter.analyze_buffer_semantic`."""

    def test_backend_without_semantic_pass_returns_nothing(self, backend_slot):
        """Backends lacking the slow pass are skipped, not errors."""
        backend_slot(_FastOnlyBackend())

        assert DiagnosticRouter.analyze_buffer_semantic(f"a{_SUFFIX}", "bad") == []

    def test_semantic_pass_is_delegated(self, backend_slot):
        """Backends offering the slow pass get the buffer."""
        backend_slot(_SemanticBackend())

        problems = DiagnosticRouter.analyze_buffer_semantic(f"a{_SUFFIX}", "bad")

        assert [p.message for p in problems] == ["semantic"]


class TestLiveResultsSurviveTheSemanticPass:
    """The semantic phase of a live parse never erases the fast phase."""

    @staticmethod
    def _run_live(qapp, widget, path: str, text: str) -> None:
        """Run one live parse synchronously and deliver its signals."""
        from editor.debugger.problems_widget import _LiveParseThread

        widget._live_gen += 1
        revision = widget._store.note_buffer_change(path)
        widget._store.mark_dirty(path)
        thread = _LiveParseThread(
            path, text, widget._live_gen, "", revision, semantic=True
        )
        received: list[tuple] = []
        thread.live_done.connect(lambda *args: received.append(args))
        thread.run()
        for args in received:
            widget._on_live_done(*args)
        qapp.processEvents()

    def test_fast_results_remain_after_an_empty_semantic_pass(
        self, qapp, backend_slot, tmp_path
    ):
        """An unsaved buffer keeps its fast diagnostics (no wipe to empty)."""
        from editor.debugger.problems_widget import ProblemsWidget

        backend_slot(_FastOnlyBackend())
        widget = ProblemsWidget()
        path = str(tmp_path / f"buffer{_SUFFIX}")

        self._run_live(qapp, widget, path, "bad")

        assert [p.message for p in widget.problems_for(path)] == ["fast"]

    def test_semantic_results_are_added_alongside_fast_results(
        self, qapp, backend_slot, tmp_path
    ):
        """Both passes are visible for the same unsaved revision."""
        from editor.debugger.problems_widget import ProblemsWidget

        backend_slot(_SemanticBackend())
        widget = ProblemsWidget()
        path = str(tmp_path / f"buffer{_SUFFIX}")

        self._run_live(qapp, widget, path, "bad")

        assert sorted(p.message for p in widget.problems_for(path)) == [
            "fast",
            "semantic",
        ]

    def test_semantic_pass_releases_the_busy_flag(self, qapp, backend_slot, tmp_path):
        """A finished semantic pass lets the next edit run another one."""
        from editor.debugger.problems_widget import ProblemsWidget

        backend_slot(_FastOnlyBackend())
        widget = ProblemsWidget()
        widget._semantic_busy = True
        path = str(tmp_path / f"buffer{_SUFFIX}")

        self._run_live(qapp, widget, path, "bad")

        assert widget._semantic_busy is False
