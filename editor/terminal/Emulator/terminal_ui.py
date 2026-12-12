"""
(C) COPYRIGHT 2026 Gizmo Microsystems
Terminal Emulator Logic for DreamStudio.
"""

from editor import *

from editor.promptx import CommandLine, HELP
from editor.terminal.OutputsWidget.output_widget import OutputWidget
from editor.terminal.OutputsWidget.outputs_window import OutputsWindow
from editor.promptx.highlight import PromptXHighlighter
from assets.fonts.font_strapper import Fonts
from editor.debugger.problems import ProblemsWidget
from editor.widgets.QDreamTabEditor import DreamStudioIDETabBar
from editor.terminal.Emulator.terminal_workspace import TerminalWorkspace

logger = logging.getLogger(__name__)

TAB_SYSTEM_SHELL = 0
TAB_PROMPTX = 1
TAB_OUTPUT = 2


from editor.utils.workspace import get_workspace_dir as _inherit_workspace


class _TerminalTabBar(DreamStudioIDETabBar):
    def tabSizeHint(self, index):
        return QSize(100, 32)


class TerminalEdit(QPlainTextEdit):
    """Read only console view with an editable command line.

    The document holds the console output and the current prompt.  Only the
    text behind the prompt (``PromptXTerminalWidget._input_pos``) may be
    changed, every other area is read only.  Selecting text works everywhere,
    exactly like in a real terminal.
    """

    def __init__(self, terminal_widget, parent=None):
        super().__init__(parent)
        self._tw = terminal_widget
        self._font_size = 14
        self.setObjectName("terminalTextEdit")
        self.setUndoRedoEnabled(False)
        self.setMaximumBlockCount(10000)
        self.document().setDocumentMargin(10)
        self._apply_font()

    def _apply_font(self) -> None:
        """Apply the current console font size to the widget."""
        font = Fonts.monospace(["JetBrains Mono", "Consolas"], self._font_size)
        self.setFont(font)

    def _zoom_font(self, delta: int) -> None:
        """Change the console font size.

        Args:
            delta: The number of points to add or remove.
        """
        self._font_size = max(6, self._font_size + delta)
        self._apply_font()

    def set_theme(self, bg: str, fg: str, sel: str) -> None:
        """Apply the terminal colors to the console view.

        Args:
            bg: The background color.
            fg: The foreground color.
            sel: The selection color.
        """
        pass

    def _in_prompt_area(self) -> bool:
        """Return whether the current cursor state may change the document text.

        A selection that starts before the prompt would be replaced by an
        insertion, so it counts as being outside of the editable area.

        Returns:
            ``True`` when the cursor only touches the editable prompt area.
        """
        cursor = self.textCursor()
        if cursor.hasSelection():
            return cursor.selectionStart() >= self._tw._input_pos
        return cursor.position() >= self._tw._input_pos

    def _changes_text(self, event) -> bool:
        """Return whether a key press would modify the document text.

        Args:
            event: The key event.

        Returns:
            ``True`` when the key inserts or removes characters.
        """
        key = event.key()
        if key in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete, Qt.Key.Key_Tab):
            return True
        text = event.text()
        return bool(text) and text.isprintable()

    def insertFromMimeData(self, source):
        """Ignore pastes outside the editable prompt area or while a command runs."""
        if self._tw.is_busy() or not self._in_prompt_area():
            return
        super().insertFromMimeData(source)

    def dropEvent(self, event):
        """Reject drops that would land outside of the editable prompt area."""
        drop_cursor = self.cursorForPosition(event.position().toPoint())
        if drop_cursor.position() < self._tw._input_pos:
            event.ignore()
            return
        self.setTextCursor(drop_cursor)
        super().dropEvent(event)

    def contextMenuEvent(self, event):
        """Provide a minimal, filtered context menu that never allows *
        Copy is always available when there is a selection."""
        cursor = self.textCursor()
        has_selection = cursor.hasSelection()

        menu = QMenu(self)

        copy_action = menu.addAction("Copy")
        copy_action.setEnabled(has_selection)
        if has_selection:
            copy_action.triggered.connect(self._ctx_copy)

        if self._in_prompt_area():
            paste_action = menu.addAction("Paste")
            paste_action.triggered.connect(self._ctx_paste)

        if menu.actions():
            menu.exec(event.globalPos())
        else:
            event.ignore()

    def _ctx_copy(self):
        """Copy the current selection to the system clipboard."""
        text = self.textCursor().selectedText()
        if text:
            QApplication.clipboard().setText(text)

    def _ctx_paste(self):
        """Paste from the system clipboard into the editable input zone."""
        text = QApplication.clipboard().text()
        if text and self._in_prompt_area():
            self.textCursor().insertText(text)

    def keyPressEvent(self, event):
        """Handle a key press, keeping the console output read only.

        Args:
            event: The key event.
        """
        tw = self._tw
        cursor = self.textCursor()
        key = event.key()
        mods = event.modifiers()

        if tw.is_busy() and (
            key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Up, Qt.Key.Key_Down)
            or self._changes_text(event)
        ):
            event.accept()
            return

        if key == Qt.Key.Key_Return and mods == Qt.KeyboardModifier.NoModifier:
            tw._execute_current()
            return

        if key == Qt.Key.Key_Up and mods == Qt.KeyboardModifier.NoModifier:
            tw._history_navigate(-1)
            return

        if key == Qt.Key.Key_Down and mods == Qt.KeyboardModifier.NoModifier:
            tw._history_navigate(1)
            return

        if key == Qt.Key.Key_Left:
            super().keyPressEvent(event)
            return

        if key == Qt.Key.Key_Right:
            super().keyPressEvent(event)
            return

        if key == Qt.Key.Key_Home:
            c = self.textCursor()
            c.setPosition(tw._input_pos)
            self.setTextCursor(c)
            return

        if key == Qt.Key.Key_End:
            self.moveCursor(QTextCursor.MoveOperation.End)
            return

        if key == Qt.Key.Key_Backspace:
            if not self._in_prompt_area():
                event.ignore()
                return
            if not cursor.hasSelection() and cursor.position() <= tw._input_pos:
                event.ignore()
                return
            super().keyPressEvent(event)
            return

        if key == Qt.Key.Key_Delete:
            if not self._in_prompt_area():
                event.ignore()
                return
            super().keyPressEvent(event)
            return

        if (
            key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal)
            and mods == Qt.KeyboardModifier.ControlModifier
        ):
            self._zoom_font(1)
            return

        if key == Qt.Key.Key_Minus and mods == Qt.KeyboardModifier.ControlModifier:
            self._zoom_font(-1)
            return

        if key == Qt.Key.Key_0 and mods == Qt.KeyboardModifier.ControlModifier:
            self._font_size = 14
            self._apply_font()
            return

        if key == Qt.Key.Key_A and mods == Qt.KeyboardModifier.ControlModifier:
            c = self.textCursor()
            c.setPosition(tw._input_pos)
            c.movePosition(
                QTextCursor.MoveOperation.End, QTextCursor.MoveMode.KeepAnchor
            )
            self.setTextCursor(c)
            return

        if not self._in_prompt_area() and self._changes_text(event):
            # Outside of the prompt the console output is read only.
            event.ignore()
            return

        super().keyPressEvent(event)

    def mousePressEvent(self, event):
        """Keep the caret where the user clicked so the selection survives."""
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        """Keep the word selection the double click produced."""
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event):
        """Scroll the console output.

        Args:
            event: The wheel event.
        """
        super().wheelEvent(event)


