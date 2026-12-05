"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tests for SplashController and RecoveryWindow.
"""

import pytest


class TestSplashController:
    """Tests for SplashController construction and timing contract."""

    def test_splash_creation(self, qapp):
        """SplashController can be constructed without showing."""
        from config.splash import SplashController

        splash = SplashController()

        assert splash is not None
        assert splash.is_visible is False
        assert hasattr(splash, "show")
        assert hasattr(splash, "close")
        assert hasattr(splash, "update_status")
        assert hasattr(splash, "set_step_count")

    def test_minimum_visible_duration_constant(self):
        """Splash enforces a five second minimum visible duration."""
        from config import splash as splash_module

        assert splash_module._MIN_VISIBLE_SECONDS == 5.0


class TestRecoveryWindow:
    """Tests for RecoveryWindow crash display."""

    def test_recovery_window_creation(self, qapp):
        """RecoveryWindow renders the supplied message."""
        from config.recovery import RecoveryWindow

        window = RecoveryWindow(message="Test error message")

        assert window._message == "Test error message"
        assert window.windowTitle() == "DreamStudio - Startup Error"
        window.deleteLater()

    def test_recovery_window_custom_details_and_actions(self, qapp):
        """Recovery actions are retained for the retry path."""
        from config.recovery import RecoveryWindow

        called = []
        window = RecoveryWindow(
            title="Custom Title",
            message="Boom",
            details="Traceback",
            recovery_actions=[("retry", lambda: called.append("retry"))],
        )

        assert window.windowTitle() == "Custom Title"
        assert window._details == "Traceback"
        assert window._recovery_actions
        window.deleteLater()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])


@pytest.fixture
def fast_splash(qapp, monkeypatch):
    """A SplashController with a near-instant fade and no minimum visible time."""
    from config import splash as splash_module

    monkeypatch.setattr(splash_module, "_FADE_IN_MS", 20)
    monkeypatch.setattr(splash_module, "_MIN_VISIBLE_SECONDS", 0.0)
    controller = splash_module.SplashController()
    yield controller
    controller.close()


def _expected_origin(widget):
    """Top-left point that centres *widget* in its screen's available geometry."""
    from PyQt6.QtCore import QPoint

    area = widget.screen().availableGeometry()
    return QPoint(
        area.x() + (area.width() - widget.width()) // 2,
        area.y() + (area.height() - widget.height()) // 2,
    )


class TestSplashCentering:
    """Tests for pinning the splash to the centre of its screen."""

    def test_show_keeps_splash_window_type(self, fast_splash):
        """The splash keeps Qt's SplashScreen type so the WM does not re-place it."""
        from PyQt6.QtCore import Qt

        fast_splash.show()
        flags = fast_splash._splash.windowFlags()

        assert flags & Qt.WindowType.SplashScreen == Qt.WindowType.SplashScreen
        assert flags & Qt.WindowType.FramelessWindowHint
        assert flags & Qt.WindowType.WindowStaysOnTopHint

    def test_show_centres_on_available_geometry(self, fast_splash):
        """The shown splash sits at the centre of the screen's usable area."""
        fast_splash.show()
        splash = fast_splash._splash

        assert (splash.width(), splash.height()) == (690, 450)
        assert splash.pos() == _expected_origin(splash)

    def test_status_updates_keep_splash_centred(self, fast_splash):
        """Progress updates (new pixmaps) never move the splash off centre."""
        fast_splash.set_step_count(4)
        fast_splash.show()
        splash = fast_splash._splash

        for step in range(1, 5):
            fast_splash.update_status(f"Step {step}", step)
            assert splash.pos() == _expected_origin(splash)

    def test_pixmap_change_repins_after_external_move(self, fast_splash):
        """A pixmap change pulls a displaced splash back to the centre."""
        from PyQt6.QtCore import QPoint

        fast_splash.show()
        splash = fast_splash._splash
        splash.move(QPoint(3, 3))

        fast_splash.update_status("Loading")

        assert splash.pos() == _expected_origin(splash)

    def test_centered_origin_uses_available_geometry(self, qapp):
        """The centring maths works on the available (not full) screen rectangle."""
        from PyQt6.QtCore import QRect

        from config.splash import _centered_origin

        class _Screen:
            def availableGeometry(self):
                return QRect(100, 40, 1820, 1000)

        origin = _centered_origin(_Screen(), 690, 450)

        assert (origin.x(), origin.y()) == (100 + (1820 - 690) // 2, 40 + (1000 - 450) // 2)
