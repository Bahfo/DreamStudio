"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Outdated-package scanner for Python files: caches the names a file imports, asks ``pip list
--outdated`` which installed packages have a newer release, and highlights those imports.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import time
from typing import Optional

from PyQt6.QtCore import QEvent, QObject, QProcess, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QCursor, QIcon, QPalette
from PyQt6.QtWidgets import QApplication, QWidget
from PyQt6.Qsci import QsciScintilla

from editor.utils.resource_path import resource_path

logger = logging.getLogger("DreamStudio.PythonSupport.PackageScanner")

QUICK_ACCESS_KEY = "package_scanner"
ICON_ASSET = "assets/menus/package.png"
OUTDATED_TTL_SECONDS = 10 * 60
SCAN_DELAY_MS = 1000
HOVER_DELAY_MS = 450
CLOSE_POLL_MS = 200

_TOOLTIP_ON = "Outdated-package highlights: on for this file (click to turn off)"
_TOOLTIP_OFF = "Outdated-package highlights: off for this file (click to turn on)"

_IMPORT_STATEMENT = re.compile(
    r"^[ \t]*(?:from[ \t]+([A-Za-z_][\w.]*)[ \t]+import\b|import[ \t]+([^\r\n]+))",
    re.MULTILINE,
)
_NAME = re.compile(r"[A-Za-z_][\w.]*")

IMPORT_CACHE: dict[str, set[str]] = {}
DISABLED_FILES: set[str] = set()
DISMISSED: dict[tuple[str, str], str] = {}

_PROCESS_STOP_MS = 2000
_PROCESSES: set[QProcess] = set()
_QUIT_HOOK = {"installed": False, "quitting": False}


def normalize(name: str) -> str:
    """
    Return the PEP 503 form of a package or import name, so ``typing_extensions`` and
    ``typing-extensions`` compare equal.

    Args:
        name: Package or module name.

    Returns:
        The lower-case name with ``-``/``_``/``.`` runs folded into ``-``.
    """
    return re.sub(r"[-_.]+", "-", str(name)).lower()


def extract_imports(source: str) -> list[tuple[str, int, int, int]]:
    """
    Find the absolute imports of *source*, one entry per imported module.

    Args:
        source: Python source text.

    Returns:
        ``(top-level name, line, start column, end column)`` tuples; columns span the dotted
        module name as written.
    """
    found: list[tuple[str, int, int, int]] = []
    line = 0
    line_start = 0
    for match in _IMPORT_STATEMENT.finditer(source):
        line += source.count("\n", line_start, match.start())
        line_start = source.rfind("\n", 0, match.start()) + 1
        if match.group(1):
            name = match.group(1)
            start = match.start(1) - line_start
            found.append((name.split(".")[0], line, start, start + len(name)))
            continue
        offset = match.start(2) - line_start
        for part in match.group(2).split("#")[0].split(","):
            name_match = _NAME.search(part)
            if name_match:
                name = name_match.group(0)
                start = offset + name_match.start()
                found.append((name.split(".")[0], line, start, start + len(name)))
            offset += len(part) + 1
    return found


def file_key(file_path: Optional[str]) -> Optional[str]:
    """Return the cache key of *file_path* (``None`` for an untitled buffer)."""
    return os.path.normcase(os.path.abspath(file_path)) if file_path else None


_PIP_BY_DIR: dict[Optional[str], Optional[str]] = {}


def find_pip(file_path: Optional[str]) -> Optional[str]:
    """
    Return the ``pip`` of the file's project virtualenv, else the ``pip`` on ``PATH``.

    The lookup walks the folders above the file, so it is cached per folder.

    Args:
        file_path: Edited file.

    Returns:
        The pip executable, or ``None`` when none exists.
    """
    from editor.Ironica.plugins.python.jedi_adapter import find_project_interpreter

    file_dir = os.path.dirname(os.path.abspath(file_path)) if file_path else None
    if file_dir in _PIP_BY_DIR:
        return _PIP_BY_DIR[file_dir]
    pip = None
    interpreter = find_project_interpreter(file_dir, None)
    if interpreter:
        bin_dir = os.path.dirname(interpreter)
        for name in ("pip", "pip3", "pip.exe", "pip3.exe"):
            candidate = os.path.join(bin_dir, name)
            if os.path.isfile(candidate):
                pip = candidate
                break
    pip = pip or shutil.which("pip3") or shutil.which("pip")
    _PIP_BY_DIR[file_dir] = pip
    return pip


