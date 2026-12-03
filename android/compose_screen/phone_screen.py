"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Phone Screen Chasis Handler (PSCH) for DreamStudio Android Kit.
Contains the source code for the phone screen chasis of the Android
developer kit for DreamStudio. It communicates with written code for UI
on-real-time changes using Code-to-Screen Protocol.
"""

from PyQt6.QtWidgets import QWidget, QVBoxLayout, QFrame
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtCore import Qt, QUrl


class PhoneScreenWidget(QWidget):
    """
    A widget for phone screen showcase.

    The core preview widget that showcases real-time code changes
    for Android phone development.

    Uses Code-to-Screen Protocol (CSP) to communicate with
    the preview runtime.
    """

    def __init__(self, width: int = 320, height: int = 640, parent=None):
        super().__init__(parent)

        self.setFixedSize(width, height)

        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(4, 2, 4, 2)
        outer_layout.setSpacing(0)

        self.chassis = QFrame(self)
        self.chassis.setObjectName("phoneChassis")

        self.chassis.setStyleSheet("""
            QFrame#phoneChassis {
                background-color: #1c1c1e;
                border: 2px solid #3a3a3c;
                border-radius: 36px;
            }
        """)

        chassis_layout = QVBoxLayout(self.chassis)
        chassis_layout.setContentsMargins(6, 7, 6, 7)
        chassis_layout.setSpacing(0)

        # Phone screen container
        self.screen = QFrame(self.chassis)
        self.screen.setObjectName("phoneScreen")

        self.screen.setStyleSheet("""
            QFrame#phoneScreen {
                background-color: #000000;
                border: none;
                border-radius: 30px;
            }
        """)

        self.screen_layout = QVBoxLayout(self.screen)
        self.screen_layout.setContentsMargins(0, 0, 0, 0)
        self.screen_layout.setSpacing(0)

        self.preview_view = QWebEngineView(self.screen)
        self.preview_view.setObjectName("applicationPreview")
        self.preview_view.setStyleSheet("""
            QWebEngineView {
                border: none;
                background-color: #000000;
            }
        """)

        self.preview_view.page().setBackgroundColor(QColor("#000000"))

        self.screen_layout.addWidget(self.preview_view)

        chassis_layout.addWidget(self.screen)
        outer_layout.addWidget(self.chassis)

        self.show_preview_message("Waiting for application...")

    def load_preview(self, url: str):
        """Load an application preview URL."""
        self.preview_view.setUrl(QUrl(url))

    def show_preview_message(self, message: str):
        """Display a placeholder or runtime status."""
        self.preview_view.setHtml(f"""
            <!DOCTYPE html>
            <html>
            <body style="
                background: #000;
                color: #888;
                font-family: Arial, sans-serif;
                display: flex;
                justify-content: center;
                align-items: center;
                height: 95vh;
                margin: 0;
            ">
                <div>{message}</div>
            </body>
            </html>
            """)

    def stop_preview(self):
        """Clear the current application preview."""
        self.preview_view.setUrl(QUrl("about:blank"))

    def paintEvent(self, event):
        super().paintEvent(event)

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#3a3a3c"))

        painter.drawRoundedRect(1, 120, 3, 34, 1.5, 1.5)
        painter.drawRoundedRect(1, 165, 3, 52, 1.5, 1.5)
        painter.drawRoundedRect(1, 226, 3, 52, 1.5, 1.5)

        painter.drawRoundedRect(self.width() - 4, 180, 3, 68, 1.5, 1.5)
