from editor import *
from editor.utils.resource_path import resource_path

from editor.api.editor_api import EditorAPI
from editor.utils.panel_shell import PanelShell
import editor.utils.git_control.git_control as git_control
from editor.utils.git_control.commit_text import ExpandingTextEdit
from editor.widgets.QToolBox import ExplorerToolbar, ToolbarButton
from editor.utils.git_control.status_service import get_status_service
from editor.utils.git_control.commit_history import GitGraph, compute_commit_graph

logger = logging.getLogger(__name__)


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
        }
        repo = git_control.return_repository(self.root_path)
        if repo is None:
            payload["error"] = "No repository"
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


class GitCommitHistory(QFrame):
    """
    Component for viewing Git log details formatted as a structured tree table.
    """

    _PAGE_SIZE = 25
    _MAX_COMMITS = 500
    _ITEM_HEIGHT = 28

    def __init__(self, parent=None):
        super().__init__(parent)
        self._repo = None
        self._branch = "main"
        self._head_sha = None
        self._all_commits = []
        self._display_start = 0
        self._display_end = 0
        self._loading = False

        self.setFrameShape(QFrame.Shape.StyledPanel)
        self._main_layout = QVBoxLayout(self)
        self._main_layout.setContentsMargins(0, 0, 0, 0)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setColumnCount(2)
        self.tree.setIndentation(4)
        self.tree.setRootIsDecorated(False)
        self.tree.setAnimated(True)
        self.tree.setTextElideMode(Qt.TextElideMode.ElideNone)

        hdr = self.tree.header()
        hdr.setStretchLastSection(False)
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        hdr.resizeSection(1, 100)

        self._main_layout.addWidget(self.tree)
        self.tree.verticalScrollBar().valueChanged.connect(self._on_scroll)

    def set_repo(self, repo):
        self._repo = repo
        self.refresh()

    def _load_history(self):
        self.tree.clear()
        self._all_commits = []
        self._display_start = 0
        self._display_end = 0

        if self._repo is None:
            return

        try:
            data = git_control.get_commit_history(self._repo, self._MAX_COMMITS)
        except Exception:
            item = QTreeWidgetItem(self.tree)
            item.setText(0, "Failed to load history")
            return

        commits = data.get("commits", [])
        self._head_sha = data.get("head_sha")
        self._branch = data.get("branch", "main")

        if not commits:
            item = QTreeWidgetItem(self.tree)
            item.setText(0, "No commits found")
            return

        self._all_commits = commits[: self._MAX_COMMITS]
        self._display_start = 0
        self._display_end = min(self._PAGE_SIZE, len(self._all_commits))

        for i in range(self._display_start, self._display_end):
            c = self._all_commits[i]
            item = self._create_item(c, i)
            self.tree.addTopLevelItem(item)

    def _create_item(self, c: object, idx: int) -> QTreeWidgetItem:
        item = QTreeWidgetItem()
        short_hash = c.hexsha[:7]
        msg = c.message.split("\n")[0] if c.message else "(no message)"
        is_head = c.hexsha == self._head_sha

        marker = "◉" if is_head else "○"
        display = f"{marker}  {short_hash}  {msg}"
        item.setText(0, display)
        item.setData(0, Qt.ItemDataRole.UserRole, c.hexsha)
        item.setToolTip(0, self._build_rich_tooltip(c))

        if is_head:
            item.setText(1, f"({self._branch})")
            item.setTextAlignment(
                1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )

        return item

    def _build_rich_tooltip(self, commit) -> str:
        author = commit.author.name if commit.author else "unknown"
        email = commit.author.email if commit.author else ""
        auth_date = QDateTime.fromSecsSinceEpoch(commit.authored_date).toString(
            "yyyy-MM-dd hh:mm:ss"
        )
        msg = commit.message.strip() if commit.message else "(no message)"
        sha = commit.hexsha

        if commit.parents:
            parents_str = ", ".join(p.hexsha[:7] for p in commit.parents)
        else:
            parents_str = "(none)"

        return (
            f"Commit: {sha}\n"
            f"Author: {author} <{email}>\n"
            f"Date: {auth_date}\n"
            f"Parents: {parents_str}\n\n"
            f"{msg}"
        )

    def _on_scroll(self, value):
        if self._loading:
            return
        self._loading = True

        sb = self.tree.verticalScrollBar()
        near_bottom = sb.maximum() - value < 40
        near_top = value - sb.minimum() < 40

        if near_bottom and self._display_end < len(self._all_commits):
            self._load_next_batch(sb)
        elif near_top and self._display_start > 0:
            self._load_prev_batch(sb)

        self._loading = False

    def _load_next_batch(self, sb):
        count = min(self._PAGE_SIZE, len(self._all_commits) - self._display_end)
        for i in range(self._display_end, self._display_end + count):
            self.tree.addTopLevelItem(self._create_item(self._all_commits[i], i))
        self._display_end += count

    def _load_prev_batch(self, sb):
        count = min(self._PAGE_SIZE, self._display_start)
        for i in range(self._display_start - 1, self._display_start - count - 1, -1):
            self.tree.insertTopLevelItem(0, self._create_item(self._all_commits[i], i))
        self._display_start -= count

        sb.blockSignals(True)
        new_val = max(sb.minimum(), sb.value() - count * self._ITEM_HEIGHT)
        sb.setValue(new_val)
        sb.blockSignals(False)

    def refresh(self):
        self._loading = True
        self._load_history()
        self._loading = False


