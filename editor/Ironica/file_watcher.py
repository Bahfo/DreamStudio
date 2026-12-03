"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Watches files open in code editors and reloads them when another
program changes them on disk.
"""

from __future__ import annotations

import logging
import os
import weakref
from typing import Optional

from PyQt6 import sip
from PyQt6.QtCore import QFileSystemWatcher, QObject, QTimer

logger = logging.getLogger("DreamStudio.FileWatcher")

#: Delay that lets an external writer finish (truncate + write, or write-temp + rename).
_SETTLE_MS = 150

#: Retries while a file is briefly missing during an atomic rename-based save.
_MISSING_RETRIES = 10

#: How often deleted files are checked for re-creation (the inode watch is gone).
_DELETED_POLL_MS = 1000


def disk_signature(path: str) -> Optional[tuple[int, int]]:
    """Return ``(mtime_ns, size)`` for *path*, or ``None`` when it cannot be read.

    Args:
        path: File to inspect.

    Returns:
        The modification time and size, used to tell external edits from our own saves.
    """
    try:
        info = os.stat(path)
    except OSError:
        return None
    return info.st_mtime_ns, info.st_size


class ExternalChangeWatcher(QObject):
    """Process-wide watcher that keeps open editors in sync with their files on disk.

    Editors register their path whenever it changes. When the file changes on disk and the
    change is not one the editor wrote itself, the editor is asked to reload it.

    Attributes:
        _watcher: The underlying ``QFileSystemWatcher``.
        _editors: Weak references to registered editors, keyed by normalised path.
        _pending: Paths with a debounced change waiting to be processed.
    """

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._watcher = QFileSystemWatcher(self)
        self._watcher.fileChanged.connect(self._on_file_changed)
        self._editors: dict[str, list] = {}
        self._pending: dict[str, int] = {}
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._process_pending)
        self._deleted: set[str] = set()
        self._deleted_timer = QTimer(self)
        self._deleted_timer.setInterval(_DELETED_POLL_MS)
        self._deleted_timer.timeout.connect(self._poll_deleted)

    @staticmethod
    def _key(path: str) -> str:
        """Return the normalised key used for *path*."""
        return os.path.normcase(os.path.abspath(path))

    def track(self, editor, path: Optional[str]) -> None:
        """Watch *path* on behalf of *editor*, replacing any path it watched before.

        Args:
            editor: The ``CodeEditor`` showing the file.
            path: Absolute file path, or ``None`` to stop watching for this editor.
        """
        self.untrack(editor)
        if not path or not os.path.isfile(path):
            return
        key = self._key(path)
        self._editors.setdefault(key, []).append(weakref.ref(editor))
        if path not in self._watcher.files():
            self._watcher.addPath(path)

    def untrack(self, editor) -> None:
        """Stop watching every path registered for *editor*.

        Args:
            editor: The editor being closed or re-pointed.
        """
        for key in list(self._editors):
            refs = [
                ref
                for ref in self._editors[key]
                if ref() is not None
                and ref() is not editor
                and not sip.isdeleted(ref())
            ]
            if refs:
                self._editors[key] = refs
                continue
            del self._editors[key]
            for watched in self._watcher.files():
                if self._key(watched) == key:
                    self._watcher.removePath(watched)

    def _on_file_changed(self, path: str) -> None:
        """Queue *path* and wait for the writer to finish before reloading."""
        self._pending[path] = 0
        self._timer.start(_SETTLE_MS)

    def _process_pending(self) -> None:
        """Reload editors for every settled change; retry files mid-rename."""
        pending, self._pending = self._pending, {}
        for path, attempts in pending.items():
            if not os.path.isfile(path):
                if attempts < _MISSING_RETRIES:
                    self._pending[path] = attempts + 1
                else:
                    self._mark_deleted(path)
                continue
            if path not in self._watcher.files():
                # NOTE: rename-based saves replace the inode, which drops the watch.
                self._watcher.addPath(path)
            self._deleted.discard(path)
            self._notify(path)
        if self._pending:
            self._timer.start(_SETTLE_MS)

    def _mark_deleted(self, path: str) -> None:
        """Flag editors showing *path* as deleted and poll for the file's return."""
        self._deleted.add(path)
        self._notify(path, "handle_external_deletion")
        if not self._deleted_timer.isActive():
            self._deleted_timer.start()

    def _poll_deleted(self) -> None:
        """Resume watching deleted files that reappeared; forget ones nobody shows."""
        for path in list(self._deleted):
            if not self._editors.get(self._key(path)):
                self._deleted.discard(path)
                continue
            if not os.path.isfile(path):
                continue
            self._deleted.discard(path)
            if path not in self._watcher.files():
                self._watcher.addPath(path)
            self._notify(path)
        if not self._deleted:
            self._deleted_timer.stop()

    def _notify(self, path: str, method: str = "handle_external_change") -> None:
        """Call *method* on every live editor showing *path*."""
        refs = self._editors.get(self._key(path), [])
        alive = []
        for ref in refs:
            editor = ref()
            if editor is None or sip.isdeleted(editor):
                continue
            alive.append(ref)
            handler = getattr(editor, method, None)
            if handler is None:
                continue
            try:
                handler()
            except Exception as exc:
                logger.warning(
                    "Reloading %s after an external change failed: %s", path, exc
                )
        if alive:
            self._editors[self._key(path)] = alive
        else:
            self._editors.pop(self._key(path), None)


_instance: Optional[ExternalChangeWatcher] = None


def external_change_watcher() -> ExternalChangeWatcher:
    """Return the process-wide :class:`ExternalChangeWatcher`, creating it on first use."""
    global _instance
    if _instance is None:
        _instance = ExternalChangeWatcher()
    return _instance
