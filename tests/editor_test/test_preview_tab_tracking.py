"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

HTML preview tab tracking tests: a preview is remembered by its widget, so closing an earlier tab (which
shifts every later tab index) must not make the editor lose or duplicate an open preview. The web view
is replaced by a plain widget (a mocked collection: only QtWebEngine is fake, the tab editor is real).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PyQt6.QtWidgets import QWidget


class _FakeViewer(QWidget):
    """Lightweight stand-in for ``WebViewer``."""

    def __init__(self, file: str, parent=None) -> None:
        super().__init__(parent)
        self.file = file


@pytest.fixture
def tabs(qapp, tab_editor_parent, monkeypatch):
    """Return a real tab editor whose previews are fake viewers."""
    from editor.Ironica import tab_editor as tab_editor_module
    from editor.Ironica.tab_editor import DreamTabbedEditor

    monkeypatch.setattr(tab_editor_module, "_webviewer_cls", lambda: _FakeViewer)
    editor = DreamTabbedEditor(tab_editor_parent)
    yield editor
    editor.deleteLater()
    qapp.processEvents()


def _open_html(tabs, path: Path) -> QWidget:
    """Open *path* and mark its editor as HTML; return the tab widget."""
    path.write_text("<p>x</p>\n", encoding="utf-8")
    tabs.open_file_by_path(str(path))
    widget = tabs.currentWidget()
    tabs._unwrap_code_editor(widget).current_lang = "html"
    return widget


def _previews(tabs) -> list[_FakeViewer]:
    return [tabs.widget(i) for i in range(tabs.count()) if isinstance(tabs.widget(i), _FakeViewer)]


def test_preview_survives_closing_an_earlier_tab(tabs, temp_workspace: Path) -> None:
    """After an earlier tab closes, re-opening a preview focuses the existing one."""
    first = _open_html(tabs, temp_workspace / "a.html")
    tabs.open_preview_tab()
    second = _open_html(tabs, temp_workspace / "b.html")
    tabs.open_preview_tab()
    second_preview = tabs.currentWidget()
    assert len(_previews(tabs)) == 2

    tabs.close_editor(tabs.indexOf(first))
    tabs.setCurrentIndex(tabs.indexOf(second))
    tabs.open_preview_tab()

    assert tabs.currentWidget() is second_preview
    assert len(_previews(tabs)) == 2


def test_closed_preview_is_forgotten(tabs, temp_workspace: Path) -> None:
    """Closing a preview tab and asking again opens a fresh preview."""
    source = _open_html(tabs, temp_workspace / "c.html")
    tabs.open_preview_tab()
    tabs.close_editor(tabs.indexOf(tabs.currentWidget()))
    assert _previews(tabs) == []

    tabs.setCurrentIndex(tabs.indexOf(source))
    tabs.open_preview_tab()

    assert len(_previews(tabs)) == 1
    assert isinstance(tabs.currentWidget(), _FakeViewer)
