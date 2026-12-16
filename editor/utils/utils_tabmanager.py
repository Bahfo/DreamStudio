from __future__ import annotations

from editor import *

from editor.base.chrome_style import CHROME_CLASSIC
from editor.widgets.QDreamTabEditor import DreamStudioIDETabBar


class UtilityTabBar(DreamStudioIDETabBar):
    """Inherits cleanly from DreamStudioIDETabBar."""

    def __init__(self, _parent=None):
        super().__init__(_parent)
        self.setExpanding(False)

    def tabSizeHint(self, index):
        text = self.tabText(index)
        fm = self.fontMetrics()
        w = fm.horizontalAdvance(text) + 40
        return QSize(w, 24)

    def set_theme(
        self,
        selected_bg: str,
        hover_bg: str,
        inactive_bg: str,
        text_selected: str,
        text_inactive: str,
        border_color: str = "#CCCEDB",
    ) -> None:
        """Dynamically re-theme color tokens at runtime."""
        self.selected_bg = QColor(selected_bg)
        self.hover_bg = QColor(hover_bg)
        self.inactive_bg = QColor(inactive_bg)
        self.border_color = QColor(border_color)
        self.hover_border_color = QColor(hover_bg)
        self.inactive_border_color = QColor(inactive_bg)
        self._text_selected = QColor(text_selected)
        self._text_inactive = QColor(text_inactive)
        self.update()

    def _rebuild_indices(self, attr: str, target: set) -> None:
        target.clear()
        if not self._parent or not hasattr(self._parent, "_stack"):
            return
        stack = self._parent._stack
        for i in range(stack.count()):
            w = stack.widget(i)
            if w is not None and hasattr(w, attr):
                try:
                    if getattr(w, attr)():
                        target.add(i)
                except RuntimeError:
                    pass

    def rebuild_dirty_indices(self) -> None:
        self._rebuild_indices("is_dirty", self._dirty_indices)

    def rebuild_readonly_indices(self) -> None:
        self._rebuild_indices("isReadOnly", self._readonly_indices)


class UtilityTabManager(QWidget):
    """Tabbed side-panel layout with tabs rendered safely underneath the panel contents."""

    panel_changed = pyqtSignal(str)
    panel_close_requested = pyqtSignal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("UtilityTabManager")
        self._panel_ids: list[str] = []
        self._chrome_style: str = ""
        self._theme: Optional[tuple[str, str, str]] = None

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)

        self._stack = QStackedWidget(self)
        self._stack.setObjectName("UtilityStack")
        self._layout.addWidget(self._stack, 1)

        self._tab_bar = UtilityTabBar(self)
        self._tab_bar.setObjectName("UtilityTabBar")
        self._tab_bar.currentChanged.connect(self._on_tab_changed)
        self._layout.addWidget(self._tab_bar)

    def set_theme(self, bg: str, fg: str, sel: str = "") -> None:
        """Propagate theme colors to all registered panels.

        The colours are kept so a panel added to the stack later receives them too.

        Args:
            bg: Panel background colour.
            fg: Panel text colour.
            sel: Selection colour.
        """
        self._theme = (bg, fg, sel)
        for i in range(self._stack.count()):
            widget = self._stack.widget(i)
            if widget is not None and hasattr(widget, "set_theme"):
                widget.set_theme(bg, fg, sel)

    def set_chrome_style(self, style: str) -> None:
        """Lay the side stack out for the modern or the classic chrome.

        The classic chrome switches tool windows from the sidebar stripes and names the active one
        in its own header, so the bottom tab row is hidden; the tabs keep driving the stack.

        Args:
            style: ``CHROME_MODERN`` or ``CHROME_CLASSIC``.
        """
        self._chrome_style = style
        self._tab_bar.setVisible(style != CHROME_CLASSIC)
        for i in range(self._stack.count()):
            widget = self._stack.widget(i)
            if widget is not None and hasattr(widget, "set_chrome_style"):
                widget.set_chrome_style(style)

    def add_panel(self, panel_id: str, title: str, widget: QWidget) -> None:
        if panel_id in self._panel_ids:
            return
        self._panel_ids.append(panel_id)
        idx = self._tab_bar.addTab(title)
        self._stack.addWidget(widget)
        if self._chrome_style and hasattr(widget, "set_chrome_style"):
            widget.set_chrome_style(self._chrome_style)
        if self._theme is not None and hasattr(widget, "set_theme"):
            widget.set_theme(*self._theme)

        if hasattr(widget, "close_requested"):
            widget.close_requested.connect(
                lambda pid=panel_id: self.panel_close_requested.emit(pid)
            )

    def set_current_panel(self, panel_id: str) -> None:
        if panel_id not in self._panel_ids:
            return
        idx = self._panel_ids.index(panel_id)
        self._tab_bar.setCurrentIndex(idx)

    def _on_tab_changed(self, index: int) -> None:
        self._stack.setCurrentIndex(index)
        if 0 <= index < len(self._panel_ids):
            self.panel_changed.emit(self._panel_ids[index])
