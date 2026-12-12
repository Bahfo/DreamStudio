"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Separate top-level window that hosts the Outputs view while it is detached ("spectated") from the
terminal dock.
"""

from editor import *


class OutputsWindow(QWidget):
    """Top-level window that temporarily owns the IDE's single ``OutputWidget``.

    The window is parented to the IDE main window (with the ``Window`` flag) so it inherits the active
    theme stylesheet and closes together with the IDE.

    Attributes:
        closed: Emitted when the user closes the window, so the host can dock the view back.
        _content: The hosted outputs view, or ``None`` when empty.
    """

    closed = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent, Qt.WindowType.Window)
        self.setObjectName("outputsWindow")
        self.setWindowTitle("DreamStudio - Outputs")
        self.resize(900, 520)

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(6, 6, 6, 6)
        self._layout.setSpacing(0)
        self._content: Optional[QWidget] = None

    def set_content(self, widget: QWidget) -> None:
        """Host *widget* inside the window.

        Args:
            widget: The outputs view to show.
        """
        if self._content is widget:
            return
        self.take_content()
        self._content = widget
        self._layout.addWidget(widget)
        widget.show()

    def take_content(self) -> Optional[QWidget]:
        """Detach and return the hosted widget without destroying it.

        Returns:
            The previously hosted widget, or ``None`` when the window was empty.
        """
        widget, self._content = self._content, None
        if widget is not None:
            self._layout.removeWidget(widget)
        return widget

    def present(self) -> None:
        """Show the window and bring it to the front."""
        if self.isMinimized():
            self.showNormal()
        else:
            self.show()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event: QCloseEvent) -> None:
        """Notify the host so the outputs view returns to the IDE dock."""
        super().closeEvent(event)
        self.closed.emit()
