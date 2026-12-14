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


class TestHoverPriority:
    """On a highlighted import, the update card wins over the diagnostic flyout."""

    def test_diagnostic_on_highlighted_import_shows_no_flyout(self, scanner, monkeypatch):
        from PyQt6.QtCore import QPoint
        from PyQt6.QtWidgets import QWidget

        from editor.Ironica.utils.hover_controller import HoverController

        editor = scanner._editor
        editor.set_diagnostic_labels(
            [
                {
                    "start_line": 1,
                    "start_col": 7,
                    "end_line": 1,
                    "end_col": 12,
                    "text": 'Import "numpy" could not be resolved',
                }
            ]
        )
        assert editor.diagnostic_label_at(1, 9)
        shown = []
        controller = HoverController(editor=editor, flyout=QWidget(), provider=None)
        monkeypatch.setattr(controller, "_point_inside_editor", lambda _pos: True)
        monkeypatch.setattr(controller, "_position_flyout_anchor", lambda _l, _c: QPoint(1, 1))
        monkeypatch.setattr(controller, "_present_hover", lambda *args: shown.append(args))
        monkeypatch.setattr(controller, "_show_diagnostic_card", lambda *args: shown.append(args))
        controller._target_line, controller._target_col = 1, 9
        controller._on_hover_timeout()
        controller.shutdown()
        assert shown == []

    def test_diagnostic_on_plain_import_still_shows(self, scanner, monkeypatch):
        from PyQt6.QtCore import QPoint
        from PyQt6.QtWidgets import QWidget

        from editor.Ironica.utils.hover_controller import HoverController

        editor = scanner._editor
        editor.set_diagnostic_labels(
            [{"start_line": 0, "start_col": 7, "end_line": 0, "end_col": 9, "text": "unused"}]
        )
        shown = []
        flyout_shown = []
        controller = HoverController(editor=editor, flyout=QWidget(), provider=None)
        monkeypatch.setattr(controller, "_point_inside_editor", lambda _pos: True)
        monkeypatch.setattr(controller, "_position_flyout_anchor", lambda _l, _c: QPoint(1, 1))
        monkeypatch.setattr(controller, "_present_hover", lambda *args: flyout_shown.append(args))
        monkeypatch.setattr(controller, "_show_diagnostic_card", lambda *args: shown.append(args))
        controller._target_line, controller._target_col = 0, 8
        controller._on_hover_timeout()
        controller.shutdown()
        assert shown == [(0, 8, "unused")]
        assert flyout_shown == []


def _pump(qapp, until, timeout: float = 10.0) -> bool:
    """Process events until *until()* holds or *timeout* passes."""
    import time

    end = time.monotonic() + timeout
    while time.monotonic() < end:
        qapp.processEvents()
        if until():
            return True
        time.sleep(0.01)
    return until()


class TestAfterUpdate:
    """A finished update refreshes the cache and the highlights on its own."""

    def test_mark_updated_drops_highlight_immediately(self, qapp, scanner, monkeypatch):
        monkeypatch.setattr(ps.OutdatedCache, "refresh", lambda self, pip, force=False: None)
        ps.outdated_cache().mark_updated(PIP, "numpy")
        qapp.processEvents()
        assert _highlighted(scanner._editor) == ["PyQt6.QtCore"]

    def test_stale_pip_run_does_not_restore_updated_package(self, qapp, scanner, monkeypatch):
        import time

        monkeypatch.setattr(ps.OutdatedCache, "refresh", lambda self, pip, force=False: None)
        started_before_update = time.monotonic()
        ps.outdated_cache().mark_updated(PIP, "numpy")
        ps.outdated_cache().set_result(PIP, OUTDATED, started_before_update)
        qapp.processEvents()
        assert _highlighted(scanner._editor) == ["PyQt6.QtCore"]

    def test_update_now_end_to_end_with_real_processes(self, qapp, scanner, monkeypatch, tmp_path):
        """A stand-in ``pip`` script is really executed for install and for list --outdated."""
        state = tmp_path / "installed"
        fake_pip = tmp_path / "pip"
        fake_pip.write_text(
            "#!/bin/sh\n"
            f'if [ "$1" = "install" ]; then touch "{state}"; exit 0; fi\n'
            f'if [ -f "{state}" ]; then\n'
            '  echo \'[{"name": "PyQt6", "version": "6.7.0", "latest_version": "6.8.1"}]\'\n'
            "else\n"
            '  echo \'[{"name": "numpy", "version": "1.26.4", "latest_version": "2.1.0"}]\'\n'
            "fi\n"
        )
        fake_pip.chmod(0o755)
        monkeypatch.setattr(ps, "_notify", lambda *args: None)
        scanner._pip = str(fake_pip)
        monkeypatch.setattr(ps, "find_pip", lambda _path: str(fake_pip))
        cache = ps.outdated_cache()
        cache.set_result(str(fake_pip), OUTDATED)
        scanner.scan()
        assert _highlighted(scanner._editor) == ["numpy", "PyQt6.QtCore"]

        assert scanner.update_package("numpy")
        assert _pump(qapp, lambda: state.exists() and "numpy" not in scanner.outdated_imports())
        assert _pump(qapp, lambda: str(fake_pip) not in cache._running)
        assert _highlighted(scanner._editor) == ["PyQt6.QtCore"]
        cache._results.pop(str(fake_pip), None)


class TestScanCost:
    """Rescans without changes leave the highlights alone; edits that drop them repaint."""

    def test_unchanged_rescan_does_not_repaint(self, scanner, monkeypatch):
        calls = []
        monkeypatch.setattr(scanner._editor, "clear_all_highlights", lambda ind: calls.append(ind))
        scanner.scan()
        assert calls == []

    def test_retyped_import_is_highlighted_again(self, scanner):
        editor = scanner._editor
        editor.setSelection(1, 7, 1, 12)
        editor.replaceSelectedText("numpy")
        scanner.scan()
        assert _highlighted(editor) == ["numpy", "PyQt6.QtCore"]

    def test_extract_imports_handles_crlf_and_indentation(self):
        source = "x = 1\r\n    import numpy\r\nif y:\r\n\tfrom a.b import c\r\n"
        assert ps.extract_imports(source) == [("numpy", 1, 11, 16), ("a", 3, 6, 9)]


class TestCardAccent:
    """The update card is tinted with the same theme colour as the highlight."""

    def test_card_accent_matches_module_highlight(self, scanner):
        editor = scanner._editor
        scanner.show_card(editor.highlight_spans(editor.module_highlighter)[0])
        card = scanner.card()
        assert card.SEVERITY_ACCENTS["update"] == editor.module_highlight_color().name()
