"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.
Server Explorer panel for DreamStudio.
"""

from editor import *

from editor.utils.panel_shell import PanelShell
from editor.utils.server_explorer.server_connection_dialog import ConnectionDialog


class ServerExplorer(PanelShell):
    """IDE sidebar panel for remote server exploration and management."""

    PANEL_OBJECT_NAME = "ServerExplorer"
    FRAME_OBJECT_NAME = "ServerExplorerFrame"
    TITLE_OBJECT_NAME = "ServerExplorerTitle"
    TITLE_TEXT = "Server Explorer"

    def __init__(self, parent=None):
        """Initialize the Server Explorer panel."""
        self._current_connection = None
        super().__init__(parent)
        self.setMinimumWidth(235)

    def _build_body(self) -> None:
        """
        Construct the main panel body with placeholder content.
        """

        self.view_stack = QStackedWidget(self)

        self._build_connections_page()
        self._build_remote_files_page()
        self._frame_layout.addWidget(self.view_stack)

    def _build_connections_page(self) -> None:
        """
        Build the connections management page.
        """

        page = QWidget(self)
        self.to_connect = ConnectionDialog()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        header_row = QHBoxLayout()
        header_row.setContentsMargins(5, 5, 5, 5)
        header_row.setSpacing(8)

        self._connections_label = QLabel("Connections")
        self._connections_label.setObjectName("ServerExplorerSectionTitle")
        header_row.addWidget(self._connections_label)
        header_row.addStretch(1)

        self._add_connection_btn = QPushButton("")
        self._add_connection_btn.setIcon(QIcon("assets/menus/add.png"))
        self._add_connection_btn.setIconSize(QSize(18, 18))
        self._add_connection_btn.setObjectName("ServerExplorerAddBtn")
        self._add_connection_btn.setFixedSize(24, 24)
        self._add_connection_btn.setToolTip("Add new server connection")
        self._add_connection_btn.clicked.connect(self._on_add_connection)
        header_row.addWidget(self._add_connection_btn)

        layout.addLayout(header_row)

        self.placeholder = QFrame()
        self.placeholder.setObjectName("ServerExplorerPlaceholder")
        placeholder_layout = QVBoxLayout(self.placeholder)
        placeholder_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        placeholder_label = QLabel(
            "No server connections configured.\n\n"
            "Click the (+) button to add a new connection."
        )
        placeholder_label.setObjectName("ServerExplorerPlaceholderText")
        placeholder_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        placeholder_label.setWordWrap(True)
        placeholder_layout.addWidget(placeholder_label)

        layout.addWidget(self.placeholder)
        layout.addWidget(self.to_connect)
        self.to_connect.hide()

        self.view_stack.addWidget(page)

    def _build_remote_files_page(self) -> None:
        """
        Build the remote files browsing page.
        """

        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        placeholder = QFrame()
        placeholder.setObjectName("ServerExplorerPlaceholder")
        placeholder_layout = QVBoxLayout(placeholder)
        placeholder_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        placeholder_label = QLabel("Connect to a server to browse files.")
        placeholder_label.setObjectName("ServerExplorerPlaceholderText")
        placeholder_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        placeholder_layout.addWidget(placeholder_label)

        layout.addWidget(placeholder)

        self.view_stack.addWidget(page)

    def _on_add_connection(self) -> None:
        """
        Handle add connection button click.
        """
        self.placeholder.hide()
        self.to_connect.show()

    def _header_right_widgets(self) -> list[QWidget]:
        """
        Provide header widgets for the panel.
        """

        return []

    def set_workspace(self, root_path: str) -> None:
        """
        Update the panel's base directory when the workspace changes.
        """

        if root_path:
            self._root_path = os.path.abspath(root_path)
