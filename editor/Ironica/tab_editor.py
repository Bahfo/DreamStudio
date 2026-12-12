"""
(C) COPYRIGHT - 2026 Gizmo Microsystems Cooperation - All Rights Reserved
Developed and Maintained Mainly by DreamStudio Maintainers and Contributors,
and Supervised by Gizmo Microsystems Co.
"""

from editor import *

from editor.widgets.QDreamTabEditor import QDreamTabEditor

logger = logging.getLogger(__name__)
from editor.utils.resource_path import resource_path
from editor.utils.platform_support import qss_path

from editor.Ironica.code_editor import CodeEditor
from editor.base.user.trial import FreeTrialWindow
from editor.base.user.whats_new import IDEStartPage
from editor.Ironica.process_manager import process_manager
from editor.Ironica.utils.minimap import MiniMapHostWidget
from android.compose_screen import composer_tab_title, is_composer_file
from android.compose_screen.ui_composer import UIComposer

EDITOR_HOST_TYPES = (MiniMapHostWidget, UIComposer)


def is_editor_host(widget: Optional[QWidget]) -> bool:
    """Return ``True`` when *widget* is a tab page that hosts a ``CodeEditor``.

    Args:
        widget: A tab page.

    Returns:
        Whether the page is a ``MiniMapHostWidget`` or a ``UIComposer``.
    """
    return isinstance(widget, EDITOR_HOST_TYPES)


def _webviewer_cls():
    """Lazy import of WebViewer to avoid early QtWebEngine init."""
    from editor.Ironica.supportive.web_browser import WebViewer

    return WebViewer


