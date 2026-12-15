"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Background lookup of a file's companion (C/C++ header <-> source) for the "Switch Header/Source"
command: the provider search runs on a worker thread and the result returns to the GUI thread.
"""

import logging
import threading
from typing import Callable, Optional

from PyQt6.QtCore import QObject, pyqtSignal

logger = logging.getLogger(__name__)


class AlternateFileLookup(QObject):
    """Resolve companion files off the GUI thread, delivering only the newest request's result.

    Attributes:
        resolved: Emitted on the GUI thread with ``(token, source_path, companion_path)``; the
            companion is an empty string when none was found.
    """

    resolved = pyqtSignal(int, str, str)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        """Create the lookup.

        Args:
            parent: Owning QObject.
        """
        super().__init__(parent)
        self._token = 0
        self._handler: Optional[Callable[[str, str], None]] = None
        self.resolved.connect(self._deliver)

    def request(
        self,
        provider,
        file_path: str,
        workspace_root: Optional[str],
        handler: Callable[[str, str], None],
    ) -> int:
        """Start resolving the companion of *file_path*; a newer request supersedes this one.

        Args:
            provider: Language provider implementing ``get_alternate_file``.
            file_path: Path of the current file.
            workspace_root: Optional workspace root bounding the search.
            handler: Called on the GUI thread with ``(file_path, companion_path)``.

        Returns:
            The request token.
        """
        self._token += 1
        token = self._token
        self._handler = handler
        worker = threading.Thread(
            target=self._resolve,
            args=(token, provider, file_path, workspace_root),
            name="AlternateFileLookup",
            daemon=True,
        )
        worker.start()
        return token

    def _resolve(
        self, token: int, provider, file_path: str, workspace_root: Optional[str]
    ) -> None:
        """Worker body: ask the provider and post the result back.

        Args:
            token: Request token.
            provider: Language provider.
            file_path: Path of the current file.
            workspace_root: Optional workspace root.
        """
        try:
            companion = provider.get_alternate_file(file_path, workspace_root) or ""
        except Exception:
            logger.exception("Companion lookup failed for %s", file_path)
            companion = ""
        try:
            self.resolved.emit(token, file_path, companion)
        except RuntimeError:
            logger.debug("Companion lookup finished after its owner was destroyed")

    def _deliver(self, token: int, file_path: str, companion: str) -> None:
        """Hand the newest result to its handler on the GUI thread.

        Args:
            token: Request token.
            file_path: Path the lookup started from.
            companion: Companion path, or an empty string.
        """
        if token != self._token or self._handler is None:
            return
        handler, self._handler = self._handler, None
        handler(file_path, companion)
