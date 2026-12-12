"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

File Browser Hierarchy that appears above the code editor - showing
file path and file hierarchy relative to the project root.
"""

from editor import *
from editor.base.window_frame import bind_popup_to_anchor, window_can_show_popups
from editor.utils.explorer.icons import DreamStudioIconProvider
from editor.utils.explorer.proxy import DreamTreeView
from editor.utils.workspace import get_workspace_dir

#: Largest panel size in on-screen (logical) pixels.
PANEL_MAX_HEIGHT_PX = 600
PANEL_MAX_WIDTH_PX = 600
#: Below this much room under the breadcrumb, the panel opens above it when there is more room.
PANEL_MIN_ROOM_BELOW_PX = 200
PANEL_MIN_WIDTH_PX = 240
PANEL_MAX_SCREEN_WIDTH_RATIO = 0.6
PANEL_FRAME_PX = 2
PANEL_ICON_PX = 16
#: Gap kept between the panel and the edges of the screen's available area.
PANEL_SCREEN_MARGIN_PX = 8

logger = logging.getLogger(__name__)

_ICON_PROVIDER: Optional[DreamStudioIconProvider] = None


def breadcrumb_icon_provider() -> DreamStudioIconProvider:
    """
    Return the shared explorer icon provider used by the breadcrumb and its panels.

    Returns:
        The process-wide ``DreamStudioIconProvider`` instance.
    """
    global _ICON_PROVIDER
    if _ICON_PROVIDER is None:
        _ICON_PROVIDER = DreamStudioIconProvider()
    return _ICON_PROVIDER


class FolderPanelTree(DreamTreeView):
    """
    Tree view shown inside a ``FolderPanel``.

    Emits ``file_open_requested`` when a file is double clicked or confirmed with Enter; folders
    expand and collapse on a single click like the entries of a context menu.
    """

    file_open_requested = pyqtSignal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("FileBrowserTree")
        self.setHeaderHidden(True)
        self.setRootIsDecorated(True)
        self.setUniformRowHeights(True)
        self.setIndentation(12)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setMouseTracking(True)
        self.setIconSize(QSize(PANEL_ICON_PX, PANEL_ICON_PX))
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setExpandsOnDoubleClick(False)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # NOTE: past the width cap, names are shortened in the middle so the extension stays visible.
        self.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.clicked.connect(self._on_clicked)
        self.doubleClicked.connect(self._on_double_clicked)

    def file_path_at(self, index: QModelIndex) -> str:
        """
        Return the file system path of *index*.

        Args:
            index: A row of the panel's ``QFileSystemModel``.

        Returns:
            The absolute path, or an empty string for an invalid index.
        """
        model = self.model()
        if not index.isValid() or not isinstance(model, QFileSystemModel):
            return ""
        return model.filePath(index)

    def _is_dir(self, index: QModelIndex) -> bool:
        """Return whether *index* is a directory row."""
        model = self.model()
        return isinstance(model, QFileSystemModel) and model.isDir(index)

    def _on_clicked(self, index: QModelIndex) -> None:
        """Toggle a folder row on a single click."""
        if index.isValid() and self._is_dir(index):
            self.setExpanded(index, not self.isExpanded(index))

    def _on_double_clicked(self, index: QModelIndex) -> None:
        """Request a file row to be opened in the tab editor."""
        if not index.isValid() or self._is_dir(index):
            return
        path = self.file_path_at(index)
        if path:
            self.file_open_requested.emit(path)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """
        Open the current file with Enter; toggle the current folder.

        Args:
            event: The key press.
        """
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            index = self.currentIndex()
            if index.isValid():
                if self._is_dir(index):
                    self.setExpanded(index, not self.isExpanded(index))
                else:
                    self._on_double_clicked(index)
                event.accept()
                return
        super().keyPressEvent(event)


class FolderPanel(QFrame):
    """
    Popup panel listing one folder's contents under a breadcrumb segment.

    The panel is a ``Qt.Popup`` frame named ``FileBrowserPanel``; every theme styles it with the
    same colors as its ``QMenu`` context panels. Icons come from the explorer's
    ``DreamStudioIconProvider``. The panel grows and shrinks with the visible rows (expanding or
    collapsing folders, rows loaded asynchronously) up to ``PANEL_MAX_HEIGHT_PX`` pixels and the
    room left under (or above) the breadcrumb, after which the tree scrolls; it widens for long
    or deeply nested names up to ``PANEL_MAX_WIDTH_PX`` pixels, after which names are elided.

    Attributes:
        folder_path: Absolute path of the folder at the root of the panel.
        tree: The ``FolderPanelTree`` showing the folder.
        model: The ``QFileSystemModel`` backing the tree.
    """

    file_open_requested = pyqtSignal(str)

    def __init__(self, folder_path: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("FileBrowserPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setFrameShape(QFrame.Shape.NoFrame)

        self.folder_path = os.path.normpath(folder_path)
        self._anchor_pos: Optional[QPoint] = None
        self._anchor_top: Optional[int] = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(PANEL_FRAME_PX, PANEL_FRAME_PX, PANEL_FRAME_PX, PANEL_FRAME_PX)
        layout.setSpacing(0)

        self.tree = FolderPanelTree(self)
        self.model = QFileSystemModel(self.tree)
        self.model.setIconProvider(breadcrumb_icon_provider())
        self.model.setFilter(QDir.Filter.AllEntries | QDir.Filter.NoDotAndDotDot)
        self.model.setRootPath(self.folder_path)
        self.model.sort(0, Qt.SortOrder.AscendingOrder)

        self.tree.setModel(self.model)
        self.tree.setRootIndex(self.model.index(self.folder_path))
        for column in range(1, self.model.columnCount()):
            self.tree.hideColumn(column)
        layout.addWidget(self.tree)

        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.setInterval(0)
        self._resize_timer.timeout.connect(self.fit_to_contents)

        self.tree.expanded.connect(self._schedule_fit)
        self.tree.collapsed.connect(self._schedule_fit)
        self.model.rowsInserted.connect(self._schedule_fit)
        self.model.rowsRemoved.connect(self._schedule_fit)
        self.model.layoutChanged.connect(self._schedule_fit)
        self.model.modelReset.connect(self._schedule_fit)
        self.model.directoryLoaded.connect(self._schedule_fit)
        self.tree.file_open_requested.connect(self._on_file_open_requested)

        self.fit_to_contents()

    def _available_area(self) -> Optional[QRect]:
        """Return the available geometry of the panel's screen (``None`` without a screen)."""
        screen = None
        if self._anchor_pos is not None:
            screen = QGuiApplication.screenAt(self._anchor_pos)
        screen = screen or self.screen() or QGuiApplication.primaryScreen()
        return screen.availableGeometry() if screen is not None else None

    def _room(self) -> tuple[int, int]:
        """Return the free pixels ``(below, above)`` the breadcrumb on its screen."""
        area = self._available_area()
        if area is None or self._anchor_pos is None:
            height = area.height() if area is not None else PANEL_MAX_HEIGHT_PX
            return height - 2 * PANEL_SCREEN_MARGIN_PX, 0
        top = self._anchor_top if self._anchor_top is not None else self._anchor_pos.y()
        below = area.bottom() + 1 - self._anchor_pos.y() - PANEL_SCREEN_MARGIN_PX
        above = top - area.top() - PANEL_SCREEN_MARGIN_PX
        return max(0, below), max(0, above)

    def opens_above(self) -> bool:
        """
        Return whether the panel opens above the breadcrumb.

        Returns:
            ``True`` when the room below is short (``PANEL_MIN_ROOM_BELOW_PX``) and the room above
            is larger.
        """
        below, above = self._room()
        return below < min(PANEL_MIN_ROOM_BELOW_PX, PANEL_MAX_HEIGHT_PX) and above > below

    def max_height(self) -> int:
        """
        Return the tallest the panel may grow, in pixels.

        Returns:
            ``PANEL_MAX_HEIGHT_PX``, never more than the room on the side of the breadcrumb the
            panel opens on, so it never covers the breadcrumb or runs off the screen.
        """
        below, above = self._room()
        room = above if self.opens_above() else below
        return max(self._row_height() + 2 * PANEL_FRAME_PX, min(PANEL_MAX_HEIGHT_PX, room))

    def max_width(self) -> int:
        """
        Return the widest the panel may grow, in pixels.

        Returns:
            ``PANEL_MAX_WIDTH_PX``, never wider than ``PANEL_MAX_SCREEN_WIDTH_RATIO`` of the
            available screen width.
        """
        limit = PANEL_MAX_WIDTH_PX
        area = self._available_area()
        if area is not None:
            limit = min(limit, int(area.width() * PANEL_MAX_SCREEN_WIDTH_RATIO))
        return max(PANEL_MIN_WIDTH_PX, limit)

    def _visible_indexes(self, height_budget: int) -> list[QModelIndex]:
        """
        Collect the rows currently shown by the tree, stopping once *height_budget* is filled.

        Args:
            height_budget: Content height in pixels after which counting stops.

        Returns:
            The visible indexes, in display order.
        """
        limit = height_budget // max(self._row_height(), 1) + 1
        indexes: list[QModelIndex] = []
        # NOTE: walks the model by expansion state; QTreeView.indexBelow() reads a lazily rebuilt
        # row cache that still lists collapsed children until the next layout pass.
        stack = [(self.tree.rootIndex(), 0)]
        while stack and len(indexes) < limit:
            parent, row = stack.pop()
            if row >= self.model.rowCount(parent):
                continue
            index = self.model.index(row, 0, parent)
            indexes.append(index)
            stack.append((parent, row + 1))
            if self.tree.isExpanded(index):
                stack.append((index, 0))
        return indexes

    def _row_height(self) -> int:
        """Return the height of one tree row in pixels."""
        root = self.tree.rootIndex()
        if self.model.rowCount(root):
            hint = self.tree.sizeHintForRow(0)
            if hint > 0:
                return hint
        return max(self.tree.fontMetrics().height() + 4, PANEL_ICON_PX + 4)

    def _depth(self, index: QModelIndex) -> int:
        """Return how many levels *index* sits below the panel's root."""
        root = self.tree.rootIndex()
        depth = 0
        parent = index.parent()
        while parent.isValid() and parent != root:
            depth += 1
            parent = parent.parent()
        return depth

    def content_size(self) -> QSize:
        """
        Compute the size the panel needs to show its visible rows without scrolling.

        Returns:
            The preferred panel size, clamped to the minimum width, the maximum width
            (``PANEL_MAX_WIDTH_PX``) and the maximum height (:meth:`max_height`).
        """
        max_height = self.max_height()
        frame = 2 * PANEL_FRAME_PX
        indexes = self._visible_indexes(max_height)
        row_height = self._row_height()
        metrics = self.tree.fontMetrics()
        decoration = self.tree.indentation() + PANEL_ICON_PX + 24

        widest = 0
        for index in indexes:
            text = self.model.fileName(index)
            width = (self._depth(index) * self.tree.indentation()
                     + decoration + metrics.horizontalAdvance(text))
            widest = max(widest, width)

        rows = max(len(indexes), 1)
        height = min(rows * row_height + frame, max_height)

        width = max(PANEL_MIN_WIDTH_PX, widest + frame)
        if len(indexes) * row_height + frame > max_height:
            width += self.tree.verticalScrollBar().sizeHint().width()
        return QSize(min(width, self.max_width()), height)

    def resizeEvent(self, event: QResizeEvent) -> None:
        """
        Pull the panel back inside its limits when the platform resizes it past them.

        Args:
            event: The resize event.
        """
        super().resizeEvent(event)
        # NOTE: a compositor-driven resize (Wayland popup constraint handling) bypasses the fixed
        # size; re-fitting on the next pass restores the computed size instead of keeping it.
        size = event.size()
        if size.width() > self.max_width() or size.height() > self.max_height():
            self._schedule_fit()

    def _schedule_fit(self, *_args) -> None:
        """Coalesce model and expansion changes into one resize on the next event loop pass."""
        self._resize_timer.start()

    def fit_to_contents(self) -> None:
        """Resize the panel to its contents and keep it on screen under its anchor."""
        size = self.content_size()
        if size != self.size() or self.minimumSize() != size or self.maximumSize() != size:
            self.setFixedSize(size)
            if self.size() != size:
                self.resize(size)
        if self._anchor_pos is not None and self.isVisible():
            self.move(self._placement(self._anchor_pos, size))

    def _placement(self, anchor: QPoint, size: QSize) -> QPoint:
        """
        Return the top-left corner of a panel of *size* next to the breadcrumb.

        The panel opens under the breadcrumb, or above it when :meth:`opens_above`; it is kept
        inside the screen horizontally.

        Args:
            anchor: Global point under the breadcrumb segment.
            size: Panel size in pixels.

        Returns:
            The global position for the panel.
        """
        area = self._available_area()
        if area is None:
            return anchor
        x = min(anchor.x(), area.right() - size.width() + 1)
        if self.opens_above():
            top = self._anchor_top if self._anchor_top is not None else anchor.y()
            y = max(area.top(), top - size.height())
        else:
            y = anchor.y()
        return QPoint(max(area.left(), x), y)

    def show_at(self, anchor_widget: QWidget, anchor: QPoint) -> None:
        """
        Show the panel under the breadcrumb segment (or above it when the room below is short).

        Args:
            anchor_widget: The breadcrumb segment (its window becomes the transient parent).
            anchor: Global position of the segment's bottom-left corner.
        """
        if not window_can_show_popups(anchor_widget):
            self.close()
            return
        bind_popup_to_anchor(self, anchor_widget)
        self._anchor_pos = QPoint(anchor)
        self._anchor_top = anchor.y() - anchor_widget.height()
        size = self.content_size()
        self.setFixedSize(size)
        self.move(self._placement(anchor, size))
        self.show()
        self.tree.setFocus(Qt.FocusReason.PopupFocusReason)

    def _on_file_open_requested(self, path: str) -> None:
        """Forward an open request and dismiss the panel."""
        self.file_open_requested.emit(path)
        self.close()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """
        Close the panel with Escape.

        Args:
            event: The key press.
        """
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            event.accept()
            return
        super().keyPressEvent(event)


