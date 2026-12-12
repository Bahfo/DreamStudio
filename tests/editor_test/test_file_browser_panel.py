"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Regression tests for the breadcrumb folder panel above the code editor: explorer icons, size that
follows the visible rows up to 600 px, theme colors shared with the IDE's context menus, and files
opened in the tab editor on double click.
"""

from __future__ import annotations

import os
import re
import time
from pathlib import Path

import pytest
from PyQt6.QtCore import QFileInfo, QSize, Qt
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import QApplication, QVBoxLayout, QWidget

pytestmark = [pytest.mark.unit, pytest.mark.regression]

QSS_DIR = Path(__file__).resolve().parents[2] / "editor" / "qss"
THEMES = (
    "dark", "acrylic", "light_hc", "dark_hc", "davy", "light", "material_light", "monokai",
    "material_dark", "moses", "solarized_light", "solarized_dark",
)


class _TabHost(QWidget):
    """Stand-in for the tab editor: records ``open_file_by_path`` calls and owns the workspace."""

    def __init__(self, workspace: str) -> None:
        super().__init__()
        self.currentDirectory = workspace
        self.opened: list[str] = []
        self.resize(900, 300)

    def open_file_by_path(self, path: str) -> None:
        """Record *path* as opened."""
        self.opened.append(path)


def _wait_until(qapp, predicate, timeout: float = 5.0) -> bool:
    """Pump events until *predicate* holds or *timeout* seconds pass.

    Args:
        qapp: Live QApplication instance.
        predicate: Callable returning ``True`` once the condition is met.
        timeout: Maximum number of seconds to wait.

    Returns:
        Whether the predicate became true.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    qapp.processEvents()
    return predicate()


@pytest.fixture
def project(tmp_path):
    """Create a small project: ``src/main.py``, ``src/util.cpp`` and ``src/pkg/inner.md``."""
    src = tmp_path / "src"
    (src / "pkg").mkdir(parents=True)
    (src / "main.py").write_text("print('hi')\n")
    (src / "util.cpp").write_text("int main() {}\n")
    (src / "pkg" / "inner.md").write_text("# inner\n")
    return tmp_path


@pytest.fixture
def browser(qapp, project):
    """Return a shown ``FileBrowser`` for ``src/main.py`` inside a fake tab editor."""
    from editor.Ironica.supportive.file_browser import FileBrowser

    host = _TabHost(str(project))
    layout = QVBoxLayout(host)
    widget = FileBrowser(host, opened_file=str(project / "src" / "main.py"))
    layout.addWidget(widget)
    host.show()
    qapp.processEvents()
    yield widget
    panel = widget.folder_panel()
    if panel is not None:
        panel.close()
    host.close()
    host.deleteLater()
    qapp.processEvents()


def _segment(browser, name: str):
    """Return the breadcrumb button labelled *name*."""
    return next(btn for btn in browser._buttons if btn.text() == name)


def _open_src_panel(qapp, browser):
    """Open the panel of the ``src`` segment and wait for its rows to load."""
    panel = browser._open_context_menu(_segment(browser, "src"))
    assert panel is not None
    root = panel.tree.rootIndex()
    assert _wait_until(qapp, lambda: panel.model.rowCount(root) == 3)
    panel.fit_to_contents()
    return panel


def _row(panel, name: str, parent=None):
    """Return the model index of the entry *name* under *parent* (the panel's root by default)."""
    parent = panel.tree.rootIndex() if parent is None else parent
    for row in range(panel.model.rowCount(parent)):
        index = panel.model.index(row, 0, parent)
        if panel.model.fileName(index) == name:
            return index
    raise AssertionError(f"{name} not listed")


def _same_icon(left, right) -> bool:
    """Return whether two icons render the same 16x16 pixmap."""
    return left.pixmap(QSize(16, 16)).toImage() == right.pixmap(QSize(16, 16)).toImage()


