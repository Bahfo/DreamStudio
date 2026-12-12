import itertools

from editor import *
from editor.utils.resource_path import resource_path

from editor.api.editor_api import EditorAPI
from editor.utils.panel_shell import PanelShell
import editor.utils.git_control.git_control as git_control
from editor.utils.git_control.commit_text import ExpandingTextEdit
from editor.widgets.QToolBox import ExplorerToolbar, ToolbarButton
from editor.utils.git_control.status_service import get_status_service
from editor.utils.git_control.commit_history import GitGraph, compute_commit_graph
from editor.utils.git_control.commit_popup import (
    CommitPopupController,
    build_commit_info,
)
from editor.utils.explorer.icons import DreamStudioIconProvider

logger = logging.getLogger(__name__)

HISTORY_COL_HASH = 0
HISTORY_COL_SUMMARY = 1
HISTORY_COL_AUTHOR = 2
HISTORY_COL_DATE = 3
HISTORY_COLUMN_COUNT = 4
HISTORY_INFO_ROLE = Qt.ItemDataRole.UserRole + 1
HISTORY_REF_ROLE = Qt.ItemDataRole.UserRole + 2

CHANGES_COL_NAME = 0
CHANGES_COL_ADDED = 1
CHANGES_COL_REMOVED = 2


class GitChangesTree(QTreeWidget):
    """Changed-files tree of the Source Control panel.

    Added-line counts are drawn in the theme's addition color and deleted-line counts in its deletion
    color; both are theme properties set from the QSS files.

    Attributes:
        added_color: Color of the ``+N`` column.
        removed_color: Color of the ``-N`` column.
    """

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        """Create the tree with default diff colors.

        Args:
            parent: Owning widget.
        """
        super().__init__(parent)
        self._added_color = QColor("#629755")
        self._removed_color = QColor("#C75450")

    def _get_added_color(self) -> QColor:
        return self._added_color

    def _set_added_color(self, color: QColor) -> None:
        self._added_color = QColor(color)
        self.recolor()

    def _get_removed_color(self) -> QColor:
        return self._removed_color

    def _set_removed_color(self, color: QColor) -> None:
        self._removed_color = QColor(color)
        self.recolor()

    added_color = pyqtProperty(QColor, _get_added_color, _set_added_color)
    removed_color = pyqtProperty(QColor, _get_removed_color, _set_removed_color)

    def color_item(self, item: QTreeWidgetItem) -> None:
        """Apply the theme diff colors to the count columns of *item*.

        Args:
            item: A changed-file row.
        """
        if self.columnCount() <= CHANGES_COL_REMOVED:
            return
        item.setForeground(CHANGES_COL_ADDED, QBrush(self._added_color))
        item.setForeground(CHANGES_COL_REMOVED, QBrush(self._removed_color))

    def recolor(self) -> None:
        """Re-apply the diff colors to every listed file, e.g. after a theme switch."""
        for i in range(self.topLevelItemCount()):
            parent = self.topLevelItem(i)
            for j in range(parent.childCount()):
                self.color_item(parent.child(j))


class _ChangedFilesWorker:
    """Background reader of a repository's changed-file list.

    The worker owns its own repository handle so a GitPython ``Repo`` object
    is never shared between the GUI thread and a worker thread. It is a
    plain Python object on purpose: it is never a ``QObject``, so it can
    never be destroyed by Qt while its thread is still running inside it.

    Attributes:
        root_path: Workspace directory holding the repository.
    """

    def __init__(self, root_path: str, publish, finish) -> None:
        """Store the repository root and the two completion callbacks.

        Args:
            root_path: Workspace directory holding the repository.
            publish: Callable receiving the loaded payload; it must hand the
                payload to the GUI thread.
            finish: Callable invoked once the payload was handed over.
        """
        self.root_path = root_path
        self._publish = publish
        self._finish = finish

    def load(self) -> None:
        """Read the changed files and branch name without touching widgets."""
        payload = {
            "files": [],
            "branch": "",
            "has_repo": False,
            "error": "",
            "blocked": "",
        }
        repo = git_control.return_repository(self.root_path)
        if repo is None:
            payload["error"] = "No repository"
            payload["blocked"] = (
                git_control.blocked_reason_for_path(self.root_path) or ""
            )
        else:
            payload["has_repo"] = True
            payload["files"] = git_control.get_changed_files(repo)
            try:
                payload["branch"] = repo.active_branch.name
            except (TypeError, ValueError):
                # A detached or unborn HEAD has no branch name to show.
                payload["branch"] = ""

        try:
            self._publish(payload)
        except RuntimeError:
            logger.debug("Source-control panel vanished before the reload landed")
        finally:
            try:
                self._finish()
            except RuntimeError:
                pass


