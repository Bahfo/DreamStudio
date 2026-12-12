"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Workspace scanning of the Problems panel: indexing, lazy batch analysis,
file watching and external provider passes.
"""

from editor import *

from editor.debugger.problems.classify import _python_suffixes
from editor.debugger.problems.constants import (
    SEVERITY_GROUPS,
    _LAZY_BATCH_GAP_MS,
    _LAZY_BATCH_SIZE,
    _LAZY_WATCH_INTERVAL_MS,
    _SCAN_DEBOUNCE_MS,
)
from editor.debugger.problems.workers import _BatchThread, _IndexThread, _WorkspaceProviderThread

logger = logging.getLogger(__name__)


class ProblemsScanningMixin:
    """
    Workspace scanning for ``ProblemsWidget``: index the workspace off the GUI thread, analyze
    files in lazy batches, watch them for changes and run the external providers.
    """

    def analyze_workspace(self) -> None:
        """Explicit "Analyze Workspace" action."""
        root = self._scan_root or os.getcwd()
        self._stop_timers()
        self._file_stamps = {}
        self._provider_errors = []
        self._provider_notes = []
        self._index_queue = []
        self._queued_paths = set()
        self._scan_gen += 1
        self._store.reset(self._scan_gen)
        self._enabled_groups = set(SEVERITY_GROUPS)
        self._sync_severity_buttons()
        self._problems = []
        self._rebuild()
        self.run_workspace_analysis(root)
        self._schedule_live_reparse(immediate=True)

    def refresh(self) -> None:
        """Alias of :meth:`analyze_workspace` kept for existing callers."""
        self.analyze_workspace()

    def request_file(self, path: str) -> None:
        """Ensure a single file is analyzed by the workspace scope."""
        if not path or not path.endswith(_python_suffixes()):
            return
        if not os.path.isfile(path):
            return
        if self._store.has_results(path) and self._store.revision_for(path) == 0:
            return
        try:
            stat = os.stat(path)
        except OSError:
            return
        self._enqueue([(path, stat.st_mtime, stat.st_size)])
        self._schedule_batch(0)

    def stop_scanning(self) -> None:
        """Stop every timer and drain worker threads (safe shutdown)."""
        self._stop_timers()
        for thread in (
            self._index_thread,
            self._batch_thread,
            self._live_thread,
            self._provider_thread,
        ):
            try:
                if thread is not None and thread.isRunning():
                    thread.wait(2000)
            except Exception:
                pass
        if self._indexing_active:
            self._indexing_active = False
            self.indexing_finished.emit()

    def _stop_timers(self) -> None:
        """Stop all debounce/watch timers owned by the scanner."""
        for timer in (self._scan_timer, self._live_timer, self._watch_timer):
            try:
                if timer is not None:
                    timer.stop()
            except Exception:
                pass

    def run_workspace_analysis(self, workspace_root: str) -> None:
        """Start continuous scanning of *workspace_root* off the GUI thread."""
        root = os.path.abspath(workspace_root or "")
        if not root or not os.path.isdir(root):
            self.set_problems([])
            if self._indexing_active:
                self._indexing_active = False
                self.indexing_finished.emit()
            return
        # Ensure per-project pyproject.toml exists
        try:
            from editor.utils.solution.pyproject_config import ensure_pyproject

            ensure_pyproject(root)
        except Exception:
            pass
        self._scan_gen += 1
        if root != self._scan_root:
            self._stop_timers()
            self._scan_root = root
            self._file_stamps = {}
            self._index_queue = []
            self._queued_paths = set()
            self._pending_index = (root, self._scan_gen, False)
            self._provider_errors = []
            self._provider_notes = []
            self._store.reset(self._scan_gen)
            self._debounce_index()
            return
        self._provider_errors = []
        self._provider_notes = []
        self._pending_index = (root, self._scan_gen, False)
        if not self._store.generation:
            self._store.reset(self._scan_gen)
        self._debounce_index()

    def _debounce_index(self) -> None:
        """Schedule the workspace index after the debounce window."""
        try:
            timer = self._scan_timer
            if timer is None:
                timer = QTimer(self)
                timer.setSingleShot(True)
                timer.timeout.connect(self._start_pending_index)
                self._scan_timer = timer
            timer.start(_SCAN_DEBOUNCE_MS)
        except Exception:
            self._start_pending_index()

    def _start_pending_index(self) -> None:
        """Launch the workspace index on its worker thread."""
        pending = self._pending_index
        if pending is None:
            return
        try:
            if self._index_thread is not None and self._index_thread.isRunning():
                self._scan_timer.start(_SCAN_DEBOUNCE_MS)
                return
        except RuntimeError:
            pass
        root, gen, incremental = pending
        self._pending_index = None
        self._index_incremental = bool(incremental)
        known = self._file_stamps if incremental else None
        thread = _IndexThread(root, known, gen, parent=self)
        thread.indexed.connect(self._on_indexed)
        self._index_thread = thread
        thread.start()

    def _on_indexed(
        self, gen: object, entries: object, skipped: object, seen: object = None
    ) -> None:
        """Queue indexed files and pump analysis batches."""
        try:
            if int(gen) != int(self._scan_gen):
                return
        except (TypeError, ValueError):
            return
        try:
            self._skipped_files = int(skipped or 0)
        except (TypeError, ValueError):
            self._skipped_files = 0
        if isinstance(seen, set):
            self._purge_vanished(seen)
        indexed = entries if isinstance(entries, list) else []
        self._enqueue(indexed)
        self._start_watch_timer()
        incremental = bool(getattr(self, "_index_incremental", False))
        if not incremental:
            if indexed:
                self._index_total = len(indexed)
                self._index_done = 0
                self._indexing_active = True
                self._providers_done = False
                self._provider_gen = None
                self.indexing_started.emit(len(indexed))
            self._start_workspace_providers()
        self._schedule_batch(0)
        self._maybe_finish_indexing()

    def _purge_vanished(self, seen: set) -> None:
        """Drop cached state for files missing from the latest walk."""
        try:
            vanished = [path for path in self._file_stamps if path not in seen]
        except Exception:
            return
        if not vanished:
            return
        gone = set(vanished)
        for path in vanished:
            self._file_stamps.pop(path, None)
            self._queued_paths.discard(path)
        if self._index_queue:
            self._index_queue = [
                entry for entry in self._index_queue if entry[0] not in gone
            ]
        try:
            self._store.purge_paths(vanished)
        except Exception:
            pass

    def _enqueue(self, entries: List[tuple]) -> None:
        """Append ``(path, mtime, size)`` entries not already queued."""
        for entry in entries:
            try:
                path, mtime, size = entry
            except (TypeError, ValueError):
                continue
            if path in self._queued_paths:
                continue
            self._queued_paths.add(path)
            self._index_queue.append((path, mtime, size))

    def _schedule_batch(self, delay: int) -> None:
        """Schedule the next analysis batch after *delay* milliseconds."""
        QTimer.singleShot(max(0, int(delay)), self._start_batch)

    def _start_batch(self) -> None:
        """Analyze the next slice of the queue on a worker thread."""
        if self._scan_busy or not self._index_queue:
            return
        try:
            if self._batch_thread is not None and self._batch_thread.isRunning():
                self._scan_busy = True
                self._schedule_batch(_LAZY_BATCH_GAP_MS)
                return
        except RuntimeError:
            pass
        batch = self._index_queue[:_LAZY_BATCH_SIZE]
        del self._index_queue[: len(batch)]
        for path, _mtime, _size in batch:
            self._queued_paths.discard(path)
        gen = self._scan_gen
        self._scan_busy = True
        thread = _BatchThread(
            [path for path, _m, _s in batch], gen, self._scan_root, parent=self
        )
        thread.batch_done.connect(self._on_batch_done)
        self._batch_thread = thread
        thread.start()

    def _on_batch_done(self, gen: object, results: object) -> None:
        """Merge a finished batch and immediately schedule the next slice."""
        self._scan_busy = False
        try:
            stale = int(gen) != int(self._scan_gen)
        except (TypeError, ValueError):
            stale = True
        if not stale and isinstance(results, list):
            pairs = []
            for item in results:
                try:
                    path, problems, mtime, size = item
                except (TypeError, ValueError):
                    continue
                self._file_stamps[path] = (mtime, size)
                pairs.append((path, list(problems)))
            self._store.set_disk_results(pairs)
        if not stale and self._indexing_active and self._index_total:
            self._index_done = max(
                0, min(self._index_total, self._index_total - len(self._index_queue))
            )
            self.indexing_progress.emit(self._index_done, self._index_total)
        self._schedule_batch(_LAZY_BATCH_GAP_MS)
        if not stale:
            self._maybe_finish_indexing()

    def _start_watch_timer(self) -> None:
        """Arm the repeating timer that re-indexes for on-disk changes."""
        timer = self._watch_timer
        if timer is None:
            timer = QTimer(self)
            timer.timeout.connect(self._on_watch_tick)
            self._watch_timer = timer
        if not timer.isActive():
            timer.start(_LAZY_WATCH_INTERVAL_MS)

    def _on_watch_tick(self) -> None:
        """Re-index the workspace and analyze only changed files."""
        if self._scan_busy or self._index_queue or self._pending_index is not None:
            return
        try:
            if self._index_thread is not None and self._index_thread.isRunning():
                return
        except RuntimeError:
            return
        root = self._scan_root
        if not root or not os.path.isdir(root):
            return
        self._pending_index = (root, self._scan_gen, True)
        self._start_pending_index()

    def _on_store_changed(self, touched: object) -> None:
        """Re-render the panel and editor squiggles from the coordinator."""
        paths = [path for path in (touched or []) if isinstance(path, str)]
        if paths and all(self._awaiting_live_result(path) for path in paths):
            return
        self._problems = self._store.problems()
        if not paths:
            self._rebuild()
            self._repaint_open_editors()
            return
        for path in paths:
            self._refresh_file_group(path)
        if self._tree.topLevelItemCount() == 0:
            self._rebuild()
        else:
            try:
                self._stack.setCurrentIndex(0)
            except Exception:
                pass
            self._update_summary()
        self._repaint_paths({path: self._store.problems_for(path) for path in paths})

    def _awaiting_live_result(self, path: str) -> bool:
        """Return True while *path* has edits but no buffer result yet."""
        try:
            if not self._store.is_dirty(path):
                return False
            if self._store.live_revision_applied(path) > 0:
                return False
            return self._store.revision_for(path) > 0
        except Exception:
            return False

    def _render_all(self) -> None:
        """Re-render everything from the coordinator state."""
        self._on_store_changed([])

    def _start_workspace_providers(self) -> None:
        """Launch the external whole-workspace provider pass."""
        root = self._scan_root
        if not root or not os.path.isdir(root):
            return
        try:
            if self._provider_thread is not None and self._provider_thread.isRunning():
                return
        except RuntimeError:
            pass
        thread = _WorkspaceProviderThread(root, self._scan_gen, parent=self)
        thread.provider_done.connect(self._on_provider_done)
        self._provider_thread = thread
        self._provider_gen = self._scan_gen
        thread.start()

    def _on_provider_done(
        self, gen: object, groups: object, errors: object, notes: object = None
    ) -> None:
        """Merge external workspace diagnostics and record provider health."""
        try:
            if int(gen) != int(self._scan_gen):
                return
        except (TypeError, ValueError):
            return
        if isinstance(groups, list):
            groups = {"external": list(groups)}
        for source, items in (groups or {}).items():
            self._store.set_external_results(
                list(items) if isinstance(items, list) else [], source=source
            )
        self._record_provider_errors(errors)
        self._record_provider_notes(notes)
        self._update_summary()
        if int(gen) == int(self._provider_gen or -1):
            self._providers_done = True
        self._maybe_finish_indexing()

    def _maybe_finish_indexing(self) -> None:
        """Emit :attr:`indexing_finished` once the active scan is drained."""
        if not self._indexing_active:
            return
        if self._index_queue or self._scan_busy:
            return
        if self._provider_gen == self._scan_gen and not self._providers_done:
            return
        self._indexing_active = False
        self.indexing_finished.emit()

    def _record_provider_errors(self, errors: object) -> None:
        """Merge provider failure messages into the visible provider status."""
        messages = (
            [str(item) for item in errors] if isinstance(errors, (list, tuple)) else []
        )
        merged = list(dict.fromkeys(self._provider_errors + messages))
        if merged != self._provider_errors:
            for message in merged:
                if message not in self._provider_errors:
                    logger.warning("Problems provider issue: %s", message)
                    self.providerError.emit(message)
        self._provider_errors = merged
        self._show_provider_status()

    def provider_errors(self) -> List[str]:
        """Return provider failure messages recorded by the scanner."""
        return list(self._provider_errors)

    def _record_provider_notes(self, notes: object) -> None:
        """Merge non-fatal provider notes into the visible provider status."""
        messages = (
            [str(item) for item in notes] if isinstance(notes, (list, tuple)) else []
        )
        merged = list(dict.fromkeys(self._provider_notes + messages))
        if merged != self._provider_notes:
            for message in merged:
                if message not in self._provider_notes:
                    logger.info("Problems provider note: %s", message)
        self._provider_notes = merged
        self._show_provider_status()

    def provider_notes(self) -> List[str]:
        """Return provider capability notes (missing optional tools)."""
        return list(self._provider_notes)

    def _show_provider_status(self) -> None:
        """Surface provider health in the header tooltip and empty state."""
        parts: List[str] = [f"failed: {message}" for message in self._provider_errors]
        parts += [f"note: {message}" for message in self._provider_notes]
        hint = "; ".join(parts)
        try:
            if self._provider_errors:
                tooltip = f"Provider issues — {hint}"
            elif self._provider_notes:
                tooltip = f"Provider notes — {hint}"
            else:
                tooltip = "All providers healthy"
            self._summary_label.setToolTip(tooltip)
            if self._provider_errors:
                self._empty_detail.setText(f"Provider issue: {hint}")
            elif self._provider_notes:
                self._empty_detail.setText(f"Some providers are unavailable: {hint}")
            else:
                self._empty_detail.setText(
                    "Build or open a workspace to see diagnostics grouped by file."
                )
        except Exception:
            pass
