"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Worker threads of the Problems panel: workspace index, batch analysis, live buffer parse and
whole-workspace provider scans. None of them touches GUI objects. Workers are unparented, tracked by
a GUI-thread registry and stopped cooperatively on owner shutdown and on ``aboutToQuit``.
"""

from editor import *

from editor.analysis.types import Problem
from editor.debugger.problems.constants import LIVE_SEMANTIC_SOURCE

logger = logging.getLogger(__name__)

_STOP_WARN_MS = 2000


class _ProblemsWorker(QThread):
    """
    Base of the Problems panel worker threads.

    Workers are created without a Qt parent so that destroying the panel can never destroy a running
    thread; :func:`track_worker` keeps them alive until they finish. Emits go through
    :meth:`_safe_emit`, which drops results once interruption was requested or the wrapper is gone.
    """

    def _safe_emit(self, signal_name: str, *args: object) -> None:
        """Emit *signal_name* with *args* unless the worker was cancelled or torn down.

        Args:
            signal_name: Name of the ``pyqtSignal`` attribute to emit.
            *args: Signal payload.
        """
        try:
            if self.isInterruptionRequested():
                return
            getattr(self, signal_name).emit(*args)
        except RuntimeError as exc:
            logger.debug("Dropped %s from a deleted worker: %s", signal_name, exc)


class _WorkerReaper(QObject):
    """
    GUI-thread registry that keeps unparented workers alive until they finish.

    Attributes:
        _owners: Maps each running worker to the token of the object that started it.
    """

    def __init__(self) -> None:
        super().__init__()
        self._owners: Dict[QThread, int] = {}

    def track(self, thread: QThread, owner: object) -> None:
        """Hold *thread* until its ``finished`` signal reaches the GUI thread.

        Args:
            thread: The worker about to be started.
            owner: Object that started the worker; used to stop only its own workers.
        """
        self._owners[thread] = id(owner)
        thread.finished.connect(self._release)

    def workers(self, owner: Optional[object] = None) -> List[QThread]:
        """Return tracked workers, optionally only those started by *owner*.

        Args:
            owner: Object whose workers to return, or ``None`` for every worker.

        Returns:
            The matching workers.
        """
        if owner is None:
            return list(self._owners)
        token = id(owner)
        return [thread for thread, tag in self._owners.items() if tag == token]

    @pyqtSlot()
    def _release(self) -> None:
        """Forget the finished sender and schedule its deletion."""
        thread = self.sender()
        if not isinstance(thread, QThread):
            return
        self._forget(thread)

    def _forget(self, thread: QThread) -> None:
        """Drop *thread* from the registry once it has fully stopped.

        Args:
            thread: A worker whose ``run`` returned.
        """
        if thread not in self._owners:
            return
        try:
            thread.wait()
            thread.deleteLater()
        except RuntimeError:
            pass
        self._owners.pop(thread, None)


_REAPER: Dict[str, _WorkerReaper] = {}


def _reaper() -> _WorkerReaper:
    """Return the GUI-thread worker registry, creating it and its quit hook once.

    Returns:
        The shared :class:`_WorkerReaper`.
    """
    reaper = _REAPER.get("instance")
    if reaper is None:
        reaper = _WorkerReaper()
        _REAPER["instance"] = reaper
        app = QCoreApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(stop_all_workers)
    return reaper


def track_worker(thread: QThread, owner: object) -> QThread:
    """Register an unparented worker so it outlives its owner until ``run`` returns.

    Args:
        thread: The worker about to be started.
        owner: Object that started the worker.

    Returns:
        *thread*, for chaining.
    """
    _reaper().track(thread, owner)
    return thread


def stop_workers(owner: Optional[object] = None) -> None:
    """Interrupt and wait for the workers of *owner* (all workers when ``None``).

    Args:
        owner: Object whose workers to stop, or ``None`` for every worker.
    """
    reaper = _REAPER.get("instance")
    if reaper is None:
        return
    threads = reaper.workers(owner)
    for thread in threads:
        try:
            thread.requestInterruption()
        except RuntimeError:
            continue
    for thread in threads:
        try:
            if thread.isRunning() and not thread.wait(_STOP_WARN_MS):
                logger.warning(
                    "Waiting for Problems worker %s to stop", type(thread).__name__
                )
                thread.wait()
        except RuntimeError:
            pass
        reaper._forget(thread)


def stop_all_workers() -> None:
    """Interrupt and wait for every Problems worker (``aboutToQuit`` hook)."""
    stop_workers(None)


class _IndexThread(_ProblemsWorker):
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

            entries, skipped = index_python_files(
                self._root, self._known, seen, cancelled=self.isInterruptionRequested
            )
        except Exception as exc:
            logger.warning("Workspace index failed: %s", exc)
        self._safe_emit("indexed", self._gen, entries, skipped, seen)


class _BatchThread(_ProblemsWorker):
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
            if self.isInterruptionRequested():
                return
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
        self._safe_emit("batch_done", self._gen, results)


class _LiveParseThread(_ProblemsWorker):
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
        self._safe_emit(
            "live_done",
            self._gen,
            self._path,
            self._revision,
            problems,
            errors,
            notes,
            None,
        )

        if not self._semantic or self.isInterruptionRequested():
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
        self._safe_emit(
            "live_done",
            self._gen,
            self._path,
            self._revision,
            semantic,
            semantic_errors,
            [],
            LIVE_SEMANTIC_SOURCE,
        )


class _WorkspaceProviderThread(_ProblemsWorker):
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
        self._safe_emit("provider_done", self._gen, groups, errors, notes)