class _WorkerRelay(QObject):
    """Process-wide carrier of changed-file results from worker threads to panels.

    A worker must never emit a signal of the panel itself: when the panel is destroyed while the worker
    still runs (closing a window), emitting on the dead C++ object crashes the process instead of
    raising. This relay is created once in the GUI thread and never destroyed, so emitting on it is
    always safe; Qt drops queued deliveries to panels that no longer exist, and each panel ignores
    results carrying another panel's token.

    Attributes:
        payload_ready: ``(token, payload)`` from a finished scan.
        reload_finished: ``(token)`` once a worker handed its payload over.
    """

    payload_ready = pyqtSignal(int, dict)
    reload_finished = pyqtSignal(int)


_worker_relay: Optional[_WorkerRelay] = None
_relay_tokens = itertools.count(1)


def _relay() -> _WorkerRelay:
    """Return the shared relay, creating it on first use (always from the GUI thread)."""
    global _worker_relay
    if _worker_relay is None:
        _worker_relay = _WorkerRelay()
    return _worker_relay


class _RefBadgeDelegate(QStyledItemDelegate):
    """Paints the commit summary of the history table, prefixed by a branch badge on the HEAD row."""

    def paint(
        self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex
    ) -> None:
        """Paint the summary cell at *index*.

        Args:
            painter: Active painter of the viewport.
            option: Style options of the cell.
            index: Model index of the cell.
        """
        ref = index.data(HISTORY_REF_ROLE)
        if not ref:
            super().paint(painter, option, index)
            return
        cell = QStyleOptionViewItem(option)
        self.initStyleOption(cell, index)
        text = cell.text
        cell.text = ""
        widget = cell.widget
        style = widget.style() if widget is not None else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, cell, painter, widget)

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        metrics = QFontMetrics(cell.font)
        painter.setFont(cell.font)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        text_color = option.palette.color(
            QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text
        )
        accent = option.palette.color(QPalette.ColorRole.Highlight)
        rect = option.rect.adjusted(4, 0, -4, 0)
        badge_text = metrics.elidedText(str(ref), Qt.TextElideMode.ElideRight, 110)
        badge_w = metrics.horizontalAdvance(badge_text) + 10
        badge_h = metrics.height() + 2
        badge = QRectF(
            rect.x(), rect.y() + (rect.height() - badge_h) / 2, badge_w, badge_h
        )
        fill = QColor(accent)
        fill.setAlpha(90)
        painter.setPen(QPen(accent, 1))
        painter.setBrush(fill)
        painter.drawRoundedRect(badge, 3, 3)
        painter.setPen(text_color)
        painter.drawText(badge, int(Qt.AlignmentFlag.AlignCenter), badge_text)

        room = int(rect.right() - badge.right() - 6)
        if room > 8:
            text_rect = QRectF(badge.right() + 6, rect.y(), room, rect.height())
            painter.drawText(
                text_rect,
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                metrics.elidedText(text, Qt.TextElideMode.ElideRight, room),
            )
        painter.restore()


class _HistoryTable(QTreeWidget):
    """Flat commit table whose summary column absorbs the width left by the other columns."""

    MIN_SUMMARY_WIDTH = 140
    MAX_AUTHOR_WIDTH = 150

    def resizeEvent(self, event) -> None:
        """Refit the columns whenever the table is resized.

        Args:
            event: The resize event.
        """
        super().resizeEvent(event)
        self.fit_columns()

    def fit_columns(self) -> None:
        """Size the hash, author and date columns to their contents and stretch the summary.

        When the panel is too narrow the date column and then the author column are hidden, so the
        summary keeps a readable width without a horizontal scroll bar; the hover card still shows
        both values.
        """
        if self.columnCount() < HISTORY_COLUMN_COUNT:
            return
        header = self.header()
        optional = (HISTORY_COL_DATE, HISTORY_COL_AUTHOR)
        for column in optional:
            self.setColumnHidden(column, False)
        for column in (HISTORY_COL_HASH, HISTORY_COL_AUTHOR, HISTORY_COL_DATE):
            self.resizeColumnToContents(column)
        author = min(header.sectionSize(HISTORY_COL_AUTHOR), self.MAX_AUTHOR_WIDTH)
        header.resizeSection(HISTORY_COL_AUTHOR, author)

        available = self.viewport().width()
        visible = [HISTORY_COL_HASH, HISTORY_COL_AUTHOR, HISTORY_COL_DATE]
        for column in optional:
            fixed = sum(header.sectionSize(index) for index in visible)
            if available - fixed >= self.MIN_SUMMARY_WIDTH:
                break
            self.setColumnHidden(column, True)
            visible.remove(column)
        fixed = sum(header.sectionSize(index) for index in visible)
        header.resizeSection(
            HISTORY_COL_SUMMARY, max(self.MIN_SUMMARY_WIDTH, available - fixed)
        )


