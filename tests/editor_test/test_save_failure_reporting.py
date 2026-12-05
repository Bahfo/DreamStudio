"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Save-failure reporting tests: a save that cannot be written must tell the user and keep the buffer
modified, instead of only writing a log line.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest


@pytest.fixture
def errors(monkeypatch) -> list[str]:
    """Collect error notifications raised during the test."""
    collected: list[str] = []

    class _Manager:
        def add_error(self, title, message, source=""):
            collected.append(f"{title}: {message}")

    import editor.utils.notifications.notification_manager as manager_module

    monkeypatch.setattr(manager_module, "get_notification_manager", lambda: _Manager())
    return collected


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0, reason="blocked: POSIX permissions")
def test_unwritable_target_is_reported_and_buffer_stays_modified(qapp, tmp_path: Path, errors) -> None:
    """Saving into a read-only folder notifies the user and leaves the document modified."""
    from editor.Ironica.code_editor import CodeEditor

    folder = tmp_path / "locked"
    folder.mkdir()
    target = folder / "main.py"
    target.write_text("print('old')\n", encoding="utf-8")
    editor = CodeEditor(None)
    editor.load_from_file(str(target))
    editor.setText("print('new')\n")
    editor.setModified(True)
    target.chmod(0o444)
    folder.chmod(0o555)
    try:
        assert editor.save_to_file(str(target)) is False
    finally:
        folder.chmod(0o755)
        target.chmod(0o644)

    assert errors and errors[0].startswith("Save Failed:") and str(target) in errors[0]
    assert editor.isModified()
    assert target.read_text(encoding="utf-8") == "print('old')\n"


def test_encoding_failure_is_reported_not_raised(qapp, tmp_path: Path, errors, monkeypatch) -> None:
    """An encoding error during save is reported instead of escaping into the Qt slot."""
    from editor.Ironica import code_editor as code_editor_module
    from editor.Ironica.code_editor import CodeEditor

    target = tmp_path / "main.py"
    target.write_text("x = 1\n", encoding="utf-8")
    editor = CodeEditor(None)
    editor.load_from_file(str(target))

    def failing_write(*_args, **_kwargs):
        raise UnicodeEncodeError("utf-8", "\ud800", 0, 1, "surrogates not allowed")

    monkeypatch.setattr(code_editor_module, "write_document", failing_write)

    assert editor.save_to_file(str(target)) is False
    assert errors and "surrogates not allowed" in errors[0]
