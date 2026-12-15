"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

The options bar explains a missing JSON layout with a warning instead of showing a silently
empty toolbar.
"""

from unittest.mock import MagicMock

from PyQt6.QtWidgets import QMainWindow


def _build(qapp, monkeypatch, json_file):
    """Build an OptionsMenu and capture the warnings it raises.

    Args:
        qapp: Live QApplication instance.
        monkeypatch: Pytest monkeypatch fixture.
        json_file: Layout path given to the bar.

    Returns:
        ``(bar, warnings)`` where *warnings* holds ``(title, message)`` tuples.
    """
    from editor.base.optionsBar import OptionsMenu
    from editor.utils.notifications import notification_manager

    warnings: list = []
    manager = MagicMock()
    manager.add_warning.side_effect = lambda title, message, source="": warnings.append(
        (title, message)
    )
    monkeypatch.setattr(notification_manager, "get_notification_manager", lambda: manager)
    host = QMainWindow()
    bar = OptionsMenu(host, json_file)
    bar._test_host = host
    return bar, warnings


class TestMissingLayout:
    """A missing layout file is reported."""

    def test_missing_file_is_reported(self, qapp, monkeypatch, tmp_path):
        """A path that does not exist produces a warning naming it."""
        missing = tmp_path / "optionbar.json"

        _bar, warnings = _build(qapp, monkeypatch, str(missing))

        assert len(warnings) == 1
        title, message = warnings[0]
        assert title == "Toolbar Layout Missing"
        assert str(missing) in message

    def test_no_file_given_is_reported(self, qapp, monkeypatch):
        """Constructing the bar without a layout also explains the empty bar."""
        _bar, warnings = _build(qapp, monkeypatch, None)

        assert warnings == [
            (
                "Toolbar Layout Missing",
                "The standard toolbar is empty because no layout file was given.",
            )
        ]

    def test_real_layout_is_silent(self, qapp, monkeypatch):
        """The shipped layout builds without a warning."""
        from editor.utils.resource_path import resource_path

        _bar, warnings = _build(
            qapp, monkeypatch, resource_path("editor/base/json/optionbar.json")
        )

        assert warnings == []
