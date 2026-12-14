"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Live diagnostics of the Problems panel: tracks the open tabs and re-parses the active buffer.
"""

from editor import *

from editor.analysis.diagnostic_store import path_key
from editor.debugger.problems.classify import _python_suffixes
from editor.debugger.problems.constants import _LIVE_DEBOUNCE_MS
from editor.debugger.problems.workers import _LiveParseThread, track_worker


class ProblemsLiveMixin:
    """
    Live diagnostics for ``ProblemsWidget``: follows the tracked tab editor, reacts to buffer
    and dirty-state changes and re-parses the active buffer off the GUI thread.
    """

    def track_tabs(self, tabs) -> None:
        """Follow tab switches so underlines stay in sync with editors."""
        try:
            old = getattr(self, "_tracked_tabs", None)
            if old is not None:
                try:
                    old.currentChanged.disconnect(self._on_tracked_tab_changed)
                except (TypeError, RuntimeError):
                    pass
            self._tracked_tabs = tabs
            if tabs is None:
                return
            tabs.currentChanged.connect(self._on_tracked_tab_changed)
            self._sync_open_editors()
            self._attach_live(tabs.currentWidget())
            self._repaint_open_editors()
        except Exception:
            pass

    def _sync_open_editors(self) -> None:
        """Register every open editor for saved/unsaved tracking."""
        try:
            tabs = getattr(self, "_tracked_tabs", None)
            if tabs is None:
                return
            for index in range(tabs.count()):
                editor = self._unwrap_editor(tabs.widget(index))
                if editor is not None:
                    self._sync_dirty_state(editor)
        except Exception:
            pass

    def _on_tracked_tab_changed(self, _index: int = -1) -> None:
        """Activate the buffer scope for the newly focused tab."""
        try:
            tabs = getattr(self, "_tracked_tabs", None)
            if tabs is None:
                return
            widget = tabs.currentWidget()
            self._attach_live(widget)
            editor = self._unwrap_editor(widget)
            if editor is None:
                return
            path = getattr(editor, "current_file_path", "") or ""
            self._paint_editor(editor, self.problems_for(path))
            self._sync_dirty_state(editor)
            if path.endswith(_python_suffixes()) and not self._store.has_results(path):
                self.request_file(path)
        except Exception:
            pass

    def _attach_live(self, widget) -> None:
        """Point active-buffer tracking at *widget*'s editor."""
        try:
            self._set_live_tracking(False)
            editor = self._unwrap_editor(widget)
            self._live_editor = editor
            if editor is None:
                return
            self._set_live_tracking(True)
            self._sync_dirty_state(editor)
            self._schedule_live_reparse()
        except Exception:
            pass

    def _set_live_tracking(self, enabled: bool) -> None:
        """Connect or disconnect the typing listener on the active editor."""
        connected = bool(getattr(self, "_live_connected", False))
        if connected == enabled:
            return
        editor = getattr(self, "_live_editor", None)
        if editor is None:
            self._live_connected = False
            return
        try:
            signal = getattr(editor, "textChanged", None)
            if signal is None or not hasattr(signal, "connect"):
                self._live_connected = False
                return
            if enabled:
                signal.connect(self._on_buffer_changed)
            else:
                signal.disconnect(self._on_buffer_changed)
            self._live_connected = enabled
        except (TypeError, RuntimeError):
            self._live_connected = False

    def _on_buffer_changed(self) -> None:
        """Handle a keystroke in the active buffer."""
        editor = getattr(self, "_live_editor", None)
        if editor is None:
            return
        path = getattr(editor, "current_file_path", "") or ""
        self._store.note_buffer_change(path)
        if path:
            self._store.mark_dirty(path)
        self._schedule_live_reparse()

    def _sync_dirty_state(self, editor) -> None:
        """Mirror an editor's saved/unsaved state into the coordinator."""
        if editor is None:
            return
        self._claim_editor(editor)
        self._connect_dirty_signal(editor)
        path = getattr(editor, "current_file_path", "") or ""
        if not path:
            return
        try:
            is_dirty = bool(editor.is_dirty())
        except Exception:
            is_dirty = False
        if is_dirty:
            self._store.mark_dirty(path)
            return
        if self._store.is_dirty(path):
            self._on_dirty_state_changed(path, False)

    def _connect_dirty_signal(self, editor) -> None:
        """Connect ``dirty_state_changed`` for *editor* exactly once."""
        for known in self._dirty_signal_editors:
            if known is editor:
                return
        signal = getattr(editor, "dirty_state_changed", None)
        if signal is None or not hasattr(signal, "connect"):
            return
        try:
            signal.connect(
                lambda state, ed=editor: self._on_editor_dirty_changed(ed, state)
            )
        except (TypeError, RuntimeError):
            return
        self._dirty_signal_editors.append(editor)

    def _on_editor_dirty_changed(self, editor, is_dirty: object) -> None:
        """Route an editor dirty event to the coordinator transition."""
        path = getattr(editor, "current_file_path", "") or ""
        if not path:
            return
        self._on_dirty_state_changed(path, bool(is_dirty))

    def _on_dirty_state_changed(self, path: str, is_dirty: object) -> None:
        """Transition a document between unsaved and saved state."""
        if bool(is_dirty):
            self._store.mark_dirty(path)
            return
        self._store.mark_clean(path)
        editor = getattr(self, "_live_editor", None)
        if editor is not None and path_key(
            getattr(editor, "current_file_path", "") or ""
        ) == path_key(path):
            self._store.note_buffer_change(path)
            self._schedule_live_reparse()
        if path.endswith(_python_suffixes()):
            self.request_file(path)
        self._repaint_paths({path_key(path): self._store.problems_for(path)})

    def _schedule_live_reparse(self, immediate: bool = False) -> None:
        """Restart the debounce timer for active-buffer analysis."""
        try:
            timer = self._live_timer
            if timer is None:
                timer = QTimer(self)
                timer.setSingleShot(True)
                timer.timeout.connect(self._live_reparse_active)
                self._live_timer = timer
            timer.start(0 if immediate else _LIVE_DEBOUNCE_MS)
        except Exception:
            pass

    def _live_reparse_active(self) -> None:
        """Snapshot the active buffer and parse it on a worker thread."""
        try:
            editor = getattr(self, "_live_editor", None)
            if editor is None:
                return
            path = getattr(editor, "current_file_path", "") or ""
            if not path or not path.endswith(_python_suffixes()):
                return
            if self._live_busy:
                self._schedule_live_reparse()
                return
            try:
                text = editor.text()
            except Exception:
                return
            self._live_gen += 1
            self._live_busy = True
            revision = self._store.note_buffer_change(path)
            run_semantic = not self._semantic_busy
            self._semantic_busy = run_semantic
            thread = track_worker(
                _LiveParseThread(
                    path,
                    text,
                    self._live_gen,
                    self._scan_root,
                    revision,
                    semantic=run_semantic,
                ),
                self,
            )
            thread.live_done.connect(self._on_live_done)
            self._live_thread = thread
            thread.start()
        except Exception:
            self._live_busy = False
            self._semantic_busy = False

    def _on_live_done(
        self,
        gen: object,
        path: str,
        revision: object,
        problems: object,
        errors: object = None,
        notes: object = None,
        source: object = None,
    ) -> None:
        """Apply an active-buffer result, rejecting stale revisions."""
        provider = str(source) if source else None
        if provider is None:
            self._live_busy = False
        else:
            self._semantic_busy = False
        try:
            stale = int(gen) != int(self._live_gen)
        except (TypeError, ValueError):
            return
        if stale:
            if provider is not None:
                self._schedule_live_reparse()
            return
        items = list(problems) if isinstance(problems, list) else []
        self._record_provider_errors(errors)
        self._record_provider_notes(notes)
        self._store.set_live_results(path, revision, items, source=provider or "all")

    @staticmethod
    def _unwrap_editor(widget):
        """Unwrap a tab widget to its ``CodeEditor``, if any."""
        if widget is None:
            return None
        try:
            from editor.Ironica.utils.minimap import ensure_inner

            editor = ensure_inner(widget)
            if editor is not None:
                return editor
        except Exception:
            pass
        if hasattr(widget, "set_diagnostics") and hasattr(widget, "text"):
            return widget
        return None
