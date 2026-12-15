"""Vertical Menus API — panel activation manager for DreamStudio."""

from __future__ import annotations

from editor import *


def _center_minimum(splitter: QSplitter) -> int:
    """Return the minimum width of the central (index 1) widget of *splitter*.

    Args:
        splitter: The side-panel splitter.

    Returns:
        The central widget's minimum width, or 0 when there is none.
    """
    try:
        center = splitter.widget(1)
        return center.minimumWidth() if center is not None else 0
    except RuntimeError:
        return 0


class VerticalMenusAPI(QObject):
    """Panel activation/deactivation controller."""

    panel_visibility_changed = pyqtSignal(str, bool)

    _TITLES = {
        "solution_explorer": "Solution Explorer",
        "file_outline": "Outline",
        "source_control": "Source Control",
        "properties": "Properties",
        "todo_search": "TODO Search",
        "server_explorer": "Server Explorer",
        "notifications": "Notifications",
        "ether_ai": "Ether AI",
        "run_debug": "Run and Debug",
        "extensions": "Extensions",
        "databases": "Databases",
        "devices": "Devices",
        "unit_tests": "Tests",
    }

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._widgets: dict[str, QWidget] = {}
        self._tab_managers: dict[str, QWidget] = {}
        self._splitters: dict[str, tuple] = {}

    def register_panel(
        self,
        panel_id: str,
        widget: QWidget,
        tab_manager: QWidget,
        side: str,
        *,
        splitter: QSplitter | None = None,
        splitter_index: int = 0,
        default_width: int = 250,
    ) -> None:
        """Register a panel for dynamic lifecycle management."""
        self._widgets[panel_id] = widget
        self._tab_managers[panel_id] = tab_manager
        self._splitters[panel_id] = (splitter, splitter_index, default_width, side)

    def set_default_width(self, panel_id: str, width: int) -> None:
        """Change the width *panel_id* opens with (e.g. after a screen change).

        Args:
            panel_id: Registered panel identifier.
            width: New default width in pixels.
        """
        entry = self._splitters.get(panel_id)
        if entry is None:
            return
        splitter, index, _old, side = entry
        self._splitters[panel_id] = (splitter, index, int(width), side)

    def panel_ids(self) -> list[str]:
        """Return every registered panel identifier.

        Returns:
            The registered panel ids, in registration order.
        """
        return list(self._widgets)

    def activate_panel(self, panel_id: str) -> None:
        """Show the panel:"""
        tm = self._tab_managers.get(panel_id)
        if tm is None:
            return

        widget = self._widgets.get(panel_id)
        if widget is not None and getattr(widget, "is_floating", False):
            self._raise_float_window(widget)
            self.panel_visibility_changed.emit(panel_id, True)
            return

        if panel_id not in tm._panel_ids:
            title = self._TITLES.get(panel_id, panel_id)
            tm.add_panel(panel_id, title, self._widgets[panel_id])
        else:
            idx = tm._panel_ids.index(panel_id)
            tm._tab_bar.setTabVisible(idx, True)

        tm.set_current_panel(panel_id)
        tm.setVisible(True)

        splitter, sidx, default_width, _ = self._splitters.get(
            panel_id, (None, 0, 250, "")
        )
        if splitter is not None:
            sizes = splitter.sizes()
            if sidx < len(sizes):
                target = max(default_width, self._widgets[panel_id].minimumWidth())
                if sizes[sidx] < target:
                    center_min = _center_minimum(splitter)
                    delta = max(0, min(target - sizes[sidx], sizes[1] - center_min))
                    if delta > 0:
                        sizes[1] -= delta
                        sizes[sidx] += delta
                        splitter.setSizes(sizes)

        self.panel_visibility_changed.emit(panel_id, True)

    def _raise_float_window(self, widget: QWidget) -> None:
        """Bring a floating panel's window to the front.

        Args:
            widget: The panel shell that owns the floating window.
        """
        window = getattr(widget, "_float_window", None)
        if window is None:
            return
        try:
            window.show()
            window.raise_()
            window.activateWindow()
        except RuntimeError:
            pass

    def deactivate_panel(self, panel_id: str) -> None:
        """Hide the panel tab."""
        tm = self._tab_managers.get(panel_id)
        if tm is None or panel_id not in tm._panel_ids:
            return

        widget = self._widgets.get(panel_id)
        if widget is not None and getattr(widget, "is_floating", False):
            dock = getattr(widget, "_dock_panel", None)
            if callable(dock):
                try:
                    dock()
                except RuntimeError:
                    pass

        idx = tm._panel_ids.index(panel_id)
        tm._tab_bar.setTabVisible(idx, False)

        if tm._tab_bar.currentIndex() == idx:
            for i in range(tm._tab_bar.count()):
                if tm._tab_bar.isTabVisible(i):
                    tm._tab_bar.setCurrentIndex(i)
                    break

        visible_tabs = sum(
            1 for i in range(tm._tab_bar.count()) if tm._tab_bar.isTabVisible(i)
        )
        if visible_tabs == 0:
            splitter, sidx, _, _ = self._splitters.get(panel_id, (None, 0, 250, ""))
            if splitter is not None and sidx < len(splitter.sizes()):
                sizes = splitter.sizes()
                tm.setVisible(False)
                sizes[1] += sizes[sidx]
                sizes[sidx] = 0
                splitter.setSizes(sizes)
            else:
                tm.setVisible(False)

        self.panel_visibility_changed.emit(panel_id, False)

    def is_visible(self, panel_id: str) -> bool:
        """Return ``True`` if *panel_id*'s tab is currently visible."""
        tm = self._tab_managers.get(panel_id)
        if tm is None or panel_id not in tm._panel_ids:
            return False
        idx = tm._panel_ids.index(panel_id)
        return tm._tab_bar.isTabVisible(idx)

    def is_active(self, panel_id: str) -> bool:
        """Return ``True`` when *panel_id* is the visible, current panel."""
        tm = self._tab_managers.get(panel_id)
        if tm is None or panel_id not in tm._panel_ids or not tm.isVisible():
            return False
        idx = tm._panel_ids.index(panel_id)
        return tm._tab_bar.isTabVisible(idx) and tm._tab_bar.currentIndex() == idx

    def toggle_panel(self, panel_id: str) -> None:
        """Show *panel_id*, or hide it when it is already the active panel."""
        if self.is_active(panel_id):
            self.deactivate_panel(panel_id)
        else:
            self.activate_panel(panel_id)
