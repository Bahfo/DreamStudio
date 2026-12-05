"""
(C) COPYRIGHT 2026 Gizmo Microsystems
Terminal Emulator Logic for DreamStudio.
"""

from editor import *
from editor.utils.resource_path import resource_path

from editor.terminal.Emulator.emulator import ShellEmulator, shell_name
from editor.terminal.Emulator.terminal_display import TerminalDisplay

import shlex

logger = logging.getLogger(__name__)

_RUN_COMMAND_DELAY_MS = 250


_POWERSHELL_NAMES = frozenset({"powershell", "powershell.exe", "pwsh", "pwsh.exe"})


#: Characters ``cmd.exe`` treats as operators unless they are inside double quotes.
_CMD_QUOTE_TRIGGERS = frozenset(" \t&|<>()^,;=")

#: Characters ``cmd.exe`` interprets even inside double quotes; such arguments cannot be passed safely.
_CMD_FORBIDDEN = frozenset('%!"\r\n')


def _cmd_argument(arg: str) -> str:
    """Quote *arg* for an interactive ``cmd.exe`` line (MSVC ``CommandLineToArgvW`` rules).

    Args:
        arg: One program argument.

    Returns:
        *arg* unchanged when it holds no special characters, otherwise wrapped in double quotes.

    Raises:
        ValueError: When *arg* contains a character ``cmd.exe`` expands even inside quotes.
    """
    bad = sorted(_CMD_FORBIDDEN.intersection(arg))
    if bad:
        raise ValueError(f"cannot pass {arg!r} to cmd.exe safely (contains {''.join(bad)!r})")
    if arg and not _CMD_QUOTE_TRIGGERS.intersection(arg):
        return arg
    trailing = len(arg) - len(arg.rstrip("\\"))
    # NOTE: backslashes right before the closing quote must be doubled or they escape the quote.
    return '"' + arg + "\\" * trailing + '"'


def _powershell_argument(arg: str) -> str:
    """Quote *arg* as a PowerShell single-quoted string, where ``$``, backticks and ``;`` are literal.

    Args:
        arg: One program argument.

    Returns:
        The argument in single quotes, with embedded single quotes doubled.
    """
    return "'" + arg.replace("'", "''") + "'"


def format_command_line(
    argv: list[str], shell: str | None = None, platform: str | None = None
) -> str:
    """Render an argv sequence as a single safely-quoted command line for *shell*.

    Args:
        argv: Program and arguments.
        shell: Path or name of the interactive shell that will receive the line.
        platform: ``sys.platform``-style string (defaults to the running platform).

    Returns:
        A command line using POSIX quoting on Linux/macOS, ``cmd.exe`` quoting on Windows, and
        PowerShell single-quoted strings behind the call operator when the shell is PowerShell (a
        quoted program path is otherwise parsed as a plain string there and not executed).

    Raises:
        ValueError: When an argument cannot be represented safely for ``cmd.exe``.
    """
    resolved = sys.platform if platform is None else platform
    if resolved != "win32":
        return shlex.join(argv)
    if shell_name(shell or "") in _POWERSHELL_NAMES:
        return "& " + " ".join(_powershell_argument(arg) for arg in argv)
    return " ".join(_cmd_argument(arg) for arg in argv)


def submit_key(platform: str | None = None) -> str:
    """Return the character that submits a typed line to the terminal's shell.

    Args:
        platform: ``sys.platform``-style string (defaults to the running platform).

    Returns:
        ``"\r"`` (the Enter key ConPTY expects) on Windows, ``"\n"`` elsewhere.
    """
    resolved = sys.platform if platform is None else platform
    return "\r" if resolved == "win32" else "\n"


class _SessionItem(QWidget):
    kill_clicked = pyqtSignal(int)

    def __init__(self, session_id: int, display_name: str, parent=None):
        super().__init__(parent)
        self.session_id = session_id

        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 3, 6, 3)
        layout.setSpacing(4)

        self._label = QLabel(display_name)
        self._label.setObjectName("terminalSessionLabel")
        layout.addWidget(self._label)

        layout.addStretch()

        btn_kill = QPushButton()
        btn_kill.setObjectName("terminalKillBtn")
        btn_kill.setIcon(QIcon(resource_path("assets/menus/trash.png")))
        btn_kill.setFixedSize(20, 20)
        btn_kill.setToolTip("Kill this terminal session")
        btn_kill.clicked.connect(self._on_kill)
        layout.addWidget(btn_kill)

    def _on_kill(self) -> None:
        self.kill_clicked.emit(self.session_id)


