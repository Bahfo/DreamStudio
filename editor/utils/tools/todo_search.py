"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

TODO Search panel: scans the workspace for TODO comments off the GUI thread and lists them
grouped by file, with a toolbar to filter by name or file type, refresh, and expand or collapse
every file.
"""

from editor import *
from editor.utils.resource_path import resource_path

from editor.base.chrome_style import CHROME_CLASSIC
from editor.utils.panel_shell import PanelShell
from editor.widgets.QSecondaryTextDelegate import ROLE_SECONDARY, SecondaryTextDelegate
from editor.widgets.QToolButton import ToolbarButton

logger = logging.getLogger(__name__)

ALL_FILE_TYPES = ""
NO_EXTENSION = "(none)"
_FILTER_DEBOUNCE_MS = 150
_CONTROL_HEIGHT = 26
_TOOL_BUTTON_SIZE = 24

_TODO_RE = re.compile(r"\btodo\b", re.IGNORECASE)
_COMMENT_RE = re.compile(r"(?:#|//|--|<!--|%|;|/\*)")

_SKIP_DIRS = frozenset(
    {
        "venv",
        ".venv",
        "env",
        ".env",
        "virtualenv",
        "__pycache__",
        ".git",
        ".svn",
        ".hg",
        "node_modules",
        "bower_components",
        ".idea",
        ".vscode",
        ".tox",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "dist",
        "build",
        ".egg-info",
        "eggs",
        ".eggs",
    }
)

# NOTE: scan threads are not parented to the panel and stay referenced here until they finish,
# so closing the panel (or the IDE) mid-scan never destroys a running QThread.
_LIVE_THREADS: set = set()

_ROLE_PATH = Qt.ItemDataRole.UserRole
_ROLE_LINE = Qt.ItemDataRole.UserRole + 1
_ROLE_KIND = Qt.ItemDataRole.UserRole + 2
_KIND_FILE = "file"
_KIND_TODO = "todo"


def file_type_of(path: str) -> str:
    """Return the lowercased extension of *path* (``".py"``), or ``NO_EXTENSION``.

    Args:
        path: File path.

    Returns:
        The file type key used by the type filter.
    """
    suffix = os.path.splitext(path)[1].lower()
    return suffix or NO_EXTENSION


def scan_file_for_todos(file_path: str) -> list:
    """Return the TODO comments of one file.

    A line counts when it contains the word ``TODO`` inside a comment or a Python docstring.

    Args:
        file_path: File to read (UTF-8; unreadable or binary files yield nothing).

    Returns:
        ``(line_number, text)`` pairs with 1-based line numbers.
    """
    found: list = []
    try:
        with open(file_path, "r", encoding="utf-8") as handle:
            lines = handle.readlines()
    except (OSError, UnicodeDecodeError):
        return found

    in_triple_double = False
    in_triple_single = False
    for line_num, line in enumerate(lines, start=1):
        stripped = line.strip()
        is_comment = bool(_COMMENT_RE.search(stripped))
        dq_count = 0 if is_comment else stripped.count('"""')
        sq_count = 0 if is_comment else stripped.count("'''")
        on_triple_line = dq_count > 0 or sq_count > 0
        in_docstring = in_triple_double or in_triple_single or on_triple_line
        if _TODO_RE.search(stripped) and (is_comment or in_docstring):
            found.append((line_num, stripped))
        if dq_count % 2 == 1:
            in_triple_double = not in_triple_double
        if sq_count % 2 == 1:
            in_triple_single = not in_triple_single
    return found


def search_for_todos(root_dir: str, should_stop=None) -> list:
    """Walk *root_dir* and return every TODO comment.

    Args:
        root_dir: Directory to scan; tool and dependency folders are skipped.
        should_stop: Optional callable; the scan ends early when it returns ``True``.

    Returns:
        ``(file_path, line_number, text)`` triples, in walk order.
    """
    results: list = []
    for root, dirs, files in os.walk(root_dir):
        if should_stop is not None and should_stop():
            break
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS)
        for file_name in sorted(files):
            file_path = os.path.join(root, file_name)
            for line_num, text in scan_file_for_todos(file_path):
                results.append((file_path, line_num, text))
    return results


