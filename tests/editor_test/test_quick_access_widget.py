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


class TestQuickAccessTheming:
    """Theme changes restyle the strip without re-entering the restyle."""

    def test_stylesheet_change_does_not_recurse(self, qapp, editor):
        strip = editor.quick_access_widget()
        _add(strip)
        editor.setStyleSheet("QWidget { color: #101010; }")
        strip.setStyleSheet(strip.styleSheet() + " ")
        qapp.processEvents()
        assert strip.isVisible()

    def test_palette_change_recomputes_colours(self, qapp, editor):
        from PyQt6.QtGui import QColor, QPalette

        strip = editor.quick_access_widget()
        _add(strip)
        light_fill = strip.colors()[0]
        palette = editor.palette()
        palette.setColor(QPalette.ColorRole.Base, QColor("#1E1E1E"))
        editor.setPalette(palette)
        editor.retheme("dark")
        qapp.processEvents()
        assert strip.colors()[0] != light_fill
        assert QColor(strip.colors()[0]).lightness() < 128

    def test_app_stylesheet_theme_restyles_strip(self, qapp, editor):
        from PyQt6.QtGui import QColor

        strip = editor.quick_access_widget()
        _add(strip)
        before = strip.styleSheet()
        qapp.setStyleSheet("QWidget { background: #111111; color: #eeeeee; }")
        try:
            for _ in range(5):
                qapp.processEvents()
            assert QColor(strip.colors()[0]).lightness() < 128
            assert strip.styleSheet() != before
        finally:
            qapp.setStyleSheet("")
            qapp.processEvents()


class TestQuickAccessOrientation:
    """The strip grows downwards, one button per row."""

    def test_buttons_stack_vertically(self, qapp, editor):
        strip = editor.quick_access_widget()
        first = _add(strip, "first")
        second = _add(strip, "second")
        qapp.processEvents()
        assert first.x() == second.x()
        assert second.y() > first.y()
        assert strip.width() < 2 * strip.BUTTON_SIZE
        assert strip.height() >= 2 * strip.BUTTON_SIZE

    def test_strip_stays_in_top_right_when_growing(self, qapp, editor):
        strip = editor.quick_access_widget()
        _add(strip, "first")
        top = strip.geometry().top()
        right = strip.geometry().right()
        _add(strip, "second")
        qapp.processEvents()
        assert strip.geometry().top() == top
        assert strip.geometry().right() == right


class TestQuickAccessIcons:
    """Button icons are redrawn in the theme foreground."""

    def test_icon_is_tinted_with_theme_foreground(self, qapp, editor):
        from PyQt6.QtGui import QColor, QIcon, QPixmap

        source = QPixmap(16, 16)
        source.fill(QColor("#797979"))
        strip = editor.quick_access_widget()
        button = strip.add_button("tint", QIcon(source), "tint")
        image = button.icon().pixmap(16, 16).toImage()
        drawn = image.pixelColor(8, 8)
        assert drawn.name() == strip.icon_color().name()
        assert drawn.name() != "#797979"
