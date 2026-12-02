"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Terminal screen model used by the DreamStudio terminal emulator.

The model extends pyte's ``HistoryScreen`` with the terminal features that
interactive applications rely on: an alternate screen buffer (DECSET 1049),
mouse reporting modes, bracketed paste, focus reporting, xterm compatible
resizing and DEC private mode tracking.
"""

from editor import *

from collections import defaultdict
from typing import Any, Optional

from pyte.screens import Cursor, HistoryScreen as PyteHistoryScreen
from pyte.screens import Screen as PyteScreen
from pyte.screens import StaticDefaultDict
from pyte.streams import Stream


class EnhancedHistoryScreen(PyteHistoryScreen):
    """VT520 style screen with an alternate buffer and xterm compatible resizing.

    The screen keeps two independent buffers: the *primary* buffer holds the
    regular shell output and its scrollback, the *alternate* buffer is used by
    full screen applications such as ``nano`` or ``vim`` (DECSET 1049).  While
    the alternate buffer is active the scrollback is left untouched, exactly
    like a real terminal does.

    Attributes:
        alternate_screen: Whether the alternate buffer is currently displayed.
        bracketed_paste: Whether pasted text has to be wrapped in paste markers.
        focus_reporting: Whether focus changes have to be reported to the app.
        cursor_blink: Whether the cursor is allowed to blink.
        application_cursor_keys: Whether cursor keys use the SS3 encoding.
        application_keypad: Whether the keypad uses the application encoding.
        mouse_mode: Active mouse tracking mode, ``0`` disables mouse reporting.
        mouse_sgr: Whether mouse reports use the SGR (1006) encoding.
        mouse_utf8: Whether mouse reports use the UTF-8 (1005) encoding.
    """

    MODE_CURSOR_KEYS = 1
    MODE_KEYPAD_APPLICATION = 10
    MODE_CURSOR_BLINK = 12
    MODE_CURSOR_VISIBLE = 25
    MODE_ALTERNATE_SCREEN = 47
    MODE_MOUSE_PRESS = 1000
    MODE_MOUSE_DRAG = 1002
    MODE_MOUSE_MOTION = 1003
    MODE_FOCUS_REPORT = 1004
    MODE_MOUSE_UTF8 = 1005
    MODE_MOUSE_SGR = 1006
    MODE_ALTERNATE_SCROLL = 1007
    MODE_SAVE_CURSOR = 1048
    MODE_ALTERNATE_SCREEN_CURSOR = 1049
    MODE_BRACKETED_PASTE = 2004

    def __init__(self, columns: int, rows: int, history: int = 10000) -> None:
        """Create the screen and prepare both buffer states.

        Args:
            columns: Initial number of columns.
            rows: Initial number of rows.
            history: Number of scrollback lines kept for the primary buffer.
        """
        self._alternate_screen = False
        self._primary_buffer: Optional[dict] = None
        self._primary_cursor: Optional[Cursor] = None
        self._primary_margins = None
        self._primary_savepoints: Optional[list] = None
        self._alternate_buffer: Optional[dict] = None
        self._alternate_cursor: Optional[Cursor] = None
        self._alternate_margins = None
        self._alternate_savepoints: Optional[list] = None
        self._mouse_mode = 0
        self._mouse_sgr = False
        self._mouse_utf8 = False
        self._bracketed_paste = False
        self._focus_reporting = False
        self._cursor_blink = True
        self._application_cursor_keys = False
        self._application_keypad = False
        super().__init__(columns, rows, history)

    # ------------------------------------------------------------------
    # Public state
    # ------------------------------------------------------------------
    @property
    def alternate_screen(self) -> bool:
        """Whether the alternate (full screen) buffer is currently displayed."""
        return self._alternate_screen

    @property
    def bracketed_paste(self) -> bool:
        """Whether pasted text has to be wrapped in bracketed paste markers."""
        return self._bracketed_paste

    @property
    def focus_reporting(self) -> bool:
        """Whether focus changes have to be reported to the application."""
        return self._focus_reporting

    @property
    def cursor_blink(self) -> bool:
        """Whether the cursor is allowed to blink."""
        return self._cursor_blink

    @property
    def application_cursor_keys(self) -> bool:
        """Whether cursor keys have to use the SS3 (application) encoding."""
        return self._application_cursor_keys

    @property
    def application_keypad(self) -> bool:
        """Whether the keypad has to use the application encoding."""
        return self._application_keypad

    @property
    def mouse_mode(self) -> int:
        """Active mouse tracking mode, ``0`` when mouse reporting is disabled."""
        return self._mouse_mode

    @property
    def mouse_sgr(self) -> bool:
        """Whether mouse reports use the SGR (1006) encoding."""
        return self._mouse_sgr

    @property
    def mouse_utf8(self) -> bool:
        """Whether mouse reports use the UTF-8 (1005) encoding."""
        return self._mouse_utf8

    # ------------------------------------------------------------------
    # DEC private modes
    # ------------------------------------------------------------------
    def set_mode(self, *modes: int, **kwargs: Any) -> None:
        """Enable the requested terminal modes.

        Private DEC modes are tracked so that the emulator can react to the
        alternate screen, mouse reporting, bracketed paste and cursor options.

        Args:
            *modes: Mode numbers as transmitted by the application.
            **kwargs: ``private`` marks the modes as DEC private modes.
        """
        if kwargs.get("private"):
            for mode in modes:
                self._apply_private_mode(mode, True)
        super().set_mode(*modes, **kwargs)

    def reset_mode(self, *modes: int, **kwargs: Any) -> None:
        """Disable the requested terminal modes.

        Args:
            *modes: Mode numbers as transmitted by the application.
            **kwargs: ``private`` marks the modes as DEC private modes.
        """
        if kwargs.get("private"):
            for mode in modes:
                self._apply_private_mode(mode, False)
        super().reset_mode(*modes, **kwargs)

    def _apply_private_mode(self, mode: int, enabled: bool) -> None:
        """Track a DEC private mode and apply the behaviour it controls.

        Args:
            mode: The DEC private mode number.
            enabled: Whether the mode was set or reset.
        """
        if mode == self.MODE_ALTERNATE_SCREEN_CURSOR:
            if enabled:
                self.save_cursor()
                self.set_alternate_screen(True, clear=True)
            else:
                self.set_alternate_screen(False)
                self.restore_cursor()
        elif mode == self.MODE_ALTERNATE_SCREEN:
            self.set_alternate_screen(enabled)
        elif mode == self.MODE_SAVE_CURSOR:
            if enabled:
                self.save_cursor()
            else:
                self.restore_cursor()
        elif mode == self.MODE_CURSOR_KEYS:
            self._application_cursor_keys = enabled
        elif mode == self.MODE_CURSOR_BLINK:
            self._cursor_blink = enabled
        elif mode == self.MODE_BRACKETED_PASTE:
            self._bracketed_paste = enabled
        elif mode == self.MODE_FOCUS_REPORT:
            self._focus_reporting = enabled
        elif mode in (
            self.MODE_MOUSE_PRESS,
            self.MODE_MOUSE_DRAG,
            self.MODE_MOUSE_MOTION,
        ):
            self._mouse_mode = mode if enabled else 0
        elif mode == self.MODE_MOUSE_UTF8:
            self._mouse_utf8 = enabled
        elif mode == self.MODE_MOUSE_SGR:
            self._mouse_sgr = enabled

    def set_keypad_application(self) -> None:
        """Enable the application keypad mode (``ESC =``)."""
        self._application_keypad = True

    def set_keypad_numeric(self) -> None:
        """Disable the application keypad mode (``ESC >``)."""
        self._application_keypad = False

    # ------------------------------------------------------------------
    # Alternate screen buffer
    # ------------------------------------------------------------------
    def set_alternate_screen(self, enabled: bool, clear: bool = False) -> None:
        """Switch between the primary and the alternate screen buffer.

        Args:
            enabled: ``True`` shows the alternate buffer, ``False`` restores the
                primary buffer together with its cursor and margins.
            clear: Whether the alternate buffer has to be cleared on entry.
        """
        if enabled == self._alternate_screen:
            return

        if enabled:
            self._primary_buffer = self.buffer
            self._primary_cursor = self.cursor
            self._primary_margins = self.margins
            self._primary_savepoints = self.savepoints
            if self._alternate_buffer is None:
                self._alternate_buffer = self._new_buffer()
                self._alternate_cursor = Cursor(0, 0)
                self._alternate_margins = None
                self._alternate_savepoints = []
            self.buffer = self._alternate_buffer
            self.cursor = self._alternate_cursor
            self.margins = self._alternate_margins
            self.savepoints = self._alternate_savepoints
            self._alternate_screen = True
            if clear:
                self.erase_in_display(2)
                self.cursor_position()
        else:
            self._alternate_buffer = self.buffer
            self._alternate_cursor = self.cursor
            self._alternate_margins = self.margins
            self._alternate_savepoints = self.savepoints
            self.buffer = self._primary_buffer
            self.cursor = self._primary_cursor
            self.margins = self._primary_margins
            self.savepoints = self._primary_savepoints
            self._alternate_screen = False

    def _new_buffer(self) -> dict:
        """Create an empty screen buffer with the same defaults pyte uses."""
        return defaultdict(lambda: StaticDefaultDict(self.default_char))

    def index(self) -> None:
        """Scroll the screen up one line.

        Scrolling the alternate buffer never adds lines to the scrollback.
        """
        if self._alternate_screen:
            PyteScreen.index(self)
        else:
            super().index()

    def reverse_index(self) -> None:
        """Scroll the screen down one line.

        Scrolling the alternate buffer never adds lines to the scrollback.
        """
        if self._alternate_screen:
            PyteScreen.reverse_index(self)
        else:
            super().reverse_index()

    # ------------------------------------------------------------------
    # Resizing
    # ------------------------------------------------------------------
    def resize(self, lines: Optional[int] = None, columns: Optional[int] = None) -> None:
        """Resize the screen while preserving the scrollback.

        Shrinking the screen moves the lines that no longer fit into the
        scrollback instead of dropping them, growing it appends empty rows.

        Args:
            lines: New number of rows, ``None`` keeps the current value.
            columns: New number of columns, ``None`` keeps the current value.
        """
        new_lines = lines or self.lines
        new_columns = columns or self.columns
        if new_lines == self.lines and new_columns == self.columns:
            return

        old_lines = self.lines
        old_columns = self.columns

        if new_columns != old_columns:
            self._resize_columns(self.buffer, old_columns, new_columns)
            for stored in (self._primary_buffer, self._alternate_buffer):
                if stored is not None and stored is not self.buffer:
                    self._resize_columns(stored, old_columns, new_columns)

        if new_lines != old_lines:
            self._resize_rows(new_lines, old_lines)

        self.lines = new_lines
        self.columns = new_columns
        self.margins = None
        self.dirty.update(range(new_lines))
        self.ensure_hbounds()
        self.ensure_vbounds()

    @staticmethod
    def _resize_columns(buffer: dict, old_columns: int, new_columns: int) -> None:
        """Trim the cells of every row when the screen gets narrower.

        Args:
            buffer: The screen buffer to trim.
            old_columns: Previous number of columns.
            new_columns: New number of columns.
        """
        if new_columns >= old_columns:
            return
        for line in buffer.values():
            for x in range(new_columns, old_columns):
                line.pop(x, None)

    def _resize_rows(self, new_lines: int, old_lines: int) -> None:
        """Add or remove screen rows, moving lines through the scrollback.

        Args:
            new_lines: New number of rows.
            old_lines: Previous number of rows.
        """
        for buffer, is_primary in self._row_resize_targets():
            rows = [buffer.get(y) for y in range(old_lines)]
            if new_lines < old_lines:
                removed = old_lines - new_lines
                if is_primary:
                    for row in rows[:removed]:
                        if row is not None:
                            self.history.top.append(row)
                    rows = rows[removed:]
                else:
                    # The alternate buffer has no scrollback, the application
                    # owns the layout and redraws it after the resize.
                    rows = rows[:new_lines]
            else:
                rows = rows + [None] * (new_lines - old_lines)

            buffer.clear()
            for y, row in enumerate(rows):
                if row is not None:
                    buffer[y] = row

    def _row_resize_targets(self) -> list:
        """Return the buffers that have to be resized together with their kind.

        Returns:
            A list of ``(buffer, is_primary)`` tuples.
        """
        targets = [(self.buffer, not self._alternate_screen)]
        stored = (
            self._primary_buffer if self._alternate_screen else self._alternate_buffer
        )
        if stored is not None and stored is not self.buffer:
            targets.append((stored, self._alternate_screen))
        return targets

    def reset(self) -> None:
        """Reset the terminal to its initial state and drop the alternate buffer."""
        if self._alternate_screen:
            self.set_alternate_screen(False)
        super().reset()
        self._primary_cursor = self.cursor
        self._primary_margins = self.margins
        self._primary_savepoints = self.savepoints
        self._alternate_buffer = None
        self._alternate_cursor = None
        self._alternate_margins = None
        self._alternate_savepoints = None

    # ------------------------------------------------------------------
    # Input encoding
    # ------------------------------------------------------------------
    def encode_mouse_event(
        self,
        action: str,
        button: int,
        x: int,
        y: int,
        modifiers: int = 0,
    ) -> Optional[str]:
        """Encode a mouse event for the application.

        Args:
            action: One of ``press``, ``release``, ``motion``, ``wheel_up`` or
                ``wheel_down``.
            button: Button index, ``0`` left, ``1`` middle, ``2`` right.
            x: Zero based column of the event.
            y: Zero based row of the event.
            modifiers: Modifier bitmask, ``4`` shift, ``8`` alt, ``16`` control.

        Returns:
            The encoded escape sequence or ``None`` when reporting is disabled.
        """
        if not self._mouse_mode:
            return None

        column = x + 1
        row = y + 1

        if self._mouse_sgr:
            if action == "wheel_up":
                code = 64
            elif action == "wheel_down":
                code = 65
            elif action == "motion":
                code = 32 + button
            else:
                code = button
            final = "m" if action == "release" else "M"
            return f"\x1b[<{code + modifiers};{column};{row}{final}"

        # Legacy X10 / X11 encoding, the release is reported as button three.
        if action == "wheel_up":
            code = 64
        elif action == "wheel_down":
            code = 65
        elif action == "motion":
            code = 32 + button
        elif action == "release":
            code = 3
        else:
            code = button
        legacy = 32 + code + modifiers
        if legacy > 255:
            return None
        return f"\x1b[M{chr(legacy)}{chr(32 + column)}{chr(32 + row)}"

    def encode_focus_event(self, focused: bool) -> Optional[str]:
        """Encode a focus change report for the application.

        Args:
            focused: ``True`` when the terminal gained focus.

        Returns:
            The encoded escape sequence or ``None`` when reporting is disabled.
        """
        if not self._focus_reporting:
            return None
        return "\x1b[I" if focused else "\x1b[O"


class EnhancedStream(Stream):
    """Terminal stream that understands the escape sequences pyte omits.

    The stream adds DEC keypad mode switching (``ESC =`` and ``ESC >``) and
    enables charset designation so that DEC special graphics and the
    ``SO``/``SI`` shifts render correctly.
    """

    escape = dict(
        Stream.escape,
        **{
            "=": "set_keypad_application",
            ">": "set_keypad_numeric",
        },
    )

    def __init__(self, screen: EnhancedHistoryScreen) -> None:
        """Attach the stream to a screen.

        Args:
            screen: The screen that receives the parsed output.
        """
        super().__init__(screen)
        self.use_utf8 = False
