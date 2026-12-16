"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.
Main workspace container for DreamStudio:
"""

from editor import *

from editor.base.statusBar import StatusBar
from editor.base.optionsBar import OptionsMenu
from editor.base.verticalBar import VerticalSidebar
from editor.base.titleBar import DreamStudioTitleBar
from editor.base.chrome_style import CHROME_ISLANDS
from editor.base.islands import IslandDecorator

from editor.api.vertical_menus_api import VerticalMenusAPI

from editor.utils.tools.todo_search import TODOSearch
from editor.utils.utils_tabmanager import UtilityTabManager
from editor.widgets.QDreamTabEditor import DreamStudioIDETabBar
from editor.utils.explorer.explorer import SolutionExplorer
from editor.utils.file_properties.tree_outline import TreeOutline
from editor.utils.properties.properties import PropertiesExplorer
from editor.utils.git_control.source_control import GitVersionControl
from editor.utils.server_explorer.server_explorer import ServerExplorer
from editor.utils.notifications.notifications_panel import NotificationsPanel
from editor.utils.etherAI.etherAI import EtherAI
from editor.utils.placeholders.placeholder_panels import PlaceholderPanel

from editor.Ironica.ui_build import EditorContainer, UtilsContainer
from editor.base.window_frame import LayoutMetrics, layout_metrics_for

logger = logging.getLogger(__name__)


class WorkspaceContainer(QWidget):
    """Main workspace container:"""

    ISLAND_MARGINS = (2, 2, 2, 6)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setWindowTitle("Workspace Container")
        self.resize(1024, 768)

        self._left_target_width = 380
        self._right_target_width = 380
        self._startup_done = False

        self._base_layout = QHBoxLayout(self)
        self._base_layout.setContentsMargins(0, 0, 0, 0)
        self._base_layout.setSpacing(0)

        self._main_vertical_splitter = QSplitter(Qt.Orientation.Vertical)
        self._top_horizontal_splitter = QSplitter(Qt.Orientation.Horizontal)
        self._main_vertical_splitter.setObjectName("WorkspaceSplitter")
        self._top_horizontal_splitter.setObjectName("WorkspaceSplitter")

        self._left_utils_manager = UtilityTabManager(self)
        self._right_utils_manager = UtilityTabManager(self)

        self._text_editor_center = EditorContainer(self)
        self._lower_widget = UtilsContainer(self)

        self._metrics: LayoutMetrics = layout_metrics_for(self._initial_screen_area())

        self._top_horizontal_splitter.addWidget(self._left_utils_manager)
        self._top_horizontal_splitter.addWidget(self._text_editor_center)
        self._top_horizontal_splitter.addWidget(self._right_utils_manager)

        # NOTE: Stretch and collapse settings only apply to widgets already in the splitter.
        # With the side panels at stretch 0, resizing/maximizing the window changes only the
        # editor width and the panels keep the width they were given.
        self._top_horizontal_splitter.setCollapsible(0, False)
        self._top_horizontal_splitter.setCollapsible(2, False)
        self._top_horizontal_splitter.setStretchFactor(0, 0)
        self._top_horizontal_splitter.setStretchFactor(1, 1)
        self._top_horizontal_splitter.setStretchFactor(2, 0)

        self._main_vertical_splitter.addWidget(self._top_horizontal_splitter)
        self._main_vertical_splitter.addWidget(self._lower_widget)
        self._main_vertical_splitter.setStretchFactor(0, 1)
        self._main_vertical_splitter.setStretchFactor(1, 0)
        self._base_layout.addWidget(self._main_vertical_splitter)

        self._left_utils_manager.setVisible(False)
        self._right_utils_manager.setVisible(False)
        self._lower_widget.setVisible(False)

        self._islands = IslandDecorator(self)
        for island in (
            self._left_utils_manager,
            self._text_editor_center,
            self._right_utils_manager,
            self._lower_widget,
        ):
            self._islands.add_island(island)

        self._top_horizontal_splitter.splitterMoved.connect(self._on_splitter_moved)

        self._populate_panels()

        self._vertical_menus_api = VerticalMenusAPI(self)
        # Default panel width follows the screen (380 px on 1920 px and wider screens).
        DEFAULT_PANEL_WIDTH = self._metrics.side_default
        for panel_id, widget, manager, side, idx, width in [
            (
                "solution_explorer",
                self._solution_explorer,
                self._left_utils_manager,
                "left",
                0,
                DEFAULT_PANEL_WIDTH,
            ),
            (
                "source_control",
                self._source_control,
                self._left_utils_manager,
                "left",
                0,
                DEFAULT_PANEL_WIDTH,
            ),
            (
                "file_outline",
                self._file_outline,
                self._left_utils_manager,
                "left",
                0,
                DEFAULT_PANEL_WIDTH,
            ),
            (
                "run_debug",
                self._run_debug,
                self._left_utils_manager,
                "left",
                0,
                DEFAULT_PANEL_WIDTH,
            ),
            (
                "extensions",
                self._extensions,
                self._left_utils_manager,
                "left",
                0,
                DEFAULT_PANEL_WIDTH,
            ),
            (
                "properties",
                self._properties_explorer,
                self._right_utils_manager,
                "right",
                2,
                DEFAULT_PANEL_WIDTH,
            ),
            (
                "todo_search",
                self._todo_search,
                self._right_utils_manager,
                "right",
                2,
                DEFAULT_PANEL_WIDTH,
            ),
            (
                "server_explorer",
                self._server_explorer,
                self._right_utils_manager,
                "right",
                2,
                DEFAULT_PANEL_WIDTH,
            ),
            (
                "notifications",
                self._notifications_panel,
                self._right_utils_manager,
                "right",
                2,
                DEFAULT_PANEL_WIDTH,
            ),
            ("ether_ai", self._ether_ai, self._right_utils_manager, "right", 2, DEFAULT_PANEL_WIDTH),
            (
                "databases",
                self._databases,
                self._right_utils_manager,
                "right",
                2,
                DEFAULT_PANEL_WIDTH,
            ),
            (
                "devices",
                self._devices,
                self._right_utils_manager,
                "right",
                2,
                DEFAULT_PANEL_WIDTH,
            ),
            (
                "unit_tests",
                self._unit_tests,
                self._right_utils_manager,
                "right",
                2,
                DEFAULT_PANEL_WIDTH,
            ),
        ]:
            self._vertical_menus_api.register_panel(
                panel_id,
                widget,
                manager,
                side,
                splitter=self._top_horizontal_splitter,
                splitter_index=idx,
                default_width=width,
            )
            # Pass registration info to panel for float/dock support
            if hasattr(widget, "set_registration_info"):
                widget.set_registration_info(
                    panel_id,
                    manager,
                    side,
                    self._top_horizontal_splitter,
                    idx,
                    width,
                    self._vertical_menus_api,
                )

        for mgr in (self._left_utils_manager, self._right_utils_manager):
            mgr.panel_close_requested.connect(
                lambda pid, api=self._vertical_menus_api: api.deactivate_panel(pid)
            )

        try:
            self._solution_explorer.item_deleted.connect(
                self._text_editor_center.tabs.close_tabs_for_path
            )
        except (AttributeError, TypeError) as exc:
            logger.debug("Explorer deletions are not wired to the tabs: %s", exc)

        try:
            problems = self._lower_widget.problems_window
            problems.track_tabs(self._text_editor_center.tabs)
            problems.problemActivated.connect(self._goto_problem)
        except Exception:
            pass

        # Panels will be activated in _apply_initial_layout after the splitter
        # has its proper geometry, to avoid the "tight and condensed" startup issue.
        self._panels_activated = False

        self.apply_screen_metrics(self._initial_screen_area())

    @staticmethod
    def _initial_screen_area() -> QRect:
        """Return the available area of the primary screen (used before the window is shown).

        Returns:
            The available geometry, or a 1366x768 fallback without a screen.
        """
        screen = QGuiApplication.primaryScreen()
        return screen.availableGeometry() if screen is not None else QRect(0, 0, 1366, 768)

    @property
    def layout_metrics(self) -> LayoutMetrics:
        """Return the screen-derived sizes currently applied.

        Returns:
            The active layout metrics.
        """
        return self._metrics

    def apply_screen_metrics(self, available: QRect) -> None:
        """Size the side panels, editor and bottom dock proportionally to *available*.

        Minimums are lowered on small or scaled screens so neither the side panels nor an open
        bottom dock can push the IDE past the screen edge.

        Args:
            available: The screen's available geometry in logical pixels.
        """
        metrics = layout_metrics_for(available)
        self._metrics = metrics

        self._left_utils_manager.setMinimumWidth(metrics.side_min)
        self._right_utils_manager.setMinimumWidth(metrics.side_min)
        self._text_editor_center.setMinimumWidth(metrics.center_min)
        self._top_horizontal_splitter.setMinimumHeight(metrics.top_min)
        self._lower_widget.setMinimumHeight(metrics.dock_min)
        # The dock may not require more width than the panel/editor row above it (the Problems
        # table alone asks for ~690 px, which overflows small screens).
        self._lower_widget.setMinimumWidth(2 * metrics.side_min + metrics.center_min)

        api = getattr(self, "_vertical_menus_api", None)
        if api is not None:
            for panel_id in api.panel_ids():
                api.set_default_width(panel_id, metrics.side_default)
                widget = api._widgets.get(panel_id)
                if widget is None:
                    continue
                if hasattr(widget, "set_default_width"):
                    widget.set_default_width(metrics.side_default)
                # A panel may never demand more than the screen's panel width; its own
                # designed minimum is remembered so wide screens keep it.
                design_min = getattr(widget, "_design_min_width", None)
                if design_min is None:
                    design_min = widget.minimumWidth()
                    widget._design_min_width = design_min
                widget.setMinimumWidth(min(design_min, metrics.side_default))

        if not self._startup_done:
            self._left_target_width = metrics.side_default
            self._right_target_width = metrics.side_default
        else:
            self._clamp_side_panels()

    def _side_width_for(self, total: int, sides: int) -> int:
        """Return a side-panel width that leaves the editor at least its minimum width.

        Args:
            total: Width of the side-panel splitter.
            sides: Number of visible side stacks (0-2).

        Returns:
            The width each visible side panel should get.
        """
        metrics = self._metrics
        if sides <= 0:
            return metrics.side_default
        room = (total - metrics.center_min) // sides
        return max(metrics.side_min, min(metrics.side_default, room))

    def _clamp_side_panels(self) -> None:
        """Shrink open side panels that would leave the editor below its minimum width."""
        splitter = self._top_horizontal_splitter
        sizes = splitter.sizes()
        if len(sizes) != 3:
            return
        total = sum(sizes)
        if total <= 0 or sizes[1] >= self._metrics.center_min:
            return
        visible = [i for i in (0, 2) if sizes[i] > 0]
        width = self._side_width_for(total, len(visible))
        for i in visible:
            sizes[i] = min(sizes[i], width)
        sizes[1] = total - sum(sizes[i] for i in visible)
        splitter.setSizes(sizes)

    def lower_dock_sizes(self) -> list[int]:
        """Return ``[top, dock]`` sizes for opening the bottom dock on this screen.

        Returns:
            Splitter sizes giving the dock its proportional share while keeping both areas usable.
        """
        splitter = self._main_vertical_splitter
        total = sum(splitter.sizes()) or splitter.height()
        metrics = self._metrics
        upper_bound = max(metrics.dock_min, total - metrics.top_min)
        dock = max(metrics.dock_min, min(int(round(total * metrics.dock_ratio)), upper_bound))
        return [max(0, total - dock), dock]

    def _goto_problem(self, problem) -> None:
        """Jump to a diagnostic's file position (go-to-definition)."""
        try:
            path = getattr(problem, "file_path", "") or ""
            if not path or not os.path.isfile(path):
                return
            tabs = self._text_editor_center.tabs
            line = max(0, int(getattr(problem, "line", 1) or 1) - 1)
            column = max(0, int(getattr(problem, "column", 1) or 1) - 1)
            tabs.open_file_at_line(path, line)
            editor = tabs.get_editor_for_path(path)
            if editor is None:
                return
            try:
                editor.setCursorPosition(line, column)
            except Exception:
                pass
            try:
                editor.ensureLineVisible(line)
            except Exception:
                pass
            self._show_problem_message(editor, problem)
        except Exception:
            pass

    def _show_problem_message(self, editor, problem) -> None:
        """Pop the diagnostic's message under its token inside *editor*."""
        try:
            show = getattr(editor, "show_error_message", None)
            if show is None:
                return
            range_0based = getattr(problem, "range_0based", None)
            if range_0based:
                start_line, start_col, end_line, end_col = range_0based
            else:
                start_line = max(0, int(getattr(problem, "line", 1) or 1) - 1)
                start_col = max(0, int(getattr(problem, "column", 1) or 1) - 1)
                end_line = start_line
                end_col = start_col + 1

            severity = getattr(problem, "severity", None)
            severity = getattr(severity, "value", severity) or "error"
            code = getattr(problem, "code", None)
            source = getattr(problem, "source", "")
            message = getattr(problem, "message", "") or ""

            show(
                start_line,
                start_col,
                end_line,
                end_col,
                message,
                severity=str(severity),
                code=str(code or ""),
                source=str(source or ""),
            )
        except Exception:
            pass

    def _on_splitter_moved(self, pos: int, index: int) -> None:
        """Cache widths ONLY when the user manually intervenes."""
        sizes = self._top_horizontal_splitter.sizes()
        if self._left_utils_manager.isVisible():
            self._left_target_width = sizes[0]
        if self._right_utils_manager.isVisible():
            self._right_target_width = sizes[2]

    def changeEvent(self, event) -> None:
        """Intercept the OS-level minimize/restore cycle directly."""
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            if not self.window().isMinimized() and (
                event.oldState() & Qt.WindowState.WindowMinimized
            ):
                QTimer.singleShot(50, self._restore_user_sizes)

    def _restore_user_sizes(self) -> None:
        """Re-apply user widths to overwrite the minimize crush."""
        total_w = self._top_horizontal_splitter.width()
        if total_w <= 0:
            QTimer.singleShot(50, self._restore_user_sizes)
            return

        left_w = self._left_target_width if self._left_utils_manager.isVisible() else 0
        right_w = (
            self._right_target_width if self._right_utils_manager.isVisible() else 0
        )
        min_center = self._text_editor_center.minimumWidth() or self._metrics.center_min
        center_w = max(min_center, total_w - left_w - right_w)
        if left_w + center_w + right_w > total_w:
            excess = left_w + center_w + right_w - total_w
            if left_w > 0:
                shrink = min(left_w - 50, excess)
                left_w -= max(0, shrink)
                excess -= max(0, shrink)
            if right_w > 0 and excess > 0:
                shrink = min(right_w - 50, excess)
                right_w -= max(0, shrink)
                excess -= max(0, shrink)
            center_w = max(min_center, total_w - left_w - right_w)

        self._top_horizontal_splitter.setSizes([left_w, center_w, right_w])

    def showEvent(self, event) -> None:
        super().showEvent(event)

        if not self._startup_done:
            self._startup_done = True
            QTimer.singleShot(0, self._apply_initial_layout)

    def _apply_initial_layout(self) -> None:
        w = self._top_horizontal_splitter.width()
        if w <= 0:
            QTimer.singleShot(50, self._apply_initial_layout)
            return
        # Activate the default panels first: a stack becoming visible takes its natural size,
        # so the final, screen-derived widths must be applied afterwards.
        if not self._panels_activated:
            self._panels_activated = True
            self._vertical_menus_api.activate_panel("solution_explorer")
            self._vertical_menus_api.activate_panel("properties")

        # Panel width follows the screen: 380 px on wide screens, narrower on small/scaled
        # ones, and never so wide that the editor drops below its minimum width.
        panel_width = self._side_width_for(w, 2)
        for panel_id in self._vertical_menus_api.panel_ids():
            self._vertical_menus_api.set_default_width(panel_id, panel_width)
        center = max(self._metrics.center_min, w - 2 * panel_width)
        self._top_horizontal_splitter.setSizes([panel_width, center, panel_width])

        self._left_target_width = panel_width
        self._right_target_width = panel_width

    def _populate_panels(self) -> None:
        self._solution_explorer = SolutionExplorer()
        self._source_control = GitVersionControl()
        self._file_outline = TreeOutline()
        self._properties_explorer = PropertiesExplorer()
        self._todo_search = TODOSearch()
        self._server_explorer = ServerExplorer()
        self._notifications_panel = NotificationsPanel()
        self._ether_ai = EtherAI()
        self._run_debug = PlaceholderPanel("Run and Debug")
        self._extensions = PlaceholderPanel("Plugins and Extensions")
        self._databases = PlaceholderPanel("Databases")
        self._devices = PlaceholderPanel("Devices and Virtual Machines")
        self._unit_tests = PlaceholderPanel("Unit Testing")

    def set_chrome_style(self, style: str) -> None:
        """Propagate the chrome style to the side stacks, their panels and every tab bar.

        Args:
            style: ``CHROME_MODERN``, ``CHROME_CLASSIC`` or ``CHROME_ISLANDS``.
        """
        islands = style == CHROME_ISLANDS
        self._islands.set_enabled(islands)
        self._base_layout.setContentsMargins(*(self.ISLAND_MARGINS if islands else (0, 0, 0, 0)))
        self._left_utils_manager.set_chrome_style(style)
        self._right_utils_manager.set_chrome_style(style)
        for panel in self._vertical_menus_api._widgets.values():
            if hasattr(panel, "set_chrome_style"):
                panel.set_chrome_style(style)
        for tab_bar in self.findChildren(DreamStudioIDETabBar):
            tab_bar.set_chrome_style(style)

    def set_theme(self, bg: str, fg: str, sel: str) -> None:
        self._left_utils_manager.set_theme(bg, fg, sel)
        self._right_utils_manager.set_theme(bg, fg, sel)
