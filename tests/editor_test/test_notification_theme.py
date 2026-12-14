"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tests that notification toasts and notifications-panel cards take their colours from the active
IDE theme: surface-derived fill and border, theme diagnostic colours for severities, a soft error
tint that never compounds, correct toast sizing, and hover keeping a toast on screen.
"""

import pytest
from PyQt6.QtGui import QColor, QPalette


def _destroy_deferred(qapp) -> None:
    """Run pending ``deleteLater`` calls so no widget outlives its test."""
    from PyQt6.QtCore import QCoreApplication, QEvent

    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()


@pytest.fixture
def host(qapp):
    """Build a shown window whose palette stands in for the IDE theme."""
    from PyQt6.QtWidgets import QWidget

    window = QWidget()
    window.resize(800, 500)
    window.show()
    qapp.processEvents()
    yield window
    window.close()
    window.deleteLater()
    _destroy_deferred(qapp)


def _set_surface(widget, color: str) -> None:
    """Give *widget* a theme surface colour."""
    palette = widget.palette()
    palette.setColor(QPalette.ColorRole.Window, QColor(color))
    widget.setPalette(palette)


def _note(kind: str, message: str = "Something happened."):
    """Create a notification of *kind* through the notification manager."""
    from editor.utils.notifications.notification_manager import get_notification_manager

    return getattr(get_notification_manager(), f"add_{kind}")("Title", message, source="Python")


class TestBalloonColours:
    """Colour derivation shared by toasts and panel cards."""

    @pytest.mark.parametrize("kind", ["ERROR", "WARNING", "INFO"])
    def test_severity_uses_theme_diagnostic_palette(self, kind):
        from editor.Ironica.retheme import diagnostic_palette
        from editor.utils.notifications.notification_manager import NotificationType
        from editor.utils.notifications.notification_style import severity_color

        color = severity_color(NotificationType[kind], QColor("#2B2B2B"))
        assert color.name() == QColor(diagnostic_palette()[kind]).name()

    def test_fill_follows_surface_brightness(self):
        from editor.utils.notifications.notification_manager import NotificationType
        from editor.utils.notifications.notification_style import balloon_colors

        dark = balloon_colors(QColor("#2B2B2B"), NotificationType.INFO)
        light = balloon_colors(QColor("#F2F2F2"), NotificationType.INFO)
        assert QColor(dark["fill"]).lightness() < 128
        assert QColor(light["fill"]).lightness() > 128
        assert QColor(dark["title"]).lightness() > QColor(dark["fill"]).lightness()
        assert QColor(light["title"]).lightness() < QColor(light["fill"]).lightness()

    def test_only_errors_are_tinted(self):
        from editor.utils.notifications.notification_manager import NotificationType
        from editor.utils.notifications.notification_style import balloon_colors

        surface = QColor("#2B2B2B")
        info = balloon_colors(surface, NotificationType.INFO)
        warning = balloon_colors(surface, NotificationType.WARNING)
        error = balloon_colors(surface, NotificationType.ERROR)
        assert info["fill"] == warning["fill"]
        assert error["fill"] != info["fill"]
        assert QColor(error["fill"]).red() > QColor(info["fill"]).red()


class TestToast:
    """Theme, sizing and hover behaviour of the floating toast."""

    def test_toast_takes_window_surface(self, qapp, host):
        from editor.utils.toast_manager.toast_manager import ToastNotification

        _set_surface(host, "#2B2B2B")
        dark = ToastNotification(_note("info"), parent=host)
        dark_fill = dark.colors()["fill"]
        _set_surface(host, "#F2F2F2")
        light = ToastNotification(_note("info"), parent=host)
        assert QColor(dark_fill).lightness() < 128
        assert QColor(light.colors()["fill"]).lightness() > 128
        assert dark_fill in dark.styleSheet()

    def test_toast_has_no_fixed_stripe_colours(self, host):
        from editor.utils.toast_manager.toast_manager import ToastNotification

        toast = ToastNotification(_note("error"), parent=host)
        sheet = toast.styleSheet()
        assert "border-left" not in sheet
        assert "#888888" not in sheet
        assert "border-radius: 6px" in sheet

    def test_single_line_toast_is_not_padded_for_two_lines(self, host):
        from editor.utils.toast_manager.toast_manager import ToastNotification

        short = ToastNotification(_note("warning", "Short."), parent=host)
        long = ToastNotification(_note("warning", "Long message. " * 20), parent=host)
        short.adjustSize()
        long.adjustSize()
        assert short.width() == ToastNotification.WIDTH
        assert short.height() < long.height()
        same = ToastNotification(_note("info", "Short."), parent=host)
        same.adjustSize()
        assert short.height() == same.height()

    def test_hover_pauses_auto_dismiss(self, qapp, host):
        from PyQt6.QtCore import QEvent, QPointF
        from PyQt6.QtGui import QEnterEvent

        from editor.utils.toast_manager.toast_manager import ToastNotification

        toast = ToastNotification(_note("info"), duration=5000, parent=host)
        toast.show_toast()
        assert toast.timer.isActive()
        toast.enterEvent(QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(5, 5)))
        assert not toast.timer.isActive()
        toast.leaveEvent(QEvent(QEvent.Type.Leave))
        assert toast.timer.isActive()

    def test_close_button_dismisses(self, qapp, host):
        from editor.utils.toast_manager.toast_manager import ToastNotification

        toast = ToastNotification(_note("info"), parent=host)
        toast.show_toast()
        toast.close_button.click()
        assert toast.fade_out.state() == toast.fade_out.State.Running


class TestPanelCard:
    """Theme of the notification cards in the side panel."""

    def _card(self, host, kind):
        from PyQt6.QtWidgets import QVBoxLayout

        from editor.utils.notifications.notifications_panel import NotificationCard

        card = NotificationCard(_note(kind))
        layout = host.layout() or QVBoxLayout(host)
        layout.addWidget(card)
        card.show()
        return card

    def test_card_has_no_fixed_stripe(self, qapp, host):
        card = self._card(host, "warning")
        assert "border-left" not in card.styleSheet()
        assert "border-bottom" in card.styleSheet()

    def test_error_card_tint_comes_from_parent_and_never_compounds(self, qapp, host):
        _set_surface(host, "#2B2B2B")
        card = self._card(host, "error")
        qapp.processEvents()
        first = card.styleSheet()
        for _ in range(3):
            card.apply_theme()
            qapp.processEvents()
        assert card.styleSheet() == first
        fill = first.split("background-color: ")[1][:7]
        assert QColor(fill).lightness() < 128

    def test_card_follows_theme_switch(self, qapp, host):
        dark_theme = "QWidget { background-color: #2B2B2B; color: #BBBBBB; }"
        light_theme = "QWidget { background-color: #F2F2F2; color: #202020; }"
        qapp.setStyleSheet(dark_theme)
        try:
            card = self._card(host, "error")
            for _ in range(3):
                qapp.processEvents()
            dark_fill = card.styleSheet().split("background-color: ")[1][:7]
            qapp.setStyleSheet(light_theme)
            for _ in range(3):
                qapp.processEvents()
            light_fill = card.styleSheet().split("background-color: ")[1][:7]
        finally:
            qapp.setStyleSheet("")
            qapp.processEvents()
        assert QColor(dark_fill).lightness() < 128
        assert QColor(light_fill).lightness() > 128