class GitVersionControl(PanelShell):
    """
    Main source control panel displaying status, commit logs, and branches.
    """

    TITLE_TEXT = "Source Control"

    #: Delay between a published status snapshot and the panel reload.
    STATUS_RELOAD_DEBOUNCE_MS = 250

    #: Carries a worker payload from the worker thread into the GUI thread.
    _status_payload_ready = pyqtSignal(dict)

    #: Signals that the worker thread finished its reload.
    _status_reload_finished = pyqtSignal()

    def __init__(self, parent=None):
        self._repo = None
        self._root_path = ""
        self._all_checked = True
        self._status_worker: Optional[_ChangedFilesWorker] = None
        self._status_thread: Optional[threading.Thread] = None
        self._status_reload_running = False
        self._status_reload_pending = False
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

    def _header_right_widgets(self) -> list[QWidget]:
        return [
            ToolbarButton(
                resource_path("editor/utils/explorer/assets/icons/dropdown.png"),
                "Options",
                (20, 20),
                (15, 15),
            ),
        ]

    def _build_init_page(self) -> None:
        init_page = QWidget()
        layout = QVBoxLayout(init_page)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        title = QLabel("No Repository Detected")
        desc = QLabel(
            "Track and monitor workspace history by initializing a Git repository."
        )
        desc.setWordWrap(True)

        init_btn = QPushButton("Initialize Repository")
        init_btn.clicked.connect(self._action_git_init)

        layout.addWidget(title)
        layout.addWidget(desc)
        layout.addWidget(init_btn, 0, Qt.AlignmentFlag.AlignCenter)

        self.view_stack.addWidget(init_page)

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

        splitter = QSplitter(Qt.Orientation.Vertical)

        self.workspace_stack = QStackedWidget(self)
        splitter.addWidget(self.workspace_stack)

        commit_side_panel = QWidget()
        commit_side_layout = QVBoxLayout(commit_side_panel)
        commit_side_layout.setContentsMargins(0, 4, 0, 0)
        commit_side_layout.setSpacing(6)

        self.commit_input = ExpandingTextEdit()
        self.commit_btn = QPushButton("Commit Changes")
        self.commit_btn.clicked.connect(self._do_commit)

        self.commit_btn.setStyleSheet(
            """
            QPushButton {
                background-color: #0078d4;
                color: white;
                border: none;
                padding: 7px 14px;
                border-radius: 4px;}
            QPushButton:hover {background-color: #106ebe;}
            QPushButton:pressed {background-color: #005a9e;}
        """
        )

        commit_side_layout.addWidget(self.commit_input, 1)
        commit_side_layout.addWidget(self.commit_btn, 0)
        commit_side_panel.setMinimumWidth(200)

        splitter.addWidget(commit_side_panel)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        layout.addWidget(splitter, 1)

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
        self.check_all_btn.setIcon(QIcon("assets/menus/testing.png"))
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

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setAnimated(True)
        self.tree.setIndentation(20)
        layout.addWidget(self.tree, 1)
        self.tree.itemDoubleClicked.connect(self._show_diff_editor)

        self.workspace_stack.addWidget(page)

    def _build_history_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(6)

        header_layout = QHBoxLayout()
        history_title = QLabel("Commit History Logs")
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
        self._status_payload_ready.connect(self._on_changed_files_loaded)
        self._status_reload_finished.connect(self._on_status_reload_finished)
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

        worker = _ChangedFilesWorker(
            root,
            self._status_payload_ready.emit,
            self._status_reload_finished.emit,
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
        try:
            if not payload.get("has_repo"):
                self._repo = None
                self._status_label.setText("Branch: Uninitialized")
                self.view_stack.setCurrentIndex(0)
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
            self._repo = None
            self._status_label.setText("Branch: Uninitialized")
            self.view_stack.setCurrentIndex(0)
        else:
            self._repo = repo_result
            self.view_stack.setCurrentIndex(1)
            self._load_changed_files()
            self.commit_history.set_repo(self._repo)

            try:
                history_data = git_control.get_commit_history(self._repo)
                commits = history_data.get("commits", [])
                processed_commits = compute_commit_graph(commits)
                self.graph_view.set_commits(processed_commits)

                self._status_label.setText(
                    f"Branch: {history_data.get('branch', 'main')}"
                )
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

        self.tree.setColumnCount(2)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)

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

        item.setText(0, display_text)

        changes_text = ""
        if additions > 0:
            changes_text += f"+{additions}"
        if deletions > 0:
            if changes_text:
                changes_text += f" -{deletions}"
            else:
                changes_text += f"-{deletions}"

        if changes_text:
            item.setText(1, changes_text)
            item.setTextAlignment(
                1,
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            )

        item.setData(0, Qt.ItemDataRole.UserRole, path)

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