class GitCommitHistory(QWidget):
    """History table of the Source Control panel: one row per commit with hash, summary, author and
    date, loaded page by page while scrolling.

    Attributes:
        tree: The commit table.
        popup_controller: Hover card controller shared with the history graph design.
    """

    _PAGE_SIZE = 50
    _MAX_COMMITS = 500

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        """Build the table and its hover card.

        Args:
            parent: Owning widget.
        """
        super().__init__(parent)
        self._repo = None
        self._branch = ""
        self._head_sha = None
        self._all_commits: list = []
        self._display_end = 0

        self.setObjectName("GitHistoryFrame")
        self._main_layout = QVBoxLayout(self)
        self._main_layout.setContentsMargins(0, 0, 0, 0)

        self.tree = _HistoryTable(self)
        self.tree.setObjectName("GitHistoryTable")
        self.tree.setColumnCount(HISTORY_COLUMN_COUNT)
        self.tree.setHeaderLabels(["Hash", "Message", "Author", "Date"])
        self.tree.setIndentation(0)
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setAllColumnsShowFocus(True)
        self.tree.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tree.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tree.setItemDelegateForColumn(
            HISTORY_COL_SUMMARY, _RefBadgeDelegate(self.tree)
        )

        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionsMovable(False)
        header.setMinimumSectionSize(40)
        header.setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        for column in range(HISTORY_COLUMN_COUNT):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Interactive)

        self._main_layout.addWidget(self.tree)
        self.tree.verticalScrollBar().valueChanged.connect(self._on_scroll)
        self.popup_controller = CommitPopupController(self.tree, self._info_for_index)

    def _info_for_index(self, index: QModelIndex) -> Optional[dict]:
        item = self.tree.topLevelItem(index.row()) if index.isValid() else None
        info = (
            item.data(HISTORY_COL_HASH, HISTORY_INFO_ROLE) if item is not None else None
        )
        return info if isinstance(info, dict) else None

    def set_repo(self, repo) -> None:
        """Load the history of *repo* synchronously.

        Args:
            repo: GitPython repository, or ``None`` to clear the table.
        """
        self._repo = repo
        self.refresh()

    def refresh(self) -> None:
        """Reload the history of the current repository."""
        if self._repo is None:
            self.set_history({"commits": []}, None)
            return
        try:
            data = git_control.get_commit_history(self._repo, self._MAX_COMMITS)
        except Exception:
            data = {"commits": [], "error": "Failed to load history"}
        self.set_history(data, self._repo)

    def set_history(self, data: dict, repo=None) -> None:
        """Show the commits of an already loaded history mapping.

        Args:
            data: Mapping produced by :func:`git_control.get_commit_history`.
            repo: Repository the history belongs to.
        """
        self._repo = repo
        self.popup_controller.hide_popup()
        self.popup_controller.set_repo_root(getattr(repo, "working_dir", "") or "")
        self.tree.clear()
        self._all_commits = list(data.get("commits") or [])[: self._MAX_COMMITS]
        self._head_sha = data.get("head_sha")
        self._branch = data.get("branch") or ""
        self._display_end = 0

        if not self._all_commits:
            message = (
                "Failed to load history" if data.get("error") else "No commits found"
            )
            item = QTreeWidgetItem(self.tree)
            item.setText(HISTORY_COL_SUMMARY, message)
            item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.tree.fit_columns()
            return

        self._append_page()

    def _append_page(self) -> None:
        end = min(self._display_end + self._PAGE_SIZE, len(self._all_commits))
        items = [
            self._create_item(commit)
            for commit in self._all_commits[self._display_end : end]
        ]
        self.tree.addTopLevelItems(items)
        self._display_end = end
        self.tree.fit_columns()

    def _create_item(self, commit) -> QTreeWidgetItem:
        info = build_commit_info(commit)
        item = QTreeWidgetItem()
        item.setText(HISTORY_COL_HASH, info["short"])
        item.setText(HISTORY_COL_SUMMARY, info["summary"] or "(no message)")
        item.setText(HISTORY_COL_AUTHOR, info["author"])
        if info["timestamp"]:
            date = QDateTime.fromSecsSinceEpoch(info["timestamp"]).toString(
                "yyyy-MM-dd"
            )
            item.setText(HISTORY_COL_DATE, date)
        item.setData(HISTORY_COL_HASH, Qt.ItemDataRole.UserRole, info["sha"])
        item.setData(HISTORY_COL_HASH, HISTORY_INFO_ROLE, info)
        item.setFont(
            HISTORY_COL_HASH,
            QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont),
        )
        if info["sha"] == self._head_sha:
            item.setData(HISTORY_COL_SUMMARY, HISTORY_REF_ROLE, self._branch or "HEAD")
            font = item.font(HISTORY_COL_HASH)
            font.setBold(True)
            item.setFont(HISTORY_COL_HASH, font)
        return item

    def _on_scroll(self, value: int) -> None:
        scroll_bar = self.tree.verticalScrollBar()
        if scroll_bar.maximum() - value < 40 and self._display_end < len(
            self._all_commits
        ):
            self._append_page()


