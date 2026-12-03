"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Captured-output view with per-source routing and colour-coded debug output.
"""

from editor import *

from editor.terminal.OutputsWidget.log_bridge import install_output_log_bridge

OUTPUT_SOURCES = ("DreamStudio Engine", "Build", "Run", "Debug")
MAX_SAVED_LINES = 50

LEVEL_COLORS = {
    "info": "#2E86DE",
    "debug": "#7F8C8D",
    "success": "#27AE60",
    "warning": "#D68910",
    "error": "#E74C3C",
}


class EmittingStream(QObject):
    text_written = pyqtSignal(str)

    def write(self, text):
        if text:
            self.text_written.emit(str(text))

    def flush(self):
        pass


class _OutputRoute:
    """Temporary saveholder for one output source.

    Retains the most recent ``MAX_SAVED_LINES`` complete lines plus the line
    currently being assembled, so switching sources never loses the tail of
    the previous route.
    """

    def __init__(self):
        self.lines: deque = deque(maxlen=MAX_SAVED_LINES)
        self.partial = ""
        self.partial_level = "plain"

    def append(self, text: str, level: str) -> None:
        """Split *text* into lines and retain only the newest ones."""
        if not text:
            return
        if not self.partial:
            self.partial_level = level
        chunks = text.split("\n")
        if len(chunks) == 1:
            self.partial += chunks[0]
            return
        self.lines.append((self.partial + chunks[0], self.partial_level))
        for chunk in chunks[1:-1]:
            self.lines.append((chunk, level))
        self.partial = chunks[-1]
        self.partial_level = level

    def entries(self):
        """Yield ``(line, level)`` pairs for every retained line."""
        yield from self.lines
        if self.partial:
            yield self.partial, self.partial_level

    def clear(self) -> None:
        """Drop every retained line for this route."""
        self.lines.clear()
        self.partial = ""
        self.partial_level = "plain"


class OutputWidget(QWidget):
    """Displays captured output, routed per source and coloured by level."""

    def __init__(self, parent=None):
        super().__init__(parent)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        self.headerLayout = QHBoxLayout()
        self.headerLayout.addSpacing(8)

        self.headerLabel = QLabel("Show Outputs From")
        self.headerLabel.setStyleSheet("font-size: 12px;")

        self.chooseOutputSource = QComboBox()
        self.chooseOutputSource.addItems(list(OUTPUT_SOURCES))

        self.searchArea = QLineEdit()
        self.searchArea.setPlaceholderText("Search Inside Outputs Window")
        self.searchArea.returnPressed.connect(self.searchText)
        self.searchArea.textChanged.connect(self._on_search_changed)
        self.searchArea.setMaximumWidth(250)

        self.clearSearch = QPushButton("")
        self.clearSearch.setIcon(QIcon("assets/menus/close_editor.png"))
        self.clearSearch.setIconSize(QSize(18, 18))
        self.clearSearch.setToolTip("Clear search")
        self.clearSearch.clicked.connect(self.endSearch)
        self.clearSearch.hide()

        self.clearButton = QPushButton("Clear Window")
        self.clearButton.setStyleSheet("""
            background-color: transparent;
        """)
        self.clearButton.clicked.connect(self.clear)

        self.headerLayout.addWidget(self.headerLabel)
        self.headerLayout.addWidget(self.chooseOutputSource)
        self.headerLayout.addStretch()
        self.headerLayout.addWidget(self.searchArea)
        self.headerLayout.addWidget(self.clearSearch)
        self.headerLayout.addWidget(self.clearButton)

        self._text = QPlainTextEdit(self)
        self._text.setObjectName("terminalOutputText")
        self._text.setReadOnly(True)
        self._text.setMaximumBlockCount(10000)
        self._text.document().setDocumentMargin(10)

        self._text.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )

        layout.addLayout(self.headerLayout)
        layout.addWidget(self._text, 1)

        self._saveholder = {name: _OutputRoute() for name in OUTPUT_SOURCES}
        self._active_source = self.chooseOutputSource.currentText()
        self.chooseOutputSource.currentTextChanged.connect(self._on_source_changed)

        install_output_log_bridge(self)
        
    def _on_search_changed(self, text: str):
        has_text = bool(text.strip())
        self.clearSearch.setVisible(has_text)
        if not text:
            self._text.setExtraSelections([])

    def searchText(self):
        query = self.searchArea.text()
        self._text.setExtraSelections([])

        if not query:
            self.clearSearch.hide()
            return

        self.clearSearch.show()

        doc = self._text.document()
        cursor = QTextCursor(doc)
        selections: list[QTextEdit.ExtraSelection] = []

        highlight_format = QTextCharFormat()
        highlight_format.setBackground(QColor("#ffe066"))
        highlight_format.setForeground(QColor("#000000"))

        while True:
            cursor = doc.find(query, cursor)
            if cursor.isNull():
                break

            selection = QTextEdit.ExtraSelection()
            selection.cursor = cursor
            selection.format = highlight_format
            selections.append(selection)

        if selections:
            self._text.setExtraSelections(selections)

    def endSearch(self):
        self._text.setExtraSelections([])

        cursor = self._text.textCursor()
        if cursor.hasSelection():
            cursor.clearSelection()
            self._text.setTextCursor(cursor)

        self.searchArea.blockSignals(True)
        self.searchArea.clear()
        self.searchArea.blockSignals(False)
        self.clearSearch.hide()

    def _route(self, source: str) -> _OutputRoute:
        """Return the saveholder for *source*, creating it on demand."""
        route = self._saveholder.get(source)
        if route is None:
            route = self._saveholder[source] = _OutputRoute()
        return route

    def _char_format(self, level: str) -> QTextCharFormat:
        """Build the text format used for a message *level*."""
        fmt = QTextCharFormat()
        color = LEVEL_COLORS.get(level)
        if color:
            fmt.setForeground(QColor(color))
        return fmt

    def append_text(
        self, text: str, source: str | None = None, level: str = "plain"
    ) -> None:
        """Append *text* to an output route using *level*'s colour.

        Args:
            text: Text to append; may contain newlines or be a fragment.
            source: Route name; defaults to the source selected in the combo.
            level: One of ``info``, ``debug``, ``success``, ``warning``,
                ``error``, or ``plain`` for the theme's default colour.
        """
        if not text:
            return
        route_name = source or self._active_source
        self._route(route_name).append(text, level)
        if route_name != self._active_source:
            return

        cursor = self._text.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(text, self._char_format(level))
        self._text.setTextCursor(cursor)
        self._text.ensureCursorVisible()

    def _on_source_changed(self, source: str) -> None:
        """Swap the visible buffer when the user picks another route."""
        if not source or source == self._active_source:
            return
        self._active_source = source
        self._render_active_route()

    def _render_active_route(self) -> None:
        """Rebuild the visible text from the selected route's saveholder."""
        self._text.clear()
        cursor = self._text.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        for line, level in self._route(self._active_source).entries():
            cursor.insertText(line + "\n", self._char_format(level))
        self._text.setTextCursor(cursor)
        self._text.ensureCursorVisible()

    def show_source(self, source: str) -> None:
        """Select *source* in the combo and render its saved output."""
        index = self.chooseOutputSource.findText(source)
        if index >= 0:
            self.chooseOutputSource.setCurrentIndex(index)

    def clear(self) -> None:
        """Clear the selected route's view and its temporary saveholder."""
        self._route(self._active_source).clear()
        self._text.clear()
