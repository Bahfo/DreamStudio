"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tests for ``QuickAccessWidget``: the permanent icon-button strip pinned to the top-right corner
of every CodeEditor.
"""

import pytest


def _destroy_deferred(qapp) -> None:
    """Run pending ``deleteLater`` calls so no editor outlives its test."""
    from PyQt6.QtCore import QCoreApplication, QEvent

    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()


@pytest.fixture
def editor(qapp):
    """Build and show a CodeEditor."""
    from editor.Ironica.code_editor import CodeEditor

    widget = CodeEditor()
    widget.setText("\n".join(f"line {i}" for i in range(200)))
    widget.resize(600, 300)
    widget.show()
    qapp.processEvents()
    yield widget
    widget.close()
    widget.deleteLater()
    _destroy_deferred(qapp)


def _add(strip, key="a"):
    """Add an icon-only button."""
    from PyQt6.QtGui import QIcon

    return strip.add_button(key, QIcon(), f"tip {key}", checkable=True)


class TestQuickAccessWidget:
    """Visibility, placement and button management of the strip."""

    def test_every_editor_owns_a_strip(self, editor):
        from editor.Ironica.utils.quick_access_widget import QuickAccessWidget

        strip = editor.quick_access_widget()
        assert isinstance(strip, QuickAccessWidget)
        assert strip.parent() is editor

    def test_strip_is_collapsed_without_buttons(self, editor):
        assert not editor.quick_access_widget().isVisible()

    def test_add_button_shows_icon_only_button(self, editor):
        from PyQt6.QtCore import Qt

        strip = editor.quick_access_widget()
        button = _add(strip)
        assert strip.isVisible()
        assert button.text() == ""
        assert button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly
        assert button.toolTip() == "tip a"

    def test_add_button_twice_returns_same_button(self, editor):
        strip = editor.quick_access_widget()
        assert _add(strip) is _add(strip)
        assert strip.button_keys() == ["a"]

    def test_strip_sits_in_top_right_of_viewport(self, editor):
        strip = editor.quick_access_widget()
        _add(strip)
        viewport = editor.viewport().geometry()
        geometry = strip.geometry()
        assert geometry.right() <= viewport.right()
        assert viewport.right() - geometry.right() <= strip.MARGIN + 1
        assert geometry.top() - viewport.top() == strip.MARGIN

    def test_strip_follows_editor_resize(self, qapp, editor):
        strip = editor.quick_access_widget()
        _add(strip)
        editor.resize(900, 300)
        qapp.processEvents()
        viewport = editor.viewport().geometry()
        assert viewport.right() - strip.geometry().right() <= strip.MARGIN + 1

    def test_hiding_last_button_collapses_strip(self, editor):
        strip = editor.quick_access_widget()
        _add(strip)
        strip.set_button_visible("a", False)
        assert not strip.isVisible()
        strip.set_button_visible("a", True)
        assert strip.isVisible()

    def test_click_forwards_checked_state(self, editor):
        from PyQt6.QtGui import QIcon

        seen = []
        strip = editor.quick_access_widget()
        button = strip.add_button("t", QIcon(), "t", on_clicked=seen.append, checkable=True)
        button.click()
        button.click()
        assert seen == [True, False]
