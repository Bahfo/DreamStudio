from editor import *
import logging

from editor.workspace_container import WorkspaceContainer
from editor.utils.resource_path import resource_path
from editor.api.editor_api import EditorAPI
from editor.api.menus_api import MenusAPI
from editor.api.shortcuts_api import ShortcutsAPI

logger = logging.getLogger(__name__)

#: Delay after ``ui_ready`` before the startup heap is frozen for the garbage collector.
_GC_FREEZE_DELAY_MS = 2000

from editor.base.statusBar import StatusBar
from editor.base.optionsBar import OptionsMenu
from editor.base.verticalBar import VerticalSidebar
from editor.base.bottomStripe import ToolWindowStripe
from editor.base.titleBar import DreamStudioTitleBar
from editor.base.window_frame import (
    FramelessWindowController,
    fit_minimum_to_screen,
    prime_normal_geometry,
)
from editor.utils.toast_manager.toast_manager import ToastManager
from editor.utils.notifications.notification_manager import get_notification_manager

OUTLINE_REFRESH_DEBOUNCE_MS = 600


class DreamStudio(ShortcutsAPI, MenusAPI, EditorAPI, QMainWindow):
    """Main IDE window."""

    ui_ready = pyqtSignal()

    def __init__(self, _parent=None, registry=None, current_workspace=""):
        super().__init__(parent=_parent)
        self._parent = _parent
        self._registry = registry
        self._current_theme_name = None
        self._pending_toast_notifications = []

        self.currentDirectory = current_workspace or ""
        self.setWindowTitle("DreamStudio")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)

        self.central_widget = QWidget()
        self.setCentralWidget(self.central_widget)

        self.setup_layout()

        self._frame_controller = FramelessWindowController(self)
        prime_normal_geometry(self)

        self.ui_ready.connect(self._on_ui_ready)

        theme_content = self._registry.get("theme_content") if self._registry else None
        if theme_content:
            config = self._registry.get("config") if self._registry else None
            if isinstance(config, dict):
                self._current_theme_name = config.get("editor", {}).get("theme", "dark")
            self._apply_theme_content(theme_content)
        else:
            self._current_theme_name = "dark"
            self._parse_styleSheet(resource_path("editor/qss/dark.qss"))

        self.adapt_to_screen()

    def adapt_to_screen(self) -> None:
        """Re-derive panel and dock sizes from the current screen and keep the window inside it.

        Called at construction and whenever the window moves to another screen or the screen's
        usable area changes (resolution, scaling, panels).
        """
        screen = self.screen() or QGuiApplication.primaryScreen()
        hero = getattr(self, "hero_window", None)
        if (
            screen is not None
            and hero is not None
            and hasattr(hero, "apply_screen_metrics")
        ):
            try:
                hero.apply_screen_metrics(screen.availableGeometry())
            except Exception as exc:
                logger.debug("Screen metrics not applied: %s", exc)
        fit_minimum_to_screen(self)

    def setup_layout(self) -> None:
        self.main_layout = self._build_main_layout()
        self._build_title_bar(self.main_layout)
        self._build_hero()
        self._build_status_bar(self.main_layout)

        from editor.utils.shortcuts.manager import ShortcutManager

        self.shortcut_manager = ShortcutManager(self)

        self.toast_manager = ToastManager(self)
        self.notification_manager = get_notification_manager()
        self.notification_manager.notification_added.connect(
            self._on_notification_added
        )

    def _build_main_layout(self) -> QVBoxLayout:
        main_layout = QVBoxLayout(self.central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.body_layout = QHBoxLayout()
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(0)
        main_layout.addLayout(self.body_layout, stretch=1)

        return main_layout

    def _build_title_bar(self, main_layout: QVBoxLayout) -> None:
        self.title_bar = DreamStudioTitleBar(self, self.currentDirectory)
        self.options_menu = OptionsMenu(
            self, resource_path("editor/base/json/optionbar.json")
        )

        main_layout.insertWidget(0, self.title_bar)
        main_layout.insertWidget(1, self.options_menu)

    def _build_hero(self) -> None:
        self.left_sidebar = VerticalSidebar(
            self, resource_path("editor/base/json/leftbar.json")
        )
        self.hero_window = WorkspaceContainer(self)
        self.right_sidebar = VerticalSidebar(
            self, resource_path("editor/base/json/rightbar.json"), side="right"
        )

        self.tab_editors = self.hero_window._text_editor_center.tabs
        self.tab_editors.currentChanged.connect(self._sync_menu_state)
        self.tab_editors.currentChanged.connect(self._sync_outline)

        from editor.debugger.run.run_menu import RunMenuController

        self._run_menu = RunMenuController(self)
        self.tab_editors.currentChanged.connect(self._run_menu.refresh_state)

        self.body_layout.addWidget(self.left_sidebar)
        self.body_layout.addWidget(self.hero_window, stretch=1)
        self.body_layout.addWidget(self.right_sidebar)

        self._wire_sidebar_toggles()
        self._set_initial_workspace()
        self._wire_explorer_double_click()
        self._wire_outline_panel()

        from editor.base.popup_guard import PopupGuard

        self._popup_guard = PopupGuard(self)

    def _wire_sidebar_toggles(self) -> None:
        api = self.hero_window._vertical_menus_api
        api.panel_visibility_changed.connect(self._on_panel_visibility_changed)
        self.left_sidebar.bind(api)
        self.right_sidebar.bind(api)

    def _set_initial_workspace(self) -> None:
        root = self.currentDirectory
        if not root or not os.path.isdir(root):
            return
        try:
            self.hero_window._source_control.set_workspace(root)
        except Exception:
            pass
        try:
            self.hero_window._solution_explorer.set_workspace(root)
        except Exception:
            pass
        try:
            term = getattr(
                getattr(self.hero_window, "_lower_widget", None),
                "terminal_window",
                None,
            )
            if term is not None and hasattr(term, "set_workspace"):
                term.set_workspace(root)
        except Exception:
            pass
        try:
            if getattr(self, "status_bar", None) is not None and hasattr(
                self.status_bar, "set_workspace"
            ):
                self.status_bar.set_workspace(root)
        except Exception:
            pass
        try:
            if getattr(self, "title_bar", None) is not None:
                self.title_bar.directory = root
        except Exception:
            pass
        try:
            hero = self.hero_window
            text_center = getattr(hero, "_text_editor_center", None)
            if text_center is not None:
                text_center.currentDirectory = root
                tabs = getattr(text_center, "tabs", None)
                if tabs is not None:
                    tabs.currentDirectory = root
            todo = getattr(hero, "_todo_search", None)
            if todo is not None and hasattr(todo, "set_base_dir"):
                todo.set_base_dir(root)
        except Exception:
            pass

    def _wire_explorer_double_click(self) -> None:
        explorer = self.hero_window._solution_explorer
        explorer.tree_view.doubleClicked.connect(self._on_explorer_double_click)

    def _on_explorer_double_click(self, index) -> None:
        explorer = self.hero_window._solution_explorer
        source_index = explorer.proxy_model.mapToSource(index)
        if not source_index.isValid():
            return

        file_path = explorer.base_model.filePath(source_index)
        if not file_path or not os.path.isfile(file_path):
            return

        tabs = self.hero_window._text_editor_center.tabs
        tabs.open_file_by_path(file_path)

    def _wire_outline_panel(self) -> None:
        """Connect the outline panel's symbol click to editor navigation."""
        outline = self.hero_window._file_outline
        outline.symbol_clicked.connect(self._on_outline_symbol_clicked)
        self._outline_text_connection = None

        self._outline_refresh_timer = QTimer(self)
        self._outline_refresh_timer.setSingleShot(True)
        self._outline_refresh_timer.setInterval(OUTLINE_REFRESH_DEBOUNCE_MS)
        self._outline_refresh_timer.timeout.connect(
            self._refresh_outline_for_current_editor
        )

        api = self.hero_window._vertical_menus_api
        api.panel_visibility_changed.connect(self._on_outline_visibility_changed)

    def _on_outline_visibility_changed(self, panel_id: str, visible: bool) -> None:
        """Refresh the outline when the outline panel becomes visible."""
        if panel_id == "file_outline" and visible:
            QTimer.singleShot(0, self._sync_outline)

    def _on_outline_symbol_clicked(self, line: int) -> None:
        """Scroll the active editor to the clicked outline symbol."""
        api = self.hero_window._text_editor_center.current_editor()
        if api is None:
            return
        editor = api.editor
        editor.setCursorPosition(line, 0)
        editor.ensureCursorVisible()
        editor.setFocus(Qt.FocusReason.MouseFocusReason)

    def _sync_outline(self, _index: int = -1) -> None:
        """Rebuild the outline tree for the currently active editor."""
        outline = self.hero_window._file_outline

        api = self.hero_window._text_editor_center.current_editor()
        if api is None:
            outline.clear_outline()
            return

        editor = api.editor

        if self._outline_text_connection is not None:
            try:
                self._outline_text_connection[0].textChanged.disconnect(
                    self._outline_text_connection[1]
                )
            except (TypeError, RuntimeError):
                pass
            self._outline_text_connection = None

        try:
            editor.textChanged.connect(self._on_outline_text_changed)
            self._outline_text_connection = (editor, self._on_outline_text_changed)
        except (TypeError, RuntimeError):
            pass

        source = editor.text()
        lang = getattr(editor, "current_lang", None)

        if not lang or not source:
            outline.clear_outline()
            return

        self._update_outline_for_editor(editor)

    def _on_outline_text_changed(self) -> None:
        """Debounced outline refresh when the editor text changes."""
        outline = self.hero_window._file_outline
        if not outline.isVisible():
            return
        timer = getattr(self, "_outline_refresh_timer", None)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.setInterval(OUTLINE_REFRESH_DEBOUNCE_MS)
            timer.timeout.connect(self._refresh_outline_for_current_editor)
            self._outline_refresh_timer = timer
        timer.start()

    def _refresh_outline_for_current_editor(self) -> None:
        """Run the debounced outline rebuild for the active editor."""
        outline = self.hero_window._file_outline
        if not outline.isVisible():
            return
        api = self.hero_window._text_editor_center.current_editor()
        if api is None:
            return
        self._update_outline_for_editor(api.editor)

    def _update_outline_for_editor(self, editor) -> None:
        """Build and push the outline for a specific editor."""
        outline = self.hero_window._file_outline
        source = editor.text()
        lang = getattr(editor, "current_lang", None)

        if not lang or not source:
            outline.clear_outline()
            return

        try:
            from editor.utils.file_properties.outline import build_outline

            result = build_outline(
                source,
                lang,
                filename=getattr(editor, "current_file_path", "") or "",
            )
            outline.update_outline(result)
        except Exception:
            outline.clear_outline()

    def _build_status_bar(self, main_layout: QVBoxLayout) -> None:
        self.status_bar = StatusBar(self, self.currentDirectory)
        self.status_bar.errorsBtn.clicked.connect(self._toggle_problems)
        self.status_bar.warningBtn.clicked.connect(self._toggle_problems)
        self.status_bar.checksBtn.clicked.connect(self._show_problem_checks)
        self.status_bar.terminalWindow.clicked.connect(self._open_native_terminal)
        self._bind_problem_counts()
        self.bottom_stripe = ToolWindowStripe(
            self, resource_path("editor/base/json/bottombar.json")
        )
        self.bottom_stripe.bind(
            self.hero_window._lower_widget,
            self.hero_window._vertical_menus_api,
            sidebars=[self.left_sidebar, self.right_sidebar],
        )
        main_layout.addWidget(self.bottom_stripe)
        main_layout.addWidget(self.status_bar)

    def _bind_problem_counts(self) -> None:
        """Mirror Problems-panel counts on the status bar."""
        try:
            problems = self.hero_window._lower_widget.problems_window
            problems.countsChanged.connect(self._on_problem_counts_changed)
            self.status_bar.set_problem_counts(*problems.problem_counts())
            self.status_bar.attach_problems_panel(problems)
            try:
                from editor.Ironica.plugins.cpp.intellisense.index import (
                    get_cpp_indexer,
                )

                self.status_bar.attach_cpp_indexer(get_cpp_indexer())
            except Exception as exc:
                logger.debug("C++ indexer not bound: %s", exc)
        except Exception as exc:
            logger.debug("Problem counts not bound: %s", exc)

    def _on_problem_counts_changed(
        self, errors: int, warnings: int, checks: int = 0
    ) -> None:
        """Update the status-bar diagnostic buttons from the scanner."""
        try:
            self.status_bar.set_problem_counts(errors, warnings, checks)
        except Exception as exc:
            logger.debug("Problem counts update failed: %s", exc)

    def _sync_menu_state(self, _idx: int = -1) -> None:
        """Update File menu enabled/disabled state from current tab count."""
        has_tabs = self.tab_editors.count() > 0
        self.title_bar._update_menu_state(has_tabs)

    def _defer_menu_sync(self) -> None:
        """Schedule a menu-state sync after the next event-loop iteration."""
        from PyQt6.QtCore import QTimer

        QTimer.singleShot(0, self._sync_menu_state)

    def _on_ui_ready(self):
        from editor.utils.gc_tuning import freeze_startup_heap

        # NOTE: delayed so the one-time collection does not land on the window reveal.
        QTimer.singleShot(_GC_FREEZE_DELAY_MS, freeze_startup_heap)
        workspace_root = self.currentDirectory
        problems = self.hero_window._lower_widget.problems_window
        problems.run_workspace_analysis(workspace_root)
        try:
            from editor.Ironica.plugins.cpp.intellisense.index import get_cpp_indexer

            get_cpp_indexer().run(workspace_root)
        except Exception as exc:
            logger.debug("C++ index on ready failed: %s", exc)

    def _on_free_trial_click(self) -> None:
        self.hero_window._text_editor_center.tabs.open_free_trial_tab()

    @pyqtSlot(object)
    def _on_notification_added(self, notification) -> None:
        """Handle newly added notifications."""

        if not self.isVisible():
            self._pending_toast_notifications.append(notification)
            return

        self.toast_manager.show_notification(notification)

    def showEvent(self, event) -> None:
        """Handle the main window becoming visible."""

        super().showEvent(event)

        try:
            self._frame_controller.attach()
        except Exception as exc:
            logger.debug("Frameless window controller not attached: %s", exc)

        if self._pending_toast_notifications:
            QTimer.singleShot(0, self._flush_pending_toasts)

    def _flush_pending_toasts(self) -> None:
        """Display the most recent pending startup notifications."""

        pending = self._pending_toast_notifications
        self._pending_toast_notifications = []

        if not pending:
            return

        pending = pending[-self.toast_manager.max_visible :]

        for notification in pending:
            self.toast_manager.show_notification(notification)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = DreamStudio()
    window.show()
    sys.exit(app.exec())