class _TodoScanThread(QThread):
    """Runs one TODO scan off the GUI thread.

    Attributes:
        root_dir: Directory being scanned.
        generation: Scan number, so stale results can be ignored.
    """

    scanned = pyqtSignal(int, list)

    def __init__(self, root_dir: str, generation: int, parent=None) -> None:
        super().__init__(parent)
        self.root_dir = root_dir
        self.generation = generation

    def run(self) -> None:
        """Scan and emit the results."""
        try:
            results = search_for_todos(self.root_dir, self.isInterruptionRequested)
        except Exception as exc:
            logger.warning("TODO scan failed for %s: %s", self.root_dir, exc)
            results = []
        if not self.isInterruptionRequested():
            self.scanned.emit(self.generation, results)


def _release_thread(thread: _TodoScanThread) -> None:
    """Drop the reference to a finished scan thread."""
    _LIVE_THREADS.discard(thread)
    thread.deleteLater()


def wait_for_scans(timeout_ms: int = 5000) -> bool:
    """Wait for every running TODO scan to finish (used on shutdown and in tests).

    Args:
        timeout_ms: Maximum wait per thread.

    Returns:
        ``True`` when no scan is still running.
    """
    for thread in list(_LIVE_THREADS):
        try:
            thread.requestInterruption()
            thread.wait(timeout_ms)
        except RuntimeError:
            _LIVE_THREADS.discard(thread)
    return all(not thread.isRunning() for thread in list(_LIVE_THREADS))


_QUIT_HOOK = {"installed": False}


def _install_quit_hook() -> None:
    """Wait for running scans when the application quits (installed once)."""
    if _QUIT_HOOK["installed"]:
        return
    app = QApplication.instance()
    if app is not None:
        app.aboutToQuit.connect(wait_for_scans)
        _QUIT_HOOK["installed"] = True


class TODOTree(QTreeWidget):
    """
    TODO results tree with themed colours.

    Attributes:
        todoColor: Colour of the TODO text rows (``qproperty-todoColor`` in each theme).
        secondaryColor: Muted colour of folders, counts and line numbers
            (``qproperty-secondaryColor`` in each theme).
    """

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._todo = QColor("#A8C023")
        self._secondary = QColor("#808080")
        self.setItemDelegate(SecondaryTextDelegate(self))

    def get_todo_color(self) -> QColor:
        """Return the colour of TODO text rows."""
        return QColor(self._todo)

    def set_todo_color(self, color: QColor) -> None:
        """
        Set the colour of TODO text rows and recolour the shown rows.

        Args:
            color: Theme TODO colour.
        """
        self._todo = QColor(color)
        self.recolor()

    todoColor = pyqtProperty(QColor, fget=get_todo_color, fset=set_todo_color)

    def get_secondary_color(self) -> QColor:
        """Return the muted colour of folders, counts and line numbers."""
        return QColor(self._secondary)

    def set_secondary_color(self, color: QColor) -> None:
        """
        Set the muted colour and recolour the shown rows.

        Args:
            color: Theme muted text colour.
        """
        self._secondary = QColor(color)
        self.recolor()

    secondaryColor = pyqtProperty(QColor, fget=get_secondary_color, fset=set_secondary_color)

    def style_file_item(self, item: QTreeWidgetItem) -> None:
        """
        Colour a file row: muted TODO count.

        Args:
            item: A file header row.
        """
        item.setForeground(1, QBrush(self._secondary))

    def style_todo_item(self, item: QTreeWidgetItem) -> None:
        """
        Colour a TODO row: TODO colour for the text, muted line number.

        Args:
            item: A TODO row.
        """
        item.setForeground(0, QBrush(self._todo))
        item.setForeground(1, QBrush(self._secondary))

    def recolor(self) -> None:
        """Re-apply the themed colours to every row."""
        for row in range(self.topLevelItemCount()):
            header = self.topLevelItem(row)
            self.style_file_item(header)
            for index in range(header.childCount()):
                self.style_todo_item(header.child(index))
        self.viewport().update()


