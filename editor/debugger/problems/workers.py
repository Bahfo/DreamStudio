"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Worker threads of the Problems panel: workspace index, batch analysis, live buffer parse and
whole-workspace provider scans. None of them touches GUI objects.
"""

from editor import *

from editor.analysis.types import Problem
from editor.debugger.problems.constants import LIVE_SEMANTIC_SOURCE

logger = logging.getLogger(__name__)


class _IndexThread(QThread):
    """Off-GUI-thread workspace index (stat only, no file reads)."""

    indexed = pyqtSignal(int, object, int, object)

    def __init__(self, root: str, known: Optional[dict], gen: int, parent=None) -> None:
        super().__init__(parent)
        self._root = root
        self._known = known
        self._gen = gen

    def run(self) -> None:
        """Collect the file list; never touch GUI objects here."""
        entries: List[tuple] = []
        skipped = 0
        seen: set = set()
        try:
            from editor.analysis.walker import index_python_files

            entries, skipped = index_python_files(self._root, self._known, seen)
        except Exception as exc:
            logger.warning("Workspace index failed: %s", exc)
        self.indexed.emit(self._gen, entries, skipped, seen)


class _BatchThread(QThread):
    """Off-GUI-thread analysis of one indexed batch of files."""

    batch_done = pyqtSignal(int, object)

    def __init__(self, paths: List[str], gen: int, root: str, parent=None) -> None:
        super().__init__(parent)
        self._paths = paths
        self._gen = gen
        self._root = root

    def run(self) -> None:
        """Read + analyze the batch; never touch GUI objects here."""
        from editor.analysis.router import DiagnosticRouter

        results: List[tuple] = []
        for path in self._paths:
            try:
                stat = os.stat(path)
                with open(path, "r", encoding="utf-8") as handle:
                    content = handle.read()
            except (OSError, UnicodeDecodeError, ValueError) as exc:
                logger.debug("Batch skip %s: %s", path, exc)
                continue
            problems: List[Problem] = []
            try:
                problems = DiagnosticRouter.analyze_file(path, content, self._root)
            except Exception as exc:
                logger.warning("Batch analyze failed %s: %s", path, exc)
                problems = []
            results.append((path, problems, stat.st_mtime, stat.st_size))
        self.batch_done.emit(self._gen, results)


class _LiveParseThread(QThread):
    """Off-GUI-thread analysis of the active buffer snapshot."""

    live_done = pyqtSignal(int, str, int, object, object, object, object)

    def __init__(
        self,
        path: str,
        text: str,
        gen: int,
        root: str,
        revision: int,
        semantic: bool = True,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._path = path
        self._text = text
        self._gen = gen
        self._root = root
        self._revision = revision
        self._semantic = semantic

    def run(self) -> None:
        """Analyze the snapshot; never touch GUI or disk objects here."""
        from editor.analysis.router import DiagnosticRouter

        problems: List[Problem] = []
        errors: List[str] = []
        notes: List[str] = []
        try:
            problems = DiagnosticRouter.analyze_buffer(
                self._path, self._text, self._root
            )
        except Exception as exc:
            logger.warning("Live parse failed %s: %s", self._path, exc)
            errors = [str(exc)]
        self.live_done.emit(
            self._gen, self._path, self._revision, problems, errors, notes, None
        )

        if not self._semantic:
            return
        # NOTE: the semantic pass is published under its own source so it can never
        # overwrite the fast pass stored for the same revision.
        semantic: List[Problem] = []
        semantic_errors: List[str] = []
        try:
            semantic = DiagnosticRouter.analyze_buffer_semantic(
                self._path, self._text, self._root
            )
        except Exception as exc:
            logger.warning("Semantic live parse failed %s: %s", self._path, exc)
            semantic_errors = [str(exc)]
        self.live_done.emit(
            self._gen,
            self._path,
            self._revision,
            semantic,
            semantic_errors,
            [],
            LIVE_SEMANTIC_SOURCE,
        )


class _WorkspaceProviderThread(QThread):
    """Off-GUI-thread whole-workspace pass of the external providers."""

    provider_done = pyqtSignal(int, object, object, object)

    def __init__(self, root: str, gen: int, parent=None) -> None:
        super().__init__(parent)
        self._root = root
        self._gen = gen

    def run(self) -> None:
        """Run the external workspace scan; never touch GUI objects here."""
        from editor.analysis.router import DiagnosticRouter

        groups: Dict[str, List[Problem]] = {}
        errors: List[str] = []
        notes: List[str] = []
        try:
            problems = DiagnosticRouter.scan_workspace(self._root)
            groups = {"all": list(problems)}
        except Exception as exc:
            logger.warning("Workspace provider scan failed %s: %s", self._root, exc)
            errors = [str(exc)]
        self.provider_done.emit(self._gen, groups, errors, notes)
