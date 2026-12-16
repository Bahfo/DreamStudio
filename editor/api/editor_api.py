from editor import *
from assets.fonts.font_strapper import Fonts
from editor.utils.resource_path import resource_path
from editor.utils.theme import extract_qss_color as _shared_qss_color
from editor.base.chrome_style import apply_chrome_style, extract_chrome_style

from editor.utils.find_replace.find_replace import FindReplace
from editor.terminal.PythonConsole.console import PythonShell
from editor.utils.node_editor.ui_build import NodeBuilder
from editor.base.user.whats_new import IDEStartPage
from docs.doc_panel import DocumentationWindow

logger = logging.getLogger(__name__)


class EditorAPI:
    """Mixin holding all editor API callbacks (toggles, theme setters, file
    operations, clipboard actions, status updates, etc.)."""

    def _toggle_panel(self, panel_id: str, manager) -> None:
        """Toggle a side panel on or off.

        Args:
            panel_id: Registered panel identifier.
            manager: Utility tab manager that owns the panel (unused; kept for
                call-site compatibility).
        """
        self.hero_window._vertical_menus_api.toggle_panel(panel_id)

    def _toggle_lower_panel(
        self, target_attr: str, switch_tab: bool = False, tab_index: int = 0
    ) -> None:
        """Toggle a bottom-panel target inside _lower_widget."""
        container = self.hero_window._lower_widget
        splitter = self.hero_window._main_vertical_splitter
        target = getattr(container, target_attr)
        if container.isVisible():
            if container._stack.currentWidget() is target:
                container.setVisible(False)
                splitter.setSizes([1, 0])
            else:
                container._stack.setCurrentWidget(target)
                if switch_tab:
                    target.switch_tab(tab_index)
        else:
            container._stack.setCurrentWidget(target)
            container.setVisible(True)
            splitter.setSizes(self.hero_window.lower_dock_sizes())
            if switch_tab:
                target.switch_tab(tab_index)

    def _toggle_file_explorer(self) -> None:
        self._toggle_panel("solution_explorer", self.hero_window._left_utils_manager)

    def _toggle_git_source_control(self) -> None:
        self._toggle_panel("source_control", self.hero_window._left_utils_manager)

    def _toggle_outline(self) -> None:
        self._toggle_panel("file_outline", self.hero_window._left_utils_manager)

    def _toggle_properties(self) -> None:
        self._toggle_panel("properties", self.hero_window._right_utils_manager)

    def _toggle_todo_search(self) -> None:
        self._toggle_panel("todo_search", self.hero_window._right_utils_manager)

    def _toggle_server_explorer(self) -> None:
        self._toggle_panel("server_explorer", self.hero_window._right_utils_manager)

    def _toggle_notifications(self) -> None:
        self._toggle_panel("notifications", self.hero_window._right_utils_manager)

    def _toggle_ether_ai(self) -> None:
        self._toggle_panel("ether_ai", self.hero_window._right_utils_manager)

    def _toggle_run_debug(self) -> None:
        """Show or hide the Run and Debug side panel."""
        self._toggle_panel("run_debug", self.hero_window._left_utils_manager)

    def _toggle_extensions(self) -> None:
        """Show or hide the Plugins and Extensions side panel."""
        self._toggle_panel("extensions", self.hero_window._left_utils_manager)

    def _toggle_databases(self) -> None:
        """Show or hide the Databases side panel."""
        self._toggle_panel("databases", self.hero_window._right_utils_manager)

    def _toggle_devices(self) -> None:
        """Show or hide the Devices and Virtual Machines side panel."""
        self._toggle_panel("devices", self.hero_window._right_utils_manager)

    def _toggle_unit_tests(self) -> None:
        """Show or hide the Unit Testing side panel."""
        self._toggle_panel("unit_tests", self.hero_window._right_utils_manager)

    def _toggle_code_push(self) -> None:
        """Show or hide the CodePush page of the bottom dock."""
        self._toggle_lower_panel("code_push_window")

    def _toggle_code_quality(self) -> None:
        """Show or hide the Code Quality Insights page of the bottom dock."""
        self._toggle_lower_panel("quality_window")

    def _toggle_terminal(self) -> None:
        self._toggle_lower_panel("terminal_window", switch_tab=True)

    def _workspace_root_path(self) -> str:
        """Return the workspace root the IDE currently points at.

        Returns:
            The absolute workspace directory, or an empty string when no
            workspace is open.
        """
        root = getattr(self, "currentDirectory", "") or ""
        if not root:
            root = getattr(getattr(self, "title_bar", None), "directory", "") or ""
        return str(root)

    def _open_native_terminal(self) -> None:
        """Open a native OS terminal in the workspace directory.

        When no native terminal emulator is installed the built-in terminal
        dock is opened instead so the request never silently does nothing.
        """
        from editor.utils.notifications.notification_manager import (
            get_notification_manager,
        )
        from editor.utils.terminal.native_terminal import open_native_terminal

        root = self._workspace_root_path()
        try:
            result = open_native_terminal(root)
        except Exception as exc:
            logger.warning("Native terminal launch failed: %s", exc)
            result = None

        if result is not None and result.ok:
            return

        reason = result.error if result is not None else "The terminal could not start."
        try:
            get_notification_manager().add_warning(
                "Native Terminal Unavailable",
                f"{reason} Opening the built-in terminal instead.",
                "Terminal",
            )
        except Exception as exc:
            logger.debug("Terminal notification failed: %s", exc)
        self._toggle_terminal()

    def _toggle_python_process_output(self) -> None:
        """Show the captured-output view: its own window when detached, else the dock's OUTPUT tab."""
        from editor.terminal.Emulator.terminal_ui import TAB_OUTPUT

        terminal = getattr(self.hero_window._lower_widget, "terminal_window", None)
        if terminal is not None and terminal.outputs_detached:
            terminal.show_outputs()
            return

        self._toggle_lower_panel(
            "terminal_window", switch_tab=True, tab_index=TAB_OUTPUT
        )

    def _toggle_outputs_window(self) -> None:
        """Show the captured stdout/stderr view inside the terminal dock."""
        self._toggle_python_process_output()

    def _toggle_python_packages(self) -> None:
        """Open the Python package manager for the active workspace."""
        from editor.utils.explorer.packages import DependenciesView

        tabs = self.hero_window._text_editor_center.tabs
        tabs.add_new_tab(DependenciesView, "Python Packages")
        view = tabs.currentWidget()
        if hasattr(view, "set_workspace"):
            view.set_workspace(getattr(self.title_bar, "directory", "") or "")

    def _toggle_system_monitor(self) -> None:
        """Open the live system monitor in a new tab."""
        from editor.utils.tools.system_monitor import SystemMonitor

        self.hero_window._text_editor_center.tabs.add_new_tab(
            SystemMonitor, "System Monitor"
        )

    def _toggle_welcome_screen(self) -> None:
        """Show the Welcome tab, focusing the existing one instead of opening a duplicate."""
        tabs = self.hero_window._text_editor_center._tabs
        for index in range(tabs.count()):
            if isinstance(tabs.widget(index), IDEStartPage):
                tabs.setCurrentIndex(index)
                return
        tabs.add_new_tab(IDEStartPage, "Welcome")

    def _toggle_python_console(self):
        self.hero_window._text_editor_center._tabs.add_new_tab(
            PythonShell, "Python Shell"
        )

    def _toggle_documentation(self):
        self.hero_window._text_editor_center._tabs.add_new_tab(
            DocumentationWindow, "Documentation"
        )

    def _toggle_nodes_editor(self):
        self.hero_window._text_editor_center.tabs.add_new_tab(
            NodeBuilder, "Nodes Editor"
        )

    def _toggle_settings_window(self):
        """Open or focus the Settings and Preferences tab."""
        from editor.utils.tools.settings_dialog import SettingsPanel

        tabs = self.hero_window._text_editor_center.tabs
        for index in range(tabs.count()):
            try:
                widget = tabs.widget(index)
            except RuntimeError:
                continue
            if isinstance(widget, SettingsPanel):
                tabs.setCurrentIndex(index)
                return

        tabs.add_new_tab(SettingsPanel, "Settings and Preferences")

    def _toggle_problems(self) -> None:
        """Open/close the Problems panel, unfiltered."""
        try:
            self.hero_window._lower_widget.problems_window.show_all_groups()
        except Exception:
            pass
        self._toggle_lower_panel("problems_window")

    def _get_tab_editor(self):
        """
        Returns the tab editor to be used by an internal widget.
        """
        try:
            return self.hero_window._text_editor_center._tabs
        except Exception:
            return None

    def _show_problem_checks(self) -> None:
        """Open the Problems panel narrowed to non-fatal checks."""
        try:
            container = self.hero_window._lower_widget
            problems = container.problems_window
            if (
                container.isVisible()
                and container._stack.currentWidget() is problems
                and problems.filter_group() == "checks"
            ):
                container.setVisible(False)
                self.hero_window._main_vertical_splitter.setSizes([1, 0])
                return
            problems.show_group("checks")
            container._stack.setCurrentWidget(problems)
            container.setVisible(True)
            self.hero_window._main_vertical_splitter.setSizes(
                self.hero_window.lower_dock_sizes()
            )
        except Exception:
            self._toggle_lower_panel("problems_window")

    def _ensure_search_widget(self):
        """Return the Find/Replace popup bound to the active workspace."""
        widget = getattr(self, "_find_replace_window", None)
        if widget is None:
            widget = FindReplace(
                parent=self,
                hanging_widget=self.title_bar._ide_search,
                current_directory=self.title_bar.directory,
            )
            self._find_replace_window = widget
        else:
            widget.current_directory = self.title_bar.directory
        return widget

    def _toggle_search_widget(self) -> None:
        widget = self._ensure_search_widget()
        if widget.isVisible():
            widget.hide()
        else:
            widget._show()

    def _update_left_button_state(self, active_id: str) -> None:
        buttons = self.left_sidebar.findChildren(QPushButton)
        for btn in buttons:
            btn.setChecked(False)
        idx = {
            "solution_explorer": 0,
            "source_control": 2,
        }.get(active_id)
        if idx is not None and idx < len(buttons):
            buttons[idx].setChecked(True)

    def _on_panel_visibility_changed(self, panel_id: str, visible: bool) -> None:
        if panel_id not in (
            "solution_explorer",
            "source_control",
        ):
            return
        if visible:
            self._update_left_button_state(panel_id)
        else:
            api = self.hero_window._vertical_menus_api
            for pid in (
                "solution_explorer",
                "source_control",
            ):
                if api.is_visible(pid):
                    self._update_left_button_state(pid)
                    return
            buttons = self.left_sidebar.findChildren(QPushButton)
            for btn in buttons:
                btn.setChecked(False)

    def _new_file(self) -> None:
        self.hero_window._text_editor_center.methods.open_new_tab()

    def _open_file(self) -> None:
        from PyQt6.QtWidgets import QFileDialog

        path, _ = QFileDialog.getOpenFileName(self, "Open File", "", "All Files (*)")
        if path:
            self.hero_window._text_editor_center.methods.open_file(path)

    def _save_file(self) -> None:
        self.hero_window._text_editor_center.methods.save_current()

    def _save_all_files(self) -> None:
        self.hero_window._text_editor_center.methods.save_all()

    def _make_file_readonly(self) -> None:
        self.hero_window._text_editor_center.tabs._make_file_readonly()

    def _with_editor(self, fn) -> None:
        api = self.hero_window._text_editor_center.methods.current_editor()
        if api:
            fn(api)

    def _cut_text(self) -> None:
        self._with_editor(lambda a: a.cut())

    def _copy_text(self) -> None:
        self._with_editor(lambda a: a.copy())

    def _paste_text(self) -> None:
        self._with_editor(lambda a: a.paste())

    def _undo_action(self) -> None:
        self._with_editor(lambda a: a.undo())

    def _redo_action(self) -> None:
        self._with_editor(lambda a: a.redo())

    def _apply_theme_content(self, content: str) -> None:
        """Apply a QSS stylesheet string and propagate colours to child widgets."""
        font_family = self._get_configured_font_family()
        if font_family:
            content = self._inject_font_family(content, font_family)
        self.setStyleSheet(content)

        self._qss_bg = (
            self._extract_qss_color(
                content, r"QMainWindow\s*,\s*QWidget", "background-color"
            )
            or "#1E1E1E"
        )
        self._qss_fg = (
            self._extract_qss_color(content, r"QMainWindow\s*,\s*QWidget", "color")
            or "#CCCCCC"
        )
        self._qss_sel = (
            self._extract_qss_color(
                content, r"UtilityTabBar::tab:selected", "background-color"
            )
            or self._qss_bg
        )
        self._qss_terminal_bg = (
            self._extract_qss_color(
                content,
                r"QPlainTextEdit#terminalOutputText",
                "background-color",
            )
            or self._qss_bg
        )

        self.current_theme = (
            "dark" if QColor(self._qss_bg).lightness() < 128 else "light"
        )
        self.chrome_style = extract_chrome_style(content)
        apply_chrome_style(self, self.chrome_style)
        self._apply_custom_theme()
        self._retheme_editors()

    def _set_theme_by_name(self, name: str) -> None:
        """Load a theme by name through ResourceManager and apply it."""
        self._current_theme_name = name
        resource_manager = self._get_resource_manager()
        if resource_manager is not None:
            content = resource_manager.load_theme(name)
            if content:
                self._apply_theme_content(content)
                return

        self._parse_styleSheet(resource_path(f"editor/qss/{name}.qss"))

    def _toggle_theme(self) -> None:
        alt = "light" if self.current_theme == "dark" else "dark"
        self._set_theme_by_name(alt)

    def _set_theme_dark(self) -> None:
        self._set_theme_by_name("dark")

    def _set_theme_light(self) -> None:
        self._set_theme_by_name("light")

    def _set_theme_moses(self) -> None:
        self._set_theme_by_name("moses")

    def _set_theme_davy(self) -> None:
        self._set_theme_by_name("davy")

    def _set_theme_solarized_dark(self) -> None:
        self._set_theme_by_name("solarized_dark")

    def _set_theme_solarized_light(self) -> None:
        self._set_theme_by_name("solarized_light")

    def _set_theme_monokai(self) -> None:
        self._set_theme_by_name("monokai")

    def _set_theme_dark_hc(self) -> None:
        self._set_theme_by_name("dark_hc")

    def _set_theme_light_hc(self) -> None:
        self._set_theme_by_name("light_hc")

    def _set_theme_material_dark(self) -> None:
        self._set_theme_by_name("material_dark")

    def _set_theme_material_light(self) -> None:
        self._set_theme_by_name("material_light")

    def _set_theme_acrylic(self) -> None:
        self._set_theme_by_name("acrylic")

    def _set_theme_islands_dark(self) -> None:
        """Apply the Islands Dark theme."""
        self._set_theme_by_name("islands_dark")

    def _set_theme_islands_light(self) -> None:
        """Apply the Islands Light theme."""
        self._set_theme_by_name("islands_light")

    def _open_color_picker(self) -> str | None:
        """Open a color dialog and return the selected color as hex string."""
        color = QColorDialog.getColor(parent=self)
        if color.isValid():
            return color.name()
        return None

    def _set_titlebar_gradient(self) -> None:
        """Change the title bar gradient end color for the current theme."""
        color = self._open_color_picker()
        if color is None:
            return
        qcolor = QColor(color)
        if not qcolor.isValid():
            return
        theme = getattr(self, "_current_theme_name", None) or getattr(
            self, "current_theme", "dark"
        )
        self.title_bar._TITLE_BAR_BLUE_ENDS[theme] = qcolor
        self.title_bar.update()

    def _apply_custom_theme(self) -> None:
        self.hero_window.set_theme(self._qss_bg, self._qss_fg, self._qss_sel)
        self.hero_window._lower_widget.terminal_window.set_theme(
            getattr(self, "_qss_terminal_bg", self._qss_bg),
            self._qss_fg,
            self._qss_sel,
        )
        self._retheme_tabs()

    def _retheme_tabs(self) -> None:
        """Propagate the current palette to tab widgets that opt in."""
        try:
            tabs = self.hero_window._text_editor_center.tabs
        except Exception:
            return

        for index in range(tabs.count()):
            try:
                widget = tabs.widget(index)
            except RuntimeError:
                continue
            handler = getattr(widget, "apply_theme", None)
            if not callable(handler):
                continue
            try:
                handler(self._qss_bg, self._qss_fg, self._qss_sel)
            except Exception:
                pass

    def _retheme_editors(self) -> None:
        """Re-colour every open code editor to match the current theme."""
        from editor.Ironica.retheme import RethemeEngine

        try:
            RethemeEngine.apply_current(self)
        except Exception:
            pass

    def _get_resource_manager(self):
        """Return the bootstrap ResourceManager if available, else ``None``."""
        registry = getattr(self, "_registry", None)
        if registry is not None and registry.has("resource_manager"):
            return registry.get("resource_manager")
        return None

    def _parse_styleSheet(self, qss_file: str) -> None:
        """Load a QSS file and apply it."""
        import os as _os

        theme_name = _os.path.splitext(_os.path.basename(qss_file))[0]
        self._current_theme_name = theme_name

        resource_manager = self._get_resource_manager()
        if resource_manager is not None:
            content = resource_manager.load_theme(theme_name)
            if content:
                self._apply_theme_content(content)
                return

        try:
            with open(qss_file, "r", encoding="utf-8") as file:
                content = file.read()
        except OSError:
            return

        self._apply_theme_content(content)

    @staticmethod
    def _extract_qss_color(
        qss_content: str, selector_re: str, property_name: str
    ) -> str | None:
        pattern = re.compile(
            rf"{selector_re}\s*\{{[^}}]*{property_name}\s*:\s*([^;\s}}]+)",
            re.IGNORECASE | re.DOTALL,
        )
        m = pattern.search(qss_content)
        return m.group(1).strip() if m else None

    def _get_configured_font_family(self) -> str | None:
        """Read the configured font family from the bootstrap config."""
        registry = getattr(self, "_registry", None)
        if registry is None:
            return None
        if not registry.has("config"):
            return None
        config = registry.get("config")
        editor_cfg = config.get("editor", {}) if isinstance(config, dict) else {}
        return editor_cfg.get("font_family")

    @staticmethod
    def _inject_font_family(qss: str, family: str) -> str:
        """Inject or replace ``font-family`` in the global widget rule.

        Args:
            qss: Stylesheet text holding the ``QMainWindow, QWidget`` rule.
            family: Requested family; aliases are resolved to the installed family first, because Qt
                skips names missing from its database and would render the next fallback instead.

        Returns:
            The stylesheet with the font family applied.
        """
        family = Fonts.match_installed_family(family) or family
        family_value = f'"{family}", "Segoe UI", "Inter", Arial, sans-serif'
        pattern = re.compile(
            r"(QMainWindow\s*,\s*QWidget\s*\{[^}]*?)" r"font-family\s*:\s*[^;]+;",
            re.IGNORECASE | re.DOTALL,
        )
        if pattern.search(qss):
            qss = pattern.sub(rf"\1font-family: {family_value};", qss)
        else:
            qss = re.sub(
                r"(QMainWindow\s*,\s*QWidget\s*\{)\s*\n",
                rf"\1\n    font-family: {family_value};\n",
                qss,
                count=1,
            )
        return qss

    def set_global_font(self, font_name: str) -> str | None:
        """Set the global UI font across the entire IDE.

        Args:
            font_name: Family name chosen or typed by the user (any installed font or alias).

        Returns:
            The installed family that was applied, or ``None`` when no such font is installed.
        """
        from editor.utils.notifications.notification_manager import (
            get_notification_manager,
        )

        resolved = Fonts.match_installed_family(font_name)
        if resolved is None:
            logger.warning("Font family %r is not installed; keeping the current font.", font_name)
            get_notification_manager().add_warning(
                "Font Not Installed",
                f'"{font_name}" is not installed on this system. The current font was kept.',
                source="Settings",
            )
            return None
        font_name = resolved

        registry = getattr(self, "_registry", None)
        if registry is not None and registry.has("config"):
            config = registry.get("config")
            if isinstance(config, dict):
                config.setdefault("editor", {})["font_family"] = font_name

        resource_manager = self._get_resource_manager()
        theme_name = getattr(self, "_current_theme_name", None)
        if resource_manager is not None and theme_name:
            content = resource_manager.load_theme(theme_name)
            if content:
                content = self._inject_font_family(content, font_name)
                self.setStyleSheet(content)
                self._apply_custom_theme()
                return font_name

        current = self.styleSheet()
        if current:
            self.setStyleSheet(self._inject_font_family(current, font_name))
        return font_name

    def _get_current_editor(self):
        return self.hero_window._text_editor_center.current_editor()

    def _run_current_file(self) -> None:
        """Run the active Python file in a new integrated terminal session."""
        self._get_run_menu_controller().run_current_file()

    def _run_and_debug_file(self) -> None:
        """Run the active Python file and attach the debugger."""
        self._debug_current_file()

    def _config_run_options(self) -> None:
        """Open the run-configuration editor dialog."""
        self._get_run_menu_controller().open_config_dialog()

    def _get_run_menu_controller(self):
        """Return the lazily-created run menu controller for this window."""
        controller = getattr(self, "_run_menu", None)
        if controller is None:
            from editor.debugger.run.run_menu import RunMenuController

            controller = RunMenuController(self)
            self._run_menu = controller
        return controller

    def update_editor_visibility(self) -> None:
        pass

    def update_position_status(self) -> None:
        api = self._get_current_editor()
        if api is None:
            return
        editor = api.editor
        line, col = editor.getCursorPosition()
        self.status_bar.lines_and_cols.setText(f"Ln {line + 1} : Col {col + 1}")

    def _debug_current_file(self) -> None:
        """Launch a debug session for the active editor."""
        active = getattr(self, "_active_debug_session", None)
        if active is not None and active.is_running():
            return

        tabs = self.hero_window._text_editor_center.tabs
        widget = tabs.currentWidget()

        if widget is None:
            return

        if hasattr(widget, "isReadOnly") and widget.isReadOnly():
            from editor.widgets.QExitDialog import ConfirmDialog

            dlg = ConfirmDialog(
                parent=self,
                title="Read-Only",
                message="Cannot execute a read-only file. Toggle read-only off first.",
                confirm_text="OK",
                cancel_text="CANCEL",
                destructive=False,
            )
            dlg.exec()
            return

        file_path = getattr(widget, "current_file_path", None)
        if not file_path:
            return

        if not file_path.endswith(".py"):
            return

        if hasattr(widget, "isModified") and widget.isModified():
            if hasattr(widget, "save"):
                try:
                    saved = widget.save()
                except Exception:
                    saved = False
                if saved is False:
                    from editor.utils.notifications.notification_manager import (
                        get_notification_manager as _nm,
                    )

                    try:
                        _nm().add_error(
                            "Debug", "Auto-save failed; debug aborted.", source="Debug"
                        )
                    except Exception:
                        pass
                    return

        breakpoints = set()
        if hasattr(widget, "get_breakpoint_lines"):
            breakpoints = widget.get_breakpoint_lines()

        if not breakpoints:
            from editor.widgets.QExitDialog import ConfirmDialog

            dlg = ConfirmDialog(
                parent=self,
                title="Warning",
                message="No breakpoints are initialized.\nStart debugging anyway?",
                confirm_text="START",
                cancel_text="CANCEL",
            )
            if dlg.exec() != ConfirmDialog.DialogCode.Accepted:
                return

        from editor.debugger.python_debug import DebugSession

        session = DebugSession(file_path, breakpoints, self)
        self._active_debug_session = session
        for signal in (
            session.session_started,
            session.session_paused,
            session.session_ended,
            session.session_error,
        ):
            signal.connect(self._on_debug_state_changed)

        session.session_started.connect(
            lambda s=session: self._append_debug_output(
                f"Session started: {os.path.basename(s.file_path)} "
                f"({len(s.resolved_breakpoints)} breakpoints)",
                "info",
            )
        )
        session.session_paused.connect(
            lambda line, info: self._append_debug_output(
                f"Paused at line {line}: {info}", "debug"
            )
        )
        session.session_ended.connect(
            lambda: self._append_debug_output("Session ended", "info")
        )
        session.session_error.connect(
            lambda message: self._append_debug_output(str(message), "error")
        )

        self._debug_btn_ref = getattr(self.options_menu, "_debug_button", None)

        session.start()

    def _append_debug_output(self, text: str, level: str = "info") -> None:
        """Reveal the Debug output route and append a debugger message.

        Args:
            text: Message to display.
            level: Colour level understood by the Outputs widget.
        """
        self._show_debug_output()
        try:
            output = self.hero_window._lower_widget.terminal_window.output_tab
        except AttributeError:
            return
        try:
            output.append_text(text + "\n", source="Debug", level=level)
        except Exception as exc:
            logger.debug("Debug output append failed: %s", exc)

    def _show_debug_output(self) -> None:
        """Show the outputs view (dock or separate window) on the Debug route."""
        from editor.terminal.Emulator.terminal_ui import TAB_OUTPUT

        try:
            container = self.hero_window._lower_widget
            terminal = container.terminal_window
        except AttributeError:
            return
        if terminal.outputs_detached:
            terminal.show_outputs("Debug")
            return
        container._stack.setCurrentWidget(terminal)
        if not container.isVisible():
            container.setVisible(True)
            self.hero_window._main_vertical_splitter.setSizes(
                self.hero_window.lower_dock_sizes()
            )
        terminal.switch_tab(TAB_OUTPUT)
        terminal.output_tab.show_source("Debug")

    def _stop_debug(self) -> None:
        active = getattr(self, "_active_debug_session", None)
        if active is not None and active.is_running():
            active.stop()
        self._active_debug_session = None

    def _continue_debug(self) -> None:
        active = getattr(self, "_active_debug_session", None)
        if active is not None and active.is_running():
            active.continue_execution()

    def _restart_debug(self) -> None:
        active = getattr(self, "_active_debug_session", None)
        if active is not None:
            active.restart()

    def _step_over(self) -> None:
        active = getattr(self, "_active_debug_session", None)
        if active is not None and active.is_running():
            active.step_over()

    def _step_into(self) -> None:
        active = getattr(self, "_active_debug_session", None)
        if active is not None and active.is_running():
            active.step_into()

    def _step_out(self) -> None:
        active = getattr(self, "_active_debug_session", None)
        if active is not None and active.is_running():
            active.step_out()

    def _on_debug_state_changed(self, *_args) -> None:
        """Refresh menu gating whenever the debug session changes state."""
        self._refresh_titlebar_state()

    def stop_all_debug_utils(self) -> None:
        """Terminate any active debug session and reset all debug UI."""
        active = getattr(self, "_active_debug_session", None)
        if active is not None:
            try:
                active.stop()
            except Exception:
                pass
            self._active_debug_session = None