class _TerminalView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.display = TerminalDisplay()
        layout.addWidget(self.display, 1)

        self._scrollbar = QScrollBar(Qt.Orientation.Vertical)
        self._scrollbar.setObjectName("terminalViewScrollbar")
        layout.addWidget(self._scrollbar)

        self.display.history_changed.connect(self._on_display_history)
        self._scrollbar.valueChanged.connect(self._on_scrollbar_changed)

    def _on_display_history(self, offset: int, max_offset: int) -> None:
        self._scrollbar.blockSignals(True)
        self._scrollbar.setRange(0, max_offset)
        self._scrollbar.setPageStep(self.display.rows)
        self._scrollbar.setValue(offset)
        self._scrollbar.blockSignals(False)

    def _on_scrollbar_changed(self, value: int) -> None:
        self.display.set_scroll_offset(value)

    def set_theme(self, bg: str, fg: str, sel: str) -> None:
        self.display.set_theme(bg, fg, sel)


class _EmptyTerminalPlaceholder(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(10)

        self._icon = QLabel()
        self._icon.setObjectName("terminalPlaceholderIcon")
        self._icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pixmap = QPixmap(resource_path("assets/menus/sleeping.png"))
        if not pixmap.isNull():
            self._icon.setPixmap(
                pixmap.scaled(
                    64,
                    64,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        layout.addWidget(self._icon, 0, Qt.AlignmentFlag.AlignCenter)

        self._title = QLabel("No Terminals Open")
        self._title.setObjectName("terminalPlaceholderTitle")
        self._title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._title, 0, Qt.AlignmentFlag.AlignCenter)

        self._subtitle = QLabel(
            "Click the (+) button to add a new system terminal,\n"
            "or click the tools menu (...) to configure a terminal."
        )
        self._subtitle.setObjectName("terminalPlaceholderSubtitle")
        self._subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._subtitle.setWordWrap(True)
        layout.addWidget(self._subtitle, 0, Qt.AlignmentFlag.AlignCenter)


class TerminalWorkspace(QWidget):
    close_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._sessions: dict[int, dict] = {}
        self._id_counter = 0
        self._active_id: int | None = None
        self._theme_bg: str | None = None
        self._theme_fg: str | None = None
        self._theme_sel: str | None = None
        self._default_cwd: str | None = None

        self.setObjectName("terminalWorkspace")
        self.setStyleSheet("border:none;")

        self._build_ui()

        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.cleanup)

    def _build_ui(self) -> None:
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._splitter = QSplitter(Qt.Orientation.Horizontal)
        self._splitter.setObjectName("terminalWorkspaceSplitter")
        self._splitter.setHandleWidth(1)

        self._stack = QStackedWidget()
        self._empty_placeholder = _EmptyTerminalPlaceholder()
        self._stack.addWidget(self._empty_placeholder)
        self._stack.setCurrentWidget(self._empty_placeholder)
        self._splitter.addWidget(self._stack)

        self._sidebar = self._build_sidebar()
        self._splitter.addWidget(self._sidebar)

        self._splitter.setStretchFactor(0, 3)
        self._splitter.setStretchFactor(1, 0)
        self._splitter.setSizes([600, 200])

        outer.addWidget(self._splitter)

    def _build_sidebar(self) -> QWidget:
        widget = QWidget()
        widget.setObjectName("terminalSidebar")
        widget.setMinimumWidth(160)
        widget.setMaximumWidth(320)

        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QWidget()
        header.setObjectName("terminalSidebarHeader")
        header.setFixedHeight(30)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(8, 4, 8, 4)
        header_layout.setSpacing(0)

        self._sidebar_title = QLabel("TERMINALS")
        self._sidebar_title.setObjectName("terminalSidebarTitle")
        header_layout.addWidget(self._sidebar_title)
        header_layout.addStretch()

        self._sidebar_add_btn = QPushButton("+")
        self._sidebar_add_btn.setObjectName("terminalSidebarAddBtn")
        self._sidebar_add_btn.setFixedSize(22, 22)
        self._sidebar_add_btn.setToolTip("Create new terminal session")
        self._sidebar_add_btn.clicked.connect(self._show_terminal_type_menu)
        header_layout.addWidget(self._sidebar_add_btn)

        layout.addWidget(header)

        self._list = QListWidget()
        self._list.setFrameShape(QFrame.Shape.NoFrame)
        self._list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._list.setObjectName("terminalSessionList")
        self._list.currentRowChanged.connect(self._on_list_row_changed)
        layout.addWidget(self._list)

        return widget

    def _show_terminal_type_menu(self) -> None:
        menu = QMenu(self)

        is_windows = sys.platform == "win32"
        primary_label = "PowerShell" if is_windows else "Bash"
        primary_shell = (
            "powershell.exe" if is_windows else os.environ.get("SHELL", "/bin/bash")
        )

        primary_act = QAction(primary_label, menu)
        primary_act.triggered.connect(
            lambda checked, shell=primary_shell: self._on_add_session(shell=shell)
        )
        menu.addAction(primary_act)

        # Position the menu under the (+) button, aligned to its left edge.
        btn = self._sidebar_add_btn
        global_pos = btn.mapToGlobal(btn.rect().bottomLeft())
        menu.exec(global_pos)

    def _on_add_session(self, cwd: str | None = None, shell: str | None = None) -> None:
        self._id_counter += 1
        session_id = self._id_counter

        if shell is None:
            try:
                from editor.terminal.Emulator.emulator import _default_shell
            except Exception:
                _default_shell = None
            if _default_shell is not None:
                shell = _default_shell()
            else:
                shell = (
                    os.environ.get("COMSPEC", "powershell.exe")
                    if sys.platform == "win32"
                    else os.environ.get("SHELL", "/bin/bash")
                )
        display_name = re.split(r"[\\/]", shell)[-1]

        view = _TerminalView()
        display = view.display
        emulator = ShellEmulator()

        emulator.raw_output_received.connect(display.feed)
        display.send_data.connect(
            lambda data, e=emulator: e.write(data.decode("utf-8", errors="replace"))
        )
        display.resized.connect(emulator.resize)
        display.set_emulator(emulator)

        init_cols = display._columns
        init_rows = display._rows
        if display._cw > 0 and display._ch > 0 and display.width() > 0:
            init_cols = max(20, display.width() // max(1, display._cw))
            init_rows = max(5, display.height() // max(1, display._ch))

        try:
            emulator.start(
                cwd=cwd or self._default_cwd or self._fallback_workspace_cwd(),
                rows=init_rows,
                cols=init_cols,
                shell=shell,
            )
        except RuntimeError as exc:
            # NOTE: An exception escaping this Qt slot aborts the whole IDE under PyQt6 (invariant
            # E-2); the session stays open and shows the reason instead.
            logger.error("Terminal session could not start: %s", exc)
            display.feed(f"[DreamStudio] {exc}\r\n")

        self._stack.addWidget(view)

        if self._stack.currentWidget() is self._empty_placeholder:
            self._stack.setCurrentWidget(view)

        item = QListWidgetItem()
        item.setData(Qt.ItemDataRole.UserRole, session_id)
        session_widget = _SessionItem(session_id, display_name)
        session_widget.kill_clicked.connect(self.kill_session)
        item.setSizeHint(session_widget.sizeHint())

        self._list.blockSignals(True)
        self._list.addItem(item)
        self._list.setItemWidget(item, session_widget)
        new_row = self._list.count() - 1
        self._list.blockSignals(False)

        self._sessions[session_id] = {
            "view": view,
            "display": display,
            "emulator": emulator,
            "list_item": item,
            "session_widget": session_widget,
            "name": display_name,
        }

        if self._theme_bg is not None:
            display.set_theme(self._theme_bg, self._theme_fg, self._theme_sel)

        self._list.setCurrentRow(new_row)

    def _on_list_row_changed(self, row: int) -> None:
        if row < 0:
            return
        item = self._list.item(row)
        if item is None:
            return
        session_id = item.data(Qt.ItemDataRole.UserRole)
        if session_id not in self._sessions:
            return

        view = self._sessions[session_id]["view"]
        self._stack.setCurrentWidget(view)
        display = view.display

        QTimer.singleShot(0, display.setFocus)

        self._active_id = session_id

    def new_session(self) -> None:
        """Start a terminal session with the default shell and focus it."""
        self._on_add_session()
        self.focus_active_session()

    def has_sessions(self) -> bool:
        """Return ``True`` while at least one terminal session is open.

        Returns:
            Whether a session exists.
        """
        return bool(self._sessions)

    def focus_active_session(self) -> bool:
        """Move keyboard focus into the visible terminal session.

        Returns:
            ``True`` when a session received focus.
        """
        view = self._stack.currentWidget()
        display = getattr(view, "display", None)
        if display is None:
            return False
        display.setFocus(Qt.FocusReason.ShortcutFocusReason)
        return True

    def active_display_has_focus(self) -> bool:
        """Return ``True`` when the visible terminal session owns keyboard focus.

        Returns:
            Whether the focus widget is the active terminal display.
        """
        display = getattr(self._stack.currentWidget(), "display", None)
        return display is not None and display.hasFocus()

    def kill_session(self, session_id: int) -> None:
        """Remove and forcibly terminate a single terminal session."""
        session = self._sessions.pop(session_id, None)
        if session is None:
            return

        emulator = session["emulator"]
        view = session["view"]
        item = session["list_item"]

        idx = self._stack.indexOf(view)
        if idx >= 0:
            self._stack.removeWidget(view)
        view.deleteLater()

        row = self._list.row(item)
        self._list.blockSignals(True)
        self._list.takeItem(row)
        self._list.blockSignals(False)

        if self._active_id == session_id:
            self._active_id = None
            remaining = self._list.count()
            if remaining > 0:
                new_row = max(0, min(row, remaining - 1))
                self._list.blockSignals(True)
                self._list.setCurrentRow(new_row)
                self._list.blockSignals(False)
                self._on_list_row_changed(new_row)
            else:
                self._list.clearSelection()
                self._stack.setCurrentWidget(self._empty_placeholder)
                QTimer.singleShot(0, self._empty_placeholder.setFocus)

        emulator.kill()

        if len(self._sessions) == 0:
            self._stack.setCurrentWidget(self._empty_placeholder)

    def open_command_session(
        self, argv: list[str], cwd: str | None = None, name: str | None = None
    ) -> bool:
        """Create a new interactive terminal session and submit a command line to it."""
        if not argv:
            return False

        self._on_add_session(cwd=cwd)
        session = self._sessions.get(self._active_id)
        if session is None:
            return False

        if name:
            session["session_widget"]._label.setText(name)
            session["name"] = name

        emulator = session["emulator"]
        session_id = self._active_id
        command_line = format_command_line(argv, shell=getattr(emulator, "shell", None))

        def _submit(attempt: int = 0) -> None:
            if session_id not in self._sessions:
                return
            try:
                if not emulator.is_running():
                    if attempt < 4:
                        QTimer.singleShot(
                            _RUN_COMMAND_DELAY_MS, lambda: _submit(attempt + 1)
                        )
                    return
            except Exception:
                return
            try:
                emulator.write(command_line + submit_key())
            except Exception:
                if attempt < 4:
                    QTimer.singleShot(
                        _RUN_COMMAND_DELAY_MS, lambda: _submit(attempt + 1)
                    )

        QTimer.singleShot(_RUN_COMMAND_DELAY_MS, lambda: _submit(0))
        return True

    def _fallback_workspace_cwd(self) -> str | None:
        """Return workspace CWD without falling back to install dir."""
        try:
            top = self.window()
            while top is not None and top.parentWidget() is not None:
                top = top.parentWidget()
            candidate = getattr(top, "currentDirectory", "") if top else ""
            if candidate and os.path.isdir(str(candidate)):
                return os.path.abspath(str(candidate))
        except Exception:
            pass
        if self._default_cwd and os.path.isdir(self._default_cwd):
            return self._default_cwd
        return None

    def set_default_cwd(self, cwd: str | None) -> None:
        """Set the working directory used for newly-created terminal sessions."""
        if cwd:
            self._default_cwd = os.path.abspath(cwd)

    def set_theme(self, bg: str, fg: str, sel: str) -> None:
        self._theme_bg = bg
        self._theme_fg = fg
        self._theme_sel = sel
        for session in self._sessions.values():
            session["view"].display.set_theme(bg, fg, sel)

    def cleanup(self) -> None:
        """Aggressively terminate every session and release all PTY resources."""
        for session_id in list(self._sessions.keys()):
            self.kill_session(session_id)

    def closeEvent(self, event) -> None:
        """Intercept close to hide the workspace rather than destroy it."""
        self.hide()
        event.ignore()
