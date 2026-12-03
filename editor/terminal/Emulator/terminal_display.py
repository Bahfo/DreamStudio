"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Terminal display widget for the DreamStudio terminal emulator.

The widget renders the VT520 style screen model, keeps a stable text selection
across output and scrolling, forwards keyboard input to the shell and only
accepts typed text while a prompt is active.
"""

from editor import *

import math

from pyte.screens import Char
from assets.fonts.font_strapper import Fonts

from .screen_model import EnhancedHistoryScreen, EnhancedStream

logger = logging.getLogger(__name__)

ANSI_COLORS = [
    QColor(0x00, 0x00, 0x00),
    QColor(0xCD, 0x00, 0x00),
    QColor(0x00, 0xCD, 0x00),
    QColor(0xCD, 0xCD, 0x00),
    QColor(0x00, 0x00, 0xCD),
    QColor(0xCD, 0x00, 0xCD),
    QColor(0x00, 0xCD, 0xCD),
    QColor(0xE5, 0xE5, 0xE5),
    QColor(0x7F, 0x7F, 0x7F),
    QColor(0xFF, 0x00, 0x00),
    QColor(0x00, 0xFF, 0x00),
    QColor(0xFF, 0xFF, 0x00),
    QColor(0x00, 0x00, 0xFF),
    QColor(0xFF, 0x00, 0xFF),
    QColor(0x00, 0xFF, 0xFF),
    QColor(0xFF, 0xFF, 0xFF),
]


def _build_256_colors():
    """Build the xterm 256 colour palette.

    Returns:
        A list of 256 ``QColor`` instances.
    """
    colors = [QColor(0, 0, 0)] * 256
    for i in range(16):
        colors[i] = ANSI_COLORS[i]
    for r in range(6):
        for g in range(6):
            for b in range(6):
                idx = 16 + r * 36 + g * 6 + b
                colors[idx] = QColor(
                    int(r * 255 / 5) if r > 0 else 0,
                    int(g * 255 / 5) if g > 0 else 0,
                    int(b * 255 / 5) if b > 0 else 0,
                )
    for i in range(24):
        idx = 232 + i
        v = int(i * 255 / 23) + 8
        colors[idx] = QColor(v, v, v)
    return colors


COLORS_256 = _build_256_colors()

_NAMED_COLORS = {
    "black": 0,
    "red": 1,
    "green": 2,
    "yellow": 3,
    "blue": 4,
    "magenta": 5,
    "cyan": 6,
    "white": 7,
}


def _resolve_color(color_val, fallback):
    """Resolve a pyte colour value into a ``QColor``.

    Args:
        color_val: The colour as stored by pyte, either ``default``, a colour
            name, a hexadecimal triplet or a palette index.
        fallback: The colour used when the value cannot be resolved.

    Returns:
        The resolved ``QColor``.
    """
    if color_val == "default":
        return fallback
    if isinstance(color_val, str):
        if color_val.startswith("#"):
            return QColor(color_val)
        if len(color_val) == 6 and all(
            c in "0123456789abcdefABCDEF" for c in color_val
        ):
            return QColor("#" + color_val)
        name = color_val.lower()
        if name.startswith("bright"):
            name = name[6:]
            idx = _NAMED_COLORS.get(name)
            if idx is not None:
                return ANSI_COLORS[idx + 8]
        idx = _NAMED_COLORS.get(name)
        if idx is not None:
            return ANSI_COLORS[idx]
    try:
        idx = int(color_val)
        if 0 <= idx < 256:
            return COLORS_256[idx]
    except (ValueError, TypeError):
        pass
    return fallback


KEY_MAP = {
    Qt.Key.Key_Up: b"\x1b[A", Qt.Key.Key_Down: b"\x1b[B",
    Qt.Key.Key_Right: b"\x1b[C", Qt.Key.Key_Left: b"\x1b[D",
    Qt.Key.Key_Home: b"\x1b[H", Qt.Key.Key_End: b"\x1b[F",
    Qt.Key.Key_PageUp: b"\x1b[5~", Qt.Key.Key_PageDown: b"\x1b[6~",
    Qt.Key.Key_Insert: b"\x1b[2~", Qt.Key.Key_Delete: b"\x1b[3~",
    Qt.Key.Key_Backspace: b"\x7f", Qt.Key.Key_Tab: b"\t",
    Qt.Key.Key_Return: b"\r", Qt.Key.Key_Enter: b"\r",
    Qt.Key.Key_Escape: b"\x1b",
    Qt.Key.Key_F1: b"\x1bOP", Qt.Key.Key_F2: b"\x1bOQ",
    Qt.Key.Key_F3: b"\x1bOR", Qt.Key.Key_F4: b"\x1bOS",
    Qt.Key.Key_F5: b"\x1b[15~", Qt.Key.Key_F6: b"\x1b[17~",
    Qt.Key.Key_F7: b"\x1b[18~", Qt.Key.Key_F8: b"\x1b[19~",
    Qt.Key.Key_F9: b"\x1b[20~", Qt.Key.Key_F10: b"\x1b[21~",
    Qt.Key.Key_F11: b"\x1b[23~", Qt.Key.Key_F12: b"\x1b[24~",
}

# Cursor keys use the SS3 encoding while the application cursor key mode
# (DECCKM) is active.
KEY_MAP_APPLICATION = {
    Qt.Key.Key_Up: b"\x1bOA", Qt.Key.Key_Down: b"\x1bOB",
    Qt.Key.Key_Right: b"\x1bOC", Qt.Key.Key_Left: b"\x1bOD",
    Qt.Key.Key_Home: b"\x1bOH", Qt.Key.Key_End: b"\x1bOF",
}

_KEY_IGNORE = {
    Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt,
    Qt.Key.Key_Meta, Qt.Key.Key_CapsLock, Qt.Key.Key_NumLock,
    Qt.Key.Key_ScrollLock, Qt.Key.Key_Super_L, Qt.Key.Key_Super_R,
    Qt.Key.Key_Menu,
}

_CTRL_KEY_MAP = {
    Qt.Key.Key_A: 0x01, Qt.Key.Key_B: 0x02, Qt.Key.Key_C: 0x03,
    Qt.Key.Key_D: 0x04, Qt.Key.Key_E: 0x05, Qt.Key.Key_F: 0x06,
    Qt.Key.Key_G: 0x07, Qt.Key.Key_H: 0x08, Qt.Key.Key_I: 0x09,
    Qt.Key.Key_J: 0x0A, Qt.Key.Key_K: 0x0B, Qt.Key.Key_L: 0x0C,
    Qt.Key.Key_M: 0x0D, Qt.Key.Key_N: 0x0E, Qt.Key.Key_O: 0x0F,
    Qt.Key.Key_P: 0x10, Qt.Key.Key_Q: 0x11, Qt.Key.Key_R: 0x12,
    Qt.Key.Key_S: 0x13, Qt.Key.Key_T: 0x14, Qt.Key.Key_U: 0x15,
    Qt.Key.Key_V: 0x16, Qt.Key.Key_W: 0x17, Qt.Key.Key_X: 0x18,
    Qt.Key.Key_Y: 0x19, Qt.Key.Key_Z: 0x1A,
}

# NOTE: Shifted punctuation of the US layout, so a pressed Ctrl+Shift+` (reported as Ctrl+Shift+~) still
# matches the IDE shortcut declared as Ctrl+Shift+`.
_SHIFTED_PUNCTUATION = {
    Qt.Key.Key_AsciiTilde: Qt.Key.Key_QuoteLeft,
    Qt.Key.Key_Exclam: Qt.Key.Key_1,
    Qt.Key.Key_At: Qt.Key.Key_2,
    Qt.Key.Key_NumberSign: Qt.Key.Key_3,
    Qt.Key.Key_Dollar: Qt.Key.Key_4,
    Qt.Key.Key_Percent: Qt.Key.Key_5,
    Qt.Key.Key_AsciiCircum: Qt.Key.Key_6,
    Qt.Key.Key_Ampersand: Qt.Key.Key_7,
    Qt.Key.Key_Asterisk: Qt.Key.Key_8,
    Qt.Key.Key_ParenLeft: Qt.Key.Key_9,
    Qt.Key.Key_ParenRight: Qt.Key.Key_0,
    Qt.Key.Key_Underscore: Qt.Key.Key_Minus,
    Qt.Key.Key_Plus: Qt.Key.Key_Equal,
    Qt.Key.Key_BraceLeft: Qt.Key.Key_BracketLeft,
    Qt.Key.Key_BraceRight: Qt.Key.Key_BracketRight,
    Qt.Key.Key_Bar: Qt.Key.Key_Backslash,
    Qt.Key.Key_Colon: Qt.Key.Key_Semicolon,
    Qt.Key.Key_QuoteDbl: Qt.Key.Key_Apostrophe,
    Qt.Key.Key_Less: Qt.Key.Key_Comma,
    Qt.Key.Key_Greater: Qt.Key.Key_Period,
    Qt.Key.Key_Question: Qt.Key.Key_Slash,
}

_PASSTHROUGH_KEYS: Optional[frozenset] = None


def ide_passthrough_keys() -> frozenset:
    """Return the key codes of IDE shortcuts that still work while the terminal has focus.

    Returns:
        Combined key codes taken from the shortcut catalogue.
    """
    global _PASSTHROUGH_KEYS
    if _PASSTHROUGH_KEYS is None:
        try:
            from editor.utils.shortcuts.registry import get_shortcut_registry

            _PASSTHROUGH_KEYS = get_shortcut_registry().terminal_passthrough_keys()
        except Exception as exc:
            logger.debug("Terminal shortcut passthrough unavailable: %s", exc)
            _PASSTHROUGH_KEYS = frozenset()
    return _PASSTHROUGH_KEYS


def key_event_codes(event) -> set:
    """Return the combined key codes a key event can match.

    Args:
        event: The key event.

    Returns:
        The literal code plus the unshifted-punctuation variant when Shift is held.
    """
    combination = event.keyCombination()
    modifiers = combination.keyboardModifiers() & ~Qt.KeyboardModifier.KeypadModifier
    key = combination.key()
    codes = {QKeyCombination(modifiers, key).toCombined()}
    base = _SHIFTED_PUNCTUATION.get(key)
    if base is not None and modifiers & Qt.KeyboardModifier.ShiftModifier:
        codes.add(QKeyCombination(modifiers, base).toCombined())
    return codes


# Selection modes used while dragging with the mouse.
SEL_MODE_CHAR = 0
SEL_MODE_WORD = 1
SEL_MODE_LINE = 2

# Modifier bits used by the xterm mouse reporting protocol.
_MOUSE_SHIFT = 4
_MOUSE_ALT = 8
_MOUSE_CONTROL = 16


class TerminalDisplay(QWidget):
    """Widget rendering a terminal screen and forwarding user input.

    The widget is a read only view of the shell output: it never edits its own
    content, every keystroke is forwarded to the shell which owns the input
    line.  Selecting and copying text works like in a real terminal.
    """

    send_data = pyqtSignal(bytes)
    resized = pyqtSignal(int, int)
    history_changed = pyqtSignal(int, int)
    title_changed = pyqtSignal(str)
    mouse_tracking_changed = pyqtSignal(bool)

    _PADDING_X = 5
    _PADDING_Y = 5

    _EMPTY = Char(data=" ")

    def __init__(self, parent=None):
        """Create the display with an empty 80x24 screen."""
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setAttribute(Qt.WidgetAttribute.WA_StaticContents, False)

        self._bg = QColor("#191A1C")
        self._fg = QColor("#d4d4d4")
        self._sel_bg = QColor("#264f78")

        self._columns = 80
        self._rows = 24
        self._screen = EnhancedHistoryScreen(self._columns, self._rows, history=10000)
        self._stream = EnhancedStream(self._screen)

        self._font = Fonts.jetbrains_mono(10)
        self._cw = 0
        self._ch = 0
        self._update_font_metrics()

        self._cursor_on = True
        self._cursor_timer = QTimer(self)
        self._cursor_timer.timeout.connect(self._on_cursor_timer)
        self._cursor_timer.start(500)

        self._scroll_offset = 0
        self._emulator = None

        self._visible_cache: list[dict] = []
        self._cache_valid = False

        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.timeout.connect(self._apply_resize)
        self._pending_cols = 0
        self._pending_rows = 0
        self._resizing = False

        # Selection state, stored in absolute screen coordinates so that it
        # stays attached to the selected text while new output arrives.
        self._sel_active = False
        self._sel_anchor: tuple[int, int] | None = None
        self._sel_focus: tuple[int, int] | None = None
        self._sel_mode = SEL_MODE_CHAR

        self._pending_feed: list[str] = []

        # Double buffering.
        self._backing_store: QPixmap | None = None

    # ------------------------------------------------------------------
    # Setup helpers
    # ------------------------------------------------------------------
    def set_emulator(self, emulator) -> None:
        """Attach the emulator that receives the keyboard input.

        Args:
            emulator: The shell emulator driving this display.
        """
        self._emulator = emulator

    def _update_font_metrics(self):
        """Recompute the character cell size from the current font."""
        fm = QFontMetricsF(self._font)
        advance = fm.horizontalAdvance("W")
        if advance <= 0:
            advance = fm.averageCharWidth()
        self._cw = max(1, round(advance))
        self._ch = max(1, round(fm.height()))

        # Snap every glyph advance to the integer cell width. Monospace fonts
        # often have a fractional advance (e.g. 7.796875px for JetBrains Mono
        # at 10pt); without this, a drawn run is narrower than the cell grid
        # and text drifts away from the cursor by a couple of characters over
        # a full line.
        self._font.setKerning(False)
        self._font.setLetterSpacing(
            QFont.SpacingType.AbsoluteSpacing, self._cw - advance
        )

    def _on_cursor_timer(self):
        """Toggle the cursor blink state and repaint the cursor cell."""
        if not self._screen.cursor_blink:
            return
        self._cursor_on = not self._cursor_on
        if (
            self.isVisible()
            and self.hasFocus()
            and self._cw > 0
            and self._ch > 0
            and self._scroll_offset == 0
        ):
            vis_row = self._screen.cursor.y
            if 0 <= vis_row < self._rows:
                cx = self._PADDING_X + self._screen.cursor.x * self._cw
                cy = self._PADDING_Y + vis_row * self._ch
                self.update(cx, cy, self._cw, self._ch)

    # ------------------------------------------------------------------
    # Screen helpers
    # ------------------------------------------------------------------
    def _count_history_lines(self) -> int:
        """Return the number of scrollback lines.

        The alternate screen never contributes to the scrollback.
        """
        if self._screen.alternate_screen:
            return 0
        return len(self._screen.history.top)

    def _get_history_line(self, abs_idx: int):
        """Return the scrollback line stored at an absolute index.

        Args:
            abs_idx: Absolute index of the line.

        Returns:
            The line mapping or ``None`` when the index is out of range.
        """
        history = self._screen.history.top
        if 0 <= abs_idx < len(history):
            return history[abs_idx]
        return None

    def _line_at(self, abs_idx: int):
        """Return the screen line stored at an absolute index.

        Args:
            abs_idx: Absolute index of the line, counting the scrollback first.

        Returns:
            The line mapping or ``None`` when the index is out of range.
        """
        total_hist = self._count_history_lines()
        if abs_idx < total_hist:
            return self._get_history_line(abs_idx)
        buffer_row = abs_idx - total_hist
        if 0 <= buffer_row < self._rows:
            return self._screen.buffer.get(buffer_row, {})
        return None

    def _visible_start_index(self) -> int:
        """Return the absolute index of the first visible row."""
        return max(0, self._count_history_lines() - self._scroll_offset)

    def _absolute_to_visible_row(self, abs_idx: int) -> int | None:
        """Map an absolute line index onto a visible row.

        Args:
            abs_idx: Absolute index of the line.

        Returns:
            The visible row or ``None`` when the line is not visible.
        """
        vis_row = abs_idx - self._visible_start_index()
        if vis_row < 0 or vis_row >= self._rows:
            return None
        return vis_row

    def _visible_to_absolute_row(self, vis_row: int) -> int:
        """Map a visible row onto an absolute line index.

        Args:
            vis_row: The visible row.

        Returns:
            The absolute index of the line.
        """
        return self._visible_start_index() + vis_row

    @staticmethod
    def _char_data(char_obj) -> str:
        """Return the text of a screen cell.

        Args:
            char_obj: The cell character or ``None``.

        Returns:
            The character data, an empty string for the trailing cell of a
            double width glyph.
        """
        if char_obj is None:
            return " "
        data = getattr(char_obj, "data", " ")
        return data if data is not None else " "

    def _row_text(self, row: int) -> str:
        """Return the plain text of a screen row.

        Args:
            row: Row index inside the active screen buffer.

        Returns:
            The text of the row.
        """
        line = self._screen.buffer.get(row, {})
        return "".join(
            self._char_data(line.get(c)) for c in range(self._columns)
        )

    # ------------------------------------------------------------------
    # Selection
    # ------------------------------------------------------------------
    def _selection_bounds(self):
        """Return the normalised selection bounds.

        Returns:
            A tuple ``((top_row, top_col), (bottom_row, bottom_col))`` or
            ``None`` when nothing is selected.
        """
        if self._sel_anchor is None or self._sel_focus is None:
            return None
        (row_a, col_a) = self._sel_anchor
        (row_b, col_b) = self._sel_focus
        if (row_a, col_a) <= (row_b, col_b):
            return (row_a, col_a), (row_b, col_b)
        return (row_b, col_b), (row_a, col_a)

    def _selection_range(self, vis_row: int):
        """Return the selected column range of a visible row.

        Args:
            vis_row: The visible row.

        Returns:
            A ``(first_col, last_col)`` tuple or ``None`` when the row is not
            part of the selection.
        """
        bounds = self._selection_bounds()
        if bounds is None:
            return None
        (top_row, top_col), (bottom_row, bottom_col) = bounds
        abs_row = self._visible_to_absolute_row(vis_row)
        if abs_row < top_row or abs_row > bottom_row:
            return None
        if top_row == bottom_row:
            return (min(top_col, bottom_col), max(top_col, bottom_col))
        if abs_row == top_row:
            return (top_col, self._columns - 1)
        if abs_row == bottom_row:
            return (0, bottom_col)
        return (0, self._columns - 1)

    def _selection_text(self) -> str:
        """Return the text covered by the current selection."""
        bounds = self._selection_bounds()
        if bounds is None:
            return ""
        (top_row, top_col), (bottom_row, bottom_col) = bounds
        parts: list[str] = []
        for abs_row in range(top_row, bottom_row + 1):
            line = self._line_at(abs_row)
            if line is None:
                parts.append("")
                continue
            if abs_row == top_row and abs_row == bottom_row:
                columns = range(top_col, bottom_col + 1)
            elif abs_row == top_row:
                columns = range(top_col, self._columns)
            elif abs_row == bottom_row:
                columns = range(0, bottom_col + 1)
            else:
                columns = range(0, self._columns)
            text = "".join(
                self._char_data(line.get(col)) for col in columns
            ).rstrip()
            parts.append(text)
        return "\n".join(parts)

    def _select_word_at(self, abs_row: int, col: int) -> None:
        """Select the word under the given position.

        Args:
            abs_row: Absolute index of the line.
            col: Column of the word.
        """
        line = self._line_at(abs_row)
        if line is None:
            self._sel_anchor = (abs_row, col)
            self._sel_focus = (abs_row, col)
            return
        text = "".join(
            self._char_data(line.get(c)) for c in range(self._columns)
        )
        start = min(col, len(text))
        end = start
        while start > 0 and not text[start - 1].isspace():
            start -= 1
        while end < len(text) and not text[end].isspace():
            end += 1
        self._sel_anchor = (abs_row, start)
        self._sel_focus = (abs_row, max(start, end - 1))

    def _position_from_event(self, event) -> tuple[int, int] | None:
        """Convert a mouse position into an absolute row and column.

        Args:
            event: The mouse event.

        Returns:
            An ``(absolute_row, column)`` tuple or ``None`` when the position
            lies outside the text area.
        """
        if self._cw <= 0 or self._ch <= 0:
            return None
        row = int((event.position().y() - self._PADDING_Y) // self._ch)
        col = int((event.position().x() - self._PADDING_X) // self._cw)
        if row < 0 or row >= self._rows:
            return None
        col = max(0, min(col, self._columns - 1))
        return self._visible_to_absolute_row(row), col

    # ------------------------------------------------------------------
    # Mouse handling
    # ------------------------------------------------------------------
    def _mouse_reporting_active(self, event) -> bool:
        """Return whether a mouse event has to be reported to the application.

        Holding the shift key always selects text, even when the application
        requested mouse reporting, which mirrors the behaviour of xterm.
        """
        if not self._screen.mouse_mode:
            return False
        return not event.modifiers() & Qt.KeyboardModifier.ShiftModifier

    def _mouse_modifiers(self, event) -> int:
        """Return the xterm modifier bitmask of a mouse event."""
        modifiers = 0
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            modifiers |= _MOUSE_SHIFT
        if event.modifiers() & Qt.KeyboardModifier.AltModifier:
            modifiers |= _MOUSE_ALT
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            modifiers |= _MOUSE_CONTROL
        return modifiers

    def _mouse_position(self, event) -> tuple[int, int]:
        """Return the zero based cell coordinates of a mouse event."""
        x = int((event.position().x() - self._PADDING_X) // max(1, self._cw))
        y = int((event.position().y() - self._PADDING_Y) // max(1, self._ch))
        x = max(0, min(x, self._columns - 1))
        y = max(0, min(y, self._rows - 1))
        return x, y

    @staticmethod
    def _button_index(button) -> int:
        """Return the xterm button index of a Qt mouse button."""
        if button == Qt.MouseButton.MiddleButton:
            return 1
        if button == Qt.MouseButton.RightButton:
            return 2
        return 0

    def _report_mouse(self, event, action: str) -> None:
        """Send a mouse event to the application.

        Args:
            event: The mouse event.
            action: The action name understood by the screen model.
        """
        x, y = self._mouse_position(event)
        if action == "motion":
            buttons = event.buttons()
            if buttons & Qt.MouseButton.MiddleButton:
                button = 1
            elif buttons & Qt.MouseButton.RightButton:
                button = 2
            elif buttons & Qt.MouseButton.LeftButton:
                button = 0
            else:
                button = 3
        else:
            button = self._button_index(event.button())
        encoded = self._screen.encode_mouse_event(
            action, button, x, y, self._mouse_modifiers(event)
        )
        if encoded:
            self.send_data.emit(encoded.encode("utf-8"))

    def mousePressEvent(self, event):
        """Start a selection or report the click to the application."""
        if self._mouse_reporting_active(event):
            self._report_mouse(event, "press")
            event.accept()
            return

        if event.button() == Qt.MouseButton.LeftButton:
            position = self._position_from_event(event)
            if position is None:
                event.accept()
                return
            abs_row, col = position
            click_count = event.clickCount() if hasattr(event, "clickCount") else 1
            if click_count >= 3:
                self._sel_mode = SEL_MODE_LINE
                self._sel_anchor = (abs_row, 0)
                self._sel_focus = (abs_row, self._columns - 1)
            elif click_count == 2:
                self._sel_mode = SEL_MODE_WORD
                self._select_word_at(abs_row, col)
            else:
                self._sel_mode = SEL_MODE_CHAR
                self._sel_anchor = (abs_row, col)
                self._sel_focus = (abs_row, col)
            self._sel_active = True
            self.update()
            event.accept()
            return

        if event.button() == Qt.MouseButton.RightButton:
            self._paste_clipboard()
            event.accept()
            return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        """Extend the selection or report the motion to the application."""
        if self._mouse_reporting_active(event):
            if event.buttons() & Qt.MouseButton.LeftButton:
                self._report_mouse(event, "motion")
            event.accept()
            return

        if self._sel_active and event.buttons() & Qt.MouseButton.LeftButton:
            position = self._position_from_event(event)
            if position is None:
                event.accept()
                return
            abs_row, col = position
            if self._sel_mode == SEL_MODE_WORD:
                self._select_word_at(abs_row, col)
            elif self._sel_mode == SEL_MODE_LINE:
                anchor = self._sel_anchor or (abs_row, 0)
                self._sel_anchor = (min(anchor[0], abs_row), 0)
                self._sel_focus = (max(anchor[0], abs_row), self._columns - 1)
            else:
                self._sel_focus = (abs_row, col)
            self.update()
            event.accept()
            return

        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        """Copy the selection or report the release to the application."""
        if self._mouse_reporting_active(event):
            self._report_mouse(event, "release")
            event.accept()
            return

        if event.button() == Qt.MouseButton.LeftButton and self._sel_active:
            text = self._selection_text()
            if text:
                QApplication.clipboard().setText(text)
            self.update()
            event.accept()
            return

        super().mouseReleaseEvent(event)

    def wheelEvent(self, event):
        """Scroll the scrollback or report the wheel to the application."""
        if self._mouse_reporting_active(event):
            delta = event.angleDelta().y()
            action = "wheel_up" if delta > 0 else "wheel_down"
            self._report_mouse(event, action)
            event.accept()
            return

        delta = event.angleDelta().y()
        hist_lines = self._count_history_lines()
        if delta > 0:
            self._scroll_offset = min(self._scroll_offset + 3, hist_lines)
        elif delta < 0:
            self._scroll_offset = max(self._scroll_offset - 3, 0)
        self._cache_valid = False
        self.update()
        self.history_changed.emit(self._scroll_offset, hist_lines)

    # ------------------------------------------------------------------
    # Focus reporting
    # ------------------------------------------------------------------
    def enterEvent(self, event):
        """Report that the terminal gained the mouse focus."""
        self._report_focus(True)
        super().enterEvent(event)

    def leaveEvent(self, event):
        """Report that the terminal lost the mouse focus."""
        self._report_focus(False)
        super().leaveEvent(event)

    def focusInEvent(self, event):
        """Report that the terminal gained the keyboard focus."""
        self._report_focus(True)
        super().focusInEvent(event)

    def focusOutEvent(self, event):
        """Report that the terminal lost the keyboard focus."""
        self._report_focus(False)
        super().focusOutEvent(event)

    def _report_focus(self, focused: bool) -> None:
        """Send a focus report to the application when requested.

        Args:
            focused: ``True`` when the terminal gained the focus.
        """
        encoded = self._screen.encode_focus_event(focused)
        if encoded:
            self.send_data.emit(encoded.encode("utf-8"))

    # ------------------------------------------------------------------
    # Scrollback
    # ------------------------------------------------------------------
    @property
    def rows(self) -> int:
        """Number of visible terminal rows."""
        return self._rows

    @property
    def scroll_offset(self) -> int:
        """Number of lines the viewport is scrolled up."""
        return self._scroll_offset

    def set_scroll_offset(self, offset: int) -> None:
        """Scroll the viewport.

        Args:
            offset: Number of lines to scroll up, clamped to the scrollback.
        """
        hist_lines = self._count_history_lines()
        offset = max(0, min(offset, hist_lines))
        if offset != self._scroll_offset:
            self._scroll_offset = offset
            self._cache_valid = False
            self.update()
            self.history_changed.emit(self._scroll_offset, hist_lines)

    # ------------------------------------------------------------------
    # Resizing
    # ------------------------------------------------------------------
    def resizeEvent(self, event):
        """Schedule a screen resize for the new widget size."""
        if self._cw > 0 and self._ch > 0:
            cols = max(20, (self.width() - 2 * self._PADDING_X) // self._cw)
            rows = max(5, (self.height() - 2 * self._PADDING_Y) // self._ch)
            if cols != self._columns or rows != self._rows:
                self._pending_cols = cols
                self._pending_rows = rows
                self._resize_timer.start(50)

    def _apply_resize(self):
        """Apply the pending screen resize and notify the emulator."""
        if not self.isVisible():
            return
        cols = self._pending_cols
        rows = self._pending_rows
        if cols < 1 or rows < 1:
            return
        if cols == self._columns and rows == self._rows:
            return

        self._resizing = True
        try:
            old_rows = self._rows
            old_cols = self._columns
            self._screen.resize(rows, cols)
            self._columns = cols
            self._rows = rows

            self._scroll_offset = min(self._scroll_offset, self._count_history_lines())
            self._cache_valid = False
            self._adjust_selection_on_resize(old_rows, old_cols)
            self.resized.emit(rows, cols)
            if self._emulator is not None:
                self._emulator.resize(rows, cols)
        except Exception:
            logger.debug("Terminal screen resize failed", exc_info=True)
            return
        finally:
            self._resizing = False

        self._flush_pending_feed()
        self.update()
        self.history_changed.emit(self._scroll_offset, self._count_history_lines())

    def _adjust_selection_on_resize(self, old_rows: int, old_cols: int) -> None:
        """Clamp the selection to the new screen dimensions.

        Args:
            old_rows: Previous number of rows.
            old_cols: Previous number of columns.
        """
        if self._sel_anchor is None or self._sel_focus is None:
            return
        self._sel_anchor = (
            min(self._sel_anchor[0], self._rows - 1),
            min(self._sel_anchor[1], self._columns - 1),
        )
        self._sel_focus = (
            min(self._sel_focus[0], self._rows - 1),
            min(self._sel_focus[1], self._columns - 1),
        )

    # ------------------------------------------------------------------
    # Output
    # ------------------------------------------------------------------
    def showEvent(self, event) -> None:
        """Flush buffered output once the widget becomes visible."""
        super().showEvent(event)
        self._flush_pending_feed()
        self._cache_valid = False
        self.update()
        self.history_changed.emit(self._scroll_offset, self._count_history_lines())

    def _flush_pending_feed(self) -> None:
        """Feed output that arrived while the widget was hidden."""
        if not self._pending_feed:
            return
        pending = "".join(self._pending_feed)
        self._pending_feed.clear()
        try:
            self._stream.feed(pending)
        except Exception:
            logger.debug("Terminal output could not be parsed", exc_info=True)
            return
        self._cache_valid = False

    def feed(self, text: str) -> None:
        """Feed terminal output into the screen model.

        Args:
            text: The output produced by the shell.
        """
        if self._resizing or not self.isVisible():
            self._pending_feed.append(text)
            if len(self._pending_feed) > 1000:
                self._pending_feed = ["".join(self._pending_feed)]
            return

        was_at_bottom = self._scroll_offset == 0
        was_alternate = self._screen.alternate_screen

        try:
            self._stream.feed(text)
        except Exception:
            logger.debug("Terminal output could not be parsed", exc_info=True)
            return

        if was_alternate != self._screen.alternate_screen:
            self._sel_active = False
            self._sel_anchor = None
            self._sel_focus = None
            self._scroll_offset = 0
        elif was_at_bottom:
            self._scroll_offset = 0

        self._cache_valid = False
        self.update()
        self.history_changed.emit(self._scroll_offset, self._count_history_lines())

    # ------------------------------------------------------------------
    # Painting
    # ------------------------------------------------------------------
    def _build_visible_cache(self) -> None:
        """Build the cache of the currently visible lines."""
        total_hist = self._count_history_lines()
        start = self._visible_start_index()
        lines: list[dict] = []
        for vis_row in range(self._rows):
            abs_idx = start + vis_row
            line = self._line_at(abs_idx)
            if line is None:
                lines.append({})
                continue
            lines.append({
                col: line.get(col, self._EMPTY) for col in range(self._columns)
            })
        self._visible_cache = lines
        self._cache_valid = True

    def _get_visible_lines(self) -> list[dict]:
        """Return the cached visible lines, rebuilding them when needed."""
        if not self._cache_valid:
            self._build_visible_cache()
        return self._visible_cache

    def _resolve_attrs(self, c):
        """Resolve the drawing attributes of a screen cell.

        Args:
            c: The cell character.

        Returns:
            A tuple with foreground colour, background colour and the bold,
            italic, underscore and blink flags.
        """
        fg = c.fg
        bg = c.bg
        bold = getattr(c, "bold", False)
        italics = getattr(c, "italics", False)
        underscore = getattr(c, "underscore", False)
        reverse = getattr(c, "reverse", False)
        blink = getattr(c, "blink", False)
        if reverse:
            qfg = _resolve_color(bg if bg != "default" else "default", self._bg)
            qbg = _resolve_color(fg if fg != "default" else "default", self._fg)
        else:
            qfg = _resolve_color(fg, self._fg)
            qbg = _resolve_color(bg, self._bg)
        return qfg, qbg, bold, italics, underscore, blink

    def paintEvent(self, event):
        """Render the visible part of the terminal screen."""
        if self._cw < 1 or self._ch < 1:
            return

        width = self.width()
        height = self.height()
        if self._backing_store_stale():
            self._backing_store = self._create_backing_store()
            damaged = QRect(0, 0, width, height)
        else:
            damaged = event.rect()

        painter = QPainter(self._backing_store)
        painter.setFont(self._font)
        default_fm = QFontMetrics(self._font)
        default_baseline = default_fm.ascent()

        painter.fillRect(damaged, self._bg)

        visible = self._get_visible_lines()
        if not visible:
            painter.end()
            self._blit()
            return

        cell_h = self._ch
        cell_w = self._cw
        pad_x = self._PADDING_X
        pad_y = self._PADDING_Y
        content_w = max(0, width - 2 * pad_x)
        content_h = max(0, height - 2 * pad_y)
        visible_rows = min(len(visible), content_h // cell_h)
        visible_cols = min(self._columns, content_w // cell_w)

        painter.setClipRect(damaged)

        start_row = max(0, (damaged.top() - pad_y) // cell_h)
        end_row = min(visible_rows, (damaged.bottom() - pad_y + cell_h) // cell_h)
        start_col = max(0, (damaged.left() - pad_x) // cell_w)
        end_col = min(visible_cols, (damaged.right() - pad_x + cell_w) // cell_w)

        for row_idx in range(start_row, end_row):
            line_dict = visible[row_idx]
            y = pad_y + row_idx * cell_h
            sel_range = self._selection_range(row_idx)
            col = start_col
            while col < end_col:
                c = line_dict.get(col, self._EMPTY)
                qfg, qbg, bold, italics, underscore, blink = self._resolve_attrs(c)
                is_sel = sel_range is not None and sel_range[0] <= col <= sel_range[1]

                run_start = col
                col += 1
                while col < end_col:
                    nc = line_dict.get(col, self._EMPTY)
                    nqfg, nqbg, nbold, nitalics, nunderscore, nblink = (
                        self._resolve_attrs(nc)
                    )
                    n_is_sel = (
                        sel_range is not None and sel_range[0] <= col <= sel_range[1]
                    )
                    if (
                        nqfg != qfg or nqbg != qbg or nbold != bold
                        or nitalics != italics or nunderscore != underscore
                        or nblink != blink or n_is_sel != is_sel
                    ):
                        break
                    col += 1

                run_width = (col - run_start) * cell_w
                x = pad_x + run_start * cell_w

                if is_sel:
                    painter.fillRect(x, y, run_width, cell_h, self._sel_bg)
                elif qbg != self._bg:
                    painter.fillRect(x, y, run_width, cell_h, qbg)

                if bold or italics:
                    f = QFont(self._font)
                    f.setBold(bold)
                    f.setItalic(italics)
                    painter.setFont(f)
                    baseline = QFontMetrics(f).ascent()
                else:
                    painter.setFont(self._font)
                    baseline = default_baseline

                text = "".join(
                    self._char_data(line_dict.get(col)) for col in range(run_start, col)
                )
                painter.setPen(QPen(qfg))
                painter.drawText(x, y + baseline, text)

                if underscore:
                    painter.drawLine(x, y + cell_h - 2, x + run_width, y + cell_h - 2)

                if blink and self._cursor_on:
                    painter.fillRect(x, y, run_width, cell_h, qfg)
                    painter.setPen(QPen(qbg))
                    painter.drawText(x, y + baseline, text)

        self._paint_cursor(painter, damaged, visible_rows, visible_cols, default_baseline)

        painter.end()
        self._blit()

    def _paint_cursor(self, painter, damaged, visible_rows, visible_cols, baseline) -> None:
        """Draw the text cursor when it is visible.

        Args:
            painter: The painter used for the screen.
            damaged: The damaged rectangle of the paint event.
            visible_rows: Number of rows that fit into the widget.
            visible_cols: Number of columns that fit into the widget.
            baseline: The baseline offset of the default font.
        """
        if self._screen.cursor.hidden:
            return
        if not (self._cursor_on or not self._screen.cursor_blink):
            return
        if not self.hasFocus() or self._scroll_offset != 0:
            return

        cursor_x = min(self._screen.cursor.x, self._columns - 1)
        cursor_y = self._screen.cursor.y
        if cursor_y < 0 or cursor_y >= visible_rows:
            return

        cx = self._PADDING_X + cursor_x * self._cw
        cy = self._PADDING_Y + cursor_y * self._ch
        cursor_rect = QRect(int(cx), int(cy), self._cw, self._ch)
        if cx + self._cw > self._PADDING_X + visible_cols * self._cw:
            return
        if not damaged.intersects(cursor_rect):
            return

        painter.fillRect(cx, cy, self._cw, self._ch, self._fg)
        char_obj = self._screen.buffer.get(cursor_y, {}).get(cursor_x)
        painter.setPen(QPen(self._bg))
        painter.drawText(cx, cy + baseline, self._char_data(char_obj))

    def _device_pixel_ratio(self) -> float:
        """Return the widget's device-pixel ratio, guarding against invalid values.

        Returns:
            The ratio between physical and logical pixels (1.0 when unknown).
        """
        dpr = self.devicePixelRatioF()
        return dpr if dpr > 0 else 1.0

    def _backing_store_stale(self) -> bool:
        """Return whether the backing store must be recreated for the current size or scaling.

        Returns:
            True when there is no store, or its logical size or device-pixel ratio no longer match.
        """
        store = self._backing_store
        if store is None:
            return True
        if abs(store.devicePixelRatio() - self._device_pixel_ratio()) > 1e-6:
            return True
        return store.deviceIndependentSize().toSize() != self.size()

    def _create_backing_store(self) -> QPixmap:
        """Create a backing store at the screen's physical resolution.

        NOTE: A store sized in logical pixels is stretched by the compositor on scaled displays
        (HiDPI, or 125%/150% fractional scaling as used on Linux Mint/Cinnamon), which renders the
        terminal text blurry. Allocating ``size * devicePixelRatio`` pixels and tagging the pixmap
        with that ratio keeps all painting in logical coordinates while glyphs are rasterized at full
        resolution.

        Returns:
            A pixmap covering the widget at device resolution.
        """
        dpr = self._device_pixel_ratio()
        physical = QSize(
            max(1, math.ceil(self.width() * dpr)), max(1, math.ceil(self.height() * dpr))
        )
        store = QPixmap(physical)
        store.setDevicePixelRatio(dpr)
        store.fill(self._bg)
        return store

    def _blit(self) -> None:
        """Copy the backing store onto the widget."""
        if self._backing_store is None:
            return
        widget_painter = QPainter(self)
        widget_painter.drawPixmap(0, 0, self._backing_store)
        widget_painter.end()

    # ------------------------------------------------------------------
    # Keyboard input
    # ------------------------------------------------------------------
    def _paste_clipboard(self) -> None:
        """Send the clipboard content to the shell."""
        text = QApplication.clipboard().text()
        if not text:
            return
        payload = text.encode("utf-8")
        if self._screen.bracketed_paste:
            payload = b"\x1b[200~" + payload + b"\x1b[201~"
        self.send_data.emit(payload)

    def _cursor_key(self, key) -> bytes | None:
        """Return the encoded sequence of a cursor key.

        Args:
            key: The Qt key code.

        Returns:
            The encoded sequence or ``None`` when the key is not a cursor key.
        """
        if self._screen.application_cursor_keys:
            return KEY_MAP_APPLICATION.get(key)
        return KEY_MAP.get(key)

    def event(self, event):
        """Keep keystrokes for the shell unless an IDE shortcut must reach the window.

        Args:
            event: The incoming event.

        Returns:
            Whether the event was handled.
        """
        if event.type() == QEvent.Type.ShortcutOverride:
            if event.key() not in _KEY_IGNORE and not (
                key_event_codes(event) & ide_passthrough_keys()
            ):
                event.accept()
                return True
        return super().event(event)

    def keyPressEvent(self, event):
        """Forward a keystroke to the shell when the terminal accepts input."""
        key = event.key()
        mods = event.modifiers()
        text = event.text()

        if key in _KEY_IGNORE:
            event.accept()
            return

        if (
            mods
            == (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
            and key == Qt.Key.Key_C
        ):
            self.copy_selection()
            event.accept()
            return

        if (
            mods
            == (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
            and key == Qt.Key.Key_V
        ):
            self._paste_clipboard()
            event.accept()
            return

        if mods == Qt.KeyboardModifier.ShiftModifier and key == Qt.Key.Key_Insert:
            self._paste_clipboard()
            event.accept()
            return

        if mods & Qt.KeyboardModifier.ControlModifier:
            if key in _CTRL_KEY_MAP:
                self.send_data.emit(bytes([_CTRL_KEY_MAP[key]]))
                event.accept()
                return
            if key in (Qt.Key.Key_Space, Qt.Key.Key_At, Qt.Key.Key_2):
                self.send_data.emit(b"\x00")
                event.accept()
                return
            if key == Qt.Key.Key_Backspace:
                self.send_data.emit(b"\x7f")
                event.accept()
                return
            if key == Qt.Key.Key_6:
                self.send_data.emit(b"\x1e")
                event.accept()
                return
            if key == Qt.Key.Key_Minus:
                self.send_data.emit(b"\x1f")
                event.accept()
                return

        if mods & Qt.KeyboardModifier.AltModifier:
            if text:
                self.send_data.emit(b"\x1b" + text.encode("utf-8"))
                event.accept()
                return
            if key in KEY_MAP:
                self.send_data.emit(b"\x1b" + KEY_MAP[key])
                event.accept()
                return

        if key in KEY_MAP:
            self.send_data.emit(self._cursor_key(key) or KEY_MAP[key])
            event.accept()
            return

        if text:
            self.send_data.emit(text.encode("utf-8"))
            event.accept()
            return

        event.accept()

    # ------------------------------------------------------------------
    # Public helpers
    # ------------------------------------------------------------------
    def set_theme(self, bg: str, fg: str, sel_bg: str) -> None:
        """Apply the terminal colours.

        Args:
            bg: Background colour.
            fg: Foreground colour.
            sel_bg: Selection background colour.
        """
        self._bg = QColor(bg)
        self._fg = QColor(fg)
        self._sel_bg = QColor(sel_bg)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self._backing_store = None
        self.update()

    def reset(self) -> None:
        """Clear the terminal and drop the scrollback."""
        self._screen.reset()
        self._scroll_offset = 0
        self._cache_valid = False
        self._sel_active = False
        self._sel_anchor = None
        self._sel_focus = None
        self.update()

    def copy_selection(self) -> None:
        """Copy the current selection to the clipboard."""
        text = self._selection_text()
        if text:
            QApplication.clipboard().setText(text)

    def select_all(self) -> None:
        """Select the whole visible screen."""
        start = self._visible_start_index()
        self._sel_active = True
        self._sel_mode = SEL_MODE_CHAR
        self._sel_anchor = (start, 0)
        self._sel_focus = (start + self._rows - 1, self._columns - 1)
        self.update()

    def clear_selection(self) -> None:
        """Clear the current selection."""
        self._sel_active = False
        self._sel_anchor = None
        self._sel_focus = None
        self.update()
