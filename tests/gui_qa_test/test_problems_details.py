"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Problems panel message pane and tree polish: the always-visible pane takes half of the width next
to the tree, shows the clicked diagnostic (message in its severity colour, then location, code and
source) or a file's diagnostics, follows keyboard navigation, offers soft-wrap and scroll-to-end
toggles, and the tree rows show no tooltips but a muted folder after file names.
"""

import pytest
from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtGui import QColor, QHelpEvent
from PyQt6.QtWidgets import QApplication, QMainWindow, QPlainTextEdit, QToolTip

from harness import pump

from editor.analysis.types import Problem
from editor.debugger.problems import ProblemsWidget, severity_color
from editor.debugger.problems.details import ProblemDetailsView
from editor.widgets.QSecondaryTextDelegate import ROLE_SECONDARY

pytestmark = [pytest.mark.gui]

ROOT = "/w"


@pytest.fixture
def panel(qapp):
    """A shown Problems panel (dark theme) holding diagnostics in two folders."""
    from pathlib import Path

    window = QMainWindow()
    qss = Path(__file__).resolve().parents[2] / "editor" / "qss" / "dark.qss"
    window.setStyleSheet(qss.read_text())
    widget = ProblemsWidget()
    widget._scan_root = ROOT
    widget.set_problems(
        [
            Problem(f"{ROOT}/app/main.py", "error", "undefined name 'foo'", 3, 1, code="F821",
                    source="ruff"),
            Problem(f"{ROOT}/app/main.py", "warning", "line too long", 9, 0, code="E501"),
            Problem(f"{ROOT}/native/engine.h", "typo", "spelling: recieve", 2, 1),
        ]
    )
    window.setCentralWidget(widget)
    window.resize(1000, 320)
    window.show()
    pump(qapp, 30)
    yield widget
    window.close()
    window.deleteLater()
    pump(qapp, 20)


def _header(panel, name):
    """Return the file row named *name*."""
    tree = panel._tree
    return next(
        tree.topLevelItem(i) for i in range(tree.topLevelItemCount())
        if tree.topLevelItem(i).text(0) == name
    )


def _first_color(view: QPlainTextEdit) -> QColor:
    """Return the foreground colour of the first character of *view*."""
    cursor = view.textCursor()
    cursor.setPosition(1)
    return cursor.charFormat().foreground().color()


class TestPaneLayout:
    """The message pane is always shown and takes half of the split."""

    def test_pane_is_visible_and_not_collapsible(self, panel):
        """The pane is part of a non-collapsible splitter next to the tree stack."""
        details = panel.details_view()
        assert isinstance(details, ProblemDetailsView)
        assert details.isVisible()
        assert panel._splitter.indexOf(details) == 1
        assert not panel._splitter.childrenCollapsible()

    def test_pane_takes_half_of_the_split(self, panel):
        """Tree and pane share the splitter width evenly."""
        left, right = panel._splitter.sizes()
        assert abs(left - right) <= 2

    def test_empty_pane_shows_placeholder(self, panel):
        """Nothing selected: the text is empty and the placeholder explains what to do."""
        view = panel.details_view().text_view
        assert view.toPlainText() == ""
        assert view.placeholderText() == "Select a problem to view its message."
        assert view.isReadOnly()


class TestPaneContent:
    """Clicking a row shows its message."""

    def test_clicking_a_problem_shows_message_and_details(self, qapp, panel):
        """Message first (severity colour), then location and code · source in the muted colour."""
        row = _header(panel, "main.py").child(0)
        panel._tree.itemClicked.emit(row, 0)
        pump(qapp, 10)
        details = panel.details_view()
        lines = details.text().splitlines()
        assert lines[0] == "undefined name 'foo'"
        assert lines[2] == f"{ROOT}/app/main.py:3:1"
        assert lines[3] == "F821 · ruff"
        problem = row.data(0, Qt.ItemDataRole.UserRole)
        assert _first_color(details.text_view) == QColor(severity_color(problem.severity))
        assert details.current_problem() is problem

    def test_clicking_a_file_lists_its_problems(self, qapp, panel):
        """A file row shows its path, count and one line per diagnostic."""
        panel._tree.itemClicked.emit(_header(panel, "main.py"), 0)
        pump(qapp, 10)
        text = panel.details_view().text()
        assert text.startswith(f"{ROOT}/app/main.py\n2 problems")
        assert "3:1  undefined name 'foo'" in text
        assert "9  line too long" in text
        assert panel.details_view().current_problem() is None

    def test_keyboard_navigation_updates_the_pane(self, qapp, panel):
        """Moving the current row (arrow keys) follows in the pane."""
        panel._tree.setCurrentItem(_header(panel, "engine.h").child(0))
        pump(qapp, 10)
        assert panel.details_view().text().startswith("spelling: recieve")

    def test_clear_empties_the_pane(self, qapp, panel):
        """Clearing the panel also clears the message."""
        panel._tree.itemClicked.emit(_header(panel, "main.py").child(0), 0)
        panel.clear()
        assert panel.details_view().text() == ""


class TestPaneActions:
    """The vertical action strip: soft wrap and scroll to end."""

    def test_soft_wrap_is_on_and_toggles(self, panel):
        """Soft wrap starts on and switches the line wrap mode."""
        details = panel.details_view()
        assert details.wrap_button.isChecked()
        assert details.text_view.lineWrapMode() == QPlainTextEdit.LineWrapMode.WidgetWidth
        details.wrap_button.click()
        assert details.text_view.lineWrapMode() == QPlainTextEdit.LineWrapMode.NoWrap

    def test_scroll_to_end_jumps_to_the_last_line(self, qapp, panel):
        """With scroll-to-end on, a long message is shown from its last line."""
        details = panel.details_view()
        details.resize(300, 80)
        long_problem = Problem(f"{ROOT}/a.py", "error", "\n".join(f"line {i}" for i in range(80)), 1, 1)
        details.scroll_end_button.click()
        details.show_problem(long_problem)
        pump(qapp, 10)
        bar = details.text_view.verticalScrollBar()
        assert bar.maximum() > 0 and bar.value() == bar.maximum()

    def test_strip_buttons_are_icon_only(self, panel):
        """Both toggles have icons and tooltips but no text."""
        details = panel.details_view()
        for button, tip in ((details.wrap_button, "Soft-Wrap"),
                            (details.scroll_end_button, "Scroll to the End")):
            assert button.text() == ""
            assert not button.icon().isNull()
            assert button.toolTip() == tip

    def test_theme_sets_the_muted_colour(self, panel):
        """``qproperty-mutedColor`` from the theme reaches the pane."""
        assert panel.details_view().mutedColor == QColor("#808080")


class TestTreePolish:
    """Tree rows: no tooltips, muted folder hints and locations."""

    def test_rows_have_no_tooltips(self, panel):
        """Neither file rows nor problem rows carry a tooltip."""
        header = _header(panel, "main.py")
        for item in (header, header.child(0)):
            assert item.toolTip(0) == "" and item.toolTip(1) == ""

    def test_tooltip_events_are_swallowed(self, qapp, panel):
        """A tooltip request over a row is consumed without showing a tooltip."""
        tree = panel._tree
        rect = tree.visualItemRect(_header(panel, "main.py").child(0))
        event = QHelpEvent(QEvent.Type.ToolTip, rect.center(), tree.viewport().mapToGlobal(rect.center()))
        assert QApplication.sendEvent(tree.viewport(), event)
        assert not QToolTip.isVisible()

    def test_file_rows_show_their_folder(self, panel):
        """File rows carry their workspace-relative folder as secondary text."""
        assert _header(panel, "main.py").data(0, ROLE_SECONDARY) == "app"
        assert _header(panel, "engine.h").data(0, ROLE_SECONDARY) == "native"

    def test_locations_are_compact_and_muted(self, panel):
        """Problem rows show ``line:column`` in the theme's muted colour."""
        header = _header(panel, "main.py")
        assert header.child(0).text(1) == "3:1"
        assert header.child(1).text(1) == "9"
        muted = panel._tree.secondaryColor
        assert muted == QColor("#808080")
        assert header.child(0).foreground(1).color() == muted
        assert header.foreground(1).color() == muted
