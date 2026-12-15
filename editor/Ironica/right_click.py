from editor import *
from editor.utils.shortcuts.manager import apply_action_shortcut
from editor.utils.shortcuts.registry import get_shortcut_registry
from editor.utils.shortcuts.editor_commands import add_line_comment, remove_line_comment

class RightClickMenu(QMenu):
    """A custom menu dedicated for Ironica with right-aligned shortcuts and custom width."""

    def __init__(self, parent=None):
        super().__init__(parent)

        self._actions = {}
        self._submenus: dict = {}

        self.setStyleSheet("""
            QMenu {
                min-width: 260px;
                padding: 4px;
            }
            QMenu::item {
                padding: 6px 24px 6px 12px;
                margin: 2px 0px;
            }
        """)

        self.build_actions()
        self.aboutToShow.connect(self._refresh_action_states)

    def _editor(self):
        """Return the parent CodeEditor, or None if unavailable."""
        return self.parent() if self.parent() else None

    def build_actions(self):
        """Build the menu: clipboard actions on top, everything else grouped in submenus."""

        def item(label: str, action, key: str) -> dict:
            return {"label": label, "action": action, "key": key}

        layout = [
            item("Cut", self.cut, "cut"),
            item("Copy", self.copy, "copy"),
            item("Paste", self.paste, "paste"),
            None,
            (
                "Go To",
                "goto",
                [
                    item("Go to Definition", self.go_to_definition, "go_to_definition"),
                    item("Go to Declaration", self.go_to_declaration, "go_to_declaration"),
                    item(
                        "Go to Implementation", self.go_to_implementation, "go_to_implementation"
                    ),
                    item("Find References", self.find_references, "find_references"),
                    None,
                    item("Go to Usage", self.go_to_usage, "go_to_usage"),
                ],
            ),
            (
                "Find",
                "find",
                [
                    item("Find and Replace", self.find_and_replace, "find_and_replace"),
                    item("Find Usages", self.find_usages, "find_usages"),
                ],
            ),
            (
                "Edit",
                "edit",
                [
                    item("Undo", self.undo_action, "undo"),
                    item("Redo", self.redo_action, "redo"),
                    None,
                    item("Comment Current Line", self.comment_current_line, "comment"),
                    item("Uncomment Current Line", self.uncomment_current_line, "uncomment"),
                    None,
                    item("Format Code", self.format_code, "format_code"),
                ],
            ),
            (
                "Folding",
                "folding",
                [
                    item("Expand All Folds", self.expand_all_folds, "expand_all_folds"),
                    item("Collapse All Folds", self.collapse_all_folds, "collapse_all_folds"),
                    None,
                    item("Expand Current Fold", self.expand_current_fold, "expand_current_fold"),
                    item(
                        "Collapse Current Fold",
                        self.collapse_current_fold,
                        "collapse_current_fold",
                    ),
                ],
            ),
            (
                "File",
                "file",
                [
                    item("Copy File Path", self.copy_file_path, "copy_file_path"),
                    item("Rename Current File", self.rename_current_file, "rename_current_file"),
                    item("Make File Read-Only", self.make_file_read_only, "make_file_read_only"),
                ],
            ),
            None,
            (
                "A.I",
                "ai",
                [
                    item("Add File to Chat", self.add_file_to_chat, "add_file_to_chat"),
                    item("Ask A.I to Analyze File", self.ask_ai_to_analyze_file, "ask_ai"),
                ],
            ),
        ]

        registry = get_shortcut_registry()
        for entry in layout:
            if entry is None:
                self.addSeparator()
            elif isinstance(entry, tuple):
                title, key, children = entry
                submenu = self.addMenu(title)
                submenu.setObjectName(f"EditorContextMenu_{key}")
                self._submenus[key] = submenu
                for child in children:
                    self._add_item(submenu, child, registry)
            else:
                self._add_item(self, entry, registry)

    def _add_item(self, menu: QMenu, entry, registry) -> None:
        """Add one action (or separator) to *menu*.

        Args:
            menu: The menu or submenu receiving the item.
            entry: ``{"label", "action", "key"}`` mapping, or ``None`` for a separator.
            registry: Shortcut catalogue providing the displayed keys.
        """
        if entry is None:
            menu.addSeparator()
            return
        qaction = menu.addAction(entry["label"])
        apply_action_shortcut(qaction, registry.for_context_menu(entry["key"]))
        if entry["action"] is not None:
            qaction.triggered.connect(entry["action"])
        self._actions[entry["key"]] = qaction

    def _refresh_action_states(self):
        """Enable or disable actions based on the current editor state."""
        editor = self._editor()
        if editor is None:
            return

        has_selection = editor.hasSelectedText()
        can_undo = editor.isUndoAvailable()
        can_redo = editor.isRedoAvailable()
        has_clipboard = bool(QApplication.clipboard().text())
        provider = editor.current_provider
        has_provider = provider is not None

        def supports(capability: str) -> bool:
            """Return whether the provider declares *capability* (as the menu bar checks)."""
            return has_provider and bool(getattr(provider, capability, lambda: False)())

        has_file = bool(editor.current_file_path)
        has_folds = hasattr(editor, "_fold_manager") and editor._fold_manager is not None
        is_readonly = editor.isReadOnly() if hasattr(editor, "isReadOnly") else False

        self._set_enabled("go_to_definition", has_provider)
        self._set_enabled("go_to_declaration", supports("supports_declaration"))
        self._set_enabled("go_to_implementation", supports("supports_implementation"))
        self._set_enabled("find_references", supports("supports_references"))
        self._set_enabled("undo", can_undo and not is_readonly)
        self._set_enabled("redo", can_redo and not is_readonly)
        self._set_enabled("cut", has_selection and not is_readonly)
        self._set_enabled("copy", has_selection)
        self._set_enabled("copy_file_path", has_file)
        self._set_enabled("paste", has_clipboard and not is_readonly)
        self._set_enabled("make_file_read_only", has_file)
        self._set_enabled("rename_current_file", has_file and not is_readonly)
        self._set_enabled("expand_all_folds", has_folds)
        self._set_enabled("collapse_all_folds", has_folds)
        self._set_enabled("expand_current_fold", has_folds)
        self._set_enabled("collapse_current_fold", has_folds)
        self._set_enabled("comment", not is_readonly)
        self._set_enabled("uncomment", not is_readonly)
        self._set_enabled("format_code", not is_readonly)
        self._set_enabled("go_to_usage", bool(editor.text().strip()))
        self._set_enabled("find_usages", supports("supports_references"))
        self._set_enabled("add_file_to_chat", False)
        self._set_enabled("ask_ai", False)
        for submenu in self._submenus.values():
            available = any(
                action.isEnabled() for action in submenu.actions() if not action.isSeparator()
            )
            submenu.menuAction().setEnabled(available)

    def _set_enabled(self, key, enabled):
        action = self._actions.get(key)
        if action is not None:
            action.setEnabled(enabled)


    def go_to_definition(self):
        editor = self._editor()
        if editor:
            editor.execute_goto_definition()

    def go_to_declaration(self):
        editor = self._editor()
        if editor:
            editor.execute_goto_declaration()

    def go_to_implementation(self):
        editor = self._editor()
        if editor:
            editor.execute_goto_implementation()

    def find_references(self):
        editor = self._editor()
        if editor:
            editor.execute_find_references()

    def go_to_usage(self):
        """Select the next usage of the identifier under the cursor in this file."""
        editor = self._editor()
        if editor is None:
            return
        from editor.Ironica.api import EditorAPI

        if EditorAPI(editor).goto_usage():
            return
        from editor.utils.notifications.notification_manager import get_notification_manager

        get_notification_manager().add_info(
            "Go to Usage",
            "The cursor is not on an identifier that is used elsewhere in this file.",
            "Editor",
        )


    def undo_action(self):
        editor = self._editor()
        if editor and hasattr(editor, "isReadOnly") and editor.isReadOnly():
            return
        if editor and editor.isUndoAvailable():
            editor.undo()

    def redo_action(self):
        editor = self._editor()
        if editor and hasattr(editor, "isReadOnly") and editor.isReadOnly():
            return
        if editor and editor.isRedoAvailable():
            editor.redo()

    def cut(self):
        editor = self._editor()
        if editor and hasattr(editor, "isReadOnly") and editor.isReadOnly():
            return
        if editor and editor.hasSelectedText():
            editor.cut()

    def copy(self):
        editor = self._editor()
        if editor and editor.hasSelectedText():
            editor.copy()

    def copy_file_path(self):
        editor = self._editor()
        if editor and editor.current_file_path:
            QApplication.clipboard().setText(editor.current_file_path)

    def paste(self):
        editor = self._editor()
        if editor and hasattr(editor, "isReadOnly") and editor.isReadOnly():
            return
        if editor:
            editor.paste()


    def make_file_read_only(self):
        editor = self._editor()
        if editor:
            editor.make_file_readonly()

    def find_and_replace(self):
        editor = self._editor()
        if editor is None:
            return
        win = editor.window()
        if hasattr(win, "_toggle_search_widget"):
            win._toggle_search_widget()

    def find_usages(self):
        """Ask the language provider for every reference to the symbol under the cursor."""
        editor = self._editor()
        if editor:
            editor.execute_find_references()

    def rename_current_file(self):
        editor = self._editor()
        if editor is None or not editor.current_file_path:
            return
        if hasattr(editor, "isReadOnly") and editor.isReadOnly():
            return
        from editor.utils.explorer.api import ExplorerAPI

        result = ExplorerAPI.rename_item(parent=editor, path=editor.current_file_path)
        if result:
            try:
                from editor.utils.git_control.status_service import get_status_service

                get_status_service().request_scan("editor:rename_current_file")
            except Exception:
                pass


    def expand_all_folds(self):
        editor = self._editor()
        if editor and hasattr(editor, "_fold_manager") and editor._fold_manager:
            editor._fold_manager.expand_all()

    def collapse_all_folds(self):
        editor = self._editor()
        if editor and hasattr(editor, "_fold_manager") and editor._fold_manager:
            editor._fold_manager.collapse_all()

    def expand_current_fold(self):
        editor = self._editor()
        if editor is None or not hasattr(editor, "_fold_manager"):
            return
        fm = editor._fold_manager
        if fm is None:
            return
        line, _ = editor.getCursorPosition()
        region = fm.get_region_at_line(line)
        if region is not None:
            fm.expand_region(region)

    def collapse_current_fold(self):
        editor = self._editor()
        if editor is None or not hasattr(editor, "_fold_manager"):
            return
        fm = editor._fold_manager
        if fm is None:
            return
        line, _ = editor.getCursorPosition()
        region = fm.get_region_at_line(line)
        if region is not None:
            fm.collapse_region(region)


    def format_code(self):
        editor = self._editor()
        if editor and hasattr(editor, "isReadOnly") and editor.isReadOnly():
            return
        if editor:
            editor.format_current_file()

    def comment_current_line(self):
        """Comment the selected lines, or the cursor line, with the language's markers."""
        add_line_comment(self._editor())

    def uncomment_current_line(self):
        """Uncomment the selected lines, or the cursor line, using the language's markers."""
        remove_line_comment(self._editor())


    def add_file_to_chat(self):
        pass

    def ask_ai_to_analyze_file(self):
        pass
