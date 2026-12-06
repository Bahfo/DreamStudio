"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Ctrl+hover navigation links for the code editor: while Ctrl is held, the identifier under the
pointer is resolved in the background and, when it has a definition, underlined and drawn in
the link colour with a pointing-hand cursor so Ctrl+Click can follow it.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable, Optional

from PyQt6.Qsci import QsciScintilla
from PyQt6.QtCore import QObject, QPoint, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QCursor
from PyQt6.QtWidgets import QApplication

logger = logging.getLogger(__name__)

#: Indicator slots drawing the link (underline, then text colour on top of semantic colours).
UNDERLINE_SLOT = 24
TEXT_SLOT = 25

_INDIC_PLAIN = getattr(QsciScintilla, "INDIC_PLAIN", 0)
_INDIC_TEXTFORE = getattr(QsciScintilla, "INDIC_TEXTFORE", 17)


class _ResolveJob:
    """One background definition lookup.

    Attributes:
        token: ``(revision, start, end)`` identifying the hovered token.
        args: Arguments for the resolver.
    """

    __slots__ = ("token", "args")

    def __init__(self, token: tuple, args: tuple) -> None:
        self.token = token
        self.args = args


class GotoLinkController(QObject):
    """Shows a navigation link on the identifier under the pointer while Ctrl is held.

    Lookups run on one daemon thread, newest request first. Positive results are cached per
    token until the text changes, so moving across already-resolved identifiers is instant.
    Negative results expire after ``NEGATIVE_TTL_S`` and failed lookups (the resolver raised or
    returned ``None``) are never cached but retried, so a transient provider failure — a busy
    language server, a translation unit still parsing — cannot hide a link until the next edit.

    A provider may expose ``is_navigable(text, line, col, file_path, project_root)``, a cheap
    ``Optional[bool]`` check; it is preferred over a full ``get_definition_location`` lookup.

    Attributes:
        editor: The ``CodeEditor`` being decorated.
        link: ``(start, end)`` byte range of the shown link, or ``None``.
    """

    resolved = pyqtSignal(object, object)

    DEBOUNCE_MS = 40
    CACHE_LIMIT = 512
    NEGATIVE_TTL_S = 2.0
    RETRY_MS = 250
    MAX_RETRIES = 3

    def __init__(
        self, editor: QsciScintilla, resolver: Optional[Callable] = None
    ) -> None:
        super().__init__(editor)
        self.editor = editor
        self.link: Optional[tuple[int, int]] = None
        self._resolver = resolver or self._default_resolver
        self._revision = 0
        self._hover_token: Optional[tuple] = None
        self._ctrl_down = False
        self._cache: dict[tuple, tuple[bool, float]] = {}
        self._in_flight: Optional[tuple] = None
        self._retries = 0
        self._link_color = QColor("#4A88C7")
        self._configured = False

        self._pending: Optional[_ResolveJob] = None
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._closed = False
        self._thread: Optional[threading.Thread] = None

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(self.DEBOUNCE_MS)
        self._debounce.timeout.connect(self._submit)

        self._retry = QTimer(self)
        self._retry.setSingleShot(True)
        self._retry.setInterval(self.RETRY_MS)
        self._retry.timeout.connect(self._retry_hovered)

        self.resolved.connect(self._on_resolved)
        editor.textChanged.connect(self.invalidate)
        editor.destroyed.connect(self.shutdown)

    # ------------------------------------------------------------------
    # Appearance
    # ------------------------------------------------------------------

    def set_link_color(self, color: QColor) -> None:
        """Set the link colour (from the theme) and repaint an active link.

        Args:
            color: Link colour.
        """
        self._link_color = QColor(color)
        self._configured = False
        if self.link is not None:
            start, end = self.link
            self._paint(start, end)

    def _configure(self) -> None:
        """Define the two link indicators on the editor."""
        send = self.editor.SendScintilla
        send(QsciScintilla.SCI_INDICSETSTYLE, UNDERLINE_SLOT, _INDIC_PLAIN)
        send(QsciScintilla.SCI_INDICSETFORE, UNDERLINE_SLOT, self._link_color)
        send(QsciScintilla.SCI_INDICSETUNDER, UNDERLINE_SLOT, False)
        send(QsciScintilla.SCI_INDICSETSTYLE, TEXT_SLOT, _INDIC_TEXTFORE)
        send(QsciScintilla.SCI_INDICSETFORE, TEXT_SLOT, self._link_color)
        self._configured = True

    # ------------------------------------------------------------------
    # Pointer and keyboard input
    # ------------------------------------------------------------------

    def token_at(self, point: QPoint) -> Optional[tuple[int, int]]:
        """Return the identifier ``(start, end)`` byte range under *point*.

        Only positions actually over text count; whitespace, punctuation and the space past a
        line's end return ``None``.

        Args:
            point: Viewport coordinate.

        Returns:
            The identifier range, or ``None``.
        """
        send = self.editor.SendScintilla
        position = send(QsciScintilla.SCI_POSITIONFROMPOINTCLOSE, point.x(), point.y())
        if position is None or position < 0:
            return None
        start = send(QsciScintilla.SCI_WORDSTARTPOSITION, position, True)
        end = send(QsciScintilla.SCI_WORDENDPOSITION, position, True)
        if end <= start or not (start <= position < end):
            return None
        first = send(QsciScintilla.SCI_GETCHARAT, start)
        if 0x30 <= (first & 0xFF) <= 0x39:
            return None
        return start, end

    def update(self, point: QPoint, ctrl_down: bool) -> None:
        """Follow the pointer: show, keep, move or remove the link.

        Args:
            point: Pointer position in viewport coordinates.
            ctrl_down: Whether Ctrl is held.
        """
        self._ctrl_down = bool(ctrl_down)
        if not ctrl_down:
            self.clear()
            return
        token = self.token_at(point)
        if token is None:
            self.clear()
            return
        key = (self._revision, token[0], token[1])
        if key == self._hover_token:
            if self.link is not None:
                self._show_hand()
                return
            if self._awaiting(key) or self._cached(key) is not None:
                return
        else:
            self._hover_token = key
            self._retries = 0
            self._retry.stop()
        cached = self._cached(key)
        if cached is not None:
            if cached:
                self._paint(*token)
            else:
                self._unpaint()
            return
        self._unpaint()
        self._debounce.start()

    def refresh_from_cursor(self, ctrl_down: Optional[bool] = None) -> None:
        """Re-evaluate the link at the current pointer position.

        Args:
            ctrl_down: Ctrl state; ``None`` reads the live keyboard state. While Ctrl itself is
                being pressed the live state may not include it yet, so callers pass ``True``.
        """
        viewport = self.editor.viewport()
        point = viewport.mapFromGlobal(QCursor.pos())
        if not viewport.rect().contains(point):
            self.clear()
            return
        if ctrl_down is None:
            ctrl_down = bool(
                QApplication.keyboardModifiers() & Qt.KeyboardModifier.ControlModifier
            )
        self.update(point, ctrl_down)

    def clear(self) -> None:
        """Remove the link and forget the hovered token."""
        self._ctrl_down = False
        self._debounce.stop()
        self._retry.stop()
        self._hover_token = None
        self._retries = 0
        with self._lock:
            self._pending = None
        self._unpaint()

    def invalidate(self) -> None:
        """Drop cached results after an edit; positions no longer match."""
        self._revision += 1
        self._cache.clear()
        self.clear()

    def _cached(self, key: tuple) -> Optional[bool]:
        """Return the usable cached result for *key*.

        Args:
            key: ``(revision, start, end)`` token key.

        Returns:
            ``True`` for a cached link, ``False`` for a fresh negative result, ``None`` when
            the token must be (re)resolved.
        """
        entry = self._cache.get(key)
        if entry is None:
            return None
        found, stamp = entry
        if found:
            return True
        if time.monotonic() - stamp < self.NEGATIVE_TTL_S:
            return False
        del self._cache[key]
        return None

    def _awaiting(self, key: tuple) -> bool:
        """Return ``True`` while a lookup or retry for *key* is scheduled or running."""
        if self._debounce.isActive() or self._retry.isActive():
            return True
        if self._in_flight == key:
            return True
        with self._lock:
            return self._pending is not None and self._pending.token == key

    def _retry_hovered(self) -> None:
        """Resolve the hovered token again after a failed lookup."""
        if self._ctrl_down and self._hover_token is not None:
            self._submit()

    # ------------------------------------------------------------------
    # Painting
    # ------------------------------------------------------------------

    def _paint(self, start: int, end: int) -> None:
        """Draw the link over ``[start, end)``."""
        if self.link == (start, end) and self._configured:
            self._show_hand()
            return
        self._unpaint()
        if not self._configured:
            self._configure()
        send = self.editor.SendScintilla
        for slot in (UNDERLINE_SLOT, TEXT_SLOT):
            send(QsciScintilla.SCI_SETINDICATORCURRENT, slot)
            send(QsciScintilla.SCI_INDICATORFILLRANGE, start, end - start)
        self.link = (start, end)
        self._show_hand()

    def _unpaint(self) -> None:
        """Remove the link indicators and restore the text cursor.

        NOTE: edits shift indicator ranges with the text, so the whole document is cleared
        rather than the recorded range; the two slots belong to this controller only.
        """
        if self.link is None:
            return
        self.link = None
        send = self.editor.SendScintilla
        length = send(QsciScintilla.SCI_GETLENGTH)
        if length > 0:
            for slot in (UNDERLINE_SLOT, TEXT_SLOT):
                send(QsciScintilla.SCI_SETINDICATORCURRENT, slot)
                send(QsciScintilla.SCI_INDICATORCLEARRANGE, 0, length)
        self.editor.viewport().setCursor(Qt.CursorShape.IBeamCursor)

    def _show_hand(self) -> None:
        """Show the pointing-hand cursor over the link."""
        self.editor.viewport().setCursor(Qt.CursorShape.PointingHandCursor)

    # ------------------------------------------------------------------
    # Background resolution
    # ------------------------------------------------------------------

    def _default_resolver(
        self, provider, text, line, col, file_path, project_root
    ) -> Optional[bool]:
        """Return whether *provider* can navigate from ``line``/``col``.

        Args:
            provider: The editor's language provider.
            text: Buffer text.
            line: Zero-based line.
            col: Zero-based column.
            file_path: Path of the buffer, if any.
            project_root: Workspace root, if any.

        Returns:
            ``True``/``False``, or ``None`` when the provider could not decide.
        """
        check = getattr(provider, "is_navigable", None)
        if callable(check):
            return check(text, line, col, file_path, project_root)
        try:
            targets = provider.get_definition_location(
                text, line, col, file_path, project_root
            )
        except TypeError:
            targets = provider.get_definition_location(text, line, col)
        return bool(targets)

    def _submit(self) -> None:
        """Queue a lookup for the hovered token (replacing any older queued lookup)."""
        token = self._hover_token
        provider = getattr(self.editor, "current_provider", None)
        if token is None or provider is None:
            return
        _revision, start, _end = token
        line, col = self.editor.lineIndexFromPosition(start)
        file_path = getattr(self.editor, "current_file_path", None) or None
        try:
            from editor.utils.workspace import get_workspace_dir

            project_root = get_workspace_dir(self.editor) or None
        except Exception:
            project_root = None
        job = _ResolveJob(
            token, (provider, self.editor.text(), line, col, file_path, project_root)
        )
        with self._lock:
            self._pending = job
        self._ensure_thread()
        self._wake.set()

    def _ensure_thread(self) -> None:
        """Start the lookup thread on first use."""
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(
                target=self._run, name="goto-link-resolver", daemon=True
            )
            self._thread.start()

    def _run(self) -> None:
        """Resolve queued tokens until the controller shuts down."""
        while True:
            self._wake.wait()
            with self._lock:
                job = self._pending
                self._pending = None
                self._wake.clear()
            if self._closed:
                return
            if job is None:
                continue
            self._in_flight = job.token
            try:
                result = self._resolver(*job.args)
                found = None if result is None else bool(result)
            except Exception as exc:
                logger.debug("Link lookup failed: %s", exc)
                found = None
            finally:
                self._in_flight = None
            if self._closed:
                return
            try:
                self.resolved.emit(job.token, found)
            except RuntimeError:
                return

    def _on_resolved(self, token: tuple, found: Optional[bool]) -> None:
        """Cache a lookup result and show the link if the token is still hovered.

        Args:
            token: The resolved ``(revision, start, end)`` key.
            found: Lookup outcome; ``None`` means the lookup failed and is retried.
        """
        if token[0] != self._revision:
            return
        if found is None:
            if token == self._hover_token and self._ctrl_down:
                if self._retries < self.MAX_RETRIES:
                    self._retries += 1
                    self._retry.start()
            return
        if len(self._cache) >= self.CACHE_LIMIT:
            self._cache.clear()
        self._cache[token] = (found, time.monotonic())
        if token != self._hover_token:
            return
        if found and self._ctrl_down:
            self._paint(token[1], token[2])
        else:
            self._unpaint()

    def shutdown(self) -> None:
        """Stop the lookup thread."""
        self._closed = True
        self._wake.set()