class FileBrowser(QWidget):
    """
    A breadcrumb-style file path widget showing the hierarchy of the current file
    relative to the project root. Each folder segment opens a ``FolderPanel`` listing that
    folder's contents; double clicking a file there opens it in the tab editor.
    """

    def __init__(self, parent=None, opened_file=""):
        super().__init__(parent)

        self.setContentsMargins(4, 2, 4, 2)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        self._layout.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )

        # path string expected here, don't put stupid strings
        self.opened_file = opened_file
        self._buttons: list[QPushButton] = []
        self._separators: list[QLabel] = []
        self._panel: Optional[FolderPanel] = None
        self._build_tree()

        self.setFixedHeight(22)

        self.setStyleSheet("""
            FileBrowser {
                background-color: transparent;
                border: none;
            }
            QPushButton {
                border: none;
                background-color: transparent;
                font-size: 12px;
                padding: 0px 4px;
                color: #CCCCCC;
            }
            QPushButton:hover {
                background-color: rgba(128, 128, 128, 0.2);
                border-radius: 2px;
            }
            QPushButton:pressed {
                background-color: rgba(128, 128, 128, 0.4);
            }
        """)

    def addButtonIndicator(
        self, text: str, full_path: str, relative_path: str, icon=None
    ) -> QPushButton:
        """
        Create a clickable breadcrumb segment button.

        Args:
            text: Label shown on the button.
            full_path: Absolute path used to root the folder panel.
            relative_path: Project-relative path used as the tooltip.
            icon: Optional ``QIcon`` (or icon path) rendered on the button.

        Returns:
            The configured breadcrumb button.
        """
        btn = QPushButton()
        btn.setText(text)
        btn.setToolTip(relative_path if relative_path else full_path)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setProperty("full_path", full_path)
        btn.setProperty("is_file", os.path.isfile(full_path))
        btn.setProperty("is_directory", os.path.isdir(full_path))

        if icon is not None:
            btn.setIcon(icon if isinstance(icon, QIcon) else QIcon(icon))
        if btn.property("is_directory"):
            btn.clicked.connect(lambda checked, b=btn: self._open_context_menu(b))
        return btn

    def _get_project_root(self) -> str:
        """Get the project root directory from the workspace."""
        return get_workspace_dir(self) or ""

    def _populate(self) -> list[tuple[str, str, str]]:
        """
        Populate the widget with hierarchy relative to project root.
        Returns list of (display_name, full_path, relative_path) tuples.
        """
        if not self.opened_file:
            return []

        path = Path(self.opened_file).resolve()
        project_root = self._get_project_root()
        root = Path(project_root).resolve() if project_root else None

        if root is not None and path.is_relative_to(root):
            parts = []
            current = root
            relative_parts = path.relative_to(root).parts
            for part in relative_parts:
                current = current / part
                rel_path = os.path.relpath(str(current), str(root))
                parts.append((part, str(current), rel_path))
            return parts

        return [(path.name, str(path), path.name)]

    def folder_panel(self) -> Optional[FolderPanel]:
        """
        Return the folder panel currently shown, if any.

        Returns:
            The open ``FolderPanel`` or ``None``.
        """
        panel = self._panel
        try:
            if panel is not None and panel.isVisible():
                return panel
        except RuntimeError:
            pass
        return None

    def _open_context_menu(self, btn: QPushButton) -> Optional[FolderPanel]:
        """
        Open the folder panel of a breadcrumb segment right under it.

        Args:
            btn: The breadcrumb segment that was clicked.

        Returns:
            The panel that was shown, or ``None`` when the segment is not an existing folder.
        """
        folder_path = btn.property("full_path") or ""
        if not folder_path:
            return None

        if os.path.isfile(folder_path):
            folder_path = os.path.dirname(folder_path)
        if not os.path.isdir(folder_path):
            return None

        current = self.folder_panel()
        if current is not None:
            current.close()

        panel = FolderPanel(folder_path, self)
        panel.file_open_requested.connect(self._open_in_tab_editor)
        panel.destroyed.connect(lambda _obj=None, p=panel: self._forget_panel(p))
        self._panel = panel
        panel.show_at(btn, btn.mapToGlobal(btn.rect().bottomLeft()))
        return panel

    def _forget_panel(self, panel: FolderPanel) -> None:
        """Drop the reference to a destroyed panel."""
        if self._panel is panel:
            self._panel = None

    def _tab_editor(self) -> Optional[QWidget]:
        """
        Return the tab editor hosting this breadcrumb.

        Returns:
            The nearest ancestor exposing ``open_file_by_path`` (the ``DreamTabbedEditor``),
            otherwise the main window's central tab editor, or ``None``.
        """
        widget = self.parentWidget()
        while widget is not None:
            if callable(getattr(widget, "open_file_by_path", None)):
                return widget
            widget = widget.parentWidget()
        try:
            hero = getattr(self.window(), "hero_window", None)
            center = getattr(hero, "_text_editor_center", None)
            tabs = getattr(center, "tabs", None)
        except RuntimeError:
            return None
        return tabs if callable(getattr(tabs, "open_file_by_path", None)) else None

    def _open_in_tab_editor(self, path: str) -> bool:
        """
        Open *path* in the tab editor.

        Args:
            path: Absolute path of the file to open.

        Returns:
            ``True`` when a tab editor accepted the request.
        """
        if not path or not os.path.isfile(path):
            return False
        tabs = self._tab_editor()
        if tabs is None:
            logger.warning("File browser: no tab editor to open %s", path)
            return False
        tabs.open_file_by_path(path)
        return True

    def _build_tree(self) -> None:
        """
        Build the breadcrumb hierarchy buttons relative to project root.
        """
        for btn in self._buttons:
            self._layout.removeWidget(btn)
            btn.deleteLater()
        self._buttons.clear()

        for sep in self._separators:
            self._layout.removeWidget(sep)
            sep.deleteLater()
        self._separators.clear()

        hierarchy = self._populate()
        provider = breadcrumb_icon_provider()

        for i, (name, full_path, relative_path) in enumerate(hierarchy):
            icon = provider.icon(QFileInfo(full_path))

            btn = self.addButtonIndicator(name, full_path, relative_path, icon)
            self._buttons.append(btn)
            self._layout.addWidget(btn)

            if i < len(hierarchy) - 1:
                sep = QLabel("›")
                sep.setStyleSheet("color: #888888; font-size: 14px; padding: 0px 2px;")
                self._separators.append(sep)
                self._layout.addWidget(sep)

    def set_file_path(self, file_path: str) -> None:
        """
        Update the displayed file path and rebuild the breadcrumb.

        Args:
            file_path: Absolute path of the file to display.
        """
        if file_path == self.opened_file:
            return
        self.opened_file = file_path
        self._build_tree()

    def clear(self) -> None:
        """Remove every breadcrumb segment (used for untitled files)."""
        self.opened_file = ""
        self._build_tree()
