"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.
HoverController:
"""

from __future__ import annotations

import inspect
import logging
import queue
import threading
from typing import Optional, Tuple

from PyQt6.QtCore import QEvent, QObject, QPoint, QRect, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QCursor
from PyQt6.QtWidgets import QApplication, QWidget

logger = logging.getLogger(__name__)

_HOVER_DELAY_MS = 500
_HOVER_MOVE_THRESHOLD = 3

_FLYOUT_BRIDGE_MS = 350

_FLYOUT_CLOSE_MS = 180

_CURSOR_TRACK_MS = 16



def _accepts_file_path(resolver) -> bool:
    """Return whether *resolver* takes a ``file_path`` keyword argument."""
    try:
        return "file_path" in inspect.signature(resolver).parameters
    except (TypeError, ValueError):
        return False

class _HoverWorker(threading.Thread):
    """Single background thread that runs provider hover lookups (Jedi, libclang).

    Jobs are plain callables; each one checks its own staleness before doing work, so a
    burst of hovers only pays for the newest one.
    """

    def __init__(self) -> None:
        super().__init__(name="DreamStudio-HoverWorker", daemon=True)
        self._jobs: "queue.Queue" = queue.Queue()

    def submit(self, job) -> None:
        """Queue *job* for execution on the worker thread."""
        self._jobs.put(job)

    def run(self) -> None:
        """Execute queued jobs forever (daemon thread, dies with the process)."""
        while True:
            job = self._jobs.get()
            try:
                job()
            except Exception:
                logger.debug("Hover job failed", exc_info=True)


_HOVER_WORKER: Optional[_HoverWorker] = None
_HOVER_WORKER_LOCK = threading.Lock()


def _hover_worker() -> _HoverWorker:
    """Return the process-wide hover worker, starting it on first use."""
    global _HOVER_WORKER
    with _HOVER_WORKER_LOCK:
        if _HOVER_WORKER is None:
            _HOVER_WORKER = _HoverWorker()
            _HOVER_WORKER.start()
        return _HOVER_WORKER


class HoverController(QObject):
    """Control symbol hover resolution and DocumentationFlyout lifetime."""

    _hover_resolved = pyqtSignal(int, object)

    def __init__(self, editor: QWidget, flyout: QWidget, provider=None) -> None:
        super().__init__(editor)

        self.editor = editor
        self.flyout = flyout
        self.provider = provider
        self._viewport = self._get_viewport()
        self._app = QApplication.instance()
        self._shutdown = False
        self._mouse_down = False

        self._target_line = -1
        self._target_col = -1
        self._target_position = -1
        self._token_rect_global = QRect()
        self._last_editor_pos = QPoint(-10_000, -10_000)

        self._hover_generation = 0
        self._pending_hover: Optional[tuple] = None
        self._hover_resolved.connect(self._on_hover_resolved)

        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.setInterval(_HOVER_DELAY_MS)
        self._hover_timer.timeout.connect(self._on_hover_timeout)

        self._flyout_close_timer = QTimer(self)
        self._flyout_close_timer.setSingleShot(True)
        self._flyout_close_timer.timeout.connect(self._on_close_timeout)

        self._cursor_timer = QTimer(self)
        self._cursor_timer.setInterval(_CURSOR_TRACK_MS)
        self._cursor_timer.timeout.connect(self._track_cursor)

        self._diagnostic_card_text = ""
        self._diagnostic_card_line = -1
        self._diagnostic_close_timer = QTimer(self)
        self._diagnostic_close_timer.setInterval(_FLYOUT_CLOSE_MS)
        self._diagnostic_close_timer.timeout.connect(self._on_diagnostic_close_poll)

        self._editor_watchers = {self.editor}
        if self._viewport is not None:
            self._editor_watchers.add(self._viewport)

        try:
            self.flyout.installEventFilter(self)
        except Exception:
            pass
        for _child_name in ("browser", "_header"):
            try:
                child = getattr(self.flyout, _child_name, None)
                if child is not None:
                    child.installEventFilter(self)
                    vp = getattr(child, "viewport", None)
                    if callable(vp):
                        vp().installEventFilter(self)
            except Exception:
                pass

        for watched in self._editor_watchers:
            watched.installEventFilter(self)
        if self._app is not None:
            self._app.installEventFilter(self)

        try:
            self.editor.destroyed.connect(self.shutdown)
        except Exception:
            pass
        try:
            self.flyout.destroyed.connect(self.shutdown)
        except Exception:
            pass

        for method_name in ("verticalScrollBar", "horizontalScrollBar"):
            try:
                bar = getattr(self.editor, method_name)()
                if bar is not None:
                    bar.valueChanged.connect(self._on_editor_scroll)
            except Exception:
                pass

    def _event_global_pos(self, event: QEvent) -> Optional[QPoint]:
        """Best-effort extraction of a global cursor position from *event*."""
        try:
            gp = getattr(event, "globalPosition", None)
            if callable(gp):
                return gp().toPoint()
            gp2 = getattr(event, "globalPos", None)
            if callable(gp2):
                return gp2()
            pos = getattr(event, "pos", None)
            if callable(pos):
                return None
        except Exception:
            pass
        return None

    def _is_editor_watched(self, watched: QObject) -> bool:
        """Identity check against editor/viewport without hashing *watched*."""
        try:
            if watched is self.editor:
                return True
            viewport = getattr(self, "_viewport", None)
            return viewport is not None and watched is viewport
        except Exception:
            return False

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if self._shutdown:
            return False

        event_type = event.type()

        if self.flyout.isVisible() and not self._flyout_is_pinned():
            if event_type == QEvent.Type.KeyPress:
                try:
                    if event.key() == Qt.Key.Key_Escape:
                        self._hide_unpinned()
                        return False
                except (AttributeError, TypeError):
                    pass

            if event_type == QEvent.Type.MouseButtonPress:
                gpos = self._event_global_pos(event)
                if gpos is None:
                    try:
                        gpos = QCursor.pos()
                    except Exception:
                        gpos = None
                if gpos is not None and not self._is_point_in_flyout(gpos):
                    self._hide_unpinned()

        if self.flyout.isVisible() and event_type in (
            QEvent.Type.MouseButtonPress,
            QEvent.Type.MouseButtonRelease,
            QEvent.Type.MouseButtonDblClick,
            QEvent.Type.Wheel,
        ):
            gpos = self._event_global_pos(event)
            if gpos is None:
                try:
                    gpos = QCursor.pos()
                except Exception:
                    gpos = None
            if gpos is not None and self._is_point_in_flyout(gpos):
                self._flyout_close_timer.stop()
                self._cursor_timer.start()
                return False
            try:
                if self._is_cursor_over_flyout():
                    self._flyout_close_timer.stop()
                    return False
            except Exception:
                pass

        is_flyout_related = False
        try:
            if watched is self.flyout:
                is_flyout_related = True
            elif isinstance(watched, QWidget) and self.flyout.isAncestorOf(watched):
                is_flyout_related = True
        except Exception:
            is_flyout_related = False

        if is_flyout_related:
            if event_type in (
                QEvent.Type.MouseButtonPress,
                QEvent.Type.MouseButtonRelease,
                QEvent.Type.MouseButtonDblClick,
                QEvent.Type.Enter,
                QEvent.Type.HoverEnter,
            ):
                self._flyout_close_timer.stop()
                if self.flyout.isVisible():
                    self._cursor_timer.start()
                return False
            if event_type == QEvent.Type.Leave:
                self._track_cursor()
                return False
            if event_type == QEvent.Type.Wheel:
                self._flyout_close_timer.stop()
                return False
            if event_type == QEvent.Type.FocusIn:
                self._flyout_close_timer.stop()
                return False
            return False

        if event_type == QEvent.Type.MouseMove:
            self._track_cursor()

            if self._is_editor_watched(watched):
                if not self._mouse_down:
                    self._handle_editor_mouse_move(watched, event)
            return False

        if self._is_editor_watched(watched):
            if event_type in (
                QEvent.Type.MouseButtonPress,
                QEvent.Type.MouseButtonDblClick,
            ):
                self._mouse_down = True
                self._hide_unpinned()
                return False

            if event_type == QEvent.Type.MouseButtonRelease:
                self._mouse_down = False
                return False

            if event_type in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
                self._hover_timer.stop()
                self._hide_unpinned()
                return False

            if event_type == QEvent.Type.Leave:
                self._on_editor_leave(watched)
                if watched is self.editor:
                    return True
                return False

            if event_type == QEvent.Type.FocusOut:
                self._hover_timer.stop()
                return False

            if event_type == QEvent.Type.Wheel:
                self._on_editor_scroll()
                return False

            if event_type in (QEvent.Type.Hide, QEvent.Type.Close):
                self._hide_unpinned(force=True)
                self._cursor_timer.stop()
                return False

        return False

    def _handle_editor_mouse_move(self, watched: QObject, event: QEvent) -> None:
        try:
            local_pos = event.position().toPoint()
        except AttributeError:
            local_pos = event.pos()

        viewport_pos = self._to_viewport_pos(watched, local_pos)
        if (
            viewport_pos - self._last_editor_pos
        ).manhattanLength() <= _HOVER_MOVE_THRESHOLD:
            return

        self._last_editor_pos = viewport_pos

        line, col = self._get_line_col_at_pos(viewport_pos)
        if line < 0 or col < 0:
            self._target_line = -1
            self._target_col = -1
            self._target_position = -1
            self._token_rect_global = QRect()
            self._hover_timer.stop()
            return

        if self.flyout.isVisible() and not self._flyout_is_pinned():
            if self._is_cursor_over_flyout() or self._is_cursor_over_target_token():
                self._flyout_close_timer.stop()
            else:
                self._flyout_close_timer.start(_FLYOUT_CLOSE_MS)

        self._target_line = line
        self._target_col = col
        self._update_target_position(viewport_pos)

        self._hover_timer.stop()
        self._hover_timer.start(_HOVER_DELAY_MS)

    def _on_editor_leave(self, watched: QObject) -> None:
        self._hover_timer.stop()

        if not self.flyout.isVisible() or self._flyout_is_pinned():
            return

        self._flyout_close_timer.start(_FLYOUT_BRIDGE_MS)
        self._cursor_timer.start()
        self._track_cursor()

    def _on_editor_scroll(self, *_args) -> None:
        self._hover_timer.stop()
        self._target_position = -1
        self._token_rect_global = QRect()
        self._hide_unpinned()
        self.hide_diagnostic_card()

    def _track_cursor(self) -> None:
        if self._shutdown:
            self._cursor_timer.stop()
            return

        if not self.flyout.isVisible():
            self._cursor_timer.stop()
            self._flyout_close_timer.stop()
            return

        if self._flyout_is_pinned():
            self._flyout_close_timer.stop()
            return

        cursor = QCursor.pos()

        if self._is_point_in_flyout(cursor):
            self._flyout_close_timer.stop()
            return

        if self._is_point_in_target_token(cursor):
            self._flyout_close_timer.stop()
            return

        if not self._flyout_close_timer.isActive():
            self._flyout_close_timer.start(_FLYOUT_CLOSE_MS)

    def _on_close_timeout(self) -> None:
        if self._shutdown or not self.flyout.isVisible():
            self._cursor_timer.stop()
            return
        if self._flyout_is_pinned():
            return

        cursor = QCursor.pos()
        if self._is_point_in_flyout(cursor):
            return
        if self._is_point_in_target_token(cursor):
            return

        self._hide_unpinned()
        self._cursor_timer.stop()

    def cancel_pending_hover(self) -> None:
        """Drop a pending hover so a stale timer or late result can't show after navigation."""
        try:
            self._hover_timer.stop()
        except Exception:
            pass
        self._hover_generation += 1
        self._pending_hover = None
        self._target_line = -1
        self._target_col = -1
        self._target_position = -1
        self._token_rect_global = QRect()

    def _on_hover_timeout(self) -> None:
        if self._shutdown:
            return

        if self._target_line < 0 or self._target_col < 0:
            return

        if not self._point_inside_editor(QCursor.pos()):
            return

        try:
            text = self.editor.text()
        except Exception:
            return
        if not text:
            return

        try:
            total_lines = int(self.editor.lines())
        except Exception:
            total_lines = -1
        if total_lines >= 0 and self._target_line >= total_lines:
            self.cancel_pending_hover()
            return

        anchor = self._position_flyout_anchor(
            self._target_line,
            self._target_col,
        )
        if anchor is None:
            return

        # NOTE: a feature card (e.g. the package updater) owns its token outright, even over
        # diagnostics, so two popups never open on the same module name.
        claimed = getattr(self.editor, "is_hover_claimed", None)
        if callable(claimed) and claimed(self._target_line, self._target_col):
            self.cancel_pending_hover()
            return

        # Problem diagnostics take priority over documentation hover
        try:
            diag_text = self.editor.diagnostic_label_at(
                self._target_line, self._target_col
            )
        except Exception:
            diag_text = ""
        if diag_text and diag_text.strip():
            self._show_diagnostic_card(self._target_line, self._target_col, diag_text)
            return

        self.hide_diagnostic_card()
        if self._in_comment_or_string(self._target_line, self._target_col):
            self.cancel_pending_hover()
            return

        self._request_hover(text, self._target_line, self._target_col)

    def _show_diagnostic_card(self, line: int, col: int, diag_text: str) -> None:
        """Open the editor's ``QErrorMessage`` card (the Problems click card) for a diagnostic.

        Args:
            line: 0-based hovered line.
            col: 0-based hovered column.
            diag_text: Diagnostic label text at the position.
        """
        same_card = self._diagnostic_card_text == diag_text and self._diagnostic_card_line == line
        if same_card and self.diagnostic_card_visible():
            self._diagnostic_close_timer.start()
            return
        if self.flyout.isVisible() and not self._flyout_is_pinned():
            try:
                self.flyout.dismiss(force=True)
            except Exception:
                self.flyout.hide()
        shower = getattr(self.editor, "show_diagnostic_card", None)
        if not callable(shower) or not shower(line, col, diag_text):
            self._diagnostic_card_text = ""
            self._diagnostic_card_line = -1
            return
        self._diagnostic_card_text = diag_text
        self._diagnostic_card_line = line
        self._diagnostic_close_timer.start()

    def diagnostic_card_visible(self) -> bool:
        """Return ``True`` while a hover-opened diagnostic card is on screen."""
        if not self._diagnostic_card_text:
            return False
        visible = getattr(self.editor, "error_message_visible", None)
        try:
            return bool(callable(visible) and visible())
        except RuntimeError:
            return False

    def hide_diagnostic_card(self) -> None:
        """Close the diagnostic card if this controller opened it on hover."""
        self._diagnostic_close_timer.stop()
        if not self._diagnostic_card_text:
            return
        self._diagnostic_card_text = ""
        self._diagnostic_card_line = -1
        hider = getattr(self.editor, "hide_error_message", None)
        if callable(hider):
            try:
                hider()
            except RuntimeError:
                pass

    def _on_diagnostic_close_poll(self) -> None:
        """Close the hover card once the mouse is neither on it nor on its diagnostic."""
        if self._shutdown or not self.diagnostic_card_visible():
            self._diagnostic_close_timer.stop()
            self._diagnostic_card_text = ""
            self._diagnostic_card_line = -1
            return
        cursor = QCursor.pos()
        on_card = getattr(self.editor, "error_message_contains", None)
        if callable(on_card) and on_card(cursor):
            return
        if self._viewport is not None:
            local = self._viewport.mapFromGlobal(cursor)
            position = None
            if self._viewport.rect().contains(local):
                position = self.editor_position_at(local)
            if position is not None:
                try:
                    line, col = self.editor.lineIndexFromPosition(position)
                    if self.editor.diagnostic_label_at(line, col) == self._diagnostic_card_text:
                        return
                except Exception:
                    pass
        self.hide_diagnostic_card()

    def _in_comment_or_string(self, line: int, col: int) -> bool:
        """Return ``True`` when ``line``/``col`` is inside a comment or string literal.

        Documentation hover is only for code; diagnostics inside comments still show.
        """
        checker = getattr(self.editor, "is_comment_or_string_at", None)
        if not callable(checker):
            return False
        position = self._position_from_line_col(line, col)
        try:
            return bool(position is not None and checker(position))
        except Exception:
            return False

    def _request_hover(self, text: str, line: int, col: int) -> None:
        """Resolve hover content on the background worker (never on the UI thread).

        Args:
            text: Buffer snapshot taken on the UI thread.
            line: 0-based hover line.
            col: 0-based hover column.
        """
        self._hover_generation += 1
        generation = self._hover_generation
        self._pending_hover = (generation, text, line, col)
        resolver = getattr(self.provider, "get_hover_display", None)
        file_path = getattr(self.editor, "current_file_path", None) or None
        wants_path = resolver is not None and _accepts_file_path(resolver)
        controller = self

        def job() -> None:
            if controller._shutdown or controller._hover_generation != generation:
                return
            result = None
            if resolver is not None:
                try:
                    if wants_path:
                        result = resolver(text, line, col, file_path=file_path)
                    else:
                        result = resolver(text, line, col)
                except Exception:
                    result = None
            try:
                controller._hover_resolved.emit(generation, result)
            except RuntimeError:
                pass

        _hover_worker().submit(job)

    def _on_hover_resolved(self, generation: int, result: object) -> None:
        """Show a finished lookup if it still matches the symbol under the mouse."""
        pending = self._pending_hover
        if self._shutdown or pending is None or pending[0] != generation:
            return
        self._pending_hover = None
        _generation, text, line, col = pending
        if (line, col) != (self._target_line, self._target_col):
            return
        if not self._point_inside_editor(QCursor.pos()):
            return
        try:
            if self.editor.text() != text:
                return
        except Exception:
            return
        anchor = self._position_flyout_anchor(line, col)
        if anchor is None:
            return
        self._present_hover(text, line, col, anchor, result)

    def _present_hover(
        self,
        text: str,
        line: int,
        col: int,
        anchor: QPoint,
        result: object,
    ) -> None:
        """Fill and show the documentation flyout for a resolved hover.

        Diagnostics never reach the flyout; they open the editor's ``QErrorMessage`` card.
        """
        if not result:
            # Only show a fallback for genuine identifiers; suppress the
            # flyout for comments, strings, numbers, operators, etc.
            token = self._get_token_at_position(text, line, col)
            if not token or not token[0].isalpha() and token[0] != "_":
                self.cancel_pending_hover()
                return
            # Suppress hover inside comment lines
            try:
                lines = text.splitlines()
                if 0 <= line < len(lines):
                    stripped = lines[line].lstrip()
                    if stripped.startswith(("//", "#", "/*", "*", '"""', "'''")):
                        self.cancel_pending_hover()
                        return
                    # Suppress hover inside string literals
                    line_text = lines[line]
                    if col < len(line_text):
                        # Count quotes before the target column
                        prefix = line_text[: col + 1]
                        # Simple heuristic: if odd number of double or single quotes before col
                        if prefix.count('"') % 2 == 1 or prefix.count("'") % 2 == 1:
                            self.cancel_pending_hover()
                            return
            except Exception:
                pass
            title_markdown = f"## {token}"
            body_markdown = "*(no information available)*"
        else:
            try:
                title_markdown, body_markdown = result
            except (TypeError, ValueError):
                return

        if not title_markdown and not body_markdown:
            return

        try:
            self.flyout.set_documentation(
                title_markdown or "Documentation",
                body_markdown or "",
            )
        except Exception:
            return

        self._update_target_token_rect()

        try:
            self.flyout.show_at(anchor)
        except Exception:
            return

        self._cursor_timer.start()
        self._track_cursor()

    def _get_token_at_position(self, text: str, line: int, col: int) -> str:
        """Extract the word/token at the given position for fallback display."""
        try:
            lines = text.splitlines()
            if 0 <= line < len(lines):
                line_text = lines[line]
                # Find word boundaries around col
                start = col
                end = col
                # Expand left
                while start > 0 and (
                    line_text[start - 1].isalnum() or line_text[start - 1] in "_"
                ):
                    start -= 1
                # Expand right
                while end < len(line_text) and (
                    line_text[end].isalnum() or line_text[end] in "_"
                ):
                    end += 1
                token = line_text[start:end]
                if token:
                    return token
        except Exception:
            pass
        return ""

    def _to_viewport_pos(self, watched: QObject, pos: QPoint) -> QPoint:
        if self._viewport is None or watched is self._viewport:
            return pos
        try:
            return self._viewport.mapFromGlobal(watched.mapToGlobal(pos))
        except Exception:
            return pos

    def _get_line_col_at_pos(self, pos: QPoint) -> Tuple[int, int]:
        try:
            sci_close = getattr(self.editor, "SCI_POSITIONFROMPOINTCLOSE", None)
            if sci_close is not None:
                position = self.editor.SendScintilla(
                    sci_close,
                    pos.x(),
                    pos.y(),
                )
            else:
                position = self.editor.SendScintilla(
                    self.editor.SCI_POSITIONFROMPOINT,
                    pos.x(),
                    pos.y(),
                )
        except Exception:
            return -1, -1

        if position is None or int(position) < 0:
            return -1, -1

        self._target_position = int(position)

        try:
            line, col = self.editor.lineIndexFromPosition(position)
            return int(line), int(col)
        except Exception:
            pass

        try:
            line = self.editor.SendScintilla(
                self.editor.SCI_LINEFROMPOSITION,
                position,
            )
            col = self.editor.SendScintilla(
                self.editor.SCI_GETCOLUMN,
                position,
            )
            return int(line), int(col)
        except Exception:
            return -1, -1

    def _position_from_line_col(self, line: int, col: int) -> Optional[int]:
        try:
            return int(self.editor.positionFromLineIndex(line, col))
        except Exception:
            try:
                base = self.editor.SendScintilla(
                    self.editor.SCI_POSITIONFROMLINE,
                    line,
                )
                return int(base) + max(0, int(col))
            except Exception:
                return None

    def _position_flyout_anchor(self, line: int, col: int) -> Optional[QPoint]:
        position = self._position_from_line_col(line, col)
        if position is None:
            return None

        self._target_position = position
        try:
            x = int(
                self.editor.SendScintilla(
                    self.editor.SCI_POINTXFROMPOSITION,
                    0,
                    position,
                )
            )
            y = int(
                self.editor.SendScintilla(
                    self.editor.SCI_POINTYFROMPOSITION,
                    0,
                    position,
                )
            )
            line_height = max(
                1,
                int(
                    self.editor.SendScintilla(
                        self.editor.SCI_TEXTHEIGHT,
                        line,
                    )
                ),
            )
        except Exception:
            return None

        if x < 0 or y < 0 or self._viewport is None:
            return None

        try:
            return self._viewport.mapToGlobal(QPoint(x, y + line_height + 6))
        except Exception:
            return None

    def _update_target_position(self, viewport_pos: QPoint) -> None:
        position = self.editor_position_at(viewport_pos)
        if position is not None:
            self._target_position = position
            self._update_target_token_rect()

    def editor_position_at(self, pos: QPoint) -> Optional[int]:
        try:
            sci_close = getattr(self.editor, "SCI_POSITIONFROMPOINTCLOSE", None)
            command = (
                sci_close
                if sci_close is not None
                else self.editor.SCI_POSITIONFROMPOINT
            )
            value = self.editor.SendScintilla(command, pos.x(), pos.y())
            value = int(value)
            return value if value >= 0 else None
        except Exception:
            return None

    def _update_target_token_rect(self) -> None:
        self._token_rect_global = QRect()
        if self._viewport is None or self._target_position < 0:
            return

        try:
            start = int(
                self.editor.SendScintilla(
                    self.editor.SCI_WORDSTARTPOSITION,
                    self._target_position,
                    1,
                )
            )
            end = int(
                self.editor.SendScintilla(
                    self.editor.SCI_WORDENDPOSITION,
                    self._target_position,
                    1,
                )
            )
            if end <= start:
                end = start + 1

            x1 = int(
                self.editor.SendScintilla(
                    self.editor.SCI_POINTXFROMPOSITION,
                    0,
                    start,
                )
            )
            x2 = int(
                self.editor.SendScintilla(
                    self.editor.SCI_POINTXFROMPOSITION,
                    0,
                    end,
                )
            )
            line = int(
                self.editor.SendScintilla(
                    self.editor.SCI_LINEFROMPOSITION,
                    self._target_position,
                )
            )
            y = int(
                self.editor.SendScintilla(
                    self.editor.SCI_POINTYFROMPOSITION,
                    0,
                    start,
                )
            )
            line_height = max(
                1,
                int(
                    self.editor.SendScintilla(
                        self.editor.SCI_TEXTHEIGHT,
                        line,
                    )
                ),
            )

            left = min(x1, x2) - 2
            right = max(x1, x2) + 2
            rect = QRect(
                left,
                max(0, y - 1),
                max(3, right - left),
                line_height + 2,
            )
            top_left = self._viewport.mapToGlobal(rect.topLeft())
            bottom_right = self._viewport.mapToGlobal(rect.bottomRight())
            self._token_rect_global = QRect(top_left, bottom_right).normalized()
        except Exception:
            self._token_rect_global = QRect()

    def _is_point_in_flyout(self, global_pos: QPoint) -> bool:
        try:
            return bool(
                self.flyout.isVisible()
                and self.flyout.frameGeometry().contains(global_pos)
            )
        except Exception:
            try:
                return bool(
                    self.flyout.rect().contains(self.flyout.mapFromGlobal(global_pos))
                )
            except Exception:
                return False

    def _is_cursor_over_flyout(self) -> bool:
        return self._is_point_in_flyout(QCursor.pos())

    def _is_point_in_target_token(self, global_pos: QPoint) -> bool:
        return bool(
            not self._token_rect_global.isNull()
            and self._token_rect_global.contains(global_pos)
        )

    def _is_cursor_over_target_token(self) -> bool:
        return self._is_point_in_target_token(QCursor.pos())

    def _point_inside_editor(self, global_pos: QPoint) -> bool:
        if self._viewport is not None:
            try:
                if self._viewport.isVisible() and self._viewport.rect().contains(
                    self._viewport.mapFromGlobal(global_pos)
                ):
                    return True
            except Exception:
                pass

        try:
            return bool(
                self.editor.isVisible()
                and self.editor.rect().contains(self.editor.mapFromGlobal(global_pos))
            )
        except Exception:
            return False

    def _hide_unpinned(self, force: bool = False) -> None:
        self._flyout_close_timer.stop()
        self._hover_timer.stop()
        self._target_line = -1
        self._target_col = -1
        self._target_position = -1
        self._token_rect_global = QRect()

        if not self.flyout.isVisible():
            return
        if force or not self._flyout_is_pinned():
            try:
                self.flyout.dismiss(force=True)
            except Exception:
                try:
                    self.flyout.hide()
                except Exception:
                    pass

    def _flyout_is_pinned(self) -> bool:
        try:
            return bool(self.flyout.is_pinned)
        except Exception:
            return False

    def _get_viewport(self) -> Optional[QWidget]:
        try:
            method = getattr(self.editor, "viewport", None)
            if callable(method):
                return method()
        except Exception:
            pass
        return None

    def shutdown(self) -> None:
        if self._shutdown:
            return
        self._shutdown = True

        self._hover_timer.stop()
        self._flyout_close_timer.stop()
        self._cursor_timer.stop()
        self._diagnostic_close_timer.stop()

        for watched in tuple(self._editor_watchers):
            try:
                watched.removeEventFilter(self)
            except Exception:
                pass

        try:
            self.flyout.removeEventFilter(self)
        except Exception:
            pass
        for _child_name in ("browser", "_header"):
            try:
                child = getattr(self.flyout, _child_name, None)
                if child is not None:
                    child.removeEventFilter(self)
                    vp = getattr(child, "viewport", None)
                    if callable(vp):
                        try:
                            vp().removeEventFilter(self)
                        except Exception:
                            pass
            except Exception:
                pass

        if self._app is not None:
            try:
                self._app.removeEventFilter(self)
            except Exception:
                pass
