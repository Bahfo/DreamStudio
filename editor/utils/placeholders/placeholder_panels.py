"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Empty placeholder tool windows for features that are not implemented yet: side panels (Run and
Debug, Extensions, Databases, Devices, Unit Tests) and bottom-dock pages (CodePush, Code Quality
Insights). They only provide the tool-window chrome so the layout and toggles can be wired now.
"""

from editor import *

from editor.utils.panel_shell import PanelShell


class PlaceholderPanel(PanelShell):
    """Empty side panel that only carries the standard ``PanelShell`` chrome.

    Attributes:
        body: Empty body widget reserved for the future panel content.
    """

    PANEL_OBJECT_NAME = "PlaceholderPanel"
    FRAME_OBJECT_NAME = "PlaceholderPanelFrame"
    MINIMUM_WIDTH = 235

    def __init__(self, title: str, parent: Optional[QWidget] = None) -> None:
        """Create the panel.

        Args:
            title: Header title of the panel.
            parent: Optional parent widget.
        """
        self.TITLE_TEXT = title
        self.body: Optional[QWidget] = None
        super().__init__(parent)
        self.setMinimumWidth(self.MINIMUM_WIDTH)

    def _build_body(self) -> None:
        """Add the empty body below the header."""
        self.body = QWidget(self._frame)
        self.body.setObjectName("PlaceholderPanelBody")
        self._frame_layout.addWidget(self.body, 1)


class PlaceholderDockPanel(QWidget):
    """Empty bottom-dock page with a title and a close button.

    Attributes:
        title: Header label holding the page title.
        close_btn: Header button that requests the dock to hide.
        body: Empty body widget reserved for the future page content.
    """

    close_requested = pyqtSignal()

    CLOSE_ICON = "✕"

    def __init__(self, title: str, parent: Optional[QWidget] = None) -> None:
        """Create the page.

        Args:
            title: Header title of the page.
            parent: Optional parent widget.
        """
        super().__init__(parent)
        self.setObjectName("PlaceholderDockPanel")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QWidget(self)
        header.setObjectName("PanelHeader")
        row = QHBoxLayout(header)
        row.setContentsMargins(8, 4, 4, 4)
        row.setSpacing(6)

        self.title = QLabel(title, header)
        self.title.setObjectName("PanelTitle")
        row.addWidget(self.title)
        row.addStretch(1)

        self.close_btn = QToolButton(header)
        self.close_btn.setObjectName("PanelCloseButton")
        self.close_btn.setToolTip("Close Panel")
        self.close_btn.setText(self.CLOSE_ICON)
        self.close_btn.clicked.connect(self.close_requested.emit)
        row.addWidget(self.close_btn)

        self.body = QWidget(self)
        self.body.setObjectName("PlaceholderDockBody")

        layout.addWidget(header)
        layout.addWidget(self.body, 1)
