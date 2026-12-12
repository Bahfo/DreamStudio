"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Captured-output view with per-source routing and colour-coded debug output.
"""

from editor import *

from editor.terminal.OutputsWidget.log_bridge import install_output_log_bridge
from editor.utils.resource_path import resource_path

OUTPUT_SOURCES = ("DreamStudio Engine", "Build", "Run", "Debug")
MAX_SAVED_LINES = 50
MAX_HELD_CHUNKS = 10000

DEFAULT_FONT_PX = 12
MIN_FONT_PX = 8
MAX_FONT_PX = 36

_MENU_ICONS_DIR = Path(resource_path("assets/menus"))

_SIDE_BUTTON_QSS = """
QPushButton { background-color: transparent; border: none; border-radius: 3px; }
QPushButton:hover { background-color: rgba(128, 128, 128, 0.25); }
QPushButton:checked { background-color: rgba(128, 128, 128, 0.45); }
QPushButton:disabled { background-color: transparent; }
"""


def _menu_icon(name: str) -> QIcon:
    """Return the ``assets/menus`` icon called *name*."""
    return QIcon(str(_MENU_ICONS_DIR / name))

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
    """Displays captured output, routed per source and coloured by level.

    Attributes:
        spectate_toggled: Emitted with ``True`` to open the view in its own window and ``False`` to dock
            it back; the hosting panel performs the move.
    """

    spectate_toggled = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)

        self._paused = False
        self._held: deque = deque(maxlen=MAX_HELD_CHUNKS)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        self.headerLayout = QHBoxLayout()
        self.headerLayout.addSpacing(8)

        self.headerLabel = QLabel("Show Outputs From")
        self.headerLabel.setStyleSheet("font-size: 12px;")

        self.chooseOutputSource = QComboBox()
        self.chooseOutputSource.addItems(list(OUTPUT_SOURCES))

        self.font_size_icon = QLabel()
        self.font_size_icon.setPixmap(_menu_icon("font.png").pixmap(QSize(18, 18)))
        self.font_size_icon.setToolTip("Output Font Size")

        self.font_size_spin = QSpinBox()
        self.font_size_spin.setRange(MIN_FONT_PX, MAX_FONT_PX)
        self.font_size_spin.setValue(DEFAULT_FONT_PX)
        self.font_size_spin.setSuffix(" px")
        self.font_size_spin.setToolTip("Output Font Size")
        self.font_size_spin.setAccelerated(True)
        self.font_size_spin.valueChanged.connect(self.set_font_size)

        self.searchArea = QLineEdit()
        self.searchArea.setPlaceholderText("Search Inside Outputs Window")
        self.searchArea.returnPressed.connect(self.searchText)
        self.searchArea.textChanged.connect(self._on_search_changed)
        self.searchArea.setMaximumWidth(250)

        self.clearSearch = QPushButton("")
        self.clearSearch.setIcon(_menu_icon("close_editor.png"))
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
        self.headerLayout.addWidget(self.font_size_icon)
        self.headerLayout.addWidget(self.font_size_spin)
        self.headerLayout.addWidget(self.searchArea)
        self.headerLayout.addWidget(self.clearSearch)
        self.headerLayout.addWidget(self.clearButton)

        self._main_layout = QHBoxLayout()

        self.left_panel = QVBoxLayout()
        self.left_panel.setContentsMargins(1, 1, 1, 1)

        self.watch_btn = self._make_side_button("spectate.png", "Spectate Outputs in a Separate Window")
        self.watch_btn.setCheckable(True)
        self.watch_btn.toggled.connect(self._on_watch_toggled)

        self.copy_log = self._make_side_button("copy_2.png", "Copy Logs to Clipboard")
        self.copy_log.clicked.connect(self.copy_logs)

        self.pause_output = self._make_side_button("pause_gray.png", "Pause Outputs")
        self.pause_output.clicked.connect(self.pause)

        self.resume_output = self._make_side_button("play.png", "Resume Outputs")
        self.resume_output.clicked.connect(self.resume)
        self.resume_output.setEnabled(False)

        self.left_panel.addWidget(self.watch_btn)
        self.left_panel.addWidget(self.copy_log)
        self.left_panel.addWidget(self.pause_output)
        self.left_panel.addWidget(self.resume_output)
        self.left_panel.addStretch()

        self._text = QPlainTextEdit(self)
        self._text.setObjectName("terminalOutputText")
        self._text.setReadOnly(True)
        self._text.setMaximumBlockCount(10000)
        self._text.document().setDocumentMargin(10)

        self._text.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )

        self._main_layout.addLayout(self.left_panel)
        self._main_layout.addWidget(self._text, 1)
        self._main_layout.addStretch()

        layout.addLayout(self.headerLayout)
        layout.addLayout(self._main_layout, 1)

        self._saveholder = {name: _OutputRoute() for name in OUTPUT_SOURCES}
        self._active_source = self.chooseOutputSource.currentText()
        self.chooseOutputSource.currentTextChanged.connect(self._on_source_changed)

        self.set_font_size(DEFAULT_FONT_PX)

        install_output_log_bridge(self)

    @staticmethod
    def _make_side_button(icon_name: str, tooltip: str) -> QPushButton:
        """Create one of the icon buttons of the left action strip.

        Args:
            icon_name: File name inside ``assets/menus``.
            tooltip: Tooltip describing the action.

        Returns:
            The configured button.
        """
        button = QPushButton("")
        button.setToolTip(tooltip)
        button.setIcon(_menu_icon(icon_name))
        button.setIconSize(QSize(20, 20))
        button.setFixedSize(26, 26)
        button.setStyleSheet(_SIDE_BUTTON_QSS)
        return button

    def _on_watch_toggled(self, checked: bool) -> None:
        """Ask the host to move the view into, or back out of, its own window."""
        self._sync_watch_tooltip(checked)
        self.spectate_toggled.emit(checked)

    def _sync_watch_tooltip(self, detached: bool) -> None:
        self.watch_btn.setToolTip(
            "Dock Outputs Back into the IDE" if detached else "Spectate Outputs in a Separate Window"
        )

    def set_detached(self, detached: bool) -> None:
        """Reflect the host's detached state on the spectate button without re-emitting.

        Args:
            detached: Whether the view currently lives in its own window.
        """
        self.watch_btn.blockSignals(True)
        self.watch_btn.setChecked(detached)
        self.watch_btn.blockSignals(False)
        self._sync_watch_tooltip(detached)

    def font_size(self) -> int:
        """Return the output font size in pixels."""
        return self.font_size_spin.value()

    def set_font_size(self, px: int) -> None:
        """Resize the output text to *px* pixels.

        The theme sets ``font-size`` on ``#terminalOutputText``; a widget's own stylesheet wins over the
        inherited one, so the size is applied there rather than through ``setFont``.

        Args:
            px: Font size in pixels; clamped to the supported range.
        """
        px = max(MIN_FONT_PX, min(MAX_FONT_PX, int(px)))
        if self.font_size_spin.value() != px:
            self.font_size_spin.setValue(px)
            return
        self._text.setStyleSheet(f"font-size: {px}px;")

    def copy_logs(self) -> None:
        """Copy the selected route's output, including output held while paused, to the clipboard."""
        text = self._text.toPlainText() + "".join(chunk for chunk, _ in self._held)
        QApplication.clipboard().setText(text)
        QToolTip.showText(QCursor.pos(), "Outputs copied to clipboard", self.copy_log)

    def is_paused(self) -> bool:
        """Return whether the view is frozen."""
        return self._paused

    def pause(self) -> None:
        """Freeze the view; new output is still recorded and shown on resume."""
        if self._paused:
            return
        self._paused = True
        self.pause_output.setEnabled(False)
        self.resume_output.setEnabled(True)

    def resume(self) -> None:
        """Unfreeze the view and append everything that arrived while paused."""
        if not self._paused:
            return
        self._paused = False
        self.pause_output.setEnabled(True)
        self.resume_output.setEnabled(False)
        held, self._held = list(self._held), deque(maxlen=MAX_HELD_CHUNKS)
        for text, level in held:
            self._insert_text(text, level)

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
        if self._paused:
            self._held.append((text, level))
            return
        self._insert_text(text, level)

    def _insert_text(self, text: str, level: str) -> None:
        """Append *text* to the visible view and keep the end in sight."""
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
        self._held.clear()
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
        self._held.clear()
        self._text.clear()