class GitVersionControl(PanelShell):
    """
    Main source control panel displaying status, commit logs, and branches.
    """

    TITLE_TEXT = "Source Control"
    NO_REPOSITORY_TITLE = "No Repository Detected"
    NO_REPOSITORY_TEXT = (
        "Track and monitor workspace history by initializing a Git repository."
    )

    #: Delay between a published status snapshot and the panel reload.
    STATUS_RELOAD_DEBOUNCE_MS = 250

    def __init__(self, parent=None):
        self._repo = None
        self._root_path = ""
        self._all_checked = True
        self._status_worker: Optional[_ChangedFilesWorker] = None
        self._status_thread: Optional[threading.Thread] = None
        self._status_reload_running = False
        self._status_reload_pending = False
        # NOTE: every load (synchronous or worker) takes a number; a result older than the one already
        # shown is dropped, so a slow scan that started before a refresh cannot overwrite it.
        self._load_counter = itertools.count(1)
        self._shown_load = 0
        super().__init__(parent)
        self._setup_focus_tracking()
        self._setup_status_tracking()

    def _build_shell(self) -> None:
        self._main_layout = QVBoxLayout(self)
        self._main_layout.setContentsMargins(0, 0, 0, 0)

        self._frame = QFrame(self)
        self._frame_layout = QVBoxLayout(self._frame)
        self._main_layout.addWidget(self._frame)

        self._build_header_row()

        self._toolbar_row = QHBoxLayout()
        self._status_label = QLabel("Branch: --")
        self._toolbar_row.addWidget(self._status_label)
        self._toolbar_row.addStretch(1)

        self._explr_toolbox = ExplorerToolbar()
        self._toolbar_row.addLayout(self._explr_toolbox)
        self._frame_layout.addLayout(self._toolbar_row)

        self.view_stack = QStackedWidget(self)
        self._build_init_page()
        self._build_workspace_page()
        self._frame_layout.addWidget(self.view_stack)

    def _build_init_page(self) -> None:
        init_page = QWidget()
        layout = QVBoxLayout(init_page)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._init_title = QLabel(self.NO_REPOSITORY_TITLE)
        self._init_desc = QLabel(self.NO_REPOSITORY_TEXT)
        self._init_desc.setWordWrap(True)

        self._init_btn = QPushButton("Initialize Repository")
        self._init_btn.clicked.connect(self._action_git_init)

        layout.addWidget(self._init_title)
        layout.addWidget(self._init_desc)
        layout.addWidget(self._init_btn, 0, Qt.AlignmentFlag.AlignCenter)

        self.view_stack.addWidget(init_page)

    def _show_no_repository(self, blocked_reason: str = "") -> None:
        """Show the no-repository page, explaining a refused repository when *blocked_reason* is set.

        Args:
            blocked_reason: Why Git integration is off for the workspace repository, or ``""`` when the
                workspace simply has no repository.
        """
        self._repo = None
        if blocked_reason:
            self._status_label.setText("Branch: Git disabled")
            self._init_title.setText("Git Integration Disabled")
            self._init_desc.setText(
                f"Git features are off for this folder: {blocked_reason}."
            )
            self._init_btn.setVisible(False)
        else:
            self._status_label.setText("Branch: Uninitialized")
            self._init_title.setText(self.NO_REPOSITORY_TITLE)
            self._init_desc.setText(self.NO_REPOSITORY_TEXT)
            self._init_btn.setVisible(True)
        self.view_stack.setCurrentIndex(0)

    def _build_workspace_page(self) -> None:
        workspace_page = QWidget()
        layout = QVBoxLayout(workspace_page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        tab_nav_layout = QHBoxLayout()
        tab_nav_layout.setContentsMargins(0, 0, 0, 0)
        tab_nav_layout.setSpacing(4)

        self.btn_status = QPushButton("Status")
        self.btn_history = QPushButton("History")
        self.btn_branches = QPushButton("Branches")

        tab_nav_layout.addWidget(self.btn_status)
        tab_nav_layout.addWidget(self.btn_history)
        tab_nav_layout.addWidget(self.btn_branches)
        tab_nav_layout.addStretch()
        layout.addLayout(tab_nav_layout)

        self.workspace_stack = QStackedWidget(self)
        layout.addWidget(self.workspace_stack, 1)

        self.btn_status.clicked.connect(lambda: self.workspace_stack.setCurrentIndex(0))
        self.btn_history.clicked.connect(
            lambda: self.workspace_stack.setCurrentIndex(1)
        )
        self.btn_branches.clicked.connect(
            lambda: self.workspace_stack.setCurrentIndex(2)
        )

        self._build_status_tab()
        self._build_history_tab()
        self._build_branches_tab()

        self.view_stack.addWidget(workspace_page)

    def _build_status_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(6)

        toolbar_layout = QHBoxLayout()
        self.refresh_btn = QPushButton()
        self.refresh_btn.setIcon(QIcon("assets/menus/restart.png"))
        self.refresh_btn.setToolTip("Refresh Source Control")
        self.refresh_btn.setFixedWidth(30)
        self.refresh_btn.clicked.connect(self._refresh)
        self.check_all_btn = QPushButton("")
        self.check_all_btn.setIcon(QIcon("assets/menus/check.png"))
        self.check_all_btn.setToolTip("Check All Changes")
        self.check_all_btn.setFixedWidth(30)
        self.check_all_btn.clicked.connect(self._toggle_check_all)
        self.expand_btn = QPushButton("")
        self.expand_btn.setIcon(QIcon("assets/menus/expand.png"))
        self.expand_btn.setToolTip("Expand All Changes")
        self.expand_btn.setFixedWidth(30)
        self.expand_btn.clicked.connect(self._expand_all)
        self.collapse_btn = QPushButton("")
        self.collapse_btn.setIcon(QIcon("assets/menus/collapse.png"))
        self.collapse_btn.setToolTip("Collapse All Changes")
        self.collapse_btn.setFixedWidth(30)
        self.collapse_btn.clicked.connect(self._collapse_all)

        toolbar_layout.addWidget(self.refresh_btn)
        toolbar_layout.addWidget(self.check_all_btn)
        toolbar_layout.addWidget(self.expand_btn)
        toolbar_layout.addWidget(self.collapse_btn)
        toolbar_layout.addStretch()
        layout.addLayout(toolbar_layout)

        self.tree = GitChangesTree()
        self.tree.setObjectName("GitChangesTree")
        self.tree.setHeaderHidden(True)
        self.tree.setAnimated(True)
        self.tree.setIndentation(20)
        self.tree.setIconSize(QSize(16, 16))
        self._icon_provider = DreamStudioIconProvider()
        self.tree.itemDoubleClicked.connect(self._show_diff_editor)

        splitter = QSplitter(Qt.Orientation.Vertical, page)
        splitter.setObjectName("GitStatusSplitter")
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self.tree)
        splitter.addWidget(self._build_commit_box())
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        layout.addWidget(splitter, 1)

        self.workspace_stack.addWidget(page)

    def _build_commit_box(self) -> QFrame:
        """Build the commit message box and Commit button that belong to the Status tab.

        Returns:
            The frame holding the message input above the commit button.
        """
        commit_box = QFrame()
        commit_box.setObjectName("GitCommitBox")
        commit_layout = QVBoxLayout(commit_box)
        commit_layout.setContentsMargins(0, 4, 0, 0)
        commit_layout.setSpacing(6)

        self.commit_input = ExpandingTextEdit()
        self.commit_btn = QPushButton("Commit Changes")
        self.commit_btn.clicked.connect(self._do_commit)
        self.commit_btn.setStyleSheet("""
            QPushButton {
                background-color: #0078d4;
                color: white;
                border: none;
                padding: 7px 14px;
                border-radius: 4px;}
            QPushButton:hover {background-color: #106ebe;}
            QPushButton:pressed {background-color: #005a9e;}
        """)

        commit_layout.addWidget(self.commit_input, 1)
        commit_layout.addWidget(self.commit_btn, 0)
        commit_box.setMinimumWidth(200)
        return commit_box

    def _build_history_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(6)

        header_layout = QHBoxLayout()
        header_layout.setContentsMargins(8, 0, 2, 0)
        history_title = QLabel("Commit History Logs")
        history_title.setObjectName("GitHistoryTitle")
        self.menu_btn = QPushButton("...")
        self.menu_btn.setFixedWidth(30)
        self.menu_btn.clicked.connect(self._show_history_options_menu)

        header_layout.addWidget(history_title)
        header_layout.addStretch()
        header_layout.addWidget(self.menu_btn)
        layout.addLayout(header_layout)

        self.history_stack = QStackedWidget(self)
        layout.addWidget(self.history_stack)

        self.commit_history = GitCommitHistory(self)
        self.history_stack.addWidget(self.commit_history)

        self.graph_view = GitGraph(self)
        self.history_stack.addWidget(self.graph_view)

        self.workspace_stack.addWidget(page)

    def _build_branches_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        placeholder = QLabel("Branch workspace settings are coming soon.")
        placeholder.setStyleSheet("color: #888888;")
        layout.addWidget(placeholder)

        self.workspace_stack.addWidget(page)

    def _show_history_options_menu(self) -> None:
        menu = QMenu(self)
        action_table = QAction("History Table", self)
        action_graph = QAction("History Graph", self)

        action_table.triggered.connect(lambda: self.history_stack.setCurrentIndex(0))
        action_graph.triggered.connect(lambda: self.history_stack.setCurrentIndex(1))

        menu.addAction(action_table)
        menu.addAction(action_graph)
        menu.exec(self.menu_btn.mapToGlobal(self.menu_btn.rect().bottomLeft()))

    def set_workspace(self, root_path: str) -> None:
        self._root_path = os.path.abspath(root_path)
        self._refresh()
        get_status_service().set_root(root_path)

    def _setup_status_tracking(self) -> None:
        """Subscribe the panel to the status snapshots published by the broker."""
        self._status_timer = QTimer(self)
        self._status_timer.setSingleShot(True)
        self._status_timer.setInterval(self.STATUS_RELOAD_DEBOUNCE_MS)
        self._status_timer.timeout.connect(self._reload_changed_files)
        self._relay_token = next(_relay_tokens)
        relay = _relay()
        relay.payload_ready.connect(self._on_relay_payload)
        relay.reload_finished.connect(self._on_relay_finished)
        try:
            get_status_service().statuses_updated.connect(self._on_statuses_updated)
        except RuntimeError as exc:
            logger.debug("Source-control status tracking unavailable: %s", exc)

    def _on_statuses_updated(self, repo_root: str, snapshot: dict) -> None:
        """Schedule a reload after the broker published a status snapshot.

        Args:
            repo_root: Repository root the snapshot belongs to.
            snapshot: Mapping of changed paths to their status letters.
        """
        if not self._root_path:
            return
        if repo_root and self._repo is not None:
            current = getattr(self._repo, "working_dir", "") or ""
            if current and not self._same_repository(current, repo_root):
                return
        try:
            self._status_timer.start()
        except RuntimeError:
            pass

    @staticmethod
    def _same_repository(first: str, second: str) -> bool:
        """Return ``True`` when both paths point at the same repository.

        Args:
            first: First repository path.
            second: Second repository path.

        Returns:
            True when the normalized paths are equal.
        """
        try:
            left = os.path.normcase(os.path.abspath(first))
            right = os.path.normcase(os.path.abspath(second))
        except (OSError, ValueError):
            return False
        return left == right

    def _reload_changed_files(self) -> None:
        """Start a background reload of the repository's changed files."""
        root = self._root_path
        if not root:
            return
        if self._status_reload_running:
            self._status_reload_pending = True
            return

        relay = _relay()
        token = self._relay_token
        load_number = next(self._load_counter)
        worker = _ChangedFilesWorker(
            root,
            lambda payload: relay.payload_ready.emit(
                token, {**payload, "load": load_number}
            ),
            lambda: relay.reload_finished.emit(token),
        )
        self._status_worker = worker
        self._status_reload_running = True
        thread = threading.Thread(
            target=worker.load,
            name="DreamStudio-VcsPanel",
            daemon=True,
        )
        self._status_thread = thread
        thread.start()

    def _on_relay_payload(self, token: int, payload: dict) -> None:
        """Accept a worker payload addressed to this panel."""
        if token == self._relay_token:
            self._on_changed_files_loaded(payload)

    def _on_relay_finished(self, token: int) -> None:
        """Accept a worker completion addressed to this panel."""
        if token == self._relay_token:
            self._on_status_reload_finished()

    def _on_status_reload_finished(self) -> None:
        """Release the finished worker and honour a pending reload."""
        self._status_reload_running = False
        self._status_worker = None
        self._status_thread = None
        if self._status_reload_pending:
            self._status_reload_pending = False
            self._reload_changed_files()

    def _on_changed_files_loaded(self, payload: dict) -> None:
        """Publish a freshly loaded changed-file list into the tree.

        The slot always runs in the GUI thread because the payload is
        delivered through a queued signal.

        Args:
            payload: Mapping with ``files``, ``branch``, ``has_repo`` and
                ``error`` entries produced by :class:`_ChangedFilesWorker`.
        """
        load_number = int(payload.get("load") or 0)
        if load_number and load_number < self._shown_load:
            logger.debug(
                "Dropping stale changed-file scan %d (showing %d)",
                load_number,
                self._shown_load,
            )
            return
        self._shown_load = max(self._shown_load, load_number)
        try:
            if not payload.get("has_repo"):
                self._show_no_repository(payload.get("blocked") or "")
                self._render_changed_files([], "")
            else:
                if self._repo is None:
                    self._repo = git_control.return_repository(self._root_path)
                    self.view_stack.setCurrentIndex(1)
                branch = payload.get("branch") or ""
                if branch:
                    self._status_label.setText(f"Branch: {branch}")
                self._render_changed_files(
                    payload.get("files") or [], payload.get("error") or ""
                )
        except RuntimeError:
            return
        except Exception as exc:
            # PyQt6 aborts the process on an unhandled exception raised from
            # a slot, so the guard has to stay broad here.
            logger.debug("Source-control reload failed: %s", exc)
            return

    def _refresh(self) -> None:
        if not self._root_path:
            return

        repo_result = git_control.return_repository(self._root_path)
        if isinstance(repo_result, Exception) or repo_result is None:
            self._show_no_repository(
                git_control.blocked_reason_for_path(self._root_path) or ""
            )
        else:
            self._repo = repo_result
            self.view_stack.setCurrentIndex(1)
            self._load_changed_files()

            try:
                history_data = git_control.get_commit_history(
                    self._repo, GitCommitHistory._MAX_COMMITS
                )
                self.commit_history.set_history(history_data, self._repo)
                branch = history_data.get("branch", "main")
                processed_commits = compute_commit_graph(
                    history_data.get("commits", []), history_data.get("head_sha")
                )
                self.graph_view.set_repo_root(self._repo.working_dir or self._root_path)
                self.graph_view.set_commits(processed_commits, branch)
                self._status_label.setText(f"Branch: {branch}")
            except Exception:
                self._status_label.setText("Branch: Unknown")

        get_status_service().request_scan("source-control:refresh")

    def _action_git_init(self) -> None:
        if not self._root_path:
            return
        try:
            from git import Repo

            Repo.init(self._root_path)
            self._refresh()
            get_status_service().set_root(self._root_path)
        except Exception:
            pass

    def _load_changed_files(self):
        self._shown_load = next(self._load_counter)
        if self._repo is None:
            self._render_changed_files([], "")
            return

        try:
            files = git_control.get_changed_files(self._repo)
        except Exception:
            self._render_changed_files([], "Error reading git changes")
            return

        self._render_changed_files(files, "")

    def _render_changed_files(self, files: list, error: str = "") -> None:
        """Fill the changes tree with *files* or an *error* placeholder.

        Args:
            files: Changed-file records produced by the git helpers.
            error: Optional message shown instead of the file list.
        """
        states = self._capture_check_states()
        self.tree.clear()
        if self._repo is None:
            self.tree.setColumnCount(1)
            return

        if error:
            item = QTreeWidgetItem(self.tree)
            item.setText(0, error)
            return

        if not files:
            item = QTreeWidgetItem(self.tree)
            item.setText(0, "No changes detected")
            return

        self.tree.setColumnCount(3)
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(CHANGES_COL_NAME, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(
            CHANGES_COL_ADDED, QHeaderView.ResizeMode.ResizeToContents
        )
        header.setSectionResizeMode(
            CHANGES_COL_REMOVED, QHeaderView.ResizeMode.ResizeToContents
        )

        modified = [f for f in files if f["status"] in ("M", "S", "R")]
        deleted = [f for f in files if f["status"] == "D"]
        added = [f for f in files if f["status"] in ("U", "A")]

        if modified:
            self._create_parent_category("Changes", modified, states)
        if deleted:
            self._create_parent_category("Deleted", deleted, states)
        if added:
            self._create_parent_category("Added", added, states)

    def _capture_check_states(self) -> dict:
        """Return the check state of every listed file.

        Returns:
            Mapping of repository-relative path to its check state.
        """
        states: dict = {}
        for i in range(self.tree.topLevelItemCount()):
            parent = self.tree.topLevelItem(i)
            for j in range(parent.childCount()):
                child = parent.child(j)
                path = child.data(0, Qt.ItemDataRole.UserRole)
                if path:
                    states[path] = child.checkState(0)
        return states

    def _create_parent_category(
        self, title: str, files: list, states: dict | None = None
    ):
        parent = QTreeWidgetItem(self.tree)
        parent.setText(0, f"{title} ({len(files)})")
        parent.setFlags(parent.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
        parent.setExpanded(True)
        for f in files:
            self._add_file_child(parent, f, states or {})

    def _add_file_child(
        self, parent: QTreeWidgetItem, file_info: dict, states: dict | None = None
    ):
        item = QTreeWidgetItem(parent)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)

        path = file_info["path"]
        state = (states or {}).get(path)
        item.setCheckState(0, state if state is not None else Qt.CheckState.Checked)
        additions = file_info.get("additions", 0)
        deletions = file_info.get("deletions", 0)

        name = os.path.basename(path)
        dir_part = os.path.dirname(path)

        if dir_part:
            display_text = f"{name}  [{dir_part}]"
        else:
            display_text = name

        item.setText(CHANGES_COL_NAME, display_text)
        item.setIcon(CHANGES_COL_NAME, self._file_icon(path))

        right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        if additions > 0:
            item.setText(CHANGES_COL_ADDED, f"+{additions}")
            item.setTextAlignment(CHANGES_COL_ADDED, right)
        if deletions > 0:
            item.setText(CHANGES_COL_REMOVED, f"-{deletions}")
            item.setTextAlignment(CHANGES_COL_REMOVED, right)
        self.tree.color_item(item)

        item.setData(0, Qt.ItemDataRole.UserRole, path)

    def _file_icon(self, path: str) -> QIcon:
        """Return the explorer file-type icon for the repository-relative *path*.

        Args:
            path: Repository-relative file path; the file may no longer exist.

        Returns:
            The icon resolved by :class:`DreamStudioIconProvider`.
        """
        base = ""
        if self._repo is not None:
            base = getattr(self._repo, "working_dir", "") or ""
        full_path = os.path.join(base or self._root_path or ".", path)
        try:
            return self._icon_provider.icon(QFileInfo(full_path))
        except Exception:
            return QIcon()

    def _expand_all(self):
        self.tree.expandAll()

    def _collapse_all(self):
        self.tree.collapseAll()

    def _toggle_check_all(self):
        self._all_checked = not self._all_checked
        state = Qt.CheckState.Checked if self._all_checked else Qt.CheckState.Unchecked
        for i in range(self.tree.topLevelItemCount()):
            parent = self.tree.topLevelItem(i)
            for j in range(parent.childCount()):
                child = parent.child(j)
                child.setCheckState(0, state)

    def _do_commit(self):
        message = self.commit_input.toPlainText().strip()
        if not message:
            return

        checked_files = self._get_checked_files()
        if not checked_files or not self._repo:
            return

        success, msg = git_control.commit_staged(self._repo, message, checked_files)
        get_status_service().request_scan("source-control:commit")
        if success:
            self.commit_input.clear()
            self._refresh()

    def _get_checked_files(self) -> list[str]:
        files = []
        for i in range(self.tree.topLevelItemCount()):
            parent = self.tree.topLevelItem(i)
            for j in range(parent.childCount()):
                child = parent.child(j)
                if child.checkState(0) == Qt.CheckState.Checked:
                    path = child.data(0, Qt.ItemDataRole.UserRole)
                    if path:
                        files.append(path)
        return files

    def getChangedFilePath(self, item: Optional[QTreeWidgetItem]) -> Optional[str]:
        """Return the file path for a changed-files tree item."""
        if item is None:
            return None
        if item.parent() is None:
            return None
        path = item.data(0, Qt.ItemDataRole.UserRole)
        return path if isinstance(path, str) and path else None

    def _setup_focus_tracking(self) -> None:
        QApplication.instance().focusChanged.connect(self._on_app_focus_changed)

    def _on_app_focus_changed(self, old, new) -> None:
        focused = False
        if new is not None:
            w = new
            while w is not None:
                if w is self:
                    focused = True
                    break
                try:
                    w = w.parent()
                except (TypeError, RuntimeError):
                    break
        self._set_frame_focused(focused)

    def _set_frame_focused(self, focused: bool) -> None:
        self._frame.setProperty("focused", focused)
        self._frame.style().unpolish(self._frame)
        self._frame.style().polish(self._frame)

    def _get_tab_editor(self):
        """
        Return the central tab editor via the main window, or None.
        """
        try:
            top = self.window()
            hero = getattr(top, "hero_window", None)
            center = getattr(hero, "_text_editor_center", None)
            return getattr(center, "tabs", None)
        except Exception:
            return None

    def _show_diff_editor(self, item) -> None:
        """
        Show the diff editor for a double-clicked file row.
        """
        path = self.getChangedFilePath(item)
        if not path or self._repo is None:
            return

        try:
            diff = git_control.get_file_diff(self._repo, path)
        except Exception:
            return

        old = diff.get("old", "") or ""
        new = diff.get("new", "") or ""

        try:
            tab_editor = self._get_tab_editor()

        except Exception:
            return

        if tab_editor is None:
            return
        if not old and not new:
            return
        if not old:
            try:
                base = self._repo.working_dir or self._root_path or "."
                tab_editor.open_file_by_path(os.path.join(base, path))
            except Exception:
                return
            return
        try:
            from editor.utils.git_control import diff_view

            diff_view.build_diff_tab(tab_editor, path, old, new)
        except Exception:
            return