def _track_process(process: QProcess) -> QProcess:
    """
    Register a pip process so :func:`stop_processes` can stop it before the app tears it down.

    Args:
        process: The process about to be started.

    Returns:
        *process*, for chaining.
    """
    _PROCESSES.add(process)
    if not _QUIT_HOOK["installed"]:
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(stop_processes)
            _QUIT_HOOK["installed"] = True
    return process


def _release_process(process: QProcess) -> None:
    """
    Forget a finished pip process and schedule its deletion.

    Args:
        process: A process whose run is over.
    """
    _PROCESSES.discard(process)
    try:
        process.deleteLater()
    except RuntimeError:
        pass


def _read_output(process: QProcess, merged: bool = False) -> Optional[str]:
    """
    Read what *process* printed, or ``None`` when its C++ object is already gone.

    Args:
        process: The finished process.
        merged: Read the merged channel instead of standard output only.

    Returns:
        The decoded output, or ``None`` when the process was destroyed.
    """
    try:
        data = process.readAll() if merged else process.readAllStandardOutput()
    except RuntimeError:
        return None
    return bytes(data).decode("utf-8", "replace")


def stop_processes() -> None:
    """
    Stop every running pip process before the application tears them down (``aboutToQuit`` hook).

    The callbacks are disconnected first so that killing a process never reaches code that reads it
    or starts a new run.
    """
    _QUIT_HOOK["quitting"] = True
    for process in list(_PROCESSES):
        _PROCESSES.discard(process)
        try:
            for signal in (process.finished, process.errorOccurred):
                try:
                    signal.disconnect()
                except TypeError:
                    pass
            if process.state() != QProcess.ProcessState.NotRunning:
                process.kill()
                if not process.waitForFinished(_PROCESS_STOP_MS):
                    logger.warning("pip process %s did not stop in time", process.program())
        except RuntimeError:
            continue


