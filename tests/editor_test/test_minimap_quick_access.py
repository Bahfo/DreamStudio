"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tests that the minimap show/hide toggle lives in each editor's QuickAccessWidget (not next to the
tabs), toggles every tab together, stays in sync, and that new tabs inherit the hidden state.
"""

import pytest


def _destroy_deferred(qapp) -> None:
    """Run pending ``deleteLater`` calls so no widget outlives its test."""
    from PyQt6.QtCore import QCoreApplication, QEvent

    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()


@pytest.fixture
def tabs(qapp, tab_editor_parent, temp_workspace):
    """Open two plain files in a shown DreamTabbedEditor."""
    from editor.Ironica.tab_editor import DreamTabbedEditor

    widget = DreamTabbedEditor(tab_editor_parent)
    for name in ("a.txt", "b.txt"):
        path = temp_workspace / name
        path.write_text("line\n" * 50)
        widget.open_file_by_path(str(path))
    widget.resize(900, 600)
    widget.show()
    qapp.processEvents()
    yield widget, temp_workspace
    widget.close()
    widget.deleteLater()
    _destroy_deferred(qapp)


def _hosts(tabs_widget):
    """Return the editor hosts of every tab."""
    return [tabs_widget.widget(i) for i in range(tabs_widget.count())]


def _button(host):
    """Return the minimap toggle of *host*'s editor strip."""
    return host._editor.quick_access_widget().button(host.MINIMAP_BUTTON_KEY)


class TestMinimapToggleLocation:
    """The toggle moved from the tab corner into the editor strip."""

    def test_tab_corner_has_no_minimap_toggle(self, tabs):
        widget, _ = tabs
        assert not hasattr(widget, "_minimap_toggle")
        corner = widget.cornerWidget()
        tips = [child.toolTip() for child in corner.findChildren(type(corner).__mro__[0])]
        assert not any("Minimap" in tip for tip in tips)

    def test_every_editor_strip_has_checked_toggle(self, tabs):
        widget, _ = tabs
        for host in _hosts(widget):
            button = _button(host)
            assert button is not None
            assert button.isCheckable() and button.isChecked()
            assert button.toolTip() == "Hide Minimap"
            assert host._editor.quick_access_widget().is_button_visible(host.MINIMAP_BUTTON_KEY)


class TestMinimapToggleBehaviour:
    """Clicking any strip toggle hides or shows the minimap of every tab."""

    def test_click_hides_all_minimaps_and_syncs_buttons(self, tabs):
        widget, _ = tabs
        first, second = _hosts(widget)
        _button(first).click()
        for host in (first, second):
            assert host._minimap_visible is False
            assert not _button(host).isChecked()
            assert _button(host).toolTip() == "Show Minimap"

    def test_click_again_shows_all_minimaps(self, tabs):
        widget, _ = tabs
        first, second = _hosts(widget)
        _button(first).click()
        _button(second).click()
        assert first._minimap_visible and second._minimap_visible
        assert _button(first).isChecked() and _button(second).isChecked()

    def test_new_tab_inherits_hidden_state(self, tabs):
        widget, workspace = tabs
        _button(_hosts(widget)[0]).click()
        path = workspace / "c.txt"
        path.write_text("x\n")
        widget.open_file_by_path(str(path))
        host = _hosts(widget)[-1]
        assert host._minimap_visible is False
        assert not _button(host).isChecked()

    def test_standalone_host_toggles_itself(self, qapp):
        from editor.Ironica.code_editor import CodeEditor
        from editor.Ironica.utils.minimap import MiniMapHostWidget

        host = MiniMapHostWidget(CodeEditor())
        _button(host).click()
        assert host._minimap_visible is False
        assert not _button(host).isChecked()
        host.deleteLater()
        _destroy_deferred(qapp)