class TestIcons:
    """Icons come from the explorer's ``DreamStudioIconProvider``."""

    def test_panel_model_uses_explorer_provider(self, qapp, browser) -> None:
        """The panel's file system model resolves icons through the explorer provider."""
        from editor.utils.explorer.icons import DreamStudioIconProvider

        panel = _open_src_panel(qapp, browser)
        assert isinstance(panel.model.iconProvider(), DreamStudioIconProvider)

    def test_panel_rows_show_file_type_icons(self, qapp, browser) -> None:
        """A ``.py`` row shows the explorer's Python icon, not a generic platform icon."""
        from editor.utils.explorer.icons import DreamStudioIconProvider

        panel = _open_src_panel(qapp, browser)
        index = _row(panel, "main.py")
        icon = panel.model.data(index, Qt.ItemDataRole.DecorationRole)
        expected = DreamStudioIconProvider().icon(QFileInfo(panel.model.filePath(index)))
        assert _same_icon(icon, expected)

    def test_breadcrumb_segments_use_explorer_provider(self, browser, project) -> None:
        """Breadcrumb buttons carry the same file-type icons as the explorer."""
        from editor.utils.explorer.icons import DreamStudioIconProvider

        provider = DreamStudioIconProvider()
        expected = provider.icon(QFileInfo(str(project / "src" / "main.py")))
        assert _same_icon(_segment(browser, "main.py").icon(), expected)


