"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Signature help (parameter hints) for the Ironica editor: the provider-neutral result models, a
lightweight call-context scanner, the hint popup, and the controller that triggers provider lookups
on a worker thread while the user types a call.
"""

from __future__ import annotations

import html
import logging
from dataclasses import dataclass, field
from typing import Optional

from PyQt6.QtCore import QEvent, QObject, QPoint, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QApplication, QFrame, QLabel, QVBoxLayout, QWidget

from editor.base.window_frame import (
    bind_popup_to_anchor,
    popup_window_flags,
    window_can_show_popups,
)

logger = logging.getLogger(__name__)

_MAX_SCAN_CHARS = 8000
_MAX_SCAN_LINES = 80
_UPDATE_DELAY_MS = 60
_POPUP_GAP = 4
_MAX_DOC_CHARS = 400
_MAX_POPUP_WIDTH = 640

_NON_CALL_KEYWORDS = frozenset(
    {
        "if",
        "elif",
        "while",
        "for",
        "switch",
        "return",
        "and",
        "or",
        "not",
        "in",
        "is",
        "assert",
        "yield",
        "await",
        "lambda",
        "catch",
        "sizeof",
        "alignof",
        "decltype",
        "case",
        "else",
        "do",
        "with",
        "except",
        "del",
    }
)


@dataclass(frozen=True)
class SignatureInformation:
    """One callable signature shown in the hint popup.

    Attributes:
        label: Full signature text, for example ``"add(int a, int b) -> int"``.
        parameters: ``(start, end)`` offsets of each parameter inside ``label``.
        documentation: Optional short documentation shown under the signature.
    """

    label: str
    parameters: tuple[tuple[int, int], ...] = ()
    documentation: str = ""


@dataclass(frozen=True)
class SignatureHelp:
    """A provider's answer for the call around the caret.

    Attributes:
        signatures: Candidate signatures (overloads), best match first.
        active_signature: Index of the signature to show first.
        active_parameter: Index of the argument under the caret, or -1 when unknown.
    """

    signatures: tuple[SignatureInformation, ...] = field(default_factory=tuple)
    active_signature: int = 0
    active_parameter: int = -1


@dataclass(frozen=True)
class CallContext:
    """The call the caret is in, as found by :func:`find_call_context`.

    Attributes:
        open_paren: Offset of the call's ``(`` in the scanned text.
        active_argument: 0-based index of the argument under the caret.
        argument_start: Offset just past the ``(`` or ``,`` that starts the current argument.
    """

    open_paren: int
    active_argument: int
    argument_start: int


def parameter_offsets(label: str, parameters: list[str], start: int = 0) -> tuple:
    """Locate each parameter's text inside *label*, left to right.

    Args:
        label: Rendered signature.
        parameters: Parameter texts in order.
        start: Offset to start searching from (usually just past the ``(``).

    Returns:
        ``(start, end)`` pairs; parameters that cannot be found are skipped.
    """
    offsets = []
    cursor = start
    for parameter in parameters:
        if not parameter:
            continue
        index = label.find(parameter, cursor)
        if index < 0:
            continue
        offsets.append((index, index + len(parameter)))
        cursor = index + len(parameter)
    return tuple(offsets)


def _scan_start(text: str, offset: int) -> int:
    """Return where the call scan starts: a line start at most ``_MAX_SCAN_LINES`` lines and
    ``_MAX_SCAN_CHARS`` characters before *offset*.

    Args:
        text: Buffer text.
        offset: Caret offset.

    Returns:
        The scan start offset.
    """
    floor = max(0, offset - _MAX_SCAN_CHARS)
    start = offset
    for _ in range(_MAX_SCAN_LINES):
        newline = text.rfind("\n", floor, start)
        if newline < 0:
            if floor == 0:
                return 0
            first = text.find("\n", floor, offset)
            return first + 1 if first >= 0 else floor
        start = newline
    return start + 1


def _callee_word(text: str, paren: int) -> str:
    """Return the identifier right before the ``(`` at *paren*, or ``""``.

    Args:
        text: Buffer text.
        paren: Offset of ``(``.

    Returns:
        The identifier, possibly empty.
    """
    end = paren
    while end > 0 and text[end - 1] in " \t":
        end -= 1
    start = end
    while start > 0 and (text[start - 1].isalnum() or text[start - 1] == "_"):
        start -= 1
    return text[start:end]


def _has_callee(text: str, paren: int) -> bool:
    """Tell whether the ``(`` at *paren* opens a call rather than a grouping or a statement.

    Args:
        text: Buffer text.
        paren: Offset of ``(``.

    Returns:
        True when an identifier, ``)``, ``]`` or ``>`` precedes it and it is not a keyword.
    """
    index = paren
    while index > 0 and text[index - 1] in " \t":
        index -= 1
    if index == 0:
        return False
    previous = text[index - 1]
    if previous in ")]>":
        return True
    if not (previous.isalnum() or previous == "_"):
        return False
    word = _callee_word(text, paren)
    return bool(word) and not word[0].isdigit() and word not in _NON_CALL_KEYWORDS


def find_call_context(
    text: str, offset: int, language: str = "python"
) -> Optional[CallContext]:
    """Find the call whose argument list contains *offset*.

    Scans forward from a bounded window before the caret, skipping string, character and comment
    literals, and tracks bracket nesting. A ``{`` between the call and the caret (a lambda or block
    body) ends the call context.

    Args:
        text: Buffer text.
        offset: Caret offset into *text*.
        language: ``"python"`` or a C-family language id (``"cpp"``, ``"c"``).

    Returns:
        The enclosing call, or None when the caret is not inside call arguments.
    """
    if offset <= 0 or offset > len(text):
        return None
    python = language == "python"
    index = _scan_start(text, offset)
    stack: list[list[int]] = []
    while index < offset:
        char = text[index]
        if python and char == "#":
            newline = text.find("\n", index, offset)
            if newline < 0:
                return None
            index = newline + 1
            continue
        if not python and char == "/" and index + 1 < len(text):
            following = text[index + 1]
            if following == "/":
                newline = text.find("\n", index, offset)
                if newline < 0:
                    return None
                index = newline + 1
                continue
            if following == "*":
                close = text.find("*/", index + 2)
                if close < 0 or close + 2 > offset:
                    return None
                index = close + 2
                continue
        if char in "\"'":
            if python and text.startswith(char * 3, index):
                close = text.find(char * 3, index + 3)
                if close < 0 or close + 3 > offset:
                    return None
                index = close + 3
                continue
            if not python and char == '"' and index > 0 and text[index - 1] == "R":
                open_paren = text.find("(", index)
                delimiter = text[index + 1 : open_paren] if open_paren > 0 else ""
                close = (
                    text.find(")" + delimiter + '"', open_paren)
                    if open_paren > 0
                    else -1
                )
                if close < 0 or close + len(delimiter) + 2 > offset:
                    return None
                index = close + len(delimiter) + 2
                continue
            probe = index + 1
            while probe < offset:
                current = text[probe]
                if current == "\\":
                    probe += 2
                    continue
                if current == char or current == "\n":
                    break
                probe += 1
            if probe >= offset:
                return None
            index = probe + 1
            continue
        if char in "([{":
            stack.append([ord(char), index, 0, index + 1])
        elif char in ")]}":
            if stack:
                stack.pop()
        elif char == "," and stack:
            frame = stack[-1]
            frame[2] += 1
            frame[3] = index + 1
        index += 1

    for frame in reversed(stack):
        if frame[0] == ord("{"):
            return None
        if frame[0] == ord("("):
            if not _has_callee(text, frame[1]):
                return None
            return CallContext(
                open_paren=frame[1], active_argument=frame[2], argument_start=frame[3]
            )
    return None


def render_signature_html(
    signature: SignatureInformation,
    active_parameter: int,
    index: int,
    count: int,
    muted: QColor,
    accent: QColor,
) -> str:
    """Render *signature* as rich text with the active parameter emphasised.

    Args:
        signature: Signature to render.
        active_parameter: Index of the highlighted parameter, or -1.
        index: Position of *signature* among the overloads.
        count: Number of overloads.
        muted: Colour of secondary text.
        accent: Colour of the active parameter.

    Returns:
        HTML for a QLabel.
    """
    label = signature.label
    pieces = []
    cursor = 0
    if 0 <= active_parameter < len(signature.parameters):
        start, end = signature.parameters[active_parameter]
        pieces.append(html.escape(label[:start]))
        pieces.append(
            f'<b><u style="color:{accent.name()}">{html.escape(label[start:end])}</u></b>'
        )
        cursor = end
    pieces.append(html.escape(label[cursor:]))
    body = "".join(pieces)
    counter = ""
    if count > 1:
        counter = (
            f'<span style="color:{muted.name()}">&#9650;&#9660; {index + 1}/{count}</span>'
            "&nbsp;&nbsp;"
        )
    doc = (signature.documentation or "").strip()
    if len(doc) > _MAX_DOC_CHARS:
        doc = doc[: _MAX_DOC_CHARS - 1].rstrip() + "…"
    doc_html = ""
    if doc:
        doc_html = (
            f'<div style="color:{muted.name()}; margin-top:4px">'
            f"{html.escape(doc).replace(chr(10), '<br>')}</div>"
        )
    return f'<div style="white-space:pre-wrap">{counter}<code>{body}</code></div>{doc_html}'


class SignatureHelpPopup(QFrame):
    """Non-activating popup that shows the signature of the call being typed."""

    def __init__(self, parent: QWidget) -> None:
        """Create the popup.

        Args:
            parent: The editor the popup belongs to.
        """
        super().__init__(
            parent,
            popup_window_flags(
                Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint
            ),
        )
        self.setObjectName("signatureHelpPopup")
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 5, 8, 5)
        self.label = QLabel(self)
        self.label.setObjectName("signatureHelpLabel")
        self.label.setTextFormat(Qt.TextFormat.RichText)
        self.label.setWordWrap(True)
        self.label.setMaximumWidth(_MAX_POPUP_WIDTH)
        layout.addWidget(self.label)
        self.muted = QColor("#9DA5B4")
        self.accent = QColor("#4EB0CC")

    def retheme(self, bg: QColor, fg: QColor, sel: QColor) -> None:
        """Adopt the editor's colours.

        Args:
            bg: Editor background.
            fg: Editor foreground.
            sel: Selection/accent colour.
        """
        dark = bg.lightness() < 128
        surface = bg.lighter(118) if dark else bg.darker(104)
        border = bg.lighter(155) if dark else bg.darker(118)
        self.muted = fg.darker(150) if dark else fg.lighter(170)
        self.accent = sel if sel.isValid() else QColor("#4EB0CC")
        self.setStyleSheet(
            f"QFrame#signatureHelpPopup {{ background: {surface.name()};"
            f" border: 1px solid {border.name()}; border-radius: 6px; }}"
            f"QLabel#signatureHelpLabel {{ color: {fg.name()}; background: transparent; }}"
        )

    def show_html(
        self, content: str, anchor: QPoint, line_height: int, host: QWidget
    ) -> None:
        """Show *content* above the caret line, or below it when there is no room.

        Args:
            content: Rich text to display.
            anchor: Global position of the caret's line top-left.
            line_height: Height of the caret line in pixels.
            host: Widget the popup is anchored to.
        """
        self.label.setText(content)
        self.adjustSize()
        size = self.sizeHint()
        x = anchor.x()
        y = anchor.y() - size.height() - _POPUP_GAP
        screen = QApplication.screenAt(anchor) or host.screen()
        if screen is not None:
            area = screen.availableGeometry()
            if y < area.top():
                y = anchor.y() + line_height + _POPUP_GAP
            x = max(area.left(), min(x, area.right() - size.width()))
        bind_popup_to_anchor(self, host)
        self.move(QPoint(x, y))
        if not self.isVisible():
            self.show()


class SignatureHelpController(QObject):
    """Ask the provider for signature help while the caret is inside a call.

    The popup opens when ``(`` or ``,`` is typed (or on an explicit trigger), follows the active
    argument as the caret moves, and closes when the caret leaves the call, on Escape, or when the
    editor loses focus. Up/Down cycle overloads while the completion list is closed.

    Attributes:
        editor: The code editor.
        popup: The hint popup.
    """

    _resolved = pyqtSignal(int, object)

    def __init__(self, editor: QWidget, provider, language: str) -> None:
        """Attach signature help to *editor*.

        Args:
            editor: The code editor (a QsciScintilla).
            provider: Language provider implementing ``get_signature_help``.
            language: Language id, used by the call-context scanner.
        """
        super().__init__(editor)
        self.editor = editor
        self.provider = provider
        self.language = language
        self.popup = SignatureHelpPopup(editor)
        self._generation = 0
        self._shutdown = False
        self._result: Optional[SignatureHelp] = None
        self._overload = 0
        self._context: Optional[CallContext] = None
        self._pending_trigger = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(_UPDATE_DELAY_MS)
        self._timer.timeout.connect(self._update)
        self._resolved.connect(self._on_resolved)
        editor.installEventFilter(self)
        editor.cursorPositionChanged.connect(self._on_cursor_moved)
        editor.textChanged.connect(self._on_cursor_moved)

    def is_visible(self) -> bool:
        """Tell whether the hint popup is showing.

        Returns:
            True while the popup is visible.
        """
        return self.popup.isVisible()

    def trigger(self) -> None:
        """Show signature help for the call around the caret (explicit request)."""
        self._pending_trigger = True
        self._update()

    def hide(self) -> None:
        """Close the popup and forget the current call."""
        self._generation += 1
        self._timer.stop()
        self._context = None
        self._result = None
        self._pending_trigger = False
        if self.popup.isVisible():
            self.popup.hide()

    def retheme(self, bg: QColor, fg: QColor, sel: QColor) -> None:
        """Forward theme colours to the popup.

        Args:
            bg: Editor background.
            fg: Editor foreground.
            sel: Accent colour.
        """
        self.popup.retheme(bg, fg, sel)
        if self._result is not None and self.popup.isVisible():
            self._render()

    def shutdown(self) -> None:
        """Detach from the editor; pending results are dropped."""
        self._shutdown = True
        self.hide()
        try:
            self.editor.removeEventFilter(self)
            self.editor.cursorPositionChanged.disconnect(self._on_cursor_moved)
            self.editor.textChanged.disconnect(self._on_cursor_moved)
        except (RuntimeError, TypeError):
            pass
        self.popup.deleteLater()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Handle trigger characters and popup navigation keys on the editor.

        Args:
            watched: The editor.
            event: The event.

        Returns:
            True when the event was consumed.
        """
        if watched is not self.editor or self._shutdown:
            return False
        kind = event.type()
        if kind == QEvent.Type.KeyPress:
            return self._on_key(event)
        if kind in (QEvent.Type.FocusOut, QEvent.Type.Hide, QEvent.Type.Close):
            self.hide()
        return False

    def _completion_visible(self) -> bool:
        """Tell whether the completion list currently owns the navigation keys.

        Returns:
            True while the completion popup is visible.
        """
        widget = getattr(self.editor, "_autocompletion_widget", None)
        popup = getattr(widget, "popup", None)
        try:
            return bool(popup is not None and popup.isVisible())
        except RuntimeError:
            return False

    def _on_key(self, event) -> bool:
        """React to a key press before the editor handles it.

        Args:
            event: The key event.

        Returns:
            True when the key was consumed.
        """
        key = event.key()
        if self.popup.isVisible() and not self._completion_visible():
            no_modifier = event.modifiers() == Qt.KeyboardModifier.NoModifier
            if key == Qt.Key.Key_Escape:
                self.hide()
                return True
            count = len(self._result.signatures) if self._result else 0
            if no_modifier and count > 1 and key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
                step = 1 if key == Qt.Key.Key_Down else -1
                self._overload = (self._overload + step) % count
                self._render()
                return True
        text = event.text()
        if text in ("(", ","):
            self._pending_trigger = True
            self._timer.start()
        elif text == ")" and self.popup.isVisible():
            self._timer.start()
        return False

    def _on_cursor_moved(self, *_args) -> None:
        """Re-evaluate the call context after the caret moved or the text changed."""
        if self._shutdown:
            return
        if self.popup.isVisible() or self._pending_trigger:
            self._timer.start()

    def _caret_offset(self, text: str) -> Optional[int]:
        """Return the caret's character offset into *text*.

        Args:
            text: Current buffer text.

        Returns:
            The offset, or None when it cannot be computed.
        """
        try:
            line, column = self.editor.getCursorPosition()
            lines = text.split("\n")
            if line >= len(lines):
                return None
            return sum(len(item) + 1 for item in lines[:line]) + min(
                column, len(lines[line])
            )
        except Exception:
            return None

    def _update(self) -> None:
        """Find the call at the caret and ask the provider about it, or hide."""
        if self._shutdown:
            return
        if getattr(self.editor, "current_provider", None) is not self.provider:
            self.hide()
            return
        try:
            text = self.editor.text()
        except RuntimeError:
            return
        offset = self._caret_offset(text)
        context = (
            find_call_context(text, offset, self.language)
            if offset is not None
            else None
        )
        if context is None:
            self.hide()
            return
        same_call = (
            self._context is not None and self._context.open_paren == context.open_paren
        )
        if not (self.popup.isVisible() or self._pending_trigger):
            return
        self._pending_trigger = False
        self._context = context
        if same_call and self._result is not None:
            self._render()
        self._request(text, offset, same_call)

    def _request(self, text: str, offset: int, same_call: bool) -> None:
        """Resolve signature help for *offset* on the shared provider worker.

        Args:
            text: Buffer snapshot.
            offset: Caret offset.
            same_call: Whether the caret stayed in the call already shown.
        """
        from editor.Ironica.utils.hover_controller import _hover_worker

        self._generation += 1
        generation = self._generation
        prefix = text[:offset]
        line = prefix.count("\n")
        column = offset - (prefix.rfind("\n") + 1)
        file_path = getattr(self.editor, "current_file_path", None) or None
        provider = self.provider
        controller = self
        if not same_call:
            self._overload = 0

        def job() -> None:
            if controller._shutdown or controller._generation != generation:
                return
            try:
                result = provider.get_signature_help(
                    text, line, column, file_path=file_path
                )
            except Exception:
                logger.debug("Signature help lookup failed", exc_info=True)
                result = None
            try:
                controller._resolved.emit(generation, result)
            except RuntimeError:
                pass

        _hover_worker().submit(job)

    def _on_resolved(self, generation: int, result: object) -> None:
        """Show a finished lookup when it still belongs to the caret's call.

        Args:
            generation: Request generation.
            result: The provider's SignatureHelp, or None.
        """
        if self._shutdown or generation != self._generation or self._context is None:
            return
        if not isinstance(result, SignatureHelp) or not result.signatures:
            self.hide()
            return
        if self._result is None or len(result.signatures) != len(
            self._result.signatures
        ):
            self._overload = min(
                max(result.active_signature, 0), len(result.signatures) - 1
            )
        self._result = result
        self._render()

    def _active_parameter(self, signature: SignatureInformation) -> int:
        """Return the parameter to highlight in *signature*.

        Args:
            signature: The signature on display.

        Returns:
            The provider's active parameter when it applies to the overload shown first,
            otherwise the argument index from the local scan; -1 past the last parameter.
        """
        result = self._result
        index = -1
        if result is not None and self._overload == result.active_signature:
            index = result.active_parameter
        if index < 0 and self._context is not None:
            index = self._context.active_argument
        return index if 0 <= index < len(signature.parameters) else -1

    def _render(self) -> None:
        """Paint the current overload into the popup and place it at the call."""
        result = self._result
        context = self._context
        if result is None or context is None or not result.signatures:
            return
        if not window_can_show_popups(self.editor) or not self.editor.hasFocus():
            return
        self._overload %= len(result.signatures)
        signature = result.signatures[self._overload]
        content = render_signature_html(
            signature,
            self._active_parameter(signature),
            self._overload,
            len(result.signatures),
            self.popup.muted,
            self.popup.accent,
        )
        anchor = self._anchor()
        if anchor is None:
            return
        point, line_height = anchor
        self.popup.show_html(content, point, line_height, self.editor)

    def _anchor(self) -> Optional[tuple[QPoint, int]]:
        """Return the global top-left of the caret line at the call's ``(`` and the line height.

        Returns:
            ``(point, line_height)``, or None when the position is off screen.
        """
        editor = self.editor
        try:
            position = int(editor.SendScintilla(editor.SCI_GETCURRENTPOS))
            line = int(editor.SendScintilla(editor.SCI_LINEFROMPOSITION, position))
            x = int(editor.SendScintilla(editor.SCI_POINTXFROMPOSITION, 0, position))
            y = int(editor.SendScintilla(editor.SCI_POINTYFROMPOSITION, 0, position))
            height = max(1, int(editor.SendScintilla(editor.SCI_TEXTHEIGHT, line)))
            viewport = editor.viewport()
        except Exception:
            return None
        if y < 0 or y > viewport.height():
            return None
        return viewport.mapToGlobal(QPoint(max(0, x), y)), height