class TODOSearch(PanelShell):
    """Sidebar panel listing the workspace's TODO comments grouped by file.

    Attributes:
        path_input: Root directory to scan (must be inside the workspace).
        scan_btn: Starts a scan of ``path_input``.
        filter_input: Name filter (matches file names and TODO text).
        type_combo: File-type filter.
        refresh_btn: Rescans the last scanned directory.
        expand_btn: Expands every file.
        collapse_btn: Collapses every file.
        tree: Files with their TODOs as children.
        status_label: Result summary or empty-state text.
    """

    PANEL_OBJECT_NAME = "TODOSearch"
    FRAME_OBJECT_NAME = "TODOSearchFrame"
    TITLE_OBJECT_NAME = "TODOSearchTitle"
    TREE_OBJECT_NAME = "TODOSearchTree"
    TITLE_TEXT = "TODO Search"
    CLASSIC_CONTENT_SPACING = 6
    CLASSIC_ROW_INSET = 8

    def __init__(self, _parent=None):
        self._theme = None
        self._results: list = []
        self._scanned_root = ""
        self._generation = 0
        self._scanning = False
        self._scan_thread: Optional[_TodoScanThread] = None
        self._file_icons: dict[str, QIcon] = {}
        self._icon_provider = None
        super().__init__(_parent)

        title_font = QFont()
        title_font.setBold(True)
        self.title.setFont(title_font)

        main_window = self.window()
        self._base_dir = getattr(main_window, "currentDirectory", "") or ""
        self.path_input.setText(self._base_dir)
        self.setMinimumWidth(235)
        if self.chrome_style != CHROME_CLASSIC:
            self._header_row.setContentsMargins(8, 0, 8, 0)
        self._show_status("Press Search TODOs to scan the workspace.")
        _install_quit_hook()

    def _build_shell(self) -> None:
        self._main_layout = QVBoxLayout(self)
        self._main_layout.setContentsMargins(0, 0, 0, 0)
        self._main_layout.setSpacing(0)

        self._frame = QFrame(self)
        self._frame.setObjectName(self.FRAME_OBJECT_NAME)
        self._frame.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._frame_layout = QVBoxLayout(self._frame)
        self._frame_layout.setContentsMargins(0, 8, 0, 0)
        self._frame_layout.setSpacing(6)

        self._main_layout.addWidget(self._frame)

        self._build_header_row()
        self._build_body()

    def set_chrome_style(self, style: str) -> None:
        """
        Lay the panel out for *style*, keeping the title aligned with the inset input rows.

        Args:
            style: ``CHROME_MODERN`` or ``CHROME_CLASSIC``.
        """
        super().set_chrome_style(style)
        if self.chrome_style != CHROME_CLASSIC:
            self._header_row.setContentsMargins(8, 0, 8, 0)

    def _build_body(self) -> None:
        top_layout = QHBoxLayout()
        top_layout.setContentsMargins(8, 0, 8, 0)
        top_layout.setSpacing(6)

        self.path_input = QLineEdit()
        self.path_input.setObjectName("TODOSearchPath")
        self.path_input.setPlaceholderText("Root directory to scan")
        self.path_input.setFixedHeight(_CONTROL_HEIGHT)
        self.path_input.addAction(
            QIcon(resource_path("assets/menus/folder.png")),
            QLineEdit.ActionPosition.LeadingPosition,
        )
        self.path_input.returnPressed.connect(self.execute_search)
        top_layout.addWidget(self.path_input, 1)

        self.scan_btn = QPushButton("Search TODOs")
        self.scan_btn.setObjectName("TODOSearchScanButton")
        self.scan_btn.setFixedHeight(_CONTROL_HEIGHT)
        self.scan_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.scan_btn.setDefault(True)
        self.scan_btn.clicked.connect(self.execute_search)
        top_layout.addWidget(self.scan_btn)

        self._frame_layout.addLayout(top_layout)
        self._frame_layout.addLayout(self._build_toolbar())

        self.status_label = QLabel()
        self.status_label.setObjectName("TODOSearchStatus")
        self.status_label.setWordWrap(True)
        self._frame_layout.addWidget(self.status_label)

        self._results_frame = QFrame()
        self._results_frame.setObjectName("TODOSearchResults")
        self._results_frame.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        results_layout = QVBoxLayout(self._results_frame)
        results_layout.setContentsMargins(0, 0, 0, 0)
        results_layout.setSpacing(0)

        self.tree = TODOTree()
        self.tree.setObjectName(self.TREE_OBJECT_NAME)
        self.tree.setColumnCount(2)
        self.tree.setHeaderHidden(True)
        self.tree.setRootIsDecorated(True)
        self.tree.setAnimated(True)
        self.tree.setIndentation(16)
        self.tree.setUniformRowHeights(True)
        self.tree.setFrameShape(QFrame.Shape.NoFrame)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.itemActivated.connect(self._on_item_activated)
        self.tree.itemDoubleClicked.connect(self._on_item_activated)
        results_layout.addWidget(self.tree, 1)
        self._frame_layout.addWidget(self._results_frame, 1)

    def _build_toolbar(self) -> QHBoxLayout:
        """Build the filter row: name filter, file-type filter and tree actions."""
        row = QHBoxLayout()
        row.setContentsMargins(8, 0, 8, 0)
        row.setSpacing(4)

        self.filter_input = QLineEdit()
        self.filter_input.setObjectName("TODOSearchFilter")
        self.filter_input.setPlaceholderText("Filter by name…")
        self.filter_input.setToolTip("Show TODOs whose file name or text contains this text")
        self.filter_input.setClearButtonEnabled(True)
        self.filter_input.setFixedHeight(_CONTROL_HEIGHT)
        self.filter_input.addAction(
            QIcon(resource_path("assets/menus/find.png")),
            QLineEdit.ActionPosition.LeadingPosition,
        )
        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.setInterval(_FILTER_DEBOUNCE_MS)
        self._filter_timer.timeout.connect(self._render)
        self.filter_input.textChanged.connect(lambda _text: self._filter_timer.start())
        row.addWidget(self.filter_input, 1)

        self.type_combo = QComboBox()
        self.type_combo.setObjectName("TODOSearchTypeCombo")
        self.type_combo.setToolTip("Show TODOs of one file type only")
        self.type_combo.setFixedHeight(_CONTROL_HEIGHT)
        self.type_combo.addItem("All Types", ALL_FILE_TYPES)
        self.type_combo.currentIndexChanged.connect(lambda _index: self._render())
        row.addWidget(self.type_combo)

        self.refresh_btn = ToolbarButton(
            resource_path("assets/menus/restart.png"),
            "Refresh",
            callback=self.refresh,
        )
        self.expand_btn = ToolbarButton(
            resource_path("assets/menus/expand.png"),
            "Expand All",
            callback=self.expand_all,
        )
        self.collapse_btn = ToolbarButton(
            resource_path("assets/menus/collapse.png"),
            "Collapse All",
            callback=self.collapse_all,
        )
        for button in (self.refresh_btn, self.expand_btn, self.collapse_btn):
            button.setObjectName("TODOSearchToolButton")
            button.setFixedSize(QSize(_TOOL_BUTTON_SIZE, _TOOL_BUTTON_SIZE))
            row.addWidget(button)
        return row

    # ------------------------------------------------------------------
    # Workspace
    # ------------------------------------------------------------------

    def set_workspace(self, path: str) -> None:
        """Uniform WorkspaceAware alias."""
        self.set_base_dir(path)

    def set_base_dir(self, path: str) -> None:
        """Point the panel at a new workspace and clear the previous results.

        Args:
            path: Workspace root.
        """
        self._base_dir = os.path.normpath(path)
        self.path_input.setText(self._base_dir)
        self._cancel_scan()
        self._results = []
        self._scanned_root = ""
        self._render()
        self._show_status("Press Search TODOs to scan the workspace.")

    def _apply_error_border(self) -> None:
        self.path_input.setStyleSheet(f"""
            QLineEdit {{
                border: 1px solid #E81123;
                border-radius: 4px;
            }}
        """)

    def _validated_root(self) -> Optional[str]:
        """Return the entered directory when it exists inside the workspace."""
        root_dir = os.path.normpath(self.path_input.text().strip())
        base_dir = os.path.normpath(self._base_dir)
        if not os.path.isdir(root_dir):
            return None
        try:
            common = os.path.commonpath([base_dir, root_dir])
        except ValueError:
            return None
        return root_dir if common == base_dir else None

    # ------------------------------------------------------------------
    # Scanning
    # ------------------------------------------------------------------

    def execute_search(self) -> None:
        """Scan the directory in ``path_input`` (it must be inside the workspace)."""
        root_dir = self._validated_root()
        if root_dir is None:
            self._apply_error_border()
            return
        self.path_input.setStyleSheet("")
        self._start_scan(root_dir)

    def refresh(self) -> None:
        """Rescan the last scanned directory (or the entered one before the first scan)."""
        if self._scanned_root and os.path.isdir(self._scanned_root):
            self._start_scan(self._scanned_root)
            return
        self.execute_search()

    def is_scanning(self) -> bool:
        """Return ``True`` until the results of the latest scan are shown."""
        return self._scanning

    def _start_scan(self, root_dir: str) -> None:
        """Start a background scan of *root_dir*, superseding any running scan."""
        self._cancel_scan()
        self._generation += 1
        self._scanned_root = root_dir
        thread = _TodoScanThread(root_dir, self._generation)
        _LIVE_THREADS.add(thread)
        thread.scanned.connect(self._on_scanned)
        thread.finished.connect(lambda t=thread: _release_thread(t))
        self._scan_thread = thread
        self._set_scanning(True)
        thread.start()

    def _cancel_scan(self) -> None:
        """Stop the running scan; its results will be ignored."""
        thread = self._scan_thread
        if thread is not None:
            try:
                thread.requestInterruption()
            except RuntimeError:
                pass
        self._scan_thread = None
        self._generation += 1
        self._set_scanning(False)

    def _set_scanning(self, scanning: bool) -> None:
        """Track the scan state and disable the scan buttons meanwhile."""
        self._scanning = scanning
        self.scan_btn.setEnabled(not scanning)
        self.refresh_btn.setEnabled(not scanning)
        if scanning:
            self._show_status("Scanning for TODOs…")

    def _on_scanned(self, generation: int, results: list) -> None:
        """Show the results of the latest scan."""
        if generation != self._generation:
            return
        self._scan_thread = None
        self._set_scanning(False)
        self._results = list(results)
        self._sync_type_combo()
        self._render()

    def _search_for_todos(self, root_dir: str) -> list:
        """Return ``(file_path, line_number, text)`` for every TODO under *root_dir*."""
        return search_for_todos(root_dir)

    def closeEvent(self, event) -> None:
        """Stop the scan before the panel closes."""
        self._cancel_scan()
        super().closeEvent(event)

    # ------------------------------------------------------------------
    # Filtering and rendering
    # ------------------------------------------------------------------

    def file_type_filter(self) -> str:
        """Return the selected file type (``ALL_FILE_TYPES`` for none)."""
        return self.type_combo.currentData() or ALL_FILE_TYPES

    def set_file_type_filter(self, file_type: str) -> None:
        """Select *file_type* (e.g. ``".py"``) in the type filter.

        Args:
            file_type: A type listed in the filter, or ``ALL_FILE_TYPES``.
        """
        index = self.type_combo.findData(file_type or ALL_FILE_TYPES)
        self.type_combo.setCurrentIndex(index if index >= 0 else 0)

    def set_name_filter(self, text: str) -> None:
        """Set the name filter and re-render immediately.

        Args:
            text: Case-insensitive text matched against file names and TODO text.
        """
        self.filter_input.setText(text)
        self._filter_timer.stop()
        self._render()

    def visible_results(self) -> list:
        """Return the scan results that pass the name and file-type filters."""
        query = self.filter_input.text().strip().lower()
        file_type = self.file_type_filter()
        visible = []
        for file_path, line_num, text in self._results:
            if file_type and file_type_of(file_path) != file_type:
                continue
            if query and query not in os.path.basename(file_path).lower() and (
                query not in text.lower()
            ):
                continue
            visible.append((file_path, line_num, text))
        return visible

    def _sync_type_combo(self) -> None:
        """List the file types found by the last scan (with TODO counts) in the filter."""
        counts: dict[str, int] = {}
        for file_path, _line, _text in self._results:
            key = file_type_of(file_path)
            counts[key] = counts.get(key, 0) + 1
        current = self.file_type_filter()
        combo = self.type_combo
        combo.blockSignals(True)
        try:
            combo.clear()
            combo.addItem("All Types", ALL_FILE_TYPES)
            for key in sorted(counts, key=lambda k: (k == NO_EXTENSION, k)):
                combo.addItem(f"{key} ({counts[key]})", key)
            index = combo.findData(current)
            combo.setCurrentIndex(index if index >= 0 else 0)
        finally:
            combo.blockSignals(False)

    def _render(self) -> None:
        """Rebuild the tree from the results and the active filters."""
        collapsed = self._collapsed_paths()
        self.tree.clear()
        visible = self.visible_results()

        grouped: dict[str, list] = {}
        for file_path, line_num, text in visible:
            grouped.setdefault(file_path, []).append((line_num, text))

        for file_path in sorted(grouped, key=lambda p: (os.path.basename(p).lower(), p)):
            todos = sorted(grouped[file_path])
            header = self._file_item(file_path, len(todos))
            for line_num, text in todos:
                child = QTreeWidgetItem(header)
                child.setText(0, text)
                child.setToolTip(0, f"{text}\n{file_path}:{line_num}")
                child.setText(1, str(line_num))
                child.setTextAlignment(
                    1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                )
                child.setData(0, _ROLE_PATH, file_path)
                child.setData(0, _ROLE_LINE, line_num)
                child.setData(0, _ROLE_KIND, _KIND_TODO)
                self.tree.style_todo_item(child)
            self.tree.addTopLevelItem(header)
            header.setExpanded(file_path not in collapsed)

        self._update_status(visible, len(grouped))

    def _file_item(self, file_path: str, count: int) -> QTreeWidgetItem:
        """Build the collapsible header row of one file."""
        item = QTreeWidgetItem()
        item.setText(0, os.path.basename(file_path))
        item.setText(1, str(count))
        item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        item.setIcon(0, self._icon_for(file_path))
        relative = file_path
        if self._base_dir:
            try:
                relative = os.path.relpath(file_path, self._base_dir)
            except ValueError:
                relative = file_path
        item.setToolTip(0, relative)
        item.setToolTip(1, f"{count} TODO{'s' if count != 1 else ''}")
        folder = os.path.dirname(relative)
        item.setData(0, ROLE_SECONDARY, folder)
        item.setData(0, _ROLE_PATH, file_path)
        item.setData(0, _ROLE_KIND, _KIND_FILE)
        font = item.font(0)
        font.setBold(True)
        item.setFont(0, font)
        self.tree.style_file_item(item)
        return item

    def _icon_for(self, file_path: str) -> QIcon:
        """Return the explorer's file-type icon for *file_path* (cached per name/type)."""
        name = os.path.basename(file_path).lower()
        key = name if "." not in name else file_type_of(file_path)
        icon = self._file_icons.get(key)
        if icon is None:
            try:
                if self._icon_provider is None:
                    from editor.utils.explorer.icons import DreamStudioIconProvider

                    self._icon_provider = DreamStudioIconProvider()
                icon = self._icon_provider.icon(QFileInfo(file_path))
            except Exception:
                icon = QIcon()
            self._file_icons[key] = icon
        return icon

    def _collapsed_paths(self) -> set:
        """Return the paths of the collapsed file rows (kept collapsed across re-renders)."""
        collapsed = set()
        for index in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(index)
            if not item.isExpanded():
                collapsed.add(item.data(0, _ROLE_PATH))
        return collapsed

    def _update_status(self, visible: list, files: int) -> None:
        """Show the result summary or the right empty-state message."""
        if self.is_scanning():
            return
        if not self._scanned_root:
            self._show_status("Press Search TODOs to scan the workspace.")
        elif not self._results:
            self._show_status("No TODOs found.")
        elif not visible:
            self._show_status("No TODOs match the filter.")
        else:
            count = len(visible)
            self._show_status(
                f"{count} TODO{'s' if count != 1 else ''} in "
                f"{files} file{'s' if files != 1 else ''}"
            )

    def _show_status(self, text: str) -> None:
        """Set the status line text."""
        self.status_label.setText(text)

    def expand_all(self) -> None:
        """Expand every file row."""
        self.tree.expandAll()

    def collapse_all(self) -> None:
        """Collapse every file row."""
        self.tree.collapseAll()

    # ------------------------------------------------------------------
    # Navigation
    # ------------------------------------------------------------------

    def _on_item_activated(self, item: QTreeWidgetItem, _column: int = 0) -> None:
        """Open the TODO under *item* (file rows just toggle on double-click)."""
        if item is None or item.data(0, _ROLE_KIND) != _KIND_TODO:
            return
        self.open_todo(item.data(0, _ROLE_PATH), int(item.data(0, _ROLE_LINE)))

    def open_todo(self, file_path: str, line_num: int) -> None:
        """Open *file_path* in the editor at the 1-based *line_num*.

        Args:
            file_path: File containing the TODO.
            line_num: 1-based line number.
        """
        tabs = getattr(self.window(), "tab_editors", None)
        if tabs is not None and hasattr(tabs, "open_file_at_line"):
            tabs.open_file_at_line(file_path, max(0, line_num - 1))