class PromptXTerminalWidget(QWidget):
    """Prompt-X console: commands run on a worker thread so slow ones never freeze the IDE.

    Attributes:
        command_finished: Emitted in the GUI thread with a command's output (``None`` for no output).
    """

    command_finished = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._engine = CommandLine(_inherit_workspace(self))
        self._busy = False
        self._worker: Optional[threading.Thread] = None
        self.command_finished.connect(self._on_command_finished)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._terminal = TerminalEdit(self)
        self._terminal.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        self._terminal.setStyleSheet("font-size: 13px;")
        layout.addWidget(self._terminal)

        self._highlighter = PromptXHighlighter(self._terminal.document())

        self._input_pos = 0
        self._saved_input = ""
        self._navigating_history = False

        self._terminal.insertPlainText(HELP)
        self._show_prompt()

    def _show_prompt(self) -> None:
        prompt = self._engine.prompt
        self._terminal.moveCursor(QTextCursor.MoveOperation.End)
        self._terminal.insertPlainText(prompt)
        self._input_pos = self._terminal.textCursor().position()

    def _get_input(self) -> str:
        cursor = self._terminal.textCursor()
        cursor.setPosition(self._input_pos)
        cursor.movePosition(
            QTextCursor.MoveOperation.End, QTextCursor.MoveMode.KeepAnchor
        )
        return cursor.selectedText()

    def _replace_input(self, text: str) -> None:
        cursor = self._terminal.textCursor()
        cursor.setPosition(self._input_pos)
        cursor.movePosition(
            QTextCursor.MoveOperation.End, QTextCursor.MoveMode.KeepAnchor
        )
        cursor.removeSelectedText()
        cursor.insertText(text)
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self._terminal.setTextCursor(cursor)

    def _history_navigate(self, direction: int) -> None:
        if not self._navigating_history:
            self._saved_input = self._get_input()
            self._navigating_history = True

        if direction < 0:
            cmd = self._engine.get_previous_command()
        else:
            cmd = self._engine.get_next_command()
            if not cmd and self._navigating_history:
                cmd = self._saved_input
                self._navigating_history = False

        self._replace_input(cmd)

    def _execute_current(self) -> None:
        cmd = self._get_input()
        self._terminal.moveCursor(QTextCursor.MoveOperation.End)
        self._terminal.insertPlainText("\n")
        self._navigating_history = False
        stripped = cmd.strip()

        if stripped.lower() == "clear":
            self._terminal.clear()
            self._show_prompt()
            return

        self._busy = True
        self._worker = threading.Thread(
            target=self._run_command, args=(cmd,), name="PromptX-Command", daemon=True
        )
        self._worker.start()

    def is_busy(self) -> bool:
        """Return ``True`` while a command is still running."""
        return self._busy

    def _run_command(self, cmd: str) -> None:
        """Run *cmd* on the worker thread and hand its output to the GUI thread."""
        try:
            result = self._engine.onecmd(cmd)
        except Exception as exc:
            logger.exception("Prompt-X command failed: %s", cmd)
            result = f"Error: {exc}"
        try:
            self.command_finished.emit(result)
        except RuntimeError:
            logger.debug("Prompt-X widget closed before %r finished", cmd)

    def _on_command_finished(self, result) -> None:
        """Print a finished command's output and show the next prompt."""
        self._busy = False
        self._worker = None
        if result is not None:
            self._terminal.moveCursor(QTextCursor.MoveOperation.End)
            self._terminal.insertPlainText(str(result) + "\n")
        self._show_prompt()

    def focus_input(self) -> None:
        self._terminal.setFocus()
        cursor = self._terminal.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self._terminal.setTextCursor(cursor)

    def set_workspace(self, path: str) -> None:
        """Re-point the PromptX working directory to the active workspace."""
        try:
            result = self._engine.set_directory(path)
        except Exception as exc:
            logger.warning("PromptX re-point failed: %s", exc)
            return
        self._terminal.moveCursor(QTextCursor.MoveOperation.End)
        self._terminal.insertPlainText(str(result) + "\n")
        self._show_prompt()


