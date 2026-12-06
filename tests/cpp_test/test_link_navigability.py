"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Ctrl+hover link checks for the C++ provider: ``CppProvider.is_navigable`` must answer from the
active translation unit alone (never the slow cross-unit definition search), treat a missing
translation unit as "unknown" rather than "not a link", and never read editor widgets off the
GUI thread.
"""

from __future__ import annotations

import re
import textwrap
import threading
from pathlib import Path

import pytest

from editor.Ironica.plugins.cpp.intellisense import args as cpp_args
from editor.Ironica.plugins.cpp.intellisense import headers
from editor.Ironica.plugins.cpp.navigation.engine import NavigationEngine
from editor.Ironica.plugins.cpp.provider import CppProvider

SOURCE = """
    #include "api.h"

    struct Widget {
        int size;
    };

    int main() {
        Widget widget;
        int total = widget.size + compute(2);
        return total;
    }
"""

HEADER = """
    #pragma once
    int compute(int value);
"""


@pytest.fixture(autouse=True)
def _clear_header_caches():
    """Keep global header/model caches from leaking between tests."""
    headers._resolved.clear()
    headers._unresolved.clear()
    cpp_args._MODEL_CACHE.clear()
    yield
    headers._resolved.clear()
    headers._unresolved.clear()
    cpp_args._MODEL_CACHE.clear()


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """Write a small project whose ``compute`` is declared but defined nowhere.

    Returns:
        Path of the main source file.
    """
    (tmp_path / "api.h").write_text(textwrap.dedent(HEADER).lstrip(), encoding="utf-8")
    source = tmp_path / "main.cpp"
    source.write_text(textwrap.dedent(SOURCE).lstrip(), encoding="utf-8")
    return source


def _position(text: str, marker: str, token: str) -> tuple[int, int]:
    """Return the zero-based ``(line, col)`` of *token* on the line containing *marker*."""
    for index, line in enumerate(text.splitlines()):
        if marker in line:
            match = re.search(rf"\b{re.escape(token)}\b", line)
            assert match is not None, f"{token!r} not on {line!r}"
            return index, match.start()
    raise AssertionError(f"{marker!r} not found")


def _navigable(provider: CppProvider, path: Path, marker: str, token: str):
    """Ask *provider* whether *token* on the *marker* line is a link."""
    text = path.read_text(encoding="utf-8")
    line, col = _position(text, marker, token)
    return provider.is_navigable(text, line, col, str(path))


class TestCppLinkNavigability:
    """``is_navigable`` mirrors what Go to Definition can reach, cheaply."""

    def test_references_and_declarations_are_links(self, project: Path):
        """Types, members, variables and declared functions are navigable."""
        provider = CppProvider()
        provider._file_path = str(project)
        assert _navigable(provider, project, "Widget widget;", "Widget") is True
        assert _navigable(provider, project, "int total", "size") is True
        assert _navigable(provider, project, "return total", "total") is True
        assert _navigable(provider, project, "int total", "compute") is True
        assert _navigable(provider, project, "struct Widget", "Widget") is True

    def test_keywords_are_not_links(self, project: Path):
        """Keywords resolve to no symbol and are never links."""
        provider = CppProvider()
        provider._file_path = str(project)
        assert _navigable(provider, project, "return total", "return") is False

    def test_include_of_existing_header_is_a_link(self, project: Path):
        """An ``#include`` of a header that exists is navigable."""
        provider = CppProvider()
        provider._file_path = str(project)
        assert _navigable(provider, project, '#include "api.h"', "api") is True

    def test_never_runs_cross_unit_search(self, project: Path, monkeypatch):
        """The link check must not fall back to the slow project-wide search."""

        def forbidden(*_args, **_kwargs):
            raise AssertionError("_find_in_units called by the link check")

        monkeypatch.setattr(NavigationEngine, "_find_in_units", forbidden)
        provider = CppProvider()
        provider._file_path = str(project)
        assert _navigable(provider, project, "int total", "compute") is True

    def test_missing_translation_unit_is_unknown(self, project: Path, monkeypatch):
        """Without a translation unit the answer is ``None`` (retry), not ``False``."""
        monkeypatch.setattr(
            NavigationEngine,
            "_active_translation_unit",
            lambda self, ctx: (None, str(project)),
        )
        provider = CppProvider()
        provider._file_path = str(project)
        assert _navigable(provider, project, "Widget widget;", "Widget") is None

    def test_engine_failure_is_unknown(self, project: Path, monkeypatch):
        """An exception inside the engine yields ``None`` instead of a cached negative."""

        def boom(self, ctx):
            raise RuntimeError("libclang busy")

        monkeypatch.setattr(NavigationEngine, "has_navigation_target", boom)
        provider = CppProvider()
        provider._file_path = str(project)
        assert _navigable(provider, project, "Widget widget;", "Widget") is None

    def test_off_gui_thread_does_not_snapshot_widgets(self, project: Path, monkeypatch):
        """Called from a worker thread, the check never reads editor widgets."""
        import editor.Ironica.plugins.cpp.provider as provider_module

        calls: list[str] = []

        def snapshot(_tab_editor):
            calls.append(threading.current_thread().name)
            return ()

        monkeypatch.setattr(provider_module, "collect_modified_buffers", snapshot)
        provider = CppProvider()
        provider._file_path = str(project)
        provider._tab_editor = object()

        results: list = []
        worker = threading.Thread(
            target=lambda: results.append(
                _navigable(provider, project, "Widget widget;", "Widget")
            ),
            name="goto-link-resolver",
        )
        worker.start()
        worker.join(60)
        assert results == [True]
        assert calls == [], f"widgets were read off the GUI thread: {calls}"
