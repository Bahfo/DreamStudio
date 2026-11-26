from editor import *
from editor.utils.resource_path import resource_path

from editor.utils.properties.env import *
from editor.utils.panel_shell import PanelShell
from editor.Ironica.code_editor import CodeEditor
from editor.utils.properties.env import LanguageAnalyzer
from editor.utils.properties.theme import PropertiesTheme
from editor.widgets.QToolBox import ExplorerToolbar, ToolbarButton
from editor.utils.properties.properties_dialog import (
    FilePropertiesGrid,
    SolutionPropertiesGrid,
)
from editor.utils.properties.project_data_engine import ProjectDataEngine


class PropertiesExplorer(PanelShell):
    PANEL_OBJECT_NAME = "PropertiesExplorer"
    FRAME_OBJECT_NAME = "PropertiesFrame"
    TITLE_OBJECT_NAME = "PropertiesTitle"
    DIRECTORY_LABEL_OBJECT_NAME = "PropertiesObjectLabel"
    TITLE_TEXT = "Properties"

    def __init__(self, parent=None):
        self.current_project_dir = None
        self._theme = PropertiesTheme()
        super().__init__(parent)
        self.setMinimumWidth(235)

        self.data_engine = ProjectDataEngine()
        self._metadata_watcher = None
        self._tracked_tabs = None

        self._setup_focus_tracking()
        try:
            QTimer.singleShot(0, self._wire_editor_tracking)
        except Exception:
            pass

    def set_theme(self, bg: str, fg: str, sel: str) -> None:
        """Re-colour the Properties window for the active IDE theme.

        The panel is registered with the side-stack manager, which pushes the
        active theme tokens into every panel that exposes ``set_theme``. The
        properties grids used to hard-code dark colours, so they stayed dark
        (and unreadable) under the light theme.

        Args:
            bg: Theme background colour.
            fg: Theme foreground colour.
            sel: Theme selection colour.
        """
        self._theme = PropertiesTheme(bg, fg, sel)
        for grid in (
            getattr(self, "config_grid", None),
            getattr(self, "file_grid", None),
        ):
            if grid is None:
                continue
            setter = getattr(grid, "set_theme", None)
            if callable(setter):
                setter(bg, fg, sel)
        analyzer = self._language_analyzer()
        if analyzer is not None and hasattr(analyzer, "set_theme"):
            analyzer.set_theme(bg, fg, sel)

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
        self._frame.setProperty("focused", focused)
        self._frame.style().unpolish(self._frame)
        self._frame.style().polish(self._frame)

        if not focused and hasattr(self, "env_tree"):
            self.env_tree.clearSelection()
        if not focused and hasattr(self, "file_grid"):
            self.file_grid.clearSelection()

    def _build_shell(self) -> None:
        self._main_layout = QVBoxLayout(self)
        self._main_layout.setContentsMargins(0, 0, 0, 0)
        self._main_layout.setSpacing(0)

        self._frame = QFrame(self)
        self._frame.setObjectName(self.FRAME_OBJECT_NAME)
        self._frame.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._frame_layout = QVBoxLayout(self._frame)
        self._frame_layout.setContentsMargins(4, 4, 4, 4)
        self._frame_layout.setSpacing(4)
        self._main_layout.addWidget(self._frame)

        self._build_header_row()
        self._build_toolbar_row()
        self._build_body()

    def _header_right_widgets(self) -> list[QWidget]:
        return [
            ToolbarButton(
                resource_path("editor/utils/explorer/assets/icons/dropdown.png"),
                "View more options",
                (20, 20),
                (15, 15),
            ),
        ]

    def _build_toolbar_row(self) -> None:
        self._toolbar_row = QHBoxLayout()
        self._toolbar_row.setContentsMargins(2, 0, 2, 0)
        self._toolbar_row.setSpacing(4)
        self._toolbar_row.addStretch(1)

        self._explr_toolbox = ExplorerToolbar()
        self._toolbar_row.addLayout(self._explr_toolbox)
        self._frame_layout.addLayout(self._toolbar_row)

    def _build_body(self) -> None:
        self.tabs_container = QTabWidget(self)
        self.tabs_container.setObjectName("PropertiesTabWidget")
        self.tabs_container.setStyleSheet("QTabWidget::pane { border: 0px; }")

        self.solution_tab = QWidget()
        self.file_tab = QWidget()

        self.tabs_container.addTab(self.solution_tab, "Solution Properties")
        self.tabs_container.addTab(self.file_tab, "File Properties")
        self._frame_layout.addWidget(self.tabs_container)

        self._initialize_solution_tab()
        self._initialize_file_tab()

    def _initialize_solution_tab(self) -> None:
        tab_layout = QVBoxLayout(self.solution_tab)
        tab_layout.setContentsMargins(0, 4, 0, 0)
        tab_layout.setSpacing(0)

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setStyleSheet(
            "QSplitter::handle { background-color: #3E3E42; height: 2px; }"
        )

        top_container = QWidget()
        top_layout = QVBoxLayout(top_container)
        top_layout.setContentsMargins(4, 0, 4, 0)
        top_layout.setSpacing(4)
        top_layout.addSpacing(10)

        global_label = QLabel("Properties")
        top_layout.addWidget(global_label)

        self.env_tree = QTreeWidget()
        self.env_tree.setObjectName("PropertiesEnvTree")
        self.env_tree.setColumnCount(2)
        self.env_tree.setHeaderHidden(True)
        self.env_tree.setFrameShape(QFrame.Shape.NoFrame)
        self.env_tree.setAnimated(True)
        self.env_tree.setIndentation(12)
        self.env_tree.setRootIsDecorated(True)
        self.env_tree.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.env_tree.setMouseTracking(True)
        self.env_tree.setStyleSheet(
            "QTreeView { border: none; background: transparent; }"
        )

        hdr = self.env_tree.header()
        hdr.setStretchLastSection(True)
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.env_tree.setColumnWidth(0, 140)

        self.env_tree.installEventFilter(self)
        try:
            self.env_tree.viewport().installEventFilter(self)
        except Exception:
            pass
        self._languages_expanded = True
        self._populate_python_info()
        top_layout.addWidget(self.env_tree)

        splitter.addWidget(top_container)
        self.config_grid = SolutionPropertiesGrid(self)
        self.config_grid.itemChanged.connect(self._on_config_property_changed)
        self.config_grid.setMinimumHeight(320)
        splitter.addWidget(self.config_grid)

        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)
        splitter.setSizes([180, 420])
        tab_layout.addWidget(splitter)

    def _initialize_file_tab(self) -> None:
        layout = QVBoxLayout(self.file_tab)
        layout.setContentsMargins(4, 4, 4, 0)
        layout.setSpacing(4)

        file_label = QLabel("Active Object Metrics")
        layout.addWidget(file_label)

        self.file_grid = FilePropertiesGrid(self.file_tab)
        layout.addWidget(self.file_grid, 1)

    def set_workspace(self, path: str) -> None:
        """Uniform WorkspaceAware alias."""
        self.set_active_project_directory(path)

    def set_active_project_directory(self, project_dir: str) -> None:
        """
        Invoked by the main IDE layout infrastructure when switching workspaces.
        """
        self.current_project_dir = project_dir
        self.data_engine.set_project_dir(project_dir)

        if self.data_engine.is_valid_project() and hasattr(self, "config_grid"):
            self.config_grid.blockSignals(True)
            project_data = self.data_engine.extract_solution_properties()
            self.config_grid.load_grid_data(project_data)
            self.config_grid.blockSignals(False)

        self.refresh_languages(force=True)
        try:
            QTimer.singleShot(0, self._fit_languages_row)
        except Exception:
            pass
        self._watch_project_metadata(project_dir)

    def _watch_project_metadata(self, project_dir: str) -> None:
        """Watch the project root so accompanying docs refresh metadata live."""
        try:
            if self._metadata_watcher is not None:
                try:
                    self._metadata_watcher.directoryChanged.disconnect(
                        self._on_metadata_path_changed
                    )
                except (TypeError, RuntimeError):
                    pass
                try:
                    watched = self._metadata_watcher.directories()
                    if watched:
                        self._metadata_watcher.removePaths(watched)
                except Exception:
                    pass
            else:
                self._metadata_watcher = QFileSystemWatcher(self)
                self._metadata_watcher.directoryChanged.connect(
                    self._on_metadata_path_changed
                )
            if project_dir and os.path.isdir(project_dir):
                self._metadata_watcher.addPath(os.path.abspath(project_dir))
        except Exception:
            pass

    def _on_metadata_path_changed(self, _path: str = "") -> None:
        """Reload project metadata when root docs are added/removed."""
        if not self.data_engine.is_valid_project():
            return
        if not hasattr(self, "config_grid"):
            return
        try:
            self.config_grid.blockSignals(True)
            project_data = self.data_engine.extract_solution_properties()
            self.config_grid.load_grid_data(project_data)
        finally:
            try:
                self.config_grid.blockSignals(False)
            except Exception:
                pass

    def _wire_editor_tracking(self) -> None:
        """Track the active editor so the File tab follows tab switches."""
        try:
            top = self.window()
            hero = getattr(top, "hero_window", None)
            center = getattr(hero, "_text_editor_center", None)
            tabs = getattr(center, "tabs", None)
            if tabs is None or tabs is self._tracked_tabs:
                return
            try:
                tabs.currentChanged.disconnect(self._on_tabs_changed)
            except (TypeError, RuntimeError):
                pass
            tabs.currentChanged.connect(self._on_tabs_changed)
            self._tracked_tabs = tabs
            self._on_tabs_changed(tabs.currentIndex())
        except Exception:
            pass

    def showEvent(self, event) -> None:
        """Re-wire editor tracking when the panel becomes visible."""
        try:
            super().showEvent(event)
        except Exception:
            pass
        try:
            self._wire_editor_tracking()
        except Exception:
            pass
        try:
            self.refresh_languages()
        except Exception:
            pass

    def _on_tabs_changed(self, _index: int = -1) -> None:
        """Push the newly active editor into the File tab."""
        try:
            tabs = self._tracked_tabs
            if tabs is None:
                return
            widget = tabs.currentWidget()
            if widget is None:
                if hasattr(self, "file_grid"):
                    self.file_grid.set_active_editor(None)
                return
            try:
                from editor.Ironica.utils.minimap import ensure_inner
            except Exception:
                ensure_inner = None
            editor = None
            if ensure_inner is not None:
                try:
                    editor = ensure_inner(widget) or widget
                except Exception:
                    editor = widget
            else:
                editor = widget
            if hasattr(self, "file_grid"):
                self.file_grid.set_active_editor(editor)
        except Exception:
            pass

    def _on_config_property_changed(self, item: QTreeWidgetItem, column: int) -> None:
        """Listens directly to the grid inputs to save modified values straight to disk."""
        if column != 1 or not self.data_engine.is_valid_project():
            return
        if not hasattr(self, "config_grid"):
            return

        updated_payload = self.config_grid.save_grid_data()
        self.data_engine.commit_solution_properties(updated_payload)

        item.setToolTip(1, item.text(1) if item.text(1) else "--")

    def eventFilter(self, source, event) -> bool:
        if source is self.env_tree and event.type() == QEvent.Type.MouseButtonPress:
            click_pos = event.position().toPoint()
            if self.env_tree.itemAt(click_pos) is None:
                self.env_tree.clearSelection()
                return True
        viewport = None
        try:
            viewport = self.env_tree.viewport()
        except Exception:
            viewport = None
        if (source is self.env_tree or source is viewport) and event.type() == QEvent.Type.Resize:
            try:
                QTimer.singleShot(0, self._fit_languages_row)
            except Exception:
                pass
        return super().eventFilter(source, event)

    def analyze_languages(self) -> LanguageAnalyzer:
        """Build a LanguageAnalyzer for the active project directory."""
        target = self.current_project_dir or os.curdir
        try:
            target = os.path.abspath(target)
        except Exception:
            pass
        analysis_widget = LanguageAnalyzer()
        analysis_widget.set_theme(*self._theme.tokens)
        analysis_widget.analyze_directory(target)
        return analysis_widget

    def _find_languages_items(self) -> tuple | tuple[None, None]:
        """Locate the Languages parent and embedded analyzer widget."""
        if not hasattr(self, "env_tree"):
            return None, None
        for i in range(self.env_tree.topLevelItemCount()):
            item = self.env_tree.topLevelItem(i)
            if item.text(0) == "Languages" and item.childCount() > 0:
                child = item.child(0)
                try:
                    widget = self.env_tree.itemWidget(child, 0)
                except Exception:
                    widget = None
                return item, child
        return None, None

    def _language_analyzer(self) -> LanguageAnalyzer | None:
        """Return the embedded language analyzer widget, when it exists."""
        found = self._find_languages_items()
        if not found or found[1] is None:
            return None
        try:
            return self.env_tree.itemWidget(found[1], 0)
        except Exception:
            return None

    @staticmethod
    def _languages_fingerprint() -> tuple:
        """Return a hashable snapshot of registered language ids."""
        try:
            from editor.Ironica.language_engine import LanguageRegistry

            return tuple(LanguageRegistry.list_languages())
        except Exception:
            return ()

    def refresh_languages(self, force: bool = False) -> None:
        """Rebuild the Languages section when registrations changed."""
        fingerprint = self._languages_fingerprint()
        if not force and fingerprint == getattr(self, "_languages_seen", ()):
            return
        self._remove_languages_section()
        self._add_languages_section()
        self._languages_seen = fingerprint
        try:
            file_grid = getattr(self, "file_grid", None)
            if file_grid is not None and hasattr(file_grid, "refresh_choices"):
                file_grid.refresh_choices()
        except Exception:
            pass
        try:
            QTimer.singleShot(0, self._fit_languages_row)
        except Exception:
            pass

    def _remove_languages_section(self) -> None:
        """Remove the existing 'Languages' tree section if present."""
        if not hasattr(self, "env_tree"):
            return
        for i in range(self.env_tree.topLevelItemCount() - 1, -1, -1):
            item = self.env_tree.topLevelItem(i)
            if item.text(0) == "Languages":
                try:
                    self._languages_expanded = item.isExpanded()
                except Exception:
                    pass
                try:
                    if item.childCount() > 0:
                        old_widget = self.env_tree.itemWidget(item.child(0), 0)
                        if old_widget is not None:
                            self.env_tree.removeItemWidget(item.child(0), 0)
                            old_widget.deleteLater()
                except Exception:
                    pass
                self.env_tree.takeTopLevelItem(i)

    def _add_languages_section(self) -> None:
        """Add a fresh 'Languages' tree section with current analysis."""
        if not hasattr(self, "env_tree"):
            return
        parent = QTreeWidgetItem(self.env_tree)
        parent.setText(0, "Languages")
        parent.setFlags(parent.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
        parent.setExpanded(getattr(self, "_languages_expanded", True))
        widget = self.analyze_languages()
        child = QTreeWidgetItem(parent)
        child.setText(0, "")
        child.setFirstColumnSpanned(True)
        self.env_tree.setItemWidget(child, 0, widget)
        self._fit_languages_row()
        try:
            QTimer.singleShot(0, self._fit_languages_row)
        except Exception:
            pass

    def _fit_languages_row(self) -> None:
        """Resize the Languages row so the bar and all badges stay visible."""
        if not hasattr(self, "env_tree"):
            return
        found = self._find_languages_items()
        if not found or found[0] is None:
            return
        parent, child = found
        try:
            widget = self.env_tree.itemWidget(child, 0)
        except Exception:
            widget = None
        if widget is None:
            return
        try:
            available = self.env_tree.viewport().width() - 8
        except Exception:
            available = 200
        try:
            needed = widget.content_height_for_width(max(80, available))
        except Exception:
            needed = 65
        needed = max(65, min(int(needed), 400))
        try:
            child.setSizeHint(0, QSize(max(80, available), needed))
        except Exception:
            pass

    def _populate_python_info(self) -> None:
        sections = [
            ("Interpreter", get_interpreter_info()),
        ]

        for section_title, data in sections:
            parent = QTreeWidgetItem(self.env_tree)
            parent.setText(0, section_title)
            parent.setFlags(parent.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
            parent.setExpanded(False)

            if isinstance(data, dict):
                for key, value in data.items():
                    child = QTreeWidgetItem(parent)
                    child.setText(0, key)
                    if isinstance(value, list):
                        display = self._elide_path_list(value)
                        child.setText(1, display)
                        child.setToolTip(1, "\n".join(value) if value else "--")
                    else:
                        text = str(value) if value is not None else "--"
                        if any(
                            t in key.lower()
                            for t in (
                                "executable",
                                "prefix",
                                "stdlib",
                                "purelib",
                                "path",
                                "dir",
                            )
                        ):
                            child.setText(1, self._elide_string(text))
                            child.setToolTip(1, text)
                        else:
                            child.setText(1, text)
                            child.setToolTip(1, text)

        self._add_languages_section()

    def set_active_editor(self, editor: CodeEditor | None) -> None:
        """Public API method for the main IDE window to update the explorer's active file focus."""
        if hasattr(self, "file_grid"):
            self.file_grid.set_active_editor(editor)

    @staticmethod
    def _elide_path_list(paths: list[str]) -> str:
        return "\n".join(PropertiesExplorer._elide_string(p) for p in paths)

    @staticmethod
    def _elide_string(text: str, max_len: int = 60) -> str:
        if len(text) <= max_len:
            return text
        return f"{text[:30]}...{text[-20:]}"