class TestDynamicSize:
    """The panel follows its visible rows up to ``PANEL_MAX_HEIGHT_PT`` points."""

    def test_height_matches_rows(self, qapp, browser) -> None:
        """Three top-level rows produce a panel three rows tall plus the frame."""
        from editor.Ironica.supportive.file_browser import PANEL_FRAME_PX

        panel = _open_src_panel(qapp, browser)
        assert panel.height() == 3 * panel._row_height() + 2 * PANEL_FRAME_PX

    def test_expanding_a_folder_grows_the_panel(self, qapp, browser) -> None:
        """Expanding ``pkg`` adds its row to the panel height; collapsing removes it."""
        panel = _open_src_panel(qapp, browser)
        before = panel.height()
        pkg = _row(panel, "pkg")
        panel.tree.expand(pkg)
        assert _wait_until(qapp, lambda: panel.height() == before + panel._row_height())
        panel.tree.collapse(_row(panel, "pkg"))
        assert _wait_until(qapp, lambda: panel.height() == before)

    def test_height_is_capped_at_600_pixels(self, qapp, browser, project, monkeypatch) -> None:
        """On a tall screen, a folder with many entries stops growing at 600 px and scrolls."""
        from PyQt6.QtCore import QRect

        from editor.Ironica.supportive.file_browser import FolderPanel

        monkeypatch.setattr(FolderPanel, "_available_area", lambda self: QRect(0, 0, 2560, 1600))
        src = project / "src"
        for i in range(400):
            (src / f"file_{i:03}.txt").write_text("")
        panel = browser._open_context_menu(_segment(browser, "src"))
        root = panel.tree.rootIndex()
        assert _wait_until(qapp, lambda: panel.model.rowCount(root) == 403)
        panel.fit_to_contents()
        assert panel.max_height() == 600
        assert panel.height() == 600

    def test_width_fits_long_names(self, qapp, browser, project) -> None:
        """A long file name widens the panel beyond its minimum width."""
        from editor.Ironica.supportive.file_browser import PANEL_MIN_WIDTH_PX

        (project / "src" / ("very_long_name_" * 6 + ".py")).write_text("")
        panel = browser._open_context_menu(_segment(browser, "src"))
        root = panel.tree.rootIndex()
        assert _wait_until(qapp, lambda: panel.model.rowCount(root) == 4)
        panel.fit_to_contents()
        assert panel.width() > PANEL_MIN_WIDTH_PX

    def test_max_width_is_600_pixels(self, qapp, browser, monkeypatch) -> None:
        """On a wide screen the width limit is exactly 600 px."""
        import editor.Ironica.supportive.file_browser as file_browser

        monkeypatch.setattr(file_browser, "PANEL_MAX_SCREEN_WIDTH_RATIO", 100.0)
        panel = _open_src_panel(qapp, browser)
        assert panel.max_width() == 600

    def test_small_screen_panel_stays_under_the_breadcrumb(self, qapp, browser, monkeypatch) -> None:
        """1366x768 with the breadcrumb near the top: at most 600 px tall, opening below it.

        This is the reported case: expanding folders used to stretch the panel over the whole
        screen height and slide it up over the breadcrumb.
        """
        from PyQt6.QtCore import QPoint, QRect, QSize

        from editor.Ironica.supportive.file_browser import FolderPanel

        monkeypatch.setattr(FolderPanel, "_available_area", lambda self: QRect(0, 0, 1366, 768))
        panel = _open_src_panel(qapp, browser)
        panel._anchor_pos, panel._anchor_top = QPoint(330, 100), 78
        assert not panel.opens_above()
        assert panel.max_height() == 600
        assert panel._placement(QPoint(330, 100), QSize(248, 600)) == QPoint(330, 100)

    def test_short_room_below_opens_above(self, qapp, browser, monkeypatch) -> None:
        """With the breadcrumb near the bottom, the panel opens above it and never covers it."""
        from PyQt6.QtCore import QPoint, QRect, QSize

        from editor.Ironica.supportive.file_browser import FolderPanel, PANEL_SCREEN_MARGIN_PX

        monkeypatch.setattr(FolderPanel, "_available_area", lambda self: QRect(0, 0, 1366, 768))
        panel = _open_src_panel(qapp, browser)
        panel._anchor_pos, panel._anchor_top = QPoint(330, 700), 678
        assert panel.opens_above()
        assert panel.max_height() == 600
        position = panel._placement(QPoint(330, 700), QSize(248, 600))
        assert position.y() + 600 <= 678
        panel._anchor_pos, panel._anchor_top = QPoint(330, 420), 398
        assert not panel.opens_above()
        assert panel.max_height() == 768 - 420 - PANEL_SCREEN_MARGIN_PX

    def test_overflowing_resize_is_pulled_back(self, qapp, browser) -> None:
        """A resize past the limits (a compositor adjusting the popup) is undone on the next pass."""
        panel = _open_src_panel(qapp, browser)
        expected = panel.content_size()
        panel.setMinimumSize(0, 0)
        panel.setMaximumSize(16777215, 16777215)
        panel.resize(panel.max_width() + 400, panel.max_height() + 400)
        assert _wait_until(qapp, lambda: panel.size() == expected)
        assert panel.minimumSize() == expected and panel.maximumSize() == expected

    def test_expanded_folders_never_exceed_600_pixels(self, qapp, browser, project, monkeypatch) -> None:
        """Deeply nested folders with long names stop widening the panel at 600 px."""
        import editor.Ironica.supportive.file_browser as file_browser

        monkeypatch.setattr(file_browser, "PANEL_MAX_SCREEN_WIDTH_RATIO", 100.0)
        folder = project / "src" / "pkg"
        for depth in range(8):
            folder = folder / (f"nested_{depth}_" + "very_long_folder_name_" * 9)
            folder.mkdir()
        (folder / ("deep_file_" * 20 + ".py")).write_text("")

        panel = _open_src_panel(qapp, browser)
        index = _row(panel, "pkg")
        for _depth in range(9):
            panel.tree.expand(index)
            assert _wait_until(qapp, lambda: panel.model.rowCount(index) > 0)
            children = [panel.model.index(r, 0, index) for r in range(panel.model.rowCount(index))]
            index = next((c for c in children if panel.model.isDir(c)), children[0])
        panel.fit_to_contents()

        unclamped = max(
            panel._depth(i) * panel.tree.indentation()
            + panel.tree.fontMetrics().horizontalAdvance(panel.model.fileName(i))
            for i in panel._visible_indexes(panel.max_height())
        )
        assert unclamped > 600, "the fixture must be wider than the limit"
        assert panel.width() == 600


