"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Process-wide error safety net. PyQt6 aborts the whole IDE when an exception escapes a slot unless a
``sys.excepthook`` is installed; this module installs one (plus thread and fatal-signal handlers) that
logs the error, keeps a crash log and tells the user, so a single bug no longer loses unsaved work.
"""

from __future__ import annotations

import faulthandler
import logging
import os
import sys
import threading
import traceback
from pathlib import Path
from typing import IO, Optional

logger = logging.getLogger("DreamStudio.Crash")

_lock = threading.Lock()
_installed = False
_reporting = threading.local()
_fault_log: Optional[IO[str]] = None


def crash_log_path() -> Path:
    """Return the crash log file (``$DREAMSTUDIO_HOME`` or ``~/.dreamstudio``, then ``logs/``)."""
    home = os.environ.get("DREAMSTUDIO_HOME")
    base = Path(home).expanduser() if home else Path.home() / ".dreamstudio"
    return base / "logs" / "crash.log"


def _append_to_crash_log(text: str) -> None:
    """Append *text* to the crash log, ignoring any failure to write it."""
    try:
        path = crash_log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(text)
    except OSError:
        pass


def _notify_user(summary: str) -> None:
    """Show *summary* through the notification centre when the GUI is running."""
    try:
        from PyQt6.QtWidgets import QApplication

        if QApplication.instance() is None:
            return
        from editor.utils.notifications.notification_manager import get_notification_manager

        get_notification_manager().add_error(
            "Unexpected Error",
            f"{summary}. DreamStudio kept running; details are in {crash_log_path()}.",
            "DreamStudio",
        )
    except Exception:
        pass


def report_exception(exc_type, exc_value, exc_traceback, origin: str = "main thread") -> None:
    """Log an uncaught exception, record it in the crash log and notify the user.

    Re-entrant calls (an error raised while reporting an error) are only logged, never re-reported.

    Args:
        exc_type: Exception class.
        exc_value: Exception instance.
        exc_traceback: Traceback object.
        origin: Where the exception escaped (for the log).
    """
    details = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))
    if getattr(_reporting, "active", False):
        logger.critical("Error while reporting an error (%s):\n%s", origin, details)
        return
    _reporting.active = True
    try:
        logger.critical("Uncaught exception in %s:\n%s", origin, details)
        _append_to_crash_log(f"--- uncaught exception in {origin} ---\n{details}\n")
        _notify_user(f"{exc_type.__name__}: {exc_value}")
    finally:
        _reporting.active = False


def _excepthook(exc_type, exc_value, exc_traceback) -> None:
    """``sys.excepthook`` that reports instead of letting PyQt abort the process."""
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_traceback)
        return
    report_exception(exc_type, exc_value, exc_traceback)


def _thread_excepthook(args: threading.ExceptHookArgs) -> None:
    """``threading.excepthook`` that reports exceptions escaping worker threads."""
    if args.exc_type is SystemExit:
        return
    name = args.thread.name if args.thread is not None else "unknown thread"
    report_exception(args.exc_type, args.exc_value, args.exc_traceback, origin=f"thread {name!r}")


def _enable_faulthandler() -> None:
    """Write native crash tracebacks (segfaults, aborts) to the crash log, else to stderr."""
    global _fault_log
    try:
        path = crash_log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        _fault_log = open(path, "a", encoding="utf-8")
        faulthandler.enable(file=_fault_log, all_threads=True)
    except (OSError, ValueError, RuntimeError):
        try:
            faulthandler.enable(all_threads=True)
        except (OSError, ValueError, RuntimeError):
            pass


def install() -> bool:
    """Install the exception hooks and the fault handler once per process.

    Returns:
        ``True`` when this call installed them, ``False`` when they were already installed.
    """
    global _installed
    with _lock:
        if _installed:
            return False
        sys.excepthook = _excepthook
        threading.excepthook = _thread_excepthook
        _enable_faulthandler()
        _installed = True
        return True
