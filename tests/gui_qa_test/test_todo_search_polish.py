"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

TODO Search panel presentation: consistent control heights, a primary search button, a muted
status line, a bordered results area, TODO rows in the theme's TODO colour with muted line numbers
and folders, and roomier spacing under the classic chrome.
"""

import os

import pytest
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QMainWindow

from harness import pump

from editor.base.chrome_style import CHROME_CLASSIC, CHROME_MODERN
from editor.utils.tools.todo_search import TODOSearch, TODOTree
from editor.widgets.QSecondaryTextDelegate import ROLE_SECONDARY

pytestmark = [pytest.mark.gui]

THEME_TODO_COLORS = {"dark": "#A8C023", "light": "#008DDE"}


@pytest.fixture(params=sorted(THEME_TODO_COLORS))
def themed(request, qapp, tmp_path):
    """A shown TODO panel styled with one theme and holding fake results."""
    from pathlib import Path

    window = QMainWindow()
    qss = Path(__file__).resolve().parents[2] / "editor" / "qss" / f"{request.param}.qss"
    window.setStyleSheet(qss.read_text())
    panel = TODOSearch()
    root = str(tmp_path)
    panel._base_dir = root
    panel._scanned_root = root
    panel._results = [
        (os.path.join(root, "pkg", "a.py"), 3, "# TODO: wire the cache"),
        (os.path.join(root, "pkg", "a.py"), 41, "# TODO: unicode paths"),
        (os.path.join(root, "b.cpp"), 12, "// TODO: free the buffer"),
    ]
    window.setCentralWidget(panel)
    window.resize(380, 460)
    window.show()
    panel._sync_type_combo()
    panel._render()
    pump(qapp, 30)
    yield request.param, panel
    window.close()
    window.deleteLater()
    pump(qapp, 20)


def _file_row(panel, name):
    """Return the file row named *name*."""
    tree = panel.tree
    return next(
        tree.topLevelItem(i) for i in range(tree.topLevelItemCount())
        if tree.topLevelItem(i).text(0) == name
    )


def test_controls_share_one_height(themed):
    """Path, scan button, filter and type selector are all 26 px tall."""
    _theme, panel = themed
    heights = {w.height() for w in (panel.path_input, panel.scan_btn, panel.filter_input,
                                    panel.type_combo)}
    assert heights == {26}


def test_search_button_is_the_primary_action(themed):
    """The scan button is the default (primary) button with its own style hook."""
    _theme, panel = themed
    assert panel.scan_btn.objectName() == "TODOSearchScanButton"
    assert panel.scan_btn.isDefault()


def test_results_sit_in_a_bordered_area(themed):
    """The tree lives in the results frame, below the status line."""
    _theme, panel = themed
    assert isinstance(panel.tree, TODOTree)
    assert panel.tree.parentWidget() is panel._results_frame


def test_rows_use_theme_colours(themed):
    """TODO text uses the theme's TODO colour; counts and line numbers the muted colour."""
    theme, panel = themed
    header = _file_row(panel, "a.py")
    todo = header.child(0)
    assert panel.tree.todoColor == QColor(THEME_TODO_COLORS[theme])
    assert todo.foreground(0).color() == QColor(THEME_TODO_COLORS[theme])
    muted = panel.tree.secondaryColor
    assert todo.foreground(1).color() == muted
    assert header.foreground(1).color() == muted


def test_file_rows_show_their_folder(themed):
    """A file row shows its folder relative to the workspace (none for the root)."""
    _theme, panel = themed
    assert _file_row(panel, "a.py").data(0, ROLE_SECONDARY) == "pkg"
    assert not _file_row(panel, "b.cpp").data(0, ROLE_SECONDARY)


def test_texts_are_unchanged(themed):
    """Row texts, counts and line numbers keep their values."""
    _theme, panel = themed
    header = _file_row(panel, "a.py")
    assert header.text(1) == "2"
    assert [header.child(i).text(0) for i in range(2)] == ["# TODO: wire the cache",
                                                           "# TODO: unicode paths"]
    assert [header.child(i).text(1) for i in range(2)] == ["3", "41"]


def test_classic_chrome_is_not_condensed(themed):
    """Under the classic chrome the rows keep 6 px spacing and an 8 px inset."""
    _theme, panel = themed
    panel.set_chrome_style(CHROME_CLASSIC)
    assert panel._frame_layout.spacing() == 6
    rows = [panel._frame_layout.itemAt(i).layout() for i in range(panel._frame_layout.count())]
    rows = [row for row in rows if row is not None]
    assert rows and all(row.contentsMargins().left() == 8 for row in rows)
    panel.set_chrome_style(CHROME_MODERN)
    assert panel._header_row.contentsMargins().left() == 8
