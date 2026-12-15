"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Regression tests for the terminal emulator protocol handling.

The tests replay byte exact captures of GNU nano and FastFetch and cover the
terminal features those applications rely on: the alternate screen buffer,
mouse reporting, bracketed paste, resizing, selection and input forwarding.
"""

from pathlib import Path

from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtGui import QKeyEvent

from editor.terminal.Emulator.screen_model import EnhancedHistoryScreen
from editor.terminal.Emulator.terminal_display import TerminalDisplay

FIXTURES = Path(__file__).parent / "fixtures"

# Width of the terminal the FastFetch capture was recorded in; its layout is 135 columns wide.
FASTFETCH_COLUMNS = 135


def _read_fixture(name: str) -> str:
    """Return the content of a recorded PTY capture.

    Args:
        name: File name inside the fixtures folder.

    Returns:
        The decoded capture.
    """
    return (FIXTURES / name).read_bytes().decode("utf-8", "replace")


def _make_display(qapp, columns: int = 80, rows: int = 24) -> TerminalDisplay:
    """Create a visible display with a fixed screen size.

    Args:
        qapp: The running application.
        columns: Number of columns of the screen.
        rows: Number of rows of the screen.

    Returns:
        The configured display.
    """
    td = TerminalDisplay()
    td.show()
    qapp.processEvents()
    td._columns = columns
    td._rows = rows
    td._screen.resize(rows, columns)
    td._cache_valid = False
    return td


def _row_text(td: TerminalDisplay, row: int) -> str:
    """Return the plain text of a screen row.

    Args:
        td: The display.
        row: The row index.

    Returns:
        The text of the row.
    """
    return "".join(
        td._screen.buffer[row][col].data for col in range(td._screen.columns)
    )


def _press_key(
    td: TerminalDisplay,
    text: str,
    key=Qt.Key.Key_A,
    modifiers=Qt.KeyboardModifier.NoModifier,
) -> None:
    """Deliver a key press to the display.

    Args:
        td: The display.
        text: The text produced by the key.
        key: The Qt key code.
        modifiers: The active keyboard modifiers.
    """
    event = QKeyEvent(QEvent.Type.KeyPress, key, modifiers, text)
    td.keyPressEvent(event)


class TestAlternateScreen:
    """The alternate screen buffer used by full screen applications."""

    def test_entering_alternate_screen_keeps_primary_content(self, qapp):
        """The shell output must survive while an application owns the screen."""
        td = _make_display(qapp)
        td.feed("shell output\r\n")
        td.feed("\x1b[?1049h\x1b[2J\x1b[Happlication view")

        assert td._screen.alternate_screen
        assert _row_text(td, 0).startswith("application view")

        td.feed("\x1b[?1049l")
        assert not td._screen.alternate_screen
        assert _row_text(td, 0).startswith("shell output")
        td.deleteLater()

    def test_alternate_screen_does_not_pollute_scrollback(self, qapp):
        """Scrolling inside the alternate buffer must not add scrollback lines."""
        td = _make_display(qapp)
        td.feed("\x1b[?1049h")
        td.feed("\r\n" * 100)

        assert td._count_history_lines() == 0
        td.deleteLater()

    def test_nano_capture_renders_and_uses_alternate_screen(self, qapp):
        """The recorded nano session has to render without losing the prompt."""
        td = _make_display(qapp)
        td.feed("user@host:~$ nano\r\n")
        td.feed(_read_fixture("nano_session.bin"))

        assert td._screen.alternate_screen
        assert "GNU nano" in _row_text(td, 0)
        assert "Write Out" in _row_text(td, 22)
        assert td._count_history_lines() == 0
        td.deleteLater()


class TestFastFetchRendering:
    """FastFetch paints its layout with absolute cursor positioning."""

    def test_fastfetch_capture_renders(self, qapp):
        """The recorded FastFetch session renders at its recorded width without raising."""
        td = _make_display(qapp, columns=FASTFETCH_COLUMNS)
        td.feed(_read_fixture("fastfetch_session.bin"))

        rows = [_row_text(td, row) for row in range(td._screen.lines)]
        memory = next((row for row in rows if "Memory:" in row), None)
        assert memory is not None, "the Memory line is not on screen"
        assert memory.index("│") == 44, "the box's left border is misplaced"
        assert memory.rstrip().endswith("│"), "the box's right border is misplaced"
        assert len(memory.rstrip()) == FASTFETCH_COLUMNS
        assert not td._screen.alternate_screen
        td.deleteLater()

    def test_fastfetch_capture_survives_a_resize(self, qapp):
        """Repainting the recorded session after a resize must not raise."""
        td = _make_display(qapp)
        td.feed(_read_fixture("fastfetch_session.bin"))

        td._screen.resize(10, 40)
        td._cache_valid = False
        td.repaint()
        assert td._screen.lines == 10
        assert td._screen.columns == 40
        td.deleteLater()


class TestResize:
    """Resizing the emulator has to preserve the scrollback."""

    def test_shrinking_keeps_the_removed_lines_in_the_scrollback(self, qapp):
        """Lines that no longer fit have to move into the scrollback."""
        td = _make_display(qapp)
        td.feed("".join(f"line {index}\r\n" for index in range(40)))
        before = td._count_history_lines()

        td._screen.resize(10, 80)

        assert td._screen.lines == 10
        assert td._count_history_lines() > before
        td.deleteLater()

    def test_growing_keeps_the_screen_content(self, qapp):
        """Growing the screen must not drop the visible content."""
        td = _make_display(qapp)
        td.feed("first line\r\n")
        td._screen.resize(30, 80)

        assert td._screen.lines == 30
        assert _row_text(td, 0).startswith("first line")
        td.deleteLater()

    def test_narrowing_trims_the_columns(self, qapp):
        """Narrowing the screen has to remove the cells outside the new width."""
        td = _make_display(qapp)
        td.feed("0123456789")

        td._screen.resize(24, 4)

        assert _row_text(td, 0)[:4] == "0123"
        td.deleteLater()

    def test_resizing_inside_the_alternate_screen_keeps_both_buffers(self, qapp):
        """A resize has to fit both the primary and the alternate buffer."""
        td = _make_display(qapp)
        td.feed("primary content\r\n")
        td.feed("\x1b[?1049h\x1b[2J\x1b[Halternate content")

        td._screen.resize(12, 40)

        assert td._screen.lines == 12
        assert td._screen.columns == 40
        assert _row_text(td, 0).startswith("alternate content")

        td.feed("\x1b[?1049l")
        # The primary buffer keeps its content, the lines that no longer fit
        # moved into the scrollback.
        visible = "\n".join(_row_text(td, row) for row in range(td._screen.lines))
        scrollback = "\n".join(
            "".join(td._screen.history.top[index][col].data for col in range(40))
            for index in range(len(td._screen.history.top))
        )
        assert "primary content" in visible + scrollback
        td.deleteLater()


class TestSelection:
    """The selection has to behave like a real terminal selection."""

    def test_selection_survives_new_output(self, qapp):
        """The selected text must stay attached to the same characters."""
        td = _make_display(qapp)
        td.feed("first line\r\nsecond line\r\n")
        td._sel_anchor = (0, 0)
        td._sel_focus = (0, 4)
        td._sel_active = True

        assert td._selection_text() == "first"

        td.feed("more output\r\n")
        assert td._selection_text() == "first"
        td.deleteLater()

    def test_selection_survives_scrolling(self, qapp):
        """Scrolling the viewport must not change the selected text."""
        td = _make_display(qapp)
        td.feed("".join(f"line {index}\r\n" for index in range(60)))
        td._sel_anchor = (0, 0)
        td._sel_focus = (0, 4)
        td._sel_active = True

        td.set_scroll_offset(10)
        assert td._selection_text() == "line"

        td.set_scroll_offset(0)
        assert td._selection_text() == "line"
        td.deleteLater()

    def test_select_all_covers_the_visible_screen(self, qapp):
        """Selecting everything has to cover the whole viewport."""
        td = _make_display(qapp)
        td.feed("alpha\r\nbeta\r\n")
        td.select_all()

        text = td._selection_text()
        assert "alpha" in text
        assert "beta" in text
        td.deleteLater()


class TestTerminalInput:
    """The emulator is a read only view, every keystroke reaches the shell."""

    def test_text_is_forwarded_to_the_shell(self, qapp):
        """Typed characters always reach the shell."""
        td = _make_display(qapp)
        received = []
        td.send_data.connect(received.append)
        td.feed("user@host:~$ ")

        _press_key(td, "x")

        assert received == [b"x"]
        td.deleteLater()

    def test_text_is_forwarded_without_a_prompt(self, qapp):
        """The shell decides what to do with the input, not the emulator."""
        td = _make_display(qapp)
        received = []
        td.send_data.connect(received.append)
        td.feed("build finished without a prompt\r\n")

        _press_key(td, "x")

        assert received == [b"x"]
        td.deleteLater()

    def test_text_is_forwarded_inside_the_alternate_screen(self, qapp):
        """Full screen applications own the keyboard."""
        td = _make_display(qapp)
        received = []
        td.send_data.connect(received.append)
        td.feed("\x1b[?1049h\x1b[2J\x1b[H")

        _press_key(td, "x")

        assert received == [b"x"]
        td.deleteLater()

    def test_control_keys_are_always_forwarded(self, qapp):
        """Control characters are signals and must reach the shell."""
        td = _make_display(qapp)
        received = []
        td.send_data.connect(received.append)
        td.feed("no prompt here\r\n")

        _press_key(
            td,
            "",
            Qt.Key.Key_C,
            Qt.KeyboardModifier.ControlModifier,
        )

        assert received == [b"\x03"]
        td.deleteLater()

    def test_the_emulator_never_edits_its_own_text(self, qapp):
        """Keystrokes must never change the rendered screen."""
        td = _make_display(qapp)
        td.feed("shell output\r\n")
        before = "\n".join(_row_text(td, row) for row in range(td._screen.lines))

        _press_key(td, "x")
        _press_key(td, "y", Qt.Key.Key_Backspace)

        after = "\n".join(_row_text(td, row) for row in range(td._screen.lines))
        assert after == before
        td.deleteLater()


class TestMouseReporting:
    """Mouse reporting follows the active xterm protocol."""

    def test_sgr_encoding(self, qapp):
        """The SGR protocol reports the column and the row of the event."""
        screen = EnhancedHistoryScreen(80, 24)
        screen.set_mode(1000, private=True)
        screen.set_mode(1006, private=True)

        assert screen.encode_mouse_event("press", 0, 4, 9) == "\x1b[<0;5;10M"
        assert screen.encode_mouse_event("release", 0, 4, 9) == "\x1b[<0;5;10m"
        assert screen.encode_mouse_event("wheel_up", 0, 4, 9) == "\x1b[<64;5;10M"

    def test_legacy_encoding(self, qapp):
        """The legacy protocol offsets the coordinates by 32."""
        screen = EnhancedHistoryScreen(80, 24)
        screen.set_mode(1000, private=True)

        assert screen.encode_mouse_event("press", 0, 0, 0) == "\x1b[M !!"

    def test_reporting_is_disabled_by_default(self, qapp):
        """Without mouse tracking nothing is encoded."""
        screen = EnhancedHistoryScreen(80, 24)

        assert screen.encode_mouse_event("press", 0, 0, 0) is None

    def test_mouse_mode_follows_the_application(self, qapp):
        """The mouse mode is taken from the private modes of the application."""
        td = _make_display(qapp)
        td.feed("\x1b[?1002h\x1b[?1006h")

        assert td._screen.mouse_mode == 1002
        assert td._screen.mouse_sgr

        td.feed("\x1b[?1002l")
        assert td._screen.mouse_mode == 0
        td.deleteLater()


class TestTerminalModes:
    """The remaining terminal options have to be tracked."""

    def test_bracketed_paste(self, qapp):
        """Bracketed paste is enabled and disabled by the application."""
        td = _make_display(qapp)
        td.feed("\x1b[?2004h")
        assert td._screen.bracketed_paste

        td.feed("\x1b[?2004l")
        assert not td._screen.bracketed_paste
        td.deleteLater()

    def test_application_cursor_keys(self, qapp):
        """The application cursor key mode switches the cursor key encoding."""
        td = _make_display(qapp)
        received = []
        td.send_data.connect(received.append)
        td.feed("\x1b[?1h")

        _press_key(td, "", Qt.Key.Key_Up)

        assert td._screen.application_cursor_keys
        assert received == [b"\x1bOA"]
        td.deleteLater()

    def test_focus_reporting(self, qapp):
        """Focus reports are only sent when the application asks for them."""
        td = _make_display(qapp)
        td.feed("\x1b[?1004h")

        assert td._screen.focus_reporting
        assert td._screen.encode_focus_event(True) == "\x1b[I"
        assert td._screen.encode_focus_event(False) == "\x1b[O"
        td.deleteLater()

    def test_cursor_visibility(self, qapp):
        """The cursor visibility follows the DECTCEM mode."""
        td = _make_display(qapp)
        td.feed("\x1b[?25l")
        assert td._screen.cursor.hidden

        td.feed("\x1b[?25h")
        assert not td._screen.cursor.hidden
        td.deleteLater()

    def test_dec_special_graphics(self, qapp):
        """The DEC special graphics charset has to be translated."""
        td = _make_display(qapp)
        td.feed("\x1b(0q\x1b(B")

        assert _row_text(td, 0)[:1] == "─"
        td.deleteLater()

    def test_keypad_application_mode(self, qapp):
        """The DEC keypad mode is tracked without disturbing the parser."""
        td = _make_display(qapp)
        td.feed("\x1b=")

        assert td._screen.application_keypad

        td.feed("\x1b>")
        assert not td._screen.application_keypad
        td.deleteLater()
