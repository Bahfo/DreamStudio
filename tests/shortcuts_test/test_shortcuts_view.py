"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Keyboard shortcuts reference view tests: it lists every catalogue entry under its category, renders
keys as key caps, filters by command/key/context, and integrated-terminal key routing.
"""

from __future__ import annotations

import pytest
from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtGui import QKeyEvent

pytestmark = [pytest.mark.gui]


@pytest.fixture
def view(qapp):
    """Return a shown shortcuts reference view.

    Args:
        qapp: Live QApplication.

    Yields:
        The view.
    """
    from editor.utils.shortcuts.shortcuts_view import ShortcutsView

    widget = ShortcutsView()
    widget.resize(1100, 700)
    widget.show()
    qapp.processEvents()
    yield widget
    widget.close()
    widget.deleteLater()
    qapp.processEvents()


class TestShortcutsView:
    """The reference tab shows the whole catalogue."""

    def test_lists_every_shortcut_under_its_category(self, view) -> None:
        """Each catalogue entry appears once, grouped by category in catalogue order."""
        from editor.utils.shortcuts.registry import get_shortcut_registry

        registry = get_shortcut_registry()
        assert view.visible_shortcut_ids() == [
            entry.shortcut_id
            for category in registry.categories
            for entry in registry.entries_in_category(category.category_id)
        ]
        titles = [view.tree.topLevelItem(i).text(0) for i in range(view.tree.topLevelItemCount())]
        assert titles == [category.title for category in registry.categories]

    def test_has_command_key_and_context_columns(self, view) -> None:
        """The table exposes Command, Keybinding, Where and When columns."""
        header = view.tree.headerItem()
        assert [header.text(i) for i in range(view.tree.columnCount())] == [
            "Command",
            "Keybinding",
            "Where",
            "When",
        ]

    def test_where_and_when_describe_the_context(self, view) -> None:
        """Rows state the focused view and the required state in short labels."""
        from editor.utils.shortcuts.registry import get_shortcut_registry

        registry = get_shortcut_registry()
        assert registry.get("run.continue").where_text() == "Anywhere, incl. terminal"
        assert registry.get("run.continue").when_text() == "Paused at breakpoint"
        assert registry.get("lines.moveUp").where_text() == "Code editor"
        assert registry.get("lines.moveUp").when_text() == "Always"

    def test_chords_and_alternatives_render_as_key_caps(self, view) -> None:
        """Chords and alternative keys become separate key caps."""
        from editor.utils.shortcuts.registry import get_shortcut_registry
        from editor.utils.shortcuts.shortcuts_view import key_text, key_tokens

        registry = get_shortcut_registry()
        assert key_tokens(registry.get("workbench.keyboardShortcuts")) == [
            [["Ctrl", "K"], ["Ctrl", "S"]]
        ]
        assert key_text(key_tokens(registry.get("workbench.showCommands"))) == (
            "Ctrl+Shift+P or F1"
        )
        assert key_text(key_tokens(registry.get("lines.insertBelow"))) == "Ctrl+Enter"

    def test_filter_by_key_combination(self, view) -> None:
        """Typing a key combination keeps only the shortcuts that use it."""
        view.filter_input.setText("ctrl+`")
        assert set(view.visible_shortcut_ids()) == {"terminal.toggle"}

    def test_modifier_only_query_lists_every_binding_with_them(self, view) -> None:
        """A modifier-only key query matches every binding that holds those modifiers."""
        view.filter_input.setText("ctrl+shift")
        visible = set(view.visible_shortcut_ids())
        assert {"workbench.showCommands", "terminal.new", "file.saveAs"} <= visible
        assert "file.save" not in visible

    def test_filter_by_command_words(self, view) -> None:
        """Every typed word must match, in any order."""
        view.filter_input.setText("terminal new")
        assert view.visible_shortcut_ids() == ["terminal.new"]

    def test_filter_without_match_shows_empty_state(self, view) -> None:
        """A search without results hides the table and explains why."""
        view.filter_input.setText("no such command anywhere")
        assert view.visible_shortcut_ids() == []
        assert view._empty_label.isVisibleTo(view)
        view.filter_input.clear()
        assert not view._empty_label.isVisibleTo(view)
        assert view.tree.isVisibleTo(view)

    def test_key_column_paints_without_errors(self, qapp, view) -> None:
        """The key-cap delegate paints every visible row."""
        pixmap = view.grab()
        assert not pixmap.isNull()


class TestTerminalKeyRouting:
    """The integrated terminal keeps shell keys and lets flagged IDE shortcuts through."""

    @staticmethod
    def _override(display, key, modifiers, text: str = "") -> bool:
        event = QKeyEvent(QEvent.Type.ShortcutOverride, key, modifiers, text)
        event.ignore()
        display.event(event)
        return event.isAccepted()

    def test_shell_keys_override_ide_shortcuts(self, qapp) -> None:
        """Ctrl+W / Ctrl+R / Ctrl+B belong to the shell (readline) while the terminal has focus."""
        from editor.terminal.Emulator.terminal_display import TerminalDisplay

        display = TerminalDisplay()
        ctrl = Qt.KeyboardModifier.ControlModifier
        for key in (Qt.Key.Key_W, Qt.Key.Key_R, Qt.Key.Key_B, Qt.Key.Key_K):
            assert self._override(display, key, ctrl), key
        display.deleteLater()

    def test_terminal_toggle_reaches_the_ide(self, qapp) -> None:
        """Ctrl+`, Ctrl+Shift+` and Ctrl+Shift+P are not swallowed by the shell."""
        from editor.terminal.Emulator.terminal_display import TerminalDisplay

        display = TerminalDisplay()
        ctrl = Qt.KeyboardModifier.ControlModifier
        shift = Qt.KeyboardModifier.ShiftModifier
        assert not self._override(display, Qt.Key.Key_QuoteLeft, ctrl)
        assert not self._override(display, Qt.Key.Key_AsciiTilde, ctrl | shift)
        assert not self._override(display, Qt.Key.Key_P, ctrl | shift)
        assert not self._override(display, Qt.Key.Key_F5, Qt.KeyboardModifier.NoModifier)
        display.deleteLater()

    def test_ctrl_shift_c_copies_instead_of_interrupting(self, qapp) -> None:
        """Ctrl+Shift+C copies the selection; only plain Ctrl+C sends SIGINT."""
        from PyQt6.QtWidgets import QApplication

        from editor.terminal.Emulator.terminal_display import TerminalDisplay

        display = TerminalDisplay()
        display.show()
        qapp.processEvents()
        display.feed("hello world\r\n")
        display.select_all()
        sent: list[bytes] = []
        display.send_data.connect(sent.append)
        event = QKeyEvent(
            QEvent.Type.KeyPress,
            Qt.Key.Key_C,
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
            "",
        )
        display.keyPressEvent(event)
        assert sent == []
        assert "hello world" in QApplication.clipboard().text()
        display.close()
        display.deleteLater()