class TerminalPanel(QWidget):
    close_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)

        self.setObjectName("terminalPanel")
        self.setWindowTitle("Terminal Panel")

        self._outputs_window: Optional[OutputsWindow] = None
        self._outputs_placeholder: Optional[QWidget] = None
        self._last_docked_tab = TAB_SYSTEM_SHELL

        self._setup_ui()

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.stack = QStackedWidget()

        self.system_shell_tab = TerminalWorkspace(self)
        self.promptXShell_tab = PromptXTerminalWidget(self)
        self.output_tab = OutputWidget(self)

        self.system_shell_tab.close_requested.connect(self.close_requested.emit)
        self.output_tab.spectate_toggled.connect(self._on_spectate_toggled)

        self.tabs = {
            TAB_SYSTEM_SHELL: (self.system_shell_tab, "TERMINAL"),
            TAB_PROMPTX: (self.promptXShell_tab, "PROMPTX"),
            TAB_OUTPUT: (self.output_tab, "OUTPUT"),
        }

        for tab_id in sorted(self.tabs.keys()):
            widget, _ = self.tabs[tab_id]
            self.stack.addWidget(widget)

        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(0, 0, 0, 0)
        toolbar.setSpacing(0)

        self.tab_bar = _TerminalTabBar(self)
        self.tab_bar.setObjectName("terminalTabBar")
        self.tab_bar.setExpanding(False)
        for tab_id in sorted(self.tabs.keys()):
            _, label = self.tabs[tab_id]
            self.tab_bar.addTab(label)
        self.tab_bar.currentChanged.connect(self._on_tab_changed)
        toolbar.addWidget(self.tab_bar, 0)

        self.btn_close = QPushButton("✕")
        self.btn_close.setObjectName("terminalCloseBtn")
        self.btn_close.setFixedSize(26, 26)
        self.btn_close.clicked.connect(self.close_requested.emit)
        toolbar.addWidget(self.btn_close)

        main_layout.addLayout(toolbar)
        main_layout.addWidget(self.stack)

        self.switch_tab(TAB_SYSTEM_SHELL)

    def _on_tab_changed(self, index):
        if index < 0 or index >= self.stack.count():
            return
        if index == TAB_OUTPUT and self.outputs_detached:
            self._select_tab_silently(self._last_docked_tab)
            self.show_outputs()
            return
        self.stack.setCurrentIndex(index)
        if index != TAB_OUTPUT:
            self._last_docked_tab = index

        if index == TAB_PROMPTX:
            self.promptXShell_tab.focus_input()

    def switch_tab(self, index):
        if index < 0 or index >= self.tab_bar.count():
            return
        if index == TAB_OUTPUT and self.outputs_detached:
            self.show_outputs()
            return
        self.tab_bar.setCurrentIndex(index)

    def _select_tab_silently(self, index: int) -> None:
        """Select tab *index* in both the tab bar and the stack without re-entering tab handling."""
        self.tab_bar.blockSignals(True)
        self.tab_bar.setCurrentIndex(index)
        self.tab_bar.blockSignals(False)
        self.stack.setCurrentIndex(index)

    @property
    def outputs_detached(self) -> bool:
        """Return whether the Outputs view currently lives in its own window."""
        return self._outputs_window is not None and self._outputs_placeholder is not None

    def show_outputs(self, source: Optional[str] = None) -> None:
        """Reveal the Outputs view: raise its window when detached, else select the OUTPUT tab.

        Args:
            source: Optional output route to select.
        """
        if self.outputs_detached:
            self._outputs_window.present()
        else:
            self.tab_bar.setCurrentIndex(TAB_OUTPUT)
        if source:
            self.output_tab.show_source(source)

    def _on_spectate_toggled(self, detached: bool) -> None:
        if detached:
            self.detach_outputs()
        else:
            self.dock_outputs()

    def detach_outputs(self) -> None:
        """Move the Outputs view out of the dock into a separate top-level window."""
        if self.outputs_detached:
            self._outputs_window.present()
            return

        was_current = self.tab_bar.currentIndex() == TAB_OUTPUT

        self._outputs_placeholder = QWidget()
        self.stack.removeWidget(self.output_tab)
        self.stack.insertWidget(TAB_OUTPUT, self._outputs_placeholder)

        if self._outputs_window is None:
            self._outputs_window = OutputsWindow(self.window())
            self._outputs_window.closed.connect(self.dock_outputs)
        self._outputs_window.set_content(self.output_tab)

        self.tab_bar.setTabToolTip(TAB_OUTPUT, "Outputs are open in a separate window. Click to raise it.")
        self._select_tab_silently(self._last_docked_tab if was_current else self.tab_bar.currentIndex())
        self.output_tab.set_detached(True)
        self._outputs_window.present()

    def dock_outputs(self) -> None:
        """Return the Outputs view from its window to the OUTPUT tab of the dock."""
        if not self.outputs_detached:
            return
        window, placeholder = self._outputs_window, self._outputs_placeholder
        self._outputs_placeholder = None

        window.take_content()
        self.stack.removeWidget(placeholder)
        placeholder.deleteLater()
        self.stack.insertWidget(TAB_OUTPUT, self.output_tab)
        self.stack.setCurrentIndex(self.tab_bar.currentIndex())

        self.tab_bar.setTabToolTip(TAB_OUTPUT, "")
        self.output_tab.set_detached(False)
        if window.isVisible():
            window.hide()

    def set_workspace(self, path: str) -> None:
        """Re-point all terminal tabs to the active workspace directory."""
        self.system_shell_tab.set_default_cwd(path)
        self.promptXShell_tab.set_workspace(path)

    def count(self):
        return self.stack.count()

    def widget(self, index):
        return self.stack.widget(index)

    def set_theme(self, bg: str, fg: str, sel: str) -> None:
        self.system_shell_tab.set_theme(bg, fg, sel)

    def cleanup(self) -> None:
        """Aggressively terminate every terminal session managed by this panel."""
        self.system_shell_tab.cleanup()

    def closeEvent(self, event) -> None:
        """Intercept close to prevent widget destruction; the workspace is
        toggled visible/hidden by the parent splitter."""
        event.ignore()
