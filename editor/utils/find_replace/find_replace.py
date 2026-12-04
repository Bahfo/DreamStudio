"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Find/Replace popup for solution-wide search: scoped search (document, open documents, directory,
project), file and folder filters, grouped results with line/column positions, and a live
replacement preview before Replace All is applied.
"""

from editor import *

from editor.base.window_frame import bind_popup_to_anchor
from editor.utils.find_replace.results_view import (
    KIND_MESSAGE,
    ROLE_COLUMN,
    ROLE_KEY,
    ROLE_KIND,
    ROLE_LINE,
    ROLE_OCCURRENCE,
    ROLE_PATH,
    SearchResultsList,
)
from editor.utils.find_replace.search_engine import (
    DEFAULT_IGNORED_DIRS,
    MAX_FILE_BYTES,
    SCOPE_DIRECTORY,
    SCOPE_DOCUMENT,
    SCOPE_OPEN_DOCUMENTS,
    SCOPE_PROJECT,
    PathFilter,
    SearchOptions,
    SearchRequest,
    SearchTarget,
    SearchWorker,
    compile_pattern,
    path_key,
    replace_in_text,
    split_patterns,
)

logger = logging.getLogger(__name__)

__all__ = ["FindReplace", "DEFAULT_IGNORED_DIRS"]

SCOPE_LABELS = (
    (SCOPE_DOCUMENT, "Document", "Search the currently opened document"),
    (SCOPE_OPEN_DOCUMENTS, "Open Documents", "Search every currently opened document"),
    (SCOPE_DIRECTORY, "Directory", "Search the folder of the current document"),
    (SCOPE_PROJECT, "Project", "Search the entire project"),
)

TIP_TEXT = "TIP: Type to search, navigate by keyboard arrows."


class FindReplace(QFrame):
    """A global find and replace popup resembling modern IDE structure.

    Attributes:
        current_directory: Project root searched by the Project scope.
        searchWorker: The running background search, if any.
        results_list: Grouped results (file rows and occurrence rows).
        scope_buttons: Scope id to its checkable button.
    """

    SEARCH_DEBOUNCE_MS = 300
    RESULTS_MAX_ROWS = 16

    def __init__(self, hanging_widget, current_directory, parent=None):
        """Initializes the FindReplace popup.

        Args:
            hanging_widget: Widget the popup hangs below.
            current_directory: Project root.
            parent: The DreamStudio main window.
        """
        super().__init__(parent=parent)

        # NOTE: Popup flag makes it act like a menu (auto-closes on click away)
        self.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("FindReplaceMenu")
        self.setFixedWidth(680)

        self._parent = parent
        self._hang_widget = hanging_widget
        self.current_directory = current_directory
        self.searchWorker: Optional[SearchWorker] = None
        self._retired_workers: set[SearchWorker] = set()
        self._untitled_editors: dict[str, QWidget] = {}
        self._replace_touched = False
        self._last_scope_label = ""

        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(self.SEARCH_DEBOUNCE_MS)
        self._search_timer.timeout.connect(self.start_search)

        self._build_ui()
        self._connect_signals()

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------

    def _build_ui(self):
        """Builds the internal UI components directly into the frame's layout."""
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(12, 12, 12, 12)
        main_layout.setSpacing(8)

        search_row = QHBoxLayout()
        search_row.setSpacing(4)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search in Solution")
        search_row.addWidget(self.search_input)

        self.btn_clear = QPushButton("✕")
        self.btn_clear.setFixedSize(24, 24)
        self.btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear.setToolTip("Clear results and inputs")
        self.btn_clear.setObjectName("btnClear")
        search_row.addWidget(self.btn_clear)

        main_layout.addLayout(search_row)

        options_layout = QHBoxLayout()
        options_layout.setContentsMargins(0, 0, 0, 4)
        options_layout.setSpacing(6)

        self.btn_match_case = QPushButton("Aa")
        self.btn_match_case.setToolTip("Match Case")
        self.btn_match_word = QPushButton('""')
        self.btn_match_word.setToolTip("Match Whole Word")
        self.btn_regex = QPushButton(".*")
        self.btn_regex.setToolTip("Use Regular Expression")

        for btn in (self.btn_match_case, self.btn_match_word, self.btn_regex):
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            options_layout.addWidget(btn)

        options_layout.addStretch()
        main_layout.addLayout(options_layout)

        self.replace_container = QFrame()
        self.replace_container.setObjectName("replaceContainer")
        rc_layout = QHBoxLayout(self.replace_container)
        rc_layout.setContentsMargins(2, 2, 4, 2)
        rc_layout.setSpacing(4)

        self.replace_input = QLineEdit()
        self.replace_input.setPlaceholderText("Replace with")
        self.replace_input.setObjectName("replaceInput")

        self.btn_replace_all = QPushButton("Replace All")
        self.btn_replace_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_replace_all.setObjectName("btnReplaceAll")

        rc_layout.addWidget(self.replace_input)
        rc_layout.addWidget(self.btn_replace_all)
        main_layout.addWidget(self.replace_container)

        main_layout.addLayout(self._build_scope_row())

        self.btn_toggle_filters = QPushButton("▾ Filters")
        self.btn_toggle_filters.setCheckable(True)
        self.btn_toggle_filters.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_filters.setObjectName("filterToggle")
        main_layout.addWidget(self.btn_toggle_filters)

        self.filters_container = QWidget()
        self.filters_container.setObjectName("findFiltersContainer")
        f_layout = QGridLayout(self.filters_container)
        f_layout.setContentsMargins(8, 0, 0, 0)
        f_layout.setHorizontalSpacing(6)
        f_layout.setVerticalSpacing(6)

        self.include_input = QLineEdit()
        self.include_input.setPlaceholderText("Files to include (e.g. *.py, *.json)")
        self.exclude_input = QLineEdit()
        self.exclude_input.setPlaceholderText(
            "Files to exclude (e.g. *test*, *.min.js)"
        )
        self.folder_include_input = QLineEdit()
        self.folder_include_input.setPlaceholderText(
            "Folders to include (e.g. src, editor/utils)"
        )
        self.folder_exclude_input = QLineEdit()
        self.folder_exclude_input.setPlaceholderText(
            "Folders to exclude (e.g. tests, build)"
        )

        f_layout.addWidget(self.include_input, 0, 0)
        f_layout.addWidget(self.exclude_input, 0, 1)
        f_layout.addWidget(self.folder_include_input, 1, 0)
        f_layout.addWidget(self.folder_exclude_input, 1, 1)
        self.filters_container.setVisible(False)
        main_layout.addWidget(self.filters_container)

        self.btn_toggle_filters.toggled.connect(self._on_filters_toggled)

        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        separator.setObjectName("menuSeparator")
        main_layout.addWidget(separator)

        self.tip_label = QLabel(TIP_TEXT)
        self.tip_label.setObjectName("tipLabel")
        self.tip_label.setWordWrap(True)
        main_layout.addWidget(self.tip_label)

        self.results_list = SearchResultsList()
        self.results_list.root = self.current_directory or ""
        self.results_list.setVisible(False)
        main_layout.addWidget(self.results_list)

    def _build_scope_row(self) -> QHBoxLayout:
        """Build the exclusive scope selector (Project is checked by default).

        Returns:
            The row layout.
        """
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)

        label = QLabel("Scope:")
        label.setObjectName("findScopeLabel")
        row.addWidget(label)

        self.scope_group = QButtonGroup(self)
        self.scope_group.setExclusive(True)
        self.scope_buttons: dict[str, QPushButton] = {}
        for scope, text, tooltip in SCOPE_LABELS:
            btn = QPushButton(text)
            btn.setObjectName("scopeButton")
            btn.setCheckable(True)
            btn.setToolTip(tooltip)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.scope_group.addButton(btn)
            self.scope_buttons[scope] = btn
            row.addWidget(btn)
        self.scope_buttons[SCOPE_PROJECT].setChecked(True)
        row.addStretch(1)
        return row

    def _on_filters_toggled(self, checked: bool):
        """Handles the expansion of the filter UI and resizes the popup window."""
        self.filters_container.setVisible(checked)
        self.btn_toggle_filters.setText("▴ Filters" if checked else "▾ Filters")
        self.adjustSize()

    def _show(self, event=None):
        """Displays the popup precisely below the hanging widget."""
        corner_left = self._hang_widget.rect().bottomLeft()
        global_pos = self._hang_widget.mapToGlobal(corner_left)
        bind_popup_to_anchor(self, self._hang_widget)
        self.move(global_pos)
        self.show()
        self.search_input.setFocus()

    def _connect_signals(self):
        """Connect UI events to the search logic."""
        self.search_input.returnPressed.connect(self.start_search)
        self.search_input.textChanged.connect(lambda _text: self._search_timer.start())
        self.search_input.installEventFilter(self)
        self.btn_clear.clicked.connect(self._clear_all)
        self.results_list.itemActivated.connect(self._on_result_clicked)
        self.btn_replace_all.clicked.connect(self._do_replace_all)
        self.replace_input.textChanged.connect(self._on_replace_text_changed)
        for btn in (self.btn_match_case, self.btn_match_word, self.btn_regex):
            btn.toggled.connect(lambda _checked: self._schedule_research())
        self.scope_group.buttonToggled.connect(
            lambda _btn, checked: checked and self._schedule_research()
        )
        for field in (
            self.include_input,
            self.exclude_input,
            self.folder_include_input,
            self.folder_exclude_input,
        ):
            field.textChanged.connect(lambda _text: self._schedule_research())

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        """Move keyboard focus from the search field into the results with the Down arrow.

        Args:
            obj: Watched object.
            event: Delivered event.

        Returns:
            ``True`` when the key was consumed.
        """
        if (
            obj is self.search_input
            and event.type() == QEvent.Type.KeyPress
            and event.key() == Qt.Key.Key_Down
            and self.results_list.isVisible()
        ):
            for row in range(self.results_list.count()):
                item = self.results_list.item(row)
                if item.data(ROLE_KIND) != KIND_MESSAGE and not item.isHidden():
                    self.results_list.setCurrentRow(row)
                    break
            self.results_list.setFocus()
            return True
        return super().eventFilter(obj, event)

    def _schedule_research(self) -> None:
        """Re-run the search shortly after an option, scope or filter changed."""
        if self.search_input.text():
            self._search_timer.start()

    # ------------------------------------------------------------------
    # Scope
    # ------------------------------------------------------------------

    def current_scope(self) -> str:
        """Return the checked scope id."""
        for scope, btn in self.scope_buttons.items():
            if btn.isChecked():
                return scope
        return SCOPE_PROJECT

    def set_scope(self, scope: str) -> None:
        """Check the button of *scope*.

        Args:
            scope: One of the ``SCOPE_*`` ids.
        """
        btn = self.scope_buttons.get(scope)
        if btn is not None:
            btn.setChecked(True)

    def _tabs(self):
        """Return the main window's editor tab widget, or ``None``."""
        parent = self._parent
        tabs = getattr(parent, "tab_editors", None)
        if tabs is None:
            try:
                tabs = parent.hero_window._text_editor_center.tabs
            except AttributeError:
                return None
        return tabs

    @staticmethod
    def _unwrap(widget):
        """Return the ``CodeEditor`` hosted by a tab page, or ``None``."""
        from editor.Ironica.code_editor import CodeEditor
        from editor.Ironica.tab_editor import is_editor_host

        if widget is None:
            return None
        if is_editor_host(widget):
            return widget.editor
        if isinstance(widget, CodeEditor):
            return widget
        return None

    def _open_documents(self) -> list[tuple[QWidget, Optional[str], str]]:
        """Return every open code editor as ``(editor, path or None, tab title)``."""
        tabs = self._tabs()
        if tabs is None:
            return []
        documents = []
        for index in range(tabs.count()):
            editor = self._unwrap(tabs.widget(index))
            if editor is None:
                continue
            path = getattr(editor, "current_file_path", None) or None
            documents.append((editor, path, tabs.tabText(index)))
        return documents

    def _current_document(self) -> tuple[Optional[QWidget], Optional[str], str]:
        """Return the active editor as ``(editor, path or None, tab title)``."""
        tabs = self._tabs()
        if tabs is None:
            return None, None, ""
        editor = self._unwrap(tabs.currentWidget())
        if editor is None:
            return None, None, ""
        path = getattr(editor, "current_file_path", None) or None
        return editor, path, tabs.tabText(tabs.currentIndex())

    @staticmethod
    def _is_dirty(editor) -> bool:
        """Return ``True`` when *editor* holds unsaved changes."""
        try:
            check = getattr(editor, "is_dirty", None)
            if callable(check):
                return bool(check())
            return bool(getattr(editor, "_is_dirty", False))
        except RuntimeError:
            return False

    def _document_target(self, editor, path: Optional[str], title: str) -> SearchTarget:
        """Return a search target reading *editor*'s buffer."""
        if path:
            return SearchTarget(
                key=path_key(path), display_path=path, text=editor.text()
            )
        key = f"untitled:{id(editor)}"
        self._untitled_editors[key] = editor
        return SearchTarget(
            key=key, display_path=title or "Untitled", text=editor.text()
        )

    def _relative(self, path: str) -> str:
        """Return *path* relative to the project root with ``/`` separators."""
        root = self.current_directory or ""
        if root:
            try:
                rel = os.path.relpath(path, root)
                if not rel.startswith(".."):
                    return rel.replace(os.sep, "/")
            except ValueError:
                pass
        return os.path.basename(path)

    def _directory_scope_root(self) -> str:
        """Return the folder of the active document, falling back to the project root."""
        _editor, path, _title = self._current_document()
        if path and os.path.isdir(os.path.dirname(path)):
            return os.path.dirname(path)
        return self.current_directory or ""

    def _build_request(self, options: SearchOptions) -> Optional[SearchRequest]:
        """Translate the checked scope into a search request.

        Args:
            options: The query.

        Returns:
            The request, or ``None`` when the scope has nothing to search (reported in the UI).
        """
        self._untitled_editors.clear()
        scope = self.current_scope()
        request = SearchRequest(options=options)

        if scope == SCOPE_DOCUMENT:
            editor, path, title = self._current_document()
            if editor is None:
                self._report_empty_scope("No document is open.")
                return None
            request.targets.append(self._document_target(editor, path, title))
            self._last_scope_label = f"in {os.path.basename(path) if path else title}"
            return request

        if scope == SCOPE_OPEN_DOCUMENTS:
            documents = self._open_documents()
            if not documents:
                self._report_empty_scope("No documents are open.")
                return None
            path_filter = PathFilter(options)
            for editor, path, title in documents:
                rel = self._relative(path) if path else (title or "Untitled")
                if path_filter.search_file(rel):
                    request.targets.append(self._document_target(editor, path, title))
            self._last_scope_label = "in open documents"
            return request

        root = (
            self._directory_scope_root()
            if scope == SCOPE_DIRECTORY
            else self.current_directory or ""
        )
        if not root or not os.path.isdir(root):
            self._report_empty_scope("Invalid search directory.")
            return None
        request.roots.append(root)
        for editor, path, _title in self._open_documents():
            if path and self._is_dirty(editor):
                request.overrides[path_key(path)] = editor.text()
        if scope == SCOPE_DIRECTORY:
            self._last_scope_label = (
                f"in {self._relative(root) or os.path.basename(root)}/"
            )
        else:
            self._last_scope_label = "in project"
        return request

    def _report_empty_scope(self, message: str) -> None:
        """Show *message* as the only result row."""
        self.results_list.clear_results()
        self.results_list.add_message(message)
        self.results_list.setVisible(True)
        self.tip_label.setText(message)
        self._update_results_height()

    # ------------------------------------------------------------------
    # Search
    # ------------------------------------------------------------------

    def search_options(self) -> SearchOptions:
        """Return the query described by the inputs and toggles."""
        return SearchOptions(
            term=self.search_input.text(),
            match_case=self.btn_match_case.isChecked(),
            match_word=self.btn_match_word.isChecked(),
            is_regex=self.btn_regex.isChecked(),
            file_includes=tuple(split_patterns(self.include_input.text())),
            file_excludes=tuple(split_patterns(self.exclude_input.text())),
            folder_includes=tuple(split_patterns(self.folder_include_input.text())),
            folder_excludes=tuple(split_patterns(self.folder_exclude_input.text())),
        )

    def _retire_worker(self) -> None:
        """Cancel the running search without blocking; it is released once it stops."""
        worker = self.searchWorker
        self.searchWorker = None
        if worker is None:
            return
        worker.cancel()
        self._retired_workers.add(worker)

    def _on_worker_stopped(self, worker: SearchWorker) -> None:
        """Release a worker whose thread has ended.

        NOTE: every Python reference is dropped before ``deleteLater`` so nothing touches the
        worker once its C++ object is gone.
        """
        self._retired_workers.discard(worker)
        if self.searchWorker is worker:
            self.searchWorker = None
        worker.deleteLater()

    def start_search(self):
        """Start a background search for the current query and scope."""
        self._search_timer.stop()
        term = self.search_input.text()
        self._retire_worker()
        if not term:
            self.results_list.clear_results()
            self.results_list.setVisible(False)
            self.tip_label.setText(TIP_TEXT)
            self._update_results_height()
            return

        options = self.search_options()
        self.results_list.root = self.current_directory or ""
        request = self._build_request(options)
        if request is None:
            return

        self.results_list.clear_results()
        self.results_list.setVisible(True)
        self.results_list.add_message(f"Searching for '{term}'...")
        self._refresh_preview()
        self._update_results_height()

        worker = SearchWorker(request)
        worker.file_matched.connect(
            lambda key, path, found, w=worker: self._on_file_matched(
                w, key, path, found
            )
        )
        worker.search_finished.connect(
            lambda total, files, cut, w=worker: self._on_search_finished(
                w, total, files, cut
            )
        )
        worker.error.connect(
            lambda message, w=worker: self._on_search_error(w, message)
        )
        worker.finished.connect(lambda w=worker: self._on_worker_stopped(w))
        self.searchWorker = worker
        worker.start()

    def _on_file_matched(
        self, worker: SearchWorker, key: str, path: str, found: list
    ) -> None:
        """Append one file's matches when they come from the current search."""
        if worker is not self.searchWorker:
            return
        if self.results_list.file_count() == 0:
            self.results_list.remove_messages()
        self.results_list.add_file(key, path, found)
        self._update_results_height()

    def _on_search_finished(
        self, worker: SearchWorker, total: int, files: int, truncated: bool
    ) -> None:
        """Summarise a finished search."""
        if worker is not self.searchWorker:
            return
        self.results_list.remove_messages()
        if total == 0:
            self.results_list.add_message("No matches found.")
            self.tip_label.setText(f"No matches {self._last_scope_label}.")
        else:
            if truncated:
                self.results_list.add_message(
                    f"Showing the first {total} matches. Refine the search to see more."
                )
            noun = "match" if total == 1 else "matches"
            file_noun = "file" if files == 1 else "files"
            self.tip_label.setText(
                f"Found {total} {noun} in {files} {file_noun} {self._last_scope_label}."
            )
        self._refresh_preview()
        self._update_results_height()

    def _on_search_error(self, worker: SearchWorker, message: str) -> None:
        """Report a query or I/O error from the current search."""
        if worker is not self.searchWorker:
            return
        self.results_list.remove_messages()
        self.results_list.add_message(f"Error: {message}")
        self.tip_label.setText(message)
        self._update_results_height()

    # ------------------------------------------------------------------
    # Replacement preview
    # ------------------------------------------------------------------

    def _on_replace_text_changed(self, text: str) -> None:
        """Start (or update) the replacement preview as soon as a replacement is typed."""
        if text:
            self._replace_touched = True
        self._refresh_preview()

    def _refresh_preview(self) -> None:
        """Show the inline preview and the Replace All summary for the current results."""
        if not self._replace_touched or not self.search_input.text():
            self.results_list.set_preview(None, None, False)
            self.btn_replace_all.setText("Replace All")
            self.btn_replace_all.setToolTip("")
            return
        options = self.search_options()
        try:
            pattern = compile_pattern(options)
        except re.error:
            pattern = None
        replacement = self.replace_input.text()
        self.results_list.set_preview(replacement, pattern, options.is_regex)
        count = self.results_list.occurrence_count()
        files = self.results_list.file_count()
        if count:
            self.btn_replace_all.setText(f"Replace All ({count})")
            self.btn_replace_all.setToolTip(
                f"Replace {count} occurrence(s) in {files} file(s): "
                f"'{options.term}' → '{replacement}'"
            )
        else:
            self.btn_replace_all.setText("Replace All")
            self.btn_replace_all.setToolTip("")

    # ------------------------------------------------------------------
    # Navigation
    # ------------------------------------------------------------------

    def _on_result_clicked(self, item: QListWidgetItem):
        """Navigate to the file, line and column of the activated search result."""
        kind = item.data(ROLE_KIND)
        if kind == KIND_MESSAGE:
            return
        filepath = item.data(ROLE_PATH)
        line_num = item.data(ROLE_LINE)
        if filepath is None or line_num is None:
            return
        column = int(item.data(ROLE_COLUMN) or 1)
        occurrence = item.data(ROLE_OCCURRENCE)
        length = occurrence.length if occurrence is not None else 0
        key = item.data(ROLE_KEY) or ""

        tabs = self._tabs()
        if tabs is None:
            return
        if key.startswith("untitled:"):
            editor = self._untitled_editors.get(key)
            if editor is None or not self._focus_editor_tab(tabs, editor):
                return
        else:
            tabs.open_file_at_line(filepath, line_num - 1)
            editor = tabs.get_editor_for_path(filepath)
        if editor is not None:
            self._select_match(editor, line_num - 1, column - 1, length)
        self.hide()

    def _focus_editor_tab(self, tabs, editor) -> bool:
        """Make the tab hosting *editor* current.

        Returns:
            ``True`` when the tab was found.
        """
        for index in range(tabs.count()):
            if self._unwrap(tabs.widget(index)) is editor:
                tabs.setCurrentIndex(index)
                return True
        return False

    @staticmethod
    def _select_match(editor, line: int, column: int, length: int) -> None:
        """Move the caret to the match and select it."""
        try:
            if length > 0:
                editor.setSelection(line, column, line, column + length)
            else:
                editor.setCursorPosition(line, column)
            editor.ensureLineVisible(line)
        except (RuntimeError, AttributeError):
            pass

    # ------------------------------------------------------------------
    # Clear
    # ------------------------------------------------------------------

    def _clear_all(self):
        """Cancel any running search, clear all inputs and results."""
        self._search_timer.stop()
        self._retire_worker()
        for field in (
            self.search_input,
            self.replace_input,
            self.include_input,
            self.exclude_input,
            self.folder_include_input,
            self.folder_exclude_input,
        ):
            field.blockSignals(True)
            field.clear()
            field.blockSignals(False)
        self._replace_touched = False
        self._refresh_preview()
        self.results_list.clear_results()
        self.results_list.setVisible(False)
        self._update_results_height()
        self.tip_label.setText(TIP_TEXT)
        self.adjustSize()

    # ------------------------------------------------------------------
    # Replace
    # ------------------------------------------------------------------

    @staticmethod
    def _replace_in_editor(editor, pattern, replacement: str, is_regex: bool) -> int:
        """Replace every match inside an open editor's buffer as one undoable step.

        Returns:
            The number of replacements.
        """
        new_text, count = replace_in_text(editor.text(), pattern, replacement, is_regex)
        if not count:
            return 0
        line, index = editor.getCursorPosition()
        first_visible = editor.firstVisibleLine()
        editor.beginUndoAction()
        try:
            editor.selectAll()
            editor.replaceSelectedText(new_text)
        finally:
            editor.endUndoAction()
        last_line = max(0, editor.lines() - 1)
        line = min(line, last_line)
        editor.setCursorPosition(line, min(index, len(editor.text(line))))
        editor.setFirstVisibleLine(min(first_visible, last_line))
        return count

    @staticmethod
    def _replace_on_disk(path: str, pattern, replacement: str, is_regex: bool) -> int:
        """Replace every match in a closed file, keeping its encoding, BOM and line endings.

        Returns:
            The number of replacements (``0`` when the file was skipped).

        Raises:
            OSError: When the file cannot be read or written.
        """
        from editor.Ironica.document_io import read_document, write_document

        if os.path.getsize(path) > MAX_FILE_BYTES:
            return 0
        with open(path, "rb") as handle:
            if b"\x00" in handle.read(4096):
                return 0
        text, fmt = read_document(path)
        if fmt.lossy:
            logger.warning(
                "Replace skipped %s: it is not valid text in a known encoding", path
            )
            return 0
        new_text, count = replace_in_text(text, pattern, replacement, is_regex)
        if count:
            write_document(path, new_text, fmt)
        return count

    def _do_replace_all(self) -> int:
        """Replace every occurrence in the checked scope, honouring the file and folder filters.

        Open documents are changed in their buffers as one undoable step (a clean open file is
        written to disk and reloaded so it stays clean); closed files are rewritten atomically.

        Returns:
            The number of replacements made.
        """
        search_term = self.search_input.text()
        if not search_term:
            self.tip_label.setText("Enter a search term to replace.")
            return 0
        options = self.search_options()
        replacement = self.replace_input.text() or ""
        try:
            pattern = compile_pattern(options)
        except re.error as exc:
            self.tip_label.setText(f"Invalid pattern: {exc}")
            return 0

        self._retire_worker()
        request = self._build_request(options)
        if request is None:
            return 0

        total = 0
        modified = 0
        errors = 0
        open_editors = {
            path_key(path): editor
            for editor, path, _title in self._open_documents()
            if path
        }

        for target in request.targets:
            editor = (
                self._untitled_editors.get(target.key)
                if target.key.startswith("untitled:")
                else open_editors.get(target.key)
            )
            if editor is None:
                continue
            count = self._replace_in_editor(
                editor, pattern, replacement, options.is_regex
            )
            if count:
                total += count
                modified += 1

        path_filter = PathFilter(options)
        for root in request.roots:
            for path in path_filter.iter_files(root):
                editor = open_editors.get(path_key(path))
                try:
                    if editor is not None and self._is_dirty(editor):
                        count = self._replace_in_editor(
                            editor, pattern, replacement, options.is_regex
                        )
                    else:
                        count = self._replace_on_disk(
                            path, pattern, replacement, options.is_regex
                        )
                        if count and editor is not None:
                            editor.load_from_file(path)
                            editor.clear_dirty()
                except (OSError, UnicodeError) as exc:
                    logger.warning("Replace failed in %s: %s", path, exc)
                    errors += 1
                    continue
                if count:
                    total += count
                    modified += 1

        self._report_replacement(total, modified, errors)
        return total

    def _report_replacement(self, total: int, modified: int, errors: int) -> None:
        """Show the outcome of Replace All and refresh git decorations."""
        self._replace_touched = False
        self.results_list.clear_results()
        self._refresh_preview()
        if total > 0:
            msg = f"Replaced {total} occurrence(s) in {modified} file(s)."
            if errors:
                msg += f" {errors} file(s) could not be written."
            self.tip_label.setText(msg)
            try:
                from editor.utils.git_control.status_service import get_status_service

                get_status_service().request_scan("find_replace:replace_all")
            except Exception:
                pass
            self.results_list.add_message(f"Replaced {total} in {modified} files.")
            self.results_list.setVisible(True)
        elif errors:
            self.tip_label.setText("No replacements made (some files unreadable).")
        else:
            self.tip_label.setText("No occurrences replaced.")
        self._update_results_height()

    # ------------------------------------------------------------------
    # Geometry
    # ------------------------------------------------------------------

    def _update_results_height(self, max_visible_items: int = RESULTS_MAX_ROWS):
        """Size the results list to its content, up to *max_visible_items* rows."""
        if self.results_list.count() == 0:
            self.results_list.setFixedHeight(0)
        else:
            self.results_list.setFixedHeight(
                self.results_list.content_height(max_visible_items)
            )
        self.adjustSize()
