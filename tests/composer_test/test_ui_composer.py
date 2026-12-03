"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tests for the UI Composer skeleton: view modes, live update and refresh, device presets, orientation and
offscreen rendering of the Android chassis.
"""

import pytest

KV_SOURCE = "BoxLayout:\n    Label:\n        text: 'Hello'\n"


@pytest.fixture
def composer(qapp, temp_workspace):
    """A UIComposer around a CodeEditor loaded from a ``.kv`` file."""
    from android.compose_screen.ui_composer import UIComposer
    from editor.Ironica.code_editor import CodeEditor

    path = temp_workspace / "view.kv"
    path.write_text(KV_SOURCE, encoding="utf-8")
    editor = CodeEditor()
    editor.load_from_file(str(path))
    widget = UIComposer(editor)
    widget.resize(1200, 800)
    yield widget
    widget.dispose()
    widget.deleteLater()


def _collect(composer):
    """Record every ``source_changed`` emission."""
    received = []
    composer.source_changed.connect(received.append)
    return received


class TestComposerRefresh:
    """Live update and the refresh button publish the source."""

    def test_refresh_emits_current_source(self, composer):
        """Refresh publishes the editor text immediately."""
        received = _collect(composer)

        composer.reload_btn.click()

        assert received == [KV_SOURCE]

    def test_live_update_debounces_typing(self, composer):
        """Typing schedules one debounced refresh."""
        received = _collect(composer)
        composer.editor.append("    Button:\n")

        assert composer._refresh_timer.isActive()
        assert received == []
        composer._refresh_timer.timeout.emit()
        assert received == [KV_SOURCE + "    Button:\n"]

    def test_live_update_off_waits_for_refresh(self, composer):
        """With live update off, typing publishes nothing until Refresh."""
        received = _collect(composer)
        composer.live_action.setChecked(False)
        composer.editor.append("    Button:\n")

        assert composer.live_update is False
        assert not composer._refresh_timer.isActive()
        assert received == []
        composer.refresh_preview()
        assert len(received) == 1

    def test_dispose_stops_refreshing(self, composer):
        """A disposed composer publishes nothing."""
        received = _collect(composer)
        composer.editor.append("x")
        composer.dispose()

        assert not composer._refresh_timer.isActive()
        composer.refresh_preview()
        assert received == []


class TestComposerControls:
    """Hotbar actions."""

    def test_view_modes(self, composer):
        """Split, code-only and preview-only views toggle the panes and sync the menu."""
        composer.set_view_mode("code")
        assert composer.host.isHidden() is False
        assert composer.preview.isHidden() is True

        composer._view_actions["preview"].trigger()
        assert composer.view_mode == "preview"
        assert composer.host.isHidden() is True
        assert composer.preview.isHidden() is False

        composer.set_view_mode("split")
        assert composer.host.isHidden() is False
        assert composer.preview.isHidden() is False
        assert composer._view_actions["split"].isChecked()

    def test_unknown_view_mode_is_ignored(self, composer):
        """Invalid modes leave the view unchanged."""
        composer.set_view_mode("nonsense")

        assert composer.view_mode == "split"

    def test_device_menu_lists_every_preset(self, composer):
        """Every phone size is offered, the default one checked."""
        from android.compose_screen.devices import DEFAULT_PROFILE, DEVICE_PROFILES

        assert list(composer._device_actions) == [profile.name for profile in DEVICE_PROFILES]
        assert composer._device_actions[DEFAULT_PROFILE.name].isChecked()

    def test_device_and_orientation(self, composer):
        """Picking a device and orientation updates the preview and the menus."""
        from android.compose_screen.devices import profile_by_name

        composer._device_actions["Tablet"].trigger()
        composer.landscape_action.trigger()

        assert composer.preview.profile == profile_by_name("Tablet")
        assert composer.preview.landscape is True
        assert composer.landscape_action.isChecked()
        composer.set_device(profile_by_name("Medium Phone"))
        composer.set_landscape(False)
        assert composer.portrait_action.isChecked()

    def test_forwards_editor_api(self, composer):
        """Unknown attributes resolve on the hosted editor."""
        assert composer.text() == composer.editor.text()
        assert composer.isReadOnly() is False
        with pytest.raises(AttributeError):
            _ = composer.no_such_attribute_xyz


class TestDeviceProfiles:
    """Device geometry."""

    def test_window_excludes_system_bars(self):
        """The app window is the screen minus the status and navigation bars, rotated in landscape."""
        from android.compose_screen.devices import (
            NAVIGATION_BAR_DP,
            STATUS_BAR_DP,
            profile_by_name,
        )

        phone = profile_by_name("Medium Phone")

        assert phone.screen_size(True) == (915.0, 412.0)
        assert phone.window_size(False) == (412.0, 915.0 - STATUS_BAR_DP - NAVIGATION_BAR_DP)

    def test_unknown_profile_falls_back(self):
        """Unknown names return the default preset."""
        from android.compose_screen.devices import DEFAULT_PROFILE, profile_by_name

        assert profile_by_name("No Such Phone") is DEFAULT_PROFILE
        assert profile_by_name(None) is DEFAULT_PROFILE


class TestChassisRendering:
    """Offscreen rendering never fails."""

    def test_render_every_device(self, composer):
        """Grab the composer for every device in both orientations; the screen fits in the widget."""
        from android.compose_screen.devices import DEVICE_PROFILES

        composer.show()
        for profile in DEVICE_PROFILES:
            for landscape in (False, True):
                composer.set_device(profile)
                composer.set_landscape(landscape)
                assert not composer.grab().toImage().isNull()
                window, _scale = composer.preview.window_rect()
                assert composer.preview.rect().toRectF().contains(window)
        composer.set_landscape(False)
