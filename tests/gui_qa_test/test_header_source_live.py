"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Live Switch Header/Source tests: the command opens the companion file in the real window, the Code
menu entry follows the active language, and a file without companions is reported, not opened.
"""

import time
from pathlib import Path

import pytest

from harness import assert_alive, pump

pytestmark = [pytest.mark.gui, pytest.mark.e2e]


def _open(qapp, window, path: Path) -> None:
    """Open *path* in the window's editor tabs.

    Args:
        qapp: Live QApplication instance.
        window: The DreamStudio main window.
        path: File to open.
    """
    window.hero_window._text_editor_center.tabs.open_file_by_path(str(path))
    pump(qapp, 200)


def _current_key(window) -> str:
    """Return the dedup key of the active tab.

    Args:
        window: The DreamStudio main window.

    Returns:
        The tab's file key, or an empty string.
    """
    tabs = window.hero_window._text_editor_center.tabs
    return getattr(tabs.currentWidget(), "file_key", "") or ""


def _wait_for_key(qapp, window, key: str, timeout: float = 5.0) -> None:
    """Process events until the active tab has *key*.

    Args:
        qapp: Live QApplication instance.
        window: The DreamStudio main window.
        key: Expected file key.
        timeout: Seconds to wait.
    """
    deadline = time.monotonic() + timeout
    while _current_key(window) != key and time.monotonic() < deadline:
        pump(qapp, 30)


class TestSwitchHeaderSource:
    """Header <-> source switching in the live IDE."""

    def test_header_opens_its_source_and_back(self, qapp, qa_window, sample_tree):
        """From a header the command opens the source, and from the source the header."""
        window = qa_window
        tabs = window.hero_window._text_editor_center.tabs
        header = Path(sample_tree) / "include" / "geo" / "shape.hpp"
        source = Path(sample_tree) / "src" / "geo" / "shape.cpp"
        header.parent.mkdir(parents=True)
        source.parent.mkdir(parents=True)
        header.write_text("int area();\n", encoding="utf-8")
        source.write_text(
            '#include "geo/shape.hpp"\nint area() { return 1; }\n', encoding="utf-8"
        )

        _open(qapp, window, header)
        window.set_switch_header_source()
        _wait_for_key(qapp, window, tabs.resolve_key(str(source)))
        assert _current_key(window) == tabs.resolve_key(
            str(source)
        ), "source did not open"

        window.set_switch_header_source()
        _wait_for_key(qapp, window, tabs.resolve_key(str(header)))
        assert _current_key(window) == tabs.resolve_key(
            str(header)
        ), "header did not reopen"
        assert_alive(qapp, window)

    def test_menu_entry_follows_the_language(self, qapp, qa_window, sample_tree):
        """The Code menu entry is enabled for C/C++ files and disabled for Python."""
        window = qa_window
        header = Path(sample_tree) / "solo.h"
        header.write_text("void solo();\n", encoding="utf-8")

        _open(qapp, window, Path(sample_tree) / "main.py")
        window.title_bar.refresh_action_states()
        action = window.title_bar._menu_actions["set_switch_header_source"]
        assert not action.isEnabled(), "enabled for a Python file"

        _open(qapp, window, header)
        window.title_bar.refresh_action_states()
        assert action.isEnabled(), "disabled for a C/C++ header"

    def test_missing_companion_is_reported(self, qapp, qa_window, sample_tree):
        """A header without a source stays the active tab and raises a warning."""
        from editor.utils.notifications.notification_manager import (
            get_notification_manager,
        )

        window = qa_window
        tabs = window.hero_window._text_editor_center.tabs
        header = Path(sample_tree) / "lonely.h"
        header.write_text("void lonely();\n", encoding="utf-8")
        _open(qapp, window, header)

        manager = get_notification_manager()

        def reported() -> bool:
            """Return True once the missing-companion warning is listed.

            Returns:
                Whether a notification names the header.
            """
            return any(
                "lonely.h" in note.message for note in manager.get_all_notifications()
            )

        window.set_switch_header_source()
        deadline = time.monotonic() + 5.0
        while not reported() and time.monotonic() < deadline:
            pump(qapp, 30)

        assert reported(), "no notification reported the missing companion"
        assert _current_key(window) == tabs.resolve_key(str(header))
        assert_alive(qapp, window)
