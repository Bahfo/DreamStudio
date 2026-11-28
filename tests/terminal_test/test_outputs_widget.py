"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tests for OutputsWidget.
"""

import sys

import pytest

from editor.terminal.OutputsWidget.output_widget import OutputWidget


class TestOutputWidget:
    def test_append_and_clear(self, qapp):
        w = OutputWidget()
        w.append_text("Hello")
        w.append_text(" World")
        assert "Hello World" in w._text.toPlainText()
        w.clear()
        assert w._text.toPlainText() == ""
        w.deleteLater()
        qapp.processEvents()

    def test_large_output(self, qapp):
        w = OutputWidget()
        for _ in range(1000):
            w.append_text("line\n")
        assert w._text.toPlainText().count("line") == 1000
        w.deleteLater()
        qapp.processEvents()

    def test_unicode(self, qapp):
        w = OutputWidget()
        w.append_text("héllo 🎉")
        assert "héllo" in w._text.toPlainText()
        w.deleteLater()
        qapp.processEvents()

    def test_content_has_document_margin(self, qapp):
        w = OutputWidget()
        assert w._text.document().documentMargin() == 10
        w.deleteLater()
        qapp.processEvents()


class TestOutputRouting:
    def test_source_switch_shows_that_route_only(self, qapp):
        w = OutputWidget()
        w.append_text("engine line\n")
        w.append_text("build line\n", source="Build")

        assert "engine line" in w._text.toPlainText()
        assert "build line" not in w._text.toPlainText()

        w.chooseOutputSource.setCurrentText("Build")
        assert "build line" in w._text.toPlainText()
        assert "engine line" not in w._text.toPlainText()

        w.chooseOutputSource.setCurrentText("DreamStudio Engine")
        assert "engine line" in w._text.toPlainText()
        w.deleteLater()
        qapp.processEvents()

    def test_saveholder_keeps_only_last_50_lines(self, qapp):
        w = OutputWidget()
        for i in range(120):
            w.append_text(f"line {i}\n")
        w.chooseOutputSource.setCurrentText("Run")
        w.chooseOutputSource.setCurrentText("DreamStudio Engine")

        lines = w._text.toPlainText().splitlines()
        assert len(lines) == 50
        assert lines[0] == "line 70"
        assert lines[-1] == "line 119"
        w.deleteLater()
        qapp.processEvents()

    def test_level_colours_the_output(self, qapp):
        w = OutputWidget()
        w.append_text("boom\n", level="error")
        fragment = w._text.document().firstBlock().begin().fragment()
        colour = fragment.charFormat().foreground().color().name().lower()
        assert colour == "#e74c3c"
        w.deleteLater()
        qapp.processEvents()


class TestEngineLogging:
    def test_logger_output_lands_in_engine_route(self, qapp):
        import logging
        import time

        w = OutputWidget()
        engine = logging.getLogger("tests.dreamstudio_engine")
        engine.setLevel(logging.INFO)
        engine.info("engine pipeline ready 4242")

        deadline = time.time() + 2.0
        while "engine pipeline ready 4242" not in w._text.toPlainText():
            if time.time() >= deadline:
                break
            qapp.processEvents()
            time.sleep(0.02)

        text = w._text.toPlainText()
        assert "engine pipeline ready 4242" in text
        assert "INFO" in text
        w.deleteLater()
        qapp.processEvents()

    def test_default_level_logger_info_is_captured(self, qapp):
        """An INFO record from a logger with no level set reaches the route.

        Most IDE modules use ``logging.getLogger(__name__)`` without setting a
        level, so the bridge must not depend on each module opting in.
        """
        import logging
        import time

        w = OutputWidget()
        engine = logging.getLogger("tests.dreamstudio_default_level")
        engine.setLevel(logging.NOTSET)
        engine.info("default level info 5150")

        deadline = time.time() + 2.0
        while "default level info 5150" not in w._text.toPlainText():
            if time.time() >= deadline:
                break
            qapp.processEvents()
            time.sleep(0.02)

        assert "default level info 5150" in w._text.toPlainText()
        w.deleteLater()
        qapp.processEvents()

    def test_engine_and_debug_routes_are_separate(self, qapp):
        w = OutputWidget()
        w.append_text("engine only\n", source="DreamStudio Engine", level="info")
        w.append_text("debug only\n", source="Debug", level="debug")

        assert "engine only" in w._text.toPlainText()
        assert "debug only" not in w._text.toPlainText()

        w.show_source("Debug")
        assert "debug only" in w._text.toPlainText()
        assert "engine only" not in w._text.toPlainText()
        w.deleteLater()
        qapp.processEvents()
