"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Shared commit hover card for the Source Control history table and history graph. It shows the commit
hash with a copy button, the author and date, the full message and the lines changed by the commit.
"""

from editor import *
from editor.utils.git_control.git_control import safe_git_args
from editor.utils.platform_support import hidden_console_kwargs
from editor.utils.resource_path import resource_path

logger = logging.getLogger(__name__)

COPY_ICON = "assets/menus/copy_text.png"
COPIED_ICON = "assets/menus/check.png"
MAX_MESSAGE_LINES = 12
MAX_MESSAGE_CHARS = 1200


def build_commit_info(commit) -> dict:
    """Extract the plain data the hover card needs from a GitPython commit.

    The result holds only Python primitives so it can be stored on model items and handed to worker
    threads without sharing the GitPython repository object.

    Args:
        commit: GitPython ``Commit`` object.

    Returns:
        Mapping with ``sha``, ``short``, ``author``, ``email``, ``timestamp``, ``message``,
        ``summary`` and ``parents`` entries.
    """
    sha = str(getattr(commit, "hexsha", "") or "")
    author = getattr(commit, "author", None)
    try:
        message = str(commit.message or "")
    except Exception:
        message = ""
    try:
        timestamp = int(commit.authored_date)
    except Exception:
        timestamp = 0
    try:
        parents = [str(parent.hexsha) for parent in commit.parents]
    except Exception:
        parents = []
    stripped = message.strip()
    return {
        "sha": sha,
        "short": sha[:7],
        "author": str(getattr(author, "name", "") or "") if author else "",
        "email": str(getattr(author, "email", "") or "") if author else "",
        "timestamp": timestamp,
        "message": stripped,
        "summary": stripped.split("\n", 1)[0] if stripped else "",
        "parents": parents,
    }


def relative_time(timestamp: int, now: Optional[int] = None) -> str:
    """Describe how long ago *timestamp* was in coarse human units.

    Args:
        timestamp: Seconds since the epoch.
        now: Reference time in seconds since the epoch; defaults to the current time.

    Returns:
        Text such as ``"just now"``, ``"5 minutes ago"`` or ``"3 years ago"``.
    """
    if now is None:
        now = int(time.time())
    delta = max(0, int(now) - int(timestamp))
    units = (
        (365 * 24 * 3600, "year"),
        (30 * 24 * 3600, "month"),
        (7 * 24 * 3600, "week"),
        (24 * 3600, "day"),
        (3600, "hour"),
        (60, "minute"),
    )
    for seconds, name in units:
        if delta >= seconds:
            count = delta // seconds
            return f"{count} {name}{'s' if count != 1 else ''} ago"
    return "just now"


def format_commit_date(timestamp: int) -> str:
    """Format *timestamp* as an absolute date followed by the relative age.

    Args:
        timestamp: Seconds since the epoch.

    Returns:
        Text such as ``"Dec 4, 2026 13:46 (2 hours ago)"``, or an empty string for a zero timestamp.
    """
    if not timestamp:
        return ""
    absolute = QDateTime.fromSecsSinceEpoch(int(timestamp)).toString("MMM d, yyyy hh:mm")
    return f"{absolute} ({relative_time(timestamp)})"


def compute_commit_stats(repo_root: str, sha: str, parents: list[str]) -> dict:
    """Count the files and lines a commit changed relative to its first parent.

    Runs ``git`` as a subprocess so it is safe to call from a worker thread.

    Args:
        repo_root: Working directory of the repository.
        sha: Full commit hash.
        parents: Parent hashes of the commit; empty for a root commit.

    Returns:
        Mapping with ``files``, ``added`` and ``removed`` counts, plus ``error`` when git failed.
    """
    # NOTE: repository-defined diff drivers and textconv filters must never run from a hover.
    diff_flags = ["--numstat", "--no-color", "--no-ext-diff", "--no-textconv"]
    if parents:
        args = ["git", *safe_git_args(), "diff", *diff_flags, parents[0], sha]
    else:
        args = ["git", *safe_git_args(), "diff-tree", "--root", "--no-commit-id", "-r", *diff_flags, sha]
    try:
        result = subprocess.run(
            args,
            cwd=repo_root or None,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            check=False,
            **hidden_console_kwargs(),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {"files": 0, "added": 0, "removed": 0, "error": str(exc)}
    if result.returncode != 0:
        return {"files": 0, "added": 0, "removed": 0, "error": result.stderr.strip()}
    files = added = removed = 0
    for line in result.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        files += 1
        # NOTE: binary files report "-" for both counts.
        if parts[0].isdigit():
            added += int(parts[0])
        if parts[1].isdigit():
            removed += int(parts[1])
    return {"files": files, "added": added, "removed": removed}


class _StatsQueue:
    """Work shared by a :class:`CommitStatsLoader` and its single worker thread.

    Attributes:
        items: Pending ``(repo_root, sha, parents)`` jobs, newest first.
        condition: Guards ``items`` and ``stopped`` and wakes the worker.
        stopped: Set once the owning loader is gone.
    """

    def __init__(self) -> None:
        self.items: deque = deque()
        self.condition = threading.Condition()
        self.stopped = False

    def stop(self, *_args) -> None:
        """Ask the worker to exit (connected to the loader's ``destroyed`` signal)."""
        with self.condition:
            self.stopped = True
            self.condition.notify_all()


def _stats_worker(queue: _StatsQueue, emit) -> None:
    """Compute queued commit statistics one at a time, newest request first."""
    while True:
        with queue.condition:
            while not queue.items and not queue.stopped:
                queue.condition.wait()
            if queue.stopped:
                return
            repo_root, sha, parents = queue.items.popleft()
        stats = compute_commit_stats(repo_root, sha, parents)
        try:
            emit(sha, stats)
        except RuntimeError:
            logger.debug("Commit stats loader vanished before %s finished", sha[:7])
            queue.stop()
            return


class CommitStatsLoader(QObject):
    """Computes commit line statistics on one worker thread and caches them by hash.

    Hovering across many commits queues at most :attr:`MAX_QUEUED` jobs; older ones are dropped, so the
    number of threads and ``git`` processes stays bounded.

    Attributes:
        stats_ready: Emitted in the GUI thread with the commit hash and its stats mapping.
    """

    stats_ready = pyqtSignal(str, dict)
    MAX_QUEUED = 4

    def __init__(self, parent: Optional[QObject] = None) -> None:
        """Create an empty loader.

        Args:
            parent: Owning QObject.
        """
        super().__init__(parent)
        self._cache: dict[str, dict] = {}
        self._pending: set[str] = set()
        self._queue = _StatsQueue()
        self._worker: Optional[threading.Thread] = None
        self.stats_ready.connect(self._store)
        self.destroyed.connect(self._queue.stop)

    def cached(self, sha: str) -> Optional[dict]:
        """Return the cached stats of *sha*, or ``None`` when not loaded yet.

        Args:
            sha: Full commit hash.

        Returns:
            The stats mapping or ``None``.
        """
        return self._cache.get(sha)

    def request(self, repo_root: str, info: dict) -> Optional[dict]:
        """Return cached stats for the commit or queue them for the background worker.

        Args:
            repo_root: Working directory of the repository.
            info: Commit mapping produced by :func:`build_commit_info`.

        Returns:
            The cached stats mapping, or ``None`` while they are being computed.
        """
        sha = info.get("sha", "")
        if not sha:
            return None
        if sha in self._cache:
            return self._cache[sha]
        if sha in self._pending or not repo_root:
            return None
        parents = list(info.get("parents") or [])
        with self._queue.condition:
            self._queue.items.appendleft((repo_root, sha, parents))
            self._pending.add(sha)
            while len(self._queue.items) > self.MAX_QUEUED:
                _root, dropped, _parents = self._queue.items.pop()
                self._pending.discard(dropped)
            self._queue.condition.notify()
        if self._worker is None:
            self._worker = threading.Thread(
                target=_stats_worker,
                args=(self._queue, self.stats_ready.emit),
                name="DreamStudio-CommitStats",
                daemon=True,
            )
            self._worker.start()
        return None

    def clear(self) -> None:
        """Forget every cached result, e.g. after the repository changed."""
        self._cache.clear()

    def _store(self, sha: str, stats: dict) -> None:
        self._pending.discard(sha)
        if "error" not in stats:
            self._cache[sha] = stats


class CommitInfoPopup(QFrame):
    """Floating hover card describing one commit.

    Attributes:
        hover_changed: Emitted with ``True`` when the pointer enters the card and ``False`` on leave.
        hash_label: Label holding the full commit hash.
        copy_button: Button copying the full hash to the clipboard.
        author_label: Label holding the author name.
        date_label: Label holding the absolute and relative date.
        message_label: Label holding the full commit message.
        files_label: Label holding the changed-file count.
        added_label: Label holding the inserted line count.
        removed_label: Label holding the deleted line count.
    """

    hover_changed = pyqtSignal(bool)
    CARD_WIDTH = 380

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        """Build the card widgets.

        Args:
            parent: Widget whose style sheet the card inherits.
        """
        super().__init__(parent, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("CommitInfoPopup")
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(self.CARD_WIDTH)
        self._sha = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        hash_row = QHBoxLayout()
        hash_row.setSpacing(6)
        caption = self._label("Commit", "CommitPopupCaption")
        self.hash_label = self._label("", "CommitPopupHash")
        self.hash_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        self.hash_label.setFont(mono)
        self.copy_button = QToolButton(self)
        self.copy_button.setObjectName("CommitPopupCopy")
        self.copy_button.setIcon(QIcon(resource_path(COPY_ICON)))
        self.copy_button.setIconSize(QSize(14, 14))
        self.copy_button.setToolTip("Copy commit hash")
        self.copy_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_button.clicked.connect(self.copy_hash)
        hash_row.addWidget(caption)
        hash_row.addWidget(self.hash_label, 1)
        hash_row.addWidget(self.copy_button)
        layout.addLayout(hash_row)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(8)
        self.author_label = self._label("", "CommitPopupAuthor")
        self.date_label = self._label("", "CommitPopupDate")
        meta_row.addWidget(self.author_label)
        meta_row.addWidget(self.date_label, 1)
        layout.addLayout(meta_row)

        layout.addWidget(self._separator())
        self.message_label = self._label("", "CommitPopupMessage")
        self.message_label.setWordWrap(True)
        layout.addWidget(self.message_label)
        layout.addWidget(self._separator())

        stats_row = QHBoxLayout()
        stats_row.setSpacing(10)
        self.files_label = self._label("", "CommitPopupFiles")
        self.added_label = self._label("", "CommitPopupAdded")
        self.removed_label = self._label("", "CommitPopupRemoved")
        stats_row.addWidget(self.files_label, 1)
        stats_row.addWidget(self.added_label)
        stats_row.addWidget(self.removed_label)
        layout.addLayout(stats_row)

        self._copied_timer = QTimer(self)
        self._copied_timer.setSingleShot(True)
        self._copied_timer.setInterval(1200)
        self._copied_timer.timeout.connect(self._reset_copy_button)

    def _label(self, text: str, name: str) -> QLabel:
        label = QLabel(text, self)
        label.setObjectName(name)
        label.setTextFormat(Qt.TextFormat.PlainText)
        return label

    def _separator(self) -> QFrame:
        line = QFrame(self)
        line.setObjectName("CommitPopupSeparator")
        line.setFixedHeight(1)
        return line

    @property
    def sha(self) -> str:
        """Return the full hash of the commit currently shown."""
        return self._sha

    def set_commit(self, info: dict) -> None:
        """Fill the card with the commit described by *info*.

        Args:
            info: Commit mapping produced by :func:`build_commit_info`.
        """
        self._sha = info.get("sha", "")
        self._reset_copy_button()
        self.hash_label.setText(self._sha)
        author = info.get("author") or "Unknown author"
        email = info.get("email") or ""
        self.author_label.setText(author)
        self.author_label.setToolTip(email)
        self.date_label.setText(format_commit_date(info.get("timestamp", 0)))
        self.message_label.setText(self._clip_message(info.get("message") or "(no message)"))
        self.set_stats(None)

    def set_stats(self, stats: Optional[dict]) -> None:
        """Show the changed-line statistics, or a loading hint when *stats* is ``None``.

        Args:
            stats: Mapping with ``files``, ``added`` and ``removed`` counts, or ``None``.
        """
        if stats is None:
            self.files_label.setText("Calculating changes…")
            self.added_label.setText("")
            self.removed_label.setText("")
        elif "error" in stats:
            self.files_label.setText("Changes unavailable")
            self.added_label.setText("")
            self.removed_label.setText("")
        else:
            files = int(stats.get("files", 0))
            self.files_label.setText(f"{files} file{'s' if files != 1 else ''} changed")
            self.added_label.setText(f"+{int(stats.get('added', 0))}")
            self.removed_label.setText(f"−{int(stats.get('removed', 0))}")
        self.adjustSize()

    @staticmethod
    def _clip_message(message: str) -> str:
        lines = message.splitlines()
        clipped = "\n".join(lines[:MAX_MESSAGE_LINES])
        if len(clipped) > MAX_MESSAGE_CHARS:
            clipped = clipped[:MAX_MESSAGE_CHARS].rstrip()
        if clipped != message.strip():
            clipped += " …"
        return clipped

    def copy_hash(self) -> None:
        """Copy the full commit hash to the clipboard and flash a confirmation."""
        if not self._sha:
            return
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self._sha)
        self.copy_button.setIcon(QIcon(resource_path(COPIED_ICON)))
        self.copy_button.setToolTip("Copied")
        self._copied_timer.start()

    def _reset_copy_button(self) -> None:
        self.copy_button.setIcon(QIcon(resource_path(COPY_ICON)))
        self.copy_button.setToolTip("Copy commit hash")

    def enterEvent(self, event) -> None:
        """Report that the pointer entered the card so it stays open."""
        self.hover_changed.emit(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        """Report that the pointer left the card so it can close."""
        self.hover_changed.emit(False)
        super().leaveEvent(event)


class CommitPopupController(QObject):
    """Shows a :class:`CommitInfoPopup` for the row under the pointer of an item view.

    Attributes:
        view: The item view whose rows describe commits.
        popup: The shared hover card.
        stats_loader: Background loader of commit line statistics.
    """

    SHOW_DELAY_MS = 350
    HIDE_DELAY_MS = 400
    SCREEN_MARGIN = 6

    def __init__(self, view: QAbstractItemView, info_for_index: Callable) -> None:
        """Attach the controller to *view*.

        Args:
            view: Item view showing one commit per row.
            info_for_index: Callable mapping a model index to a commit mapping or ``None``.
        """
        super().__init__(view)
        self.view = view
        self._info_for_index = info_for_index
        self._repo_root = ""
        self._pending = QPersistentModelIndex()
        self._shown_row = -1
        self._over_popup = False

        self.popup = CommitInfoPopup(view)
        self.popup.hover_changed.connect(self._on_popup_hover)
        self.stats_loader = CommitStatsLoader(self)
        self.stats_loader.stats_ready.connect(self._on_stats_ready)

        self._show_timer = QTimer(self)
        self._show_timer.setSingleShot(True)
        self._show_timer.setInterval(self.SHOW_DELAY_MS)
        self._show_timer.timeout.connect(self._show_pending)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.setInterval(self.HIDE_DELAY_MS)
        self._hide_timer.timeout.connect(self.hide_popup)

        view.setMouseTracking(True)
        view.viewport().installEventFilter(self)

    def set_repo_root(self, repo_root: str) -> None:
        """Set the repository the commit statistics are computed in.

        Args:
            repo_root: Working directory of the repository.
        """
        if repo_root != self._repo_root:
            self.stats_loader.clear()
        self._repo_root = repo_root or ""

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        """Track the hovered row of the view's viewport.

        Args:
            obj: Watched object.
            event: Delivered event.

        Returns:
            Always ``False`` so the view still handles the event.
        """
        try:
            watched = self.view.viewport()
        except RuntimeError:
            # NOTE: the view is already destroyed while its viewport delivers the last events.
            return False
        if obj is watched:
            kind = event.type()
            if kind == QEvent.Type.MouseMove:
                self._on_mouse_move(event.position().toPoint())
            elif kind == QEvent.Type.Leave:
                self._show_timer.stop()
                self._hide_timer.start()
            elif kind in (QEvent.Type.Wheel, QEvent.Type.MouseButtonPress, QEvent.Type.Hide):
                self._show_timer.stop()
                self.hide_popup()
        return False

    def _on_mouse_move(self, pos: QPoint) -> None:
        index = self.view.indexAt(pos)
        if not index.isValid() or self._info_for_index(index) is None:
            self._pending = QPersistentModelIndex()
            self._show_timer.stop()
            self._hide_timer.start()
            return
        if self.popup.isVisible() and index.row() == self._shown_row:
            self._hide_timer.stop()
            self._show_timer.stop()
            return
        if self._pending.isValid() and QModelIndex(self._pending).row() == index.row():
            return
        self._pending = QPersistentModelIndex(index)
        self._show_timer.start()

    def _show_pending(self) -> None:
        if not self._pending.isValid():
            return
        index = QModelIndex(self._pending)
        info = self._info_for_index(index)
        if info is None:
            return
        self.show_for_index(index, info)

    def show_for_index(self, index: QModelIndex, info: dict) -> None:
        """Fill the card with *info* and place it beside the row of *index*.

        Args:
            index: Model index of the hovered row.
            info: Commit mapping produced by :func:`build_commit_info`.
        """
        from editor.base.window_frame import window_can_show_popups

        if not window_can_show_popups(self.view):
            return
        self._hide_timer.stop()
        self._shown_row = index.row()
        self.popup.set_commit(info)
        stats = self.stats_loader.request(self._repo_root, info)
        if stats is not None:
            self.popup.set_stats(stats)
        self.popup.adjustSize()
        self.popup.move(self._popup_position(index))
        self.popup.show()
        self.popup.raise_()

    def _popup_position(self, index: QModelIndex) -> QPoint:
        viewport = self.view.viewport()
        row_rect = self.view.visualRect(index)
        top_left = viewport.mapToGlobal(QPoint(0, row_rect.top()))
        top_right = viewport.mapToGlobal(QPoint(viewport.width(), row_rect.top()))
        width = self.popup.width()
        height = self.popup.height()
        screen = QGuiApplication.screenAt(top_left) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry() if screen is not None else QRect(0, 0, 1920, 1080)
        margin = self.SCREEN_MARGIN

        x = top_right.x() + margin
        if x + width > area.right():
            x = top_left.x() - width - margin
        if x < area.left():
            x = max(area.left() + margin, min(top_left.x(), area.right() - width - margin))
        y = top_left.y()
        if y + height > area.bottom():
            y = area.bottom() - height - margin
        y = max(area.top() + margin, y)
        return QPoint(int(x), int(y))

    def _on_stats_ready(self, sha: str, stats: dict) -> None:
        if self.popup.isVisible() and self.popup.sha == sha:
            self.popup.set_stats(stats)

    def _on_popup_hover(self, inside: bool) -> None:
        self._over_popup = inside
        if inside:
            self._hide_timer.stop()
        else:
            self._hide_timer.start()

    def hide_popup(self) -> None:
        """Hide the card unless the pointer rests on it."""
        if self._over_popup and self.popup.isVisible():
            return
        self._shown_row = -1
        self._pending = QPersistentModelIndex()
        self.popup.hide()