class DreamTabbedEditor(QDreamTabEditor):
    """Tab container that manages the lifecycle of ``CodeEditor`` widgets."""

    def __init__(self, _parent):
        super().__init__(_parent)

        self.setTabsClosable(True)
        self._parent = _parent
        self.currentDirectory = self._parent.currentDirectory
        self.opened_files: dict[str, int] = {}

        self.tab_counter = self.count()

        self._base_tab_style = """
        QTabWidget::pane {{
            border: none;
            background-color: transparent;
        }}
        QTabBar::tab {{
            padding: 6px 12px;
            margin-right: 2px;
        }}
        QTabBar::tab:selected {{
            color: {selected_color};
        }}
        QTabBar::close-button {{
            image: url({close_icon});
            background: transparent;
        }}"""
        self._apply_tab_style_from_palette()
        self.setStyleSheet("""QTabWidget::corner-widget {
            margin-right: -30px;
            padding: 0px;
        }""")

        self._close_interceptors = []
        self.tabCloseRequested.connect(self._on_close_requested)

        self.currentChanged.connect(self._on_editor_tab_changed)

        self._corner_container = QWidget()
        self._corner_layout = QHBoxLayout(self._corner_container)
        self._corner_layout.setContentsMargins(0, 0, 0, 0)
        self._corner_layout.setSpacing(4)

        # NOTE: previews are tracked by widget, not by tab index: indexes shift as other tabs close.
        self._preview_tabs: dict[str, QWidget] = {}
        self._preview_button = QPushButton()
        self._preview_button.setIcon(QIcon(resource_path("assets/menus/browser.png")))
        self._preview_button.setIconSize(QSize(20, 20))
        self._preview_button.setFixedSize(24, 24)
        self._preview_button.setToolTip("Open HTML Preview")
        self._preview_button.setStyleSheet(
            "QPushButton { background: rgba(128,128,128,40); "
            "border: none; border-radius: 4px; }"
            "QPushButton:hover { background: rgba(128,128,128,90); }"
        )
        self._preview_button.clicked.connect(self.open_preview_tab)
        self._preview_button.setVisible(False)
        self._corner_layout.addWidget(self._preview_button)

        self._minimap_visible = True
        self._minimap_toggle = QPushButton()
        self._minimap_toggle.setIcon(QIcon(resource_path("assets/editor/minimap.png")))
        self._minimap_toggle.setIconSize(QSize(20, 20))
        self._minimap_toggle.setFixedSize(24, 24)
        self._minimap_toggle.setCheckable(True)
        self._minimap_toggle.setChecked(True)
        self._minimap_toggle.setToolTip("Hide Minimap")
        self._minimap_toggle.clicked.connect(self._toggle_minimap)
        self._minimap_toggle.setVisible(False)
        self._corner_layout.addWidget(self._minimap_toggle)

        self.setCornerWidget(self._corner_container, Qt.Corner.TopRightCorner)

        self.currentChanged.connect(self._update_preview_button_visibility)
        try:
            self.tabBar().tabMoved.connect(self._on_tabs_reordered)
        except Exception:
            pass
        self.add_close_interceptor(self._on_preview_close_interceptor)

    def _apply_tab_style(self, selected_color: str) -> None:
        self.setStyleSheet(
            self._base_tab_style.format(
                selected_color=selected_color,
                close_icon=qss_path(resource_path("assets/menus/close_editor.png")),
            )
        )

    def _apply_tab_style_from_palette(self) -> None:
        color = self.palette().color(QPalette.ColorRole.WindowText).name()
        self._apply_tab_style(color)

    def _toggle_minimap(self) -> None:
        self._minimap_visible = not self._minimap_visible

        self._minimap_toggle.setChecked(self._minimap_visible)
        self._minimap_toggle.setToolTip(
            "Hide Minimap" if self._minimap_visible else "Show Minimap"
        )

        for i in range(self.count()):
            w = self.widget(i)
            if is_editor_host(w):
                w.set_minimap_visible(self._minimap_visible)

    def changeEvent(self, event) -> None:
        if event.type() in (
            QEvent.Type.StyleChange,
            QEvent.Type.PaletteChange,
        ):
            if getattr(self, "_in_change_event", False):
                return
            self._in_change_event = True
            try:
                self._apply_tab_style_from_palette()
            finally:
                self._in_change_event = False
        super().changeEvent(event)

    def _on_editor_tab_changed(self, index: int) -> None:
        """Update the status bar and route analysis focus on tab change."""
        self.return_file_info()
        # Only show minimap toggle when the current tab holds a CodeEditor
        code_editor = None
        if self.count() > 0 and index >= 0:
            widget = self.widget(index)
            code_editor = self._unwrap_code_editor(widget)
        should_show = code_editor is not None
        if self._minimap_toggle.isVisible() != should_show:
            self._minimap_toggle.setVisible(should_show)
            QTimer.singleShot(0, self.updateGeometry)

        for i in range(self.count()):
            widget = self.widget(i)
            code = self._unwrap_code_editor(widget)
            if code is not None:
                try:
                    code._dismiss_all_popups(force=True)
                except Exception:
                    pass
                if i != index:
                    code.set_analysis_active(False)

        code = None
        if 0 <= index < self.count():
            code = self._unwrap_code_editor(self.widget(index))
        if code is not None:
            process_manager.set_active(code._analysis_owner_id)
            code.set_analysis_active(True)
        else:
            process_manager.set_active(None)

    def _on_editor_dirty_changed_explicit(
        self, editor: QWidget, is_dirty: bool
    ) -> None:
        for i in range(self.count()):
            if self.widget(i) is editor:
                self.tabBar().mark_dirty(i, is_dirty)
                break
        try:
            from editor.utils.git_control.status_service import get_status_service

            reason = "editor:dirty_true" if is_dirty else "editor:dirty_false"
            get_status_service().request_scan(reason)
        except Exception:
            pass

    def _on_editor_dirty_changed(self, is_dirty: bool) -> None:
        editor = self.sender()
        if editor is None:
            return
        self._on_editor_dirty_changed_explicit(editor, is_dirty)
        try:
            from editor.utils.git_control.status_service import get_status_service

            reason = "editor:dirty_true" if is_dirty else "editor:dirty_false"
            get_status_service().request_scan(reason)
        except Exception:
            pass

    def _on_tabs_reordered(self, _from: int = -1, _to: int = -1) -> None:
        """Rebuild path→index maps after user drags tabs."""
        try:
            new_map: dict[str, int] = {}
            for i in range(self.count()):
                w = self.widget(i)
                fp = None
                if w is not None:
                    if hasattr(w, "editor") and hasattr(w.editor, "current_file_path"):
                        fp = w.editor.current_file_path
                    elif hasattr(w, "current_file_path"):
                        fp = w.current_file_path
                    if fp:
                        new_map[os.path.normpath(fp)] = i
            self.opened_files = new_map
        except Exception:
            pass

    def _update_preview_button_visibility(self, _idx: int = -1) -> None:
        """Show the preview button when any open tab is an HTML editor."""
        has_html = False
        for i in range(self.count()):
            code_editor = self._unwrap_code_editor(self.widget(i))
            if (
                code_editor is not None
                and getattr(code_editor, "current_lang", None) == "html"
            ):
                has_html = True
                break
        self._preview_button.setVisible(has_html)
        self._reposition_preview_button()

    def _reposition_preview_button(self) -> None:
        """Place the preview button at the top-right of the editor area."""
        if not self._preview_button.isVisible():
            return
        tab_bar_height = self.tabBar().height()
        btn_w = self._preview_button.width()
        x = self.width() - btn_w - 4
        self._preview_button.move(x, tab_bar_height + 4)
        self._preview_button.raise_()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._reposition_preview_button()

    def open_preview_tab(self) -> None:
        """Open or focus an HTML preview tab for the active editor."""
        index = self.currentIndex()
        if index < 0 or index >= self.count():
            return

        widget = self.widget(index)
        if isinstance(widget, _webviewer_cls()):
            return

        code_editor = self._unwrap_code_editor(widget)
        if code_editor is None:
            return
        if getattr(code_editor, "current_lang", None) != "html":
            return

        file_path = code_editor.current_file_path
        if not file_path:
            return

        norm_path = os.path.normcase(os.path.normpath(file_path))
        existing = self._preview_tabs.get(norm_path)
        if existing is not None:
            try:
                existing_index = self.indexOf(existing)
            except RuntimeError:
                existing_index = -1
            if existing_index >= 0:
                self.setCurrentIndex(existing_index)
                return
            del self._preview_tabs[norm_path]

        file_name = pathlib.Path(file_path).name
        preview = _webviewer_cls()(file_path, parent=self)
        preview.file_key = f"__preview_{norm_path}"

        index = self.addTab(preview, f"Preview: {file_name}")
        self.setCurrentIndex(index)
        self._preview_tabs[norm_path] = preview
        self._update_preview_button_visibility()

    def _on_preview_close_interceptor(self, index: int, editor) -> bool | None:
        """Clean up preview tracking when a preview tab is closed."""
        if isinstance(editor, _webviewer_cls()):
            for path, preview in list(self._preview_tabs.items()):
                if preview is editor:
                    del self._preview_tabs[path]
                    break
            self._update_preview_button_visibility()
        return None

    def set_font_size(self, value: int) -> None:
        """Propagate a font-size change to every open editor."""
        for i in range(self.count()):
            editor = self.widget(i)
            if editor and hasattr(editor, "font_size"):
                editor.font_size = value

    def set_editor_font_by_name(self, font_name: str, size: int = 10) -> None:
        """Set the monospace font across all code editors."""
        for i in range(self.count()):
            widget = self.widget(i)
            if isinstance(widget, CodeEditor):
                widget.set_editor_font(font_name)
                widget.font_size = size

    @staticmethod
    def _is_elf_binary(file_path: str) -> bool:
        """Return ``True`` when *file_path* is an ELF64 executable."""
        if not file_path or not os.path.isfile(file_path):
            return False
        try:
            from editor.Ironica.inspector.hex_view import is_elf_file

            if not is_elf_file(file_path):
                return False
            try:
                from editor.Ironica.inspector.binding import get_inspector

                return get_inspector().is_elf(file_path)
            except Exception:
                return True
        except Exception:
            return False

    def add_new_tab(self, widget: QWidget, title: str):
        """Constructs and adds an empty tab for later construction."""
        tab = widget(self)
        index = self.addTab(tab, title)
        self.setCurrentIndex(index)
        self.setFocus()

    def diffed_tab(
        self,
        left_widget: QWidget,
        right_widget: QWidget,
        title: str,
    ) -> QWidget:
        """
        Constructed a two parts tab, can be used to show diff changes.
        """
        main_widget = QWidget()
        index = self.addTab(main_widget, title)
        self.setCurrentIndex(index)
        self.setFocus()

        _layout = QVBoxLayout(main_widget)
        splitter = QSplitter(Qt.Orientation.Horizontal)

        splitter.addWidget(left_widget)
        splitter.addWidget(right_widget)

        _layout.addWidget(splitter)
        return main_widget

    def add_binary_editor(self, file_name: str, file_path: str):
        """Create a tab for a binary/ELF file in read-only hex mode."""
        key = self.resolve_key(file_path) if file_path else None
        if key and key in self.opened_files:
            index = self.opened_files[key]
            if index != -1 and index < self.count():
                self.setCurrentIndex(index)
                return self.widget(index)
            else:
                del self.opened_files[key]

        try:
            code_editor = CodeEditor(self, language=None)
            ok = code_editor.load_binary_file(file_path)
            if not ok:
                raise OSError("Failed to load binary file")
            new_editor = MiniMapHostWidget(code_editor, parent=self)
        except Exception as exc:
            logger.warning("Failed to load binary %s: %s", file_path, exc)
            try:
                from editor.utils.notifications.notification_manager import (
                    get_notification_manager,
                )

                get_notification_manager().add_error(
                    "Binary Open Failed",
                    f"Could not open binary '{file_name}': {exc}",
                    "Inspector",
                )
            except Exception:
                pass
            new_editor = FallBack(self)
            new_editor.setText(f"Failed to open binary file: {file_path}\n{exc}")

        code_editor = getattr(new_editor, "editor", None)
        if code_editor is not None:
            status = getattr(self._parent, "status_bar", None)
            if status is not None:
                start_handler = getattr(status, "start_analysis_spinner", None)
                finish_handler = getattr(status, "stop_analysis_spinner", None)
                if start_handler is not None:
                    code_editor.analysis_started.connect(start_handler)
                if finish_handler is not None:
                    code_editor.analysis_finished.connect(finish_handler)

        if isinstance(new_editor, MiniMapHostWidget):
            if hasattr(self._parent, "update_position_status"):
                new_editor.position_changed.connect(self._parent.update_position_status)

        if not key:
            key = f"__untitled_{id(new_editor)}"

        if file_name is None:
            file_name = f"untitled - {self.count()}"

        index = self.addTab(new_editor, file_name)
        self.setCurrentIndex(index)
        new_editor.file_key = key
        self.opened_files[key] = index
        if isinstance(new_editor, MiniMapHostWidget):
            new_editor.dirty_state_changed.connect(
                lambda is_dirty, ed=new_editor: self._on_editor_dirty_changed_explicit(
                    ed, is_dirty
                )
            )
        self.tabBar().rebuild_dirty_indices()
        if isinstance(new_editor, MiniMapHostWidget) and new_editor.isReadOnly():
            self.tabBar().mark_readonly(index, True)
        self.setFocus()
        if hasattr(self._parent, "update_editor_visibility"):
            self._parent.update_editor_visibility()
        logger.debug("Opened binary files: %s", self.opened_files)
        if hasattr(self._parent, "update_position_status"):
            self._parent.update_position_status()
        self.return_file_info()
        return new_editor

    @staticmethod
    def _is_fallback(widget) -> bool:
        """Return ``True`` if *widget* is a ``FallBack`` placeholder."""
        return isinstance(widget, FallBack)

    def add_new_editor(
        self,
        file_name=None,
        content="",
        language=None,
        file_path=None,
    ):
        """Create a new tab containing either a ``MiniMapHostWidget``
        (wrapping a ``CodeEditor``) or a ``FallBack`` placeholder."""
        key = self.resolve_key(file_path) if file_path else None

        if key and key in self.opened_files:
            index = self.opened_files[key]
            if index != -1 and index < self.count():
                self.setCurrentIndex(index)
                return self.widget(index)
            else:
                del self.opened_files[key]

        code_editor = None
        if file_path:
            if self._is_elf_binary(file_path):
                return self.add_binary_editor(
                    file_name=file_name or pathlib.Path(file_path).name,
                    file_path=file_path,
                )
            try:
                code_editor = CodeEditor(self, language=language)
                code_editor.load_from_file(file_path)
                if is_composer_file(file_path):
                    new_editor = UIComposer(code_editor, parent=self)
                    new_editor.set_minimap_visible(self._minimap_visible)
                else:
                    new_editor = MiniMapHostWidget(code_editor, parent=self)
                file_name = self.tab_title_for(file_path)
            except (UnicodeDecodeError, OSError, ValueError) as exc:
                logger.warning("Failed to load %s: %s", file_path, exc)
                new_editor = FallBack(self)
                new_editor.setText(content)
        else:
            code_editor = CodeEditor(self, language=language)
            code_editor.setText(content)
            code_editor.clear_dirty()
            new_editor = MiniMapHostWidget(code_editor, parent=self)

        if code_editor is not None:
            status = getattr(self._parent, "status_bar", None)
            if status is not None:
                start_handler = getattr(status, "start_analysis_spinner", None)
                finish_handler = getattr(status, "stop_analysis_spinner", None)
                if start_handler is not None:
                    code_editor.analysis_started.connect(start_handler)
                if finish_handler is not None:
                    code_editor.analysis_finished.connect(finish_handler)

        if is_editor_host(new_editor) and language:
            from editor.Ironica.language_engine import LanguageRegistry

            provider = LanguageRegistry.get_provider(language)
            if provider and provider.has_diagnostics():
                code_editor._diag_manager = provider.create_diagnostic_manager(
                    editor=code_editor,
                    file_path=file_path,
                    parent=code_editor,
                )

            if provider and provider.has_module_updates():
                code_editor._module_update_scanner = (
                    provider.create_module_update_scanner(
                        editor=code_editor,
                        file_path=file_path,
                        parent=code_editor,
                    )
                )

            if provider and hasattr(provider, "create_completion_manager"):
                code_editor._completion_manager = provider.create_completion_manager(
                    editor=code_editor,
                    file_path=file_path,
                    parent=code_editor,
                )
                self._schedule_completion_warmup(code_editor, file_path)

        if is_editor_host(new_editor):
            if hasattr(self._parent, "update_position_status"):
                new_editor.position_changed.connect(self._parent.update_position_status)

        if not key:
            key = f"__untitled_{id(new_editor)}"

        if file_name is None:
            file_name = f"untitled - {self.count()}"

        index = self.addTab(new_editor, file_name)
        self.setCurrentIndex(index)

        new_editor.file_key = key

        self.opened_files[key] = index

        if is_editor_host(new_editor):
            new_editor.dirty_state_changed.connect(
                lambda is_dirty, ed=new_editor: self._on_editor_dirty_changed_explicit(
                    ed, is_dirty
                )
            )

        self.tabBar().rebuild_dirty_indices()

        if is_editor_host(new_editor) and new_editor.isReadOnly():
            self.tabBar().mark_readonly(index, True)

        self.setFocus()
        if hasattr(self._parent, "update_editor_visibility"):
            self._parent.update_editor_visibility()

        logger.debug("Opened files: %s", self.opened_files)

        if hasattr(self._parent, "update_position_status"):
            self._parent.update_position_status()
        self.return_file_info()

        return new_editor

    @staticmethod
    def _schedule_completion_warmup(code_editor, file_path) -> None:
        """Prime completion caches once while the fresh tab is idle."""
        try:
            import weakref

            target = weakref.ref(code_editor)

            def _warm() -> None:
                editor = target()
                if editor is None:
                    return
                manager = getattr(editor, "_completion_manager", None)
                warmup = getattr(manager, "warmup", None)
                if not callable(warmup):
                    return
                if getattr(manager, "_request_counter", 1) != 0:
                    return
                try:
                    line, col = editor.getCursorPosition()
                    warmup(editor.text(), line, col, file_path)
                except Exception as exc:
                    logger.debug("completion warmup skipped: %s", exc)

            QTimer.singleShot(500, _warm)
        except Exception as exc:
            logger.debug("completion warmup not scheduled: %s", exc)

    def open_free_trial_tab(self) -> None:
        """
        Opens the tab responsible for subscriptions and free trials.
        """
        for i in range(self.count()):
            if isinstance(self.widget(i), FreeTrialWindow):
                self.setCurrentIndex(i)
                return

        tab = FreeTrialWindow(self)
        index = self.addTab(tab, "DreamStudio Subscriptions")
        self.setCurrentIndex(index)
        self.setFocus()

    def add_close_interceptor(self, callback) -> None:
        """Register a callback that is invoked before a tab is closed."""
        self._close_interceptors.append(callback)

    def remove_close_interceptor(self, callback) -> None:
        """Unregister a previously registered close interceptor."""
        if callback in self._close_interceptors:
            self._close_interceptors.remove(callback)

    def _on_close_requested(self, index: int) -> None:
        """Handle the ``tabCloseRequested`` signal."""
        editor = self.widget(index)
        if editor is None:
            return

        code_editor = self._unwrap_code_editor(editor)
        if code_editor is not None and code_editor.isModified():
            from editor.widgets.QExitDialog import UnsavedChangesDialog

            tab_name = self.tabText(index)
            dlg = UnsavedChangesDialog(parent=self, dirty_files=[tab_name])
            dlg.exec()
            choice = dlg.result

            if choice == UnsavedChangesDialog.RESULT_CANCEL:
                return
            if choice == UnsavedChangesDialog.RESULT_SAVE:
                try:
                    saved = code_editor.save()
                except Exception:
                    saved = False
                if not saved:
                    try:
                        from editor.utils.notifications.notification_manager import (
                            get_notification_manager,
                        )

                        get_notification_manager().add_error(
                            "Close",
                            f"Save failed for '{tab_name}'; tab left open.",
                            source="Editor",
                        )
                    except Exception:
                        pass
                    return

        self.close_editor(index)

    @staticmethod
    def _unwrap_code_editor(widget):
        """Delegate to shared ensure_inner helper."""
        try:
            from editor.Ironica.utils.minimap import ensure_inner

            return ensure_inner(widget)
        except Exception:
            return None

    def close_editor(self, index: int) -> None:
        """Close the tab at *index* and clean up all associated state."""
        editor = self.widget(index)
        if not editor:
            return

        code_editor = self._unwrap_code_editor(editor)

        for cb in self._close_interceptors:
            try:
                result = cb(index, editor)
                if result is False:
                    return
            except Exception as e:
                logger.debug("Close interceptor error: %s", e)

        closing_path = getattr(code_editor, "current_file_path", None)
        if closing_path:
            parent = self._parent
            while parent is not None:
                session = getattr(parent, "_active_debug_session", None)
                if session is not None:
                    if getattr(session, "file_path", None) == closing_path:
                        try:
                            session.stop()
                        except Exception:
                            pass
                        parent._active_debug_session = None
                    break
                parent = getattr(parent, "parent", lambda: None)()

        if isinstance(editor, UIComposer):
            try:
                editor.dispose()
            except Exception as exc:
                logger.debug("Composer dispose failed: %s", exc)

        if hasattr(editor, "dirty_state_changed"):
            try:
                editor.dirty_state_changed.disconnect()
            except (TypeError, RuntimeError):
                pass

        if hasattr(code_editor, "_diag_manager"):
            code_editor._diag_manager.shutdown()

        completion_manager = getattr(code_editor, "_completion_manager", None)
        if completion_manager is not None:
            try:
                completion_manager.shutdown()
            except Exception:
                pass

        if code_editor is not None:
            if hasattr(code_editor, "_analysis_manager"):
                try:
                    code_editor._analysis_manager.shutdown()
                except Exception:
                    pass
            for sig_name in ("analysis_started", "analysis_finished"):
                sig = getattr(code_editor, sig_name, None)
                if sig is not None:
                    try:
                        sig.disconnect()
                    except (TypeError, RuntimeError):
                        pass

        if code_editor is not None and hasattr(code_editor, "textChanged"):
            try:
                code_editor.textChanged.disconnect()
            except (TypeError, RuntimeError):
                pass

        if code_editor is not None and hasattr(code_editor, "_teardown_hover_engine"):
            try:
                code_editor._teardown_hover_engine()
            except Exception:
                pass

        key = getattr(editor, "file_key", None)
        if key and key in self.opened_files:
            del self.opened_files[key]

        self.removeTab(index)
        editor.deleteLater()
        self.tabBar().rebuild_dirty_indices()

        for k in list(self.opened_files.keys()):
            if self.opened_files[k] > index:
                self.opened_files[k] -= 1

        logger.debug("Opened files after close: %s", self.opened_files)

        if hasattr(self._parent, "update_editor_visibility"):
            self._parent.update_editor_visibility()

        win = self.window()
        if hasattr(win, "_defer_menu_sync"):
            win._defer_menu_sync()

    def close_tab(self) -> None:
        """Close the currently active tab."""
        index = self.currentIndex()
        if index < 0 or index >= self.count():
            return

        self.close_editor(index)
        if hasattr(self._parent, "update_editor_visibility"):
            self._parent.update_editor_visibility()

    def open_file(self) -> None:
        """Open a file chooser dialog and load the selected file."""
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Open File",
            self.currentDirectory,
            "All Supported Files "
            "(*.py *.pyw *.pyi *.txt *.json *.xml "
            "*.yaml *.yml *.md *.kv);;"
            "Python Files (*.py *.pyw *.pyi);;"
            "Kivy UI Files (*.kv);;"
            "Text/Config Files "
            "(*.txt *.json *.xml *.yaml *.yml);;"
            "All Files (*)",
        )

        if not file_path:
            return

        self.open_file_by_path(file_path)

    def open_file_by_path(self, file_path: str) -> None:
        """Open *file_path* in a new (or existing) tab."""
        file_name = pathlib.Path(file_path).name

        try:
            if self._is_elf_binary(file_path):
                self.add_binary_editor(file_name=file_name, file_path=file_path)
                return
            self.add_new_editor(
                file_name=file_name,
                file_path=file_path,
                language=self.set_language_for_file(file_path),
            )
        except Exception as e:
            logger.error("Open file by path failed: %s", e)
            try:
                from editor.utils.notifications.notification_manager import (
                    get_notification_manager,
                )

                get_notification_manager().add_error(
                    "Open File Failed",
                    f"Could not open '{file_name}': {e}",
                    "Explorer",
                )
            except Exception:
                pass

    def open_file_at_line(self, file_path: str, line: int) -> None:
        """Open *file_path* and jump its underlying editor to *line*."""
        file_name = pathlib.Path(file_path).name
        destination_line = max(0, int(line))

        try:
            self.add_new_editor(
                file_name=file_name,
                file_path=file_path,
                language=self.set_language_for_file(file_path),
            )
            editor = self.get_editor_for_path(file_path)
            if editor is None:
                return
            editor.setCursorPosition(destination_line, 0)
            editor.ensureLineVisible(destination_line)
            QTimer.singleShot(
                0,
                lambda e=editor: e.setFocus() if hasattr(e, "setFocus") else None,
            )
        except Exception as e:
            logger.error("Open file at line failed: %s", e)

    def get_editor_for_path(self, file_path: str):
        """Return the ``CodeEditor`` widget for *file_path*, or ``None``."""
        key = self.resolve_key(file_path)
        if key is None or key not in self.opened_files:
            return None

        index = self.opened_files[key]
        if index < 0 or index >= self.count():
            return None

        widget = self.widget(index)
        if widget is None:
            return None

        if is_editor_host(widget):
            return widget.editor

        if isinstance(widget, CodeEditor):
            return widget

        return None

    @staticmethod
    def set_language(lang: str):
        """Resolve a file extension to a language identifier."""
        from editor.Ironica.language_engine import LanguageRegistry

        return LanguageRegistry.get_language_by_extension(lang)

    @staticmethod
    def set_language_for_file(file_path: str):
        """Resolve a full file path to a language identifier."""
        from editor.Ironica.language_engine import LanguageRegistry

        return LanguageRegistry.get_language_for_file(file_path)

    def open_new_workspace(self, path: str) -> None:
        """Update the current working directory for the file chooser."""
        self.currentDirectory = path
        try:
            self._parent.currentDirectory = path
        except Exception:
            pass

    def tab_file_path(self, index: int) -> Optional[str]:
        """Return the file a tab shows, or ``None`` for untitled and non-file tabs.

        HTML preview tabs report the file they preview.

        Args:
            index: Tab index.

        Returns:
            The file path, or ``None``.
        """
        widget = self.widget(index)
        if widget is None:
            return None
        code_editor = self._unwrap_code_editor(widget)
        path = (
            getattr(code_editor, "current_file_path", None)
            if code_editor is not None
            else None
        )
        if path:
            return path
        key = getattr(widget, "file_key", "") or ""
        if key.startswith("__preview_"):
            return key[len("__preview_") :]
        if key and not key.startswith("__"):
            return key
        return None

    def close_tabs_for_path(self, path: str) -> int:
        """Close every tab showing *path*, or any file inside it when *path* is a folder.

        Used after a file or folder is deleted, so no tab keeps editing a file that no longer exists.
        The deletion was already confirmed by the user, so unsaved changes are not prompted for.

        Args:
            path: The deleted file or folder.

        Returns:
            The number of tabs closed.
        """
        target = self.resolve_key(os.path.abspath(path)) if path else None
        if not target:
            return 0
        prefix = target.rstrip(os.sep) + os.sep
        closed = 0
        for index in range(self.count() - 1, -1, -1):
            tab_path = self.tab_file_path(index)
            if not tab_path:
                continue
            key = self.resolve_key(os.path.abspath(tab_path))
            if key == target or key.startswith(prefix):
                self.close_editor(index)
                closed += 1
        if closed:
            logger.info("Closed %d tab(s) for deleted path %s", closed, path)
        return closed

    @staticmethod
    def tab_title_for(file_path: str) -> str:
        """Return the tab title for *file_path*.

        ``.kv`` files open in the UI Composer and are titled ``"UI Preview of <name>"``; every other file
        uses its base name.

        Args:
            file_path: The file shown by the tab.

        Returns:
            The title.
        """
        file_name = pathlib.Path(file_path).name
        return (
            composer_tab_title(file_name) if is_composer_file(file_path) else file_name
        )

    @staticmethod
    def resolve_key(file_path):
        """Normalise a file path for use as a dedup key."""
        if not file_path:
            return None
        return os.path.normcase(os.path.normpath(file_path))

    def save_current_file(self) -> None:
        """Save the currently active editor's buffer."""
        editor = self.currentWidget()
        if not editor or not hasattr(editor, "save"):
            return
        code_editor = self._unwrap_code_editor(editor) or editor
        if hasattr(code_editor, "isReadOnly") and code_editor.isReadOnly():
            return
        was_unsaved = not getattr(code_editor, "current_file_path", None)
        try:
            saved = code_editor.save()
        except Exception:
            logger.exception("Save failed for the active tab")
            saved = False
        if not saved:
            self.tabBar().rebuild_dirty_indices()
            return
        if was_unsaved and getattr(code_editor, "current_file_path", None):
            self._reopen_saved_tab(code_editor)
            return
        self.tabBar().rebuild_dirty_indices()

    def save_current_file_as(self) -> None:
        """Prompt for a new path and save the active editor."""
        editor = self.currentWidget()
        if not editor or not hasattr(editor, "save_as"):
            return
        code_editor = self._unwrap_code_editor(editor) or editor
        if hasattr(code_editor, "isReadOnly") and code_editor.isReadOnly():
            return
        old_path = getattr(code_editor, "current_file_path", None)
        try:
            saved = code_editor.save_as()
        except Exception:
            logger.exception("Save As failed for the active tab")
            saved = False
        if not saved:
            self.tabBar().rebuild_dirty_indices()
            return
        new_path = getattr(code_editor, "current_file_path", None)
        if new_path and new_path != old_path:
            self._reopen_saved_tab(code_editor)
            return
        self.tabBar().rebuild_dirty_indices()

    def _reopen_saved_tab(self, editor) -> None:
        """
        Close the current tab and re-open the file so that the tab title,
        icon, and dedup key reflect the saved path.
        """
        file_path = editor.current_file_path
        current_idx = self.currentIndex()
        self.close_editor(current_idx)
        self.add_new_editor(
            file_name=pathlib.Path(file_path).name,
            file_path=file_path,
            language=self.set_language_for_file(file_path),
        )

    def save_all_files(self) -> None:
        """Save every open editor that has a file path."""
        for i in range(self.count()):
            editor = self.widget(i)
            code_editor = self._unwrap_code_editor(editor) or editor
            if (
                code_editor
                and hasattr(code_editor, "save")
                and code_editor.current_file_path
                and not (
                    hasattr(code_editor, "isReadOnly") and code_editor.isReadOnly()
                )
            ):
                try:
                    code_editor.save()
                except Exception:
                    logger.exception("Save-all failed for tab %d", i)
        self.tabBar().rebuild_dirty_indices()

    def return_file_info(self) -> None:
        """
        Push the active editor's EOL and indentation info to the status bar.
        """
        if not hasattr(self._parent, "_get_current_editor"):
            return
        editor = self._parent._get_current_editor()
        if editor is None:
            return

        from PyQt6.Qsci import QsciScintilla

        eol_mode = editor.eol_mode()
        if eol_mode == QsciScintilla.EolMode.EolWindows:
            line_ending = "CRLF"
        elif eol_mode == QsciScintilla.EolMode.EolMac:
            line_ending = "CR"
        else:
            line_ending = "LF"

        tab_width = editor.indentation_width()
        uses_tabs = editor.uses_tabs()

        if uses_tabs:
            indentation_width = "Tabs"
        else:
            indentation_width = f"{tab_width}"

        status = self._parent.status_bar
        if status is not None:
            status.EOL.setText(f"{line_ending}")
            status.spacing_options.setText(f"Indent {indentation_width} Spaces")

    def format_current_file(self) -> None:
        """Delegate formatting to the active editor's language provider."""
        editor = self.currentWidget()
        if editor and hasattr(editor, "format_current_file"):
            code = self._unwrap_code_editor(editor) or editor
            if hasattr(code, "isReadOnly") and code.isReadOnly():
                return
            editor.format_current_file()

    def _make_file_readonly(self):
        current_tab = self.currentWidget()
        if current_tab is None:
            return
        code_editor = self._unwrap_code_editor(current_tab)
        target = code_editor if code_editor is not None else current_tab
        if hasattr(target, "make_file_readonly"):
            target.make_file_readonly()


class FallBack(QWidget):
    """Fallback frame for unsupported file types."""

    def __init__(self, _parent=None):
        super().__init__(_parent)

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._layout.setSpacing(12)

        self.icon_label = QLabel()
        icon = self.style().standardIcon(QStyle.StandardPixmap.SP_MessageBoxWarning)
        self.icon_label.setPixmap(icon.pixmap(64, 64))
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.page_label = QLabel(
            "This file cannot be opened because it uses unsupported data types."
        )
        self.page_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.page_label.setWordWrap(True)
        self.page_label.setMinimumSize(400, 100)

        self.action_button = QPushButton("Open Anyway")
        self.action_button.setFixedWidth(160)

        self._layout.addWidget(self.icon_label)
        self._layout.addWidget(self.page_label)
        self._layout.addWidget(
            self.action_button,
            alignment=Qt.AlignmentFlag.AlignCenter,
        )

    def setText(self, text: str) -> None:
        self.page_label.setText(text)