class OutdatedCache(QObject):
    """
    Process-wide cache of ``pip list --outdated`` results, one entry per pip executable.

    Attributes:
        refreshed: Emitted with the pip path once its outdated list is (re)loaded.
    """

    refreshed = pyqtSignal(str)

    def __init__(self) -> None:
        """Create the empty cache."""
        super().__init__()
        self._results: dict[str, tuple[float, dict[str, tuple[str, str, str]]]] = {}
        self._running: dict[str, QProcess] = {}
        self._updated_at: dict[str, dict[str, float]] = {}

    def outdated(self, pip: str) -> Optional[dict[str, tuple[str, str, str]]]:
        """
        Return ``{normalized name: (name, installed, latest)}`` for *pip*, refreshing it in the
        background when missing or stale.

        Args:
            pip: pip executable.

        Returns:
            The cached map, or ``None`` until the first ``pip`` run finishes.
        """
        entry = self._results.get(pip)
        if entry is None or time.monotonic() - entry[0] > OUTDATED_TTL_SECONDS:
            self.refresh(pip)
        return entry[1] if entry is not None else None

    def set_result(self, pip: str, packages: list[dict], started_at: Optional[float] = None) -> None:
        """
        Store a parsed ``pip list --outdated --format=json`` result and notify the scanners.

        Args:
            pip: pip executable the result belongs to.
            packages: Entries with ``name``, ``version`` and ``latest_version``.
            started_at: When the ``pip`` run began; packages updated after that are left out,
                because the run still saw their old version.
        """
        updated = self._updated_at.get(pip, {})
        result = {
            normalize(item["name"]): (
                item["name"],
                item["version"],
                item["latest_version"],
            )
            for item in packages
            if item.get("name")
            and item.get("version")
            and item.get("latest_version")
            and not (started_at is not None and updated.get(normalize(item["name"]), -1.0) >= started_at)
        }
        self._results[pip] = (time.monotonic(), result)
        self.refreshed.emit(pip)

    def mark_updated(self, pip: str, package: str) -> None:
        """
        Record that *package* was just upgraded: drop it from the cached result at once (so its
        highlights go away immediately) and re-check the environment in the background.

        Args:
            pip: pip executable that ran the upgrade.
            package: Upgraded package name.
        """
        key = normalize(package)
        self._updated_at.setdefault(pip, {})[key] = time.monotonic()
        entry = self._results.get(pip)
        if entry is not None:
            remaining = {name: info for name, info in entry[1].items() if name != key}
            self._results[pip] = (entry[0], remaining)
            self.refreshed.emit(pip)
        self.refresh(pip, force=True)

    def refresh(self, pip: str, force: bool = False) -> None:
        """
        Run ``pip list --outdated`` for *pip* unless a run is already in progress.

        Args:
            pip: pip executable.
            force: Start another run after the one in progress, whose view may be outdated.
        """
        if _QUIT_HOOK["quitting"]:
            return
        if pip in self._running:
            if force:
                self._running[pip].setProperty("rerun", True)
            return
        started_at = time.monotonic()
        process = _track_process(QProcess(self))
        process.setProgram(pip)
        process.setArguments(["list", "--outdated", "--format=json", "--disable-pip-version-check"])
        self._running[pip] = process

        def finished(exit_code: int, _status) -> None:
            self._running.pop(pip, None)
            output = _read_output(process)
            if output is None:
                _PROCESSES.discard(process)
                return
            rerun = bool(process.property("rerun"))
            _release_process(process)
            try:
                packages = json.loads(output.strip().splitlines()[-1]) if exit_code == 0 else []
            except (ValueError, IndexError):
                packages = []
            if exit_code != 0:
                logger.debug("pip list --outdated failed (%s) for %s", exit_code, pip)
                if pip not in self._results:
                    self.set_result(pip, [])
            else:
                self.set_result(pip, packages, started_at)
            if rerun:
                self.refresh(pip)

        def failed(_error) -> None:
            try:
                stopped = process.state() == QProcess.ProcessState.NotRunning
            except RuntimeError:
                self._running.pop(pip, None)
                _PROCESSES.discard(process)
                return
            if stopped:
                self._running.pop(pip, None)
                _release_process(process)
                if pip not in self._results:
                    self.set_result(pip, [])

        process.finished.connect(finished)
        process.errorOccurred.connect(failed)
        process.start()


_CACHE: Optional[OutdatedCache] = None
_ICON: Optional[QIcon] = None


def _button_icon() -> QIcon:
    """Return the quick-access button icon, loaded once per process."""
    global _ICON
    if _ICON is None:
        _ICON = QIcon(resource_path(ICON_ASSET))
    return _ICON


def outdated_cache() -> OutdatedCache:
    """Return the shared ``pip list --outdated`` cache."""
    global _CACHE
    if _CACHE is None:
        _CACHE = OutdatedCache()
    return _CACHE


