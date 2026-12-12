"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tests for the Python plugin's outdated-package scanner: import extraction, highlighting of
imports that ``pip list --outdated`` reports, the update card, Dismiss, and the quick-access
on/off button. ``pip`` itself is never run: its JSON result is fed to the shared cache.
"""

import pytest

from editor.Ironica.plugins.python import package_scanner as ps

PIP = "/fake/pip"
SOURCE = "import os\nimport numpy as np, requests\nfrom PyQt6.QtCore import Qt\nx = 1\n"
OUTDATED = [
    {"name": "numpy", "version": "1.26.4", "latest_version": "2.1.0"},
    {"name": "PyQt6", "version": "6.7.0", "latest_version": "6.8.1"},
]


def _destroy_deferred(qapp) -> None:
    """Run pending ``deleteLater`` calls so no editor outlives its test."""
    from PyQt6.QtCore import QCoreApplication, QEvent

    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()


@pytest.fixture
def scanner(qapp, monkeypatch, tmp_path):
    """Build a Python CodeEditor with a scanner whose pip result is already cached."""
    from editor.Ironica.code_editor import CodeEditor

    monkeypatch.setattr(ps, "find_pip", lambda _path: PIP)
    ps.DISABLED_FILES.clear()
    ps.DISMISSED.clear()
    cache = ps.outdated_cache()
    cache._results[PIP] = (float("inf"), {})
    editor = CodeEditor()
    editor.current_lang = "python"
    editor.setText(SOURCE)
    editor.resize(640, 300)
    editor.show()
    path = str(tmp_path / "sample.py")
    editor._module_update_scanner = ps.PackageScanner(editor, path)
    editor._module_update_scanner.scan()
    cache.set_result(PIP, OUTDATED)
    qapp.processEvents()
    yield editor._module_update_scanner
    editor.close()
    editor.deleteLater()
    _destroy_deferred(qapp)
    cache._results.pop(PIP, None)


def _highlighted(editor):
    """Return the highlighted text of every module-highlighter span."""
    data = editor.text().encode("utf-8")
    return [data[a:b].decode() for a, b in editor.highlight_spans(editor.module_highlighter)]


class TestExtractImports:
    """Import names and their columns come out of plain and from-imports."""

    def test_extracts_every_module_with_columns(self):
        found = ps.extract_imports(SOURCE)
        assert found == [
            ("os", 0, 7, 9),
            ("numpy", 1, 7, 12),
            ("requests", 1, 20, 28),
            ("PyQt6", 2, 5, 17),
        ]

    def test_skips_relative_and_non_import_lines(self):
        assert ps.extract_imports("from . import x\nprint('import y')\n# import z\n") == []

    def test_normalize_folds_separators(self):
        assert ps.normalize("typing_extensions") == ps.normalize("Typing.Extensions")


class TestHighlighting:
    """Outdated imports are highlighted and cached."""

    def test_outdated_imports_are_highlighted(self, scanner):
        assert _highlighted(scanner._editor) == ["numpy", "PyQt6.QtCore"]
        assert set(scanner.outdated_imports()) == {"numpy", "PyQt6"}

    def test_imports_are_cached_per_file(self, scanner):
        assert ps.IMPORT_CACHE[scanner._key()] == {"os", "numpy", "requests", "PyQt6"}

    def test_highlighted_import_claims_hover(self, scanner):
        assert scanner._editor.is_hover_claimed(1, 9)
        assert not scanner._editor.is_hover_claimed(0, 8)


class TestUpdateCard:
    """Hover card content and actions."""

    def test_card_names_package_and_versions(self, scanner):
        span = scanner._editor.highlight_spans(scanner._editor.module_highlighter)[0]
        assert scanner.show_card(span)
        card = scanner.card()
        assert card.isVisible()
        assert card.message == "A new version of numpy is available."
        assert card.code() == "1.26.4 → 2.1.0"
        assert card.update_button().text() == "Update Now"
        assert card.dismiss_button().text() == "Dismiss"

    def test_dismiss_removes_only_that_package(self, scanner):
        span = scanner._editor.highlight_spans(scanner._editor.module_highlighter)[0]
        scanner.show_card(span)
        scanner.card().dismiss_button().click()
        assert not scanner.card_visible()
        assert _highlighted(scanner._editor) == ["PyQt6.QtCore"]

    def test_update_button_runs_pip_install_upgrade(self, scanner, monkeypatch):
        started = []
        monkeypatch.setattr(ps.QProcess, "start", lambda self, prog, args: started.append((prog, args)))
        monkeypatch.setattr(ps, "_notify", lambda *args: None)
        span = scanner._editor.highlight_spans(scanner._editor.module_highlighter)[0]
        scanner.show_card(span)
        scanner.card().update_button().click()
        assert started == [(PIP, ["install", "--upgrade", "--disable-pip-version-check", "numpy"])]


class TestQuickAccessToggle:
    """The quick-access button shuts the scanner down for the file."""

    def test_button_is_registered_and_checked(self, scanner):
        button = scanner._editor.quick_access_widget().button(ps.QUICK_ACCESS_KEY)
        assert button is not None and button.isChecked()

    def test_toggle_off_clears_highlights_for_file(self, scanner):
        button = scanner._editor.quick_access_widget().button(ps.QUICK_ACCESS_KEY)
        button.click()
        assert _highlighted(scanner._editor) == []
        assert not scanner.is_enabled()
        assert scanner._key() in ps.DISABLED_FILES
        scanner._editor.setText(SOURCE + "\n")
        scanner.scan()
        assert _highlighted(scanner._editor) == []

    def test_toggle_on_restores_highlights(self, scanner):
        button = scanner._editor.quick_access_widget().button(ps.QUICK_ACCESS_KEY)
        button.click()
        button.click()
        assert scanner.is_enabled()
        assert _highlighted(scanner._editor) == ["numpy", "PyQt6.QtCore"]