class TestThemeColors:
    """Every theme styles the panel with its own ``QMenu`` context-panel colors."""

    def test_panel_and_tree_object_names(self, qapp, browser) -> None:
        """The QSS selectors match the panel and tree object names."""
        panel = _open_src_panel(qapp, browser)
        assert panel.objectName() == "FileBrowserPanel"
        assert panel.tree.objectName() == "FileBrowserTree"
        assert panel.windowFlags() & Qt.WindowType.Popup

    @pytest.mark.parametrize("theme", THEMES)
    def test_theme_uses_menu_colors(self, theme: str) -> None:
        """The panel background, border and highlight equal the theme's ``QMenu`` rules."""
        text = (QSS_DIR / f"{theme}.qss").read_text()

        def body(selector: str) -> str:
            match = re.search(r"^" + re.escape(selector) + r" \{(.*?)^\}", text, re.S | re.M)
            assert match, f"{theme}: missing {selector}"
            return match.group(1)

        def value(block: str, name: str) -> str:
            return re.search(r"^\s*" + name + r":\s*([^;]+);", block, re.M).group(1).strip()

        menu = body("QMenu")
        selected = body("QMenu::item:selected")
        panel = body("QFrame#FileBrowserPanel")
        tree = body("QFrame#FileBrowserPanel QTreeView#FileBrowserTree")
        highlight = body("QFrame#FileBrowserPanel QTreeView#FileBrowserTree::item:selected:active")

        assert value(panel, "background-color") == value(menu, "background-color")
        assert value(panel, "border") == value(menu, "border")
        assert value(tree, "color") == value(menu, "color")
        assert value(highlight, "background") == value(selected, "background")
        assert value(highlight, "color") == value(selected, "color")


class TestOpenFiles:
    """Double clicking a file opens it in the tab editor."""

    def test_double_click_file_opens_tab_and_closes_panel(self, qapp, browser, project) -> None:
        """A file row is opened through ``open_file_by_path`` and the panel is dismissed."""
        panel = _open_src_panel(qapp, browser)
        panel.tree.doubleClicked.emit(_row(panel, "util.cpp"))
        qapp.processEvents()
        host = browser.parentWidget()
        assert host.opened == [os.path.normpath(str(project / "src" / "util.cpp"))]
        assert browser.folder_panel() is None

    def test_double_click_folder_does_not_open(self, qapp, browser) -> None:
        """A folder row is never sent to the tab editor."""
        panel = _open_src_panel(qapp, browser)
        panel.tree.doubleClicked.emit(_row(panel, "pkg"))
        qapp.processEvents()
        assert browser.parentWidget().opened == []

    def test_enter_opens_current_file(self, qapp, browser, project) -> None:
        """Enter on the current file row opens it like a double click."""
        panel = _open_src_panel(qapp, browser)
        panel.tree.setCurrentIndex(_row(panel, "main.py"))
        event = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(panel.tree, event)
        qapp.processEvents()
        assert browser.parentWidget().opened == [os.path.normpath(str(project / "src" / "main.py"))]

    def test_single_click_toggles_folder(self, qapp, browser) -> None:
        """A single click on a folder expands it like a submenu."""
        panel = _open_src_panel(qapp, browser)
        pkg = _row(panel, "pkg")
        panel.tree.clicked.emit(pkg)
        assert panel.tree.isExpanded(pkg)
        panel.tree.clicked.emit(pkg)
        assert not panel.tree.isExpanded(pkg)

    def test_reopening_replaces_the_previous_panel(self, qapp, browser) -> None:
        """Clicking a segment again closes the old panel before showing a new one."""
        first = _open_src_panel(qapp, browser)
        second = _open_src_panel(qapp, browser)
        assert first is not second
        assert browser.folder_panel() is second