class PackageScanner(QObject):
    """
    Per-editor controller: highlights outdated imports, shows their update card on hover and
    owns the quick-access on/off button.
    """

    scan_finished = pyqtSignal()

    def __init__(self, editor: QWidget, file_path: Optional[str] = None, parent=None) -> None:
        """
        Attach the scanner to *editor*.

        Args:
            editor: The ``CodeEditor`` to scan.
            file_path: Path of the edited file.
            parent: Qt parent (normally the editor).
        """
        super().__init__(parent if parent is not None else editor)
        self._editor = editor
        self._file_path = file_path
        self._pip: Optional[str] = None
        self._outdated: dict[str, tuple[str, str, str]] = {}
        self._painted: list = []
        self._card = None
        self._card_span: Optional[tuple[int, int]] = None
        self._local_disabled = False

        self._scan_timer = QTimer(self, singleShot=True, interval=SCAN_DELAY_MS)
        self._scan_timer.timeout.connect(self.scan)
        self._hover_timer = QTimer(self, singleShot=True, interval=HOVER_DELAY_MS)
        self._hover_timer.timeout.connect(self._on_hover_timeout)
        self._close_timer = QTimer(self, interval=CLOSE_POLL_MS)
        self._close_timer.timeout.connect(self._on_close_poll)

        editor.textChanged.connect(self._on_text_changed)
        editor.verticalScrollBar().valueChanged.connect(self.hide_card)
        editor.viewport().installEventFilter(self)
        editor.installEventFilter(self)
        outdated_cache().refreshed.connect(self._on_cache_refreshed)

        strip = editor.quick_access_widget()
        strip.add_button(
            QUICK_ACCESS_KEY,
            _button_icon(),
            _TOOLTIP_ON,
            on_clicked=self.set_enabled,
            checkable=True,
        )
        strip.set_button_visible(QUICK_ACCESS_KEY, True)
        self._sync_button()
        self._scan_timer.start()

    # ------------------------------------------------------------------
    # On / off
    # ------------------------------------------------------------------

    def _key(self) -> Optional[str]:
        """Return the cache key of the editor's file."""
        return file_key(getattr(self._editor, "current_file_path", None) or self._file_path)

    def is_enabled(self) -> bool:
        """Return ``True`` while the scanner highlights this file."""
        key = self._key()
        return key not in DISABLED_FILES if key else not self._local_disabled

    def set_enabled(self, enabled: bool) -> None:
        """
        Turn the scanner on or off for this file; off clears every highlight.

        Args:
            enabled: Whether outdated imports are highlighted.
        """
        key = self._key()
        if key is None:
            self._local_disabled = not enabled
        elif enabled:
            DISABLED_FILES.discard(key)
        else:
            DISABLED_FILES.add(key)
        self._sync_button()
        if enabled:
            self.scan()
        else:
            self._scan_timer.stop()
            self.hide_card()
            self._clear()

    def _sync_button(self) -> None:
        """Mirror the on/off state in the quick-access button."""
        button = self._editor.quick_access_widget().button(QUICK_ACCESS_KEY)
        if button is None:
            return
        enabled = self.is_enabled()
        button.blockSignals(True)
        button.setChecked(enabled)
        button.blockSignals(False)
        button.setToolTip(_TOOLTIP_ON if enabled else _TOOLTIP_OFF)

    # ------------------------------------------------------------------
    # Scanning
    # ------------------------------------------------------------------

    def _on_text_changed(self) -> None:
        """Rescan once typing pauses."""
        self.hide_card()
        if self.is_enabled():
            self._scan_timer.start()

    def _on_cache_refreshed(self, pip: str) -> None:
        """Repaint when a ``pip`` run for this file's environment finishes."""
        if pip == self._pip and self.is_enabled():
            self.scan()

    def scan(self) -> None:
        """Cache the file's imports and highlight those ``pip`` reports as outdated."""
        if not self.is_enabled() or getattr(self._editor, "current_lang", None) != "python":
            self._clear()
            return
        imports = extract_imports(self._editor.text())
        key = self._key() or f"editor:{id(self._editor)}"
        IMPORT_CACHE[key] = {name for name, *_ in imports}
        self._pip = find_pip(self._key())
        if not self._pip:
            return
        outdated = outdated_cache().outdated(self._pip)
        if outdated is None:
            return
        wanted = []
        for name, line, start, end in imports:
            entry = outdated.get(normalize(name))
            if entry is not None and DISMISSED.get((key, normalize(name))) != entry[2]:
                wanted.append((name, line, start, end, entry))
        if wanted != self._painted or not self._highlights_intact(wanted):
            self._clear()
            indicator = self._editor.module_highlighter
            for name, line, start, end, entry in wanted:
                self._editor.highlight_range(line, start, line, end, indicator)
                self._outdated[name] = entry
            self._painted = wanted
        self.scan_finished.emit()

    def _highlights_intact(self, wanted: list) -> bool:
        """Return ``True`` when every wanted import still carries its highlight (an edit
        that retypes a name drops the indicator even though the scan result is unchanged)."""
        indicator = self._editor.module_highlighter
        for _name, line, start, end, _entry in wanted:
            position = self._editor.positionFromLineIndex(line, start)
            span = self._editor.highlight_span_at(position, indicator)
            if span is None or span[1] != self._editor.positionFromLineIndex(line, end):
                return False
        return True

    def outdated_imports(self) -> dict[str, tuple[str, str, str]]:
        """Return ``{import name: (package, installed, latest)}`` currently highlighted."""
        return dict(self._outdated)

    def _clear(self) -> None:
        """Remove every outdated-import highlight."""
        self._outdated.clear()
        self._painted = []
        self._editor.clear_all_highlights(self._editor.module_highlighter)

    # ------------------------------------------------------------------
    # Hover card
    # ------------------------------------------------------------------

    def _span_name(self, span: tuple[int, int]) -> str:
        """Return the top-level import name written in a highlighted span."""
        line, start = self._editor.lineIndexFromPosition(span[0])
        _line, end = self._editor.lineIndexFromPosition(span[1])
        return self._editor.text(line)[start:end].split(".")[0]

    def _span_at_point(self, point) -> Optional[tuple[int, int]]:
        """Return the highlighted span under a viewport point."""
        if not self._outdated:
            return None
        position = self._editor.SendScintilla(QsciScintilla.SCI_POSITIONFROMPOINTCLOSE, point.x(), point.y())
        return self._editor.highlight_span_at(position, self._editor.module_highlighter)

    def claims_hover(self, line: int, column: int) -> bool:
        """
        Return ``True`` when the token at a position is a highlighted import, so the
        documentation flyout stays away from it.

        Args:
            line: 0-based line.
            column: 0-based column.

        Returns:
            Whether this scanner's card owns the hover.
        """
        if not self._outdated:
            return False
        position = self._editor.positionFromLineIndex(int(line), int(column))
        return self._editor.highlight_span_at(position, self._editor.module_highlighter) is not None

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Arm the hover card over highlighted imports; close it on any interaction."""
        kind = event.type()
        if kind == QEvent.Type.MouseMove and watched is self._editor.viewport():
            span = self._span_at_point(event.position().toPoint())
            if span is None:
                self._hover_timer.stop()
            elif span != self._card_span or not self.card_visible():
                self._hover_timer.start()
        elif kind in (
            QEvent.Type.MouseButtonPress,
            QEvent.Type.Wheel,
            QEvent.Type.KeyPress,
            QEvent.Type.Hide,
        ):
            self._hover_timer.stop()
            self.hide_card()
        return False

    def _on_hover_timeout(self) -> None:
        """Open the card for the import still under the mouse."""
        span = self._span_at_point(self._editor.viewport().mapFromGlobal(QCursor.pos()))
        if span is not None:
            self.show_card(span)

    def show_card(self, span: tuple[int, int]) -> bool:
        """
        Show the "new version available" card under a highlighted import.

        Args:
            span: ``(start, end)`` byte positions of the highlighted import.

        Returns:
            ``True`` when the card was shown.
        """
        entry = self._outdated.get(self._span_name(span))
        if entry is None:
            return False
        if self._card is None:
            from editor.widgets.QUpdateMessage import QUpdateMessage

            self._card = QUpdateMessage(self._editor)
            self._card.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
            self._card.update_requested.connect(self.update_package)
            self._card.dismiss_requested.connect(self.dismiss)
        self._card.set_theme_color(self._editor.palette().color(QPalette.ColorRole.Base))
        self._card.set_accent(self._editor.module_highlight_color())
        self._card.set_update(*entry)
        self._card.adjustSize()
        self._editor._dismiss_hover_flyout(force=False)
        self._editor.hide_error_message()
        line, start = self._editor.lineIndexFromPosition(span[0])
        end_line, end = self._editor.lineIndexFromPosition(span[1])
        if not self._editor.place_token_popup(self._card, line, start, end_line, end):
            return False
        self._card_span = span
        self._close_timer.start()
        return True

    def card(self):
        """Return the update card (``None`` until first shown)."""
        return self._card

    def card_visible(self) -> bool:
        """Return ``True`` while the update card is on screen."""
        return self._card is not None and self._card.isVisible()

    def hide_card(self, *_args) -> None:
        """Close the update card."""
        self._close_timer.stop()
        self._card_span = None
        if self.card_visible():
            self._card.hide()

    def _on_close_poll(self) -> None:
        """Close the card once the mouse is neither on it nor on its import."""
        cursor = QCursor.pos()
        on_card = self.card_visible() and self._card.rect().contains(self._card.mapFromGlobal(cursor))
        on_span = self._span_at_point(self._editor.viewport().mapFromGlobal(cursor)) == (self._card_span)
        if not (on_card or on_span):
            self.hide_card()

    # ------------------------------------------------------------------
    # Card actions
    # ------------------------------------------------------------------

    def dismiss(self, package: str) -> None:
        """
        Stop highlighting *package* in this file until a newer release appears.

        Args:
            package: Package name shown on the card.
        """
        self.hide_card()
        key = self._key() or f"editor:{id(self._editor)}"
        for name, entry in list(self._outdated.items()):
            if normalize(entry[0]) == normalize(package):
                DISMISSED[(key, normalize(name))] = entry[2]
        self.scan()

    def update_package(self, package: str) -> bool:
        """
        Run ``pip install --upgrade <package>``; the outcome goes to the notification centre
        and the outdated list is refreshed afterwards.

        Args:
            package: Package name shown on the card.

        Returns:
            ``True`` when pip was started.
        """
        self.hide_card()
        pip = self._pip
        if not pip:
            _notify("error", "Package update failed", f"No pip found to update {package}.")
            return False
        process = _track_process(QProcess(QApplication.instance()))
        process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)

        def finished(exit_code: int, _status) -> None:
            output = _read_output(process, merged=True)
            if output is None:
                _PROCESSES.discard(process)
                return
            output = output.strip()
            _release_process(process)
            if exit_code == 0:
                _notify("success", "Package updated", f"{package} was updated.")
                outdated_cache().mark_updated(pip, package)
            else:
                tail = "\n".join(output.splitlines()[-6:]) or "pip did not report a reason."
                _notify("error", "Package update failed", f"{package}: {tail}")
                outdated_cache().refresh(pip, force=True)

        def failed(error) -> None:
            if error == QProcess.ProcessError.FailedToStart:
                _release_process(process)
                _notify("error", "Package update failed", f"{package}: pip could not be started.")

        process.finished.connect(finished)
        process.errorOccurred.connect(failed)
        _notify("info", "Updating package", f"Updating {package}…")
        process.start(pip, ["install", "--upgrade", "--disable-pip-version-check", package])
        return True

    def shutdown(self) -> None:
        """Detach from the editor: stop timers, close the card and drop the highlights."""
        for timer in (self._scan_timer, self._hover_timer, self._close_timer):
            timer.stop()
        try:
            outdated_cache().refreshed.disconnect(self._on_cache_refreshed)
            self._editor.viewport().removeEventFilter(self)
            self._editor.removeEventFilter(self)
        except (TypeError, RuntimeError):
            pass
        self.hide_card()


def _notify(kind: str, title: str, message: str) -> None:
    """Send a message to the IDE's notification centre."""
    try:
        from editor.utils.notifications.notification_manager import (
            get_notification_manager,
        )

        manager = get_notification_manager()
        {"success": manager.add_success, "error": manager.add_error}.get(kind, manager.add_info)(
            title, message, source="Python"
        )
    except Exception:
        logger.info("%s: %s", title, message)
