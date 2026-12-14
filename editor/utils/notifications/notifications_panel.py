"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.
Notifications panel for DreamStudio.
"""

from editor import *

from editor.utils.panel_shell import PanelShell
from editor.utils.notifications.notification_manager import (
    get_notification_manager,
    Notification,
    NotificationType,
)
from editor.utils.notifications.notification_style import (
    balloon_colors,
    mix,
    severity_icon,
)


class NotificationCard(QFrame):
    """
    A list entry for one notification: severity icon, bold title, time, message and source,
    separated from its neighbours by a theme-derived divider.
    """

    close_clicked = pyqtSignal(int)

    ICON_SIZE = 16
    ICON_GAP = 8

    def __init__(self, notification: Notification, parent=None):
        """Initialize the notification card."""
        super().__init__(parent)
        self._notification = notification
        self._restyling = False
        self._restyle_pending = False
        self._setup_ui()

    def _setup_ui(self) -> None:
        """Build the card UI."""
        self.setObjectName("NotificationCard")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

        self.apply_theme()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(4)

        header_layout = QHBoxLayout()
        header_layout.setSpacing(self.ICON_GAP)

        icon_label = QLabel()
        icon_label.setObjectName("NotificationIcon")
        icon_label.setFixedSize(self.ICON_SIZE, self.ICON_SIZE)
        icon_label.setStyleSheet("background: transparent; border: none;")
        pixmap = severity_icon(self._notification.notification_type).pixmap(self.ICON_SIZE, self.ICON_SIZE)
        if not pixmap.isNull():
            icon_label.setPixmap(pixmap)
        header_layout.addWidget(icon_label)

        title_text = QLabel(self._notification.title)
        title_text.setObjectName("NotificationTitle")
        title_font = QFont()
        title_font.setBold(True)
        title_font.setPointSize(10)
        title_text.setFont(title_font)
        header_layout.addWidget(title_text)

        header_layout.addStretch()

        if self._notification.timestamp:
            time_label = QLabel(self._notification.timestamp.strftime("%H:%M"))
            time_label.setObjectName("NotificationTimestamp")
            header_layout.addWidget(time_label)

        close_btn = QPushButton("\u2715")
        close_btn.setObjectName("NotificationCloseBtn")
        close_btn.setFixedSize(18, 18)
        close_btn.setStyleSheet("padding: 0px; min-width: 0px; min-height: 0px;")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setToolTip("Dismiss")
        close_btn.clicked.connect(lambda: self.close_clicked.emit(self._notification.id))
        header_layout.addWidget(close_btn)

        layout.addLayout(header_layout)

        msg_layout = QHBoxLayout()
        msg_layout.setContentsMargins(self.ICON_SIZE + self.ICON_GAP, 0, 0, 0)

        inner_vbox = QVBoxLayout()
        inner_vbox.setSpacing(4)

        message_label = QLabel(self._notification.message)
        message_label.setObjectName("NotificationMessage")
        message_label.setWordWrap(True)
        inner_vbox.addWidget(message_label)

        if self._notification.source:
            source_label = QLabel(self._notification.source)
            source_label.setObjectName("NotificationSource")
            inner_vbox.addWidget(source_label)

        msg_layout.addLayout(inner_vbox)
        layout.addLayout(msg_layout)

    def notification(self) -> Notification:
        """Return the notification this card shows."""
        return self._notification

    def apply_theme(self) -> None:
        """Re-derive the divider and the error tint from the panel's current theme."""
        self._restyle_pending = False
        # NOTE: the surface comes from the parent, because an error card's own tinted
        # background would otherwise feed back into its next restyle.
        host = self.parentWidget()
        if host is None:
            return
        surface = QColor(host.palette().color(QPalette.ColorRole.Window))
        colors = balloon_colors(surface, self._notification.notification_type)
        divider = mix(surface, QColor(colors["border"]), 0.7).name()
        rule = f"border: none; border-bottom: 1px solid {divider};"
        if self._notification.notification_type == NotificationType.ERROR:
            rule += f" background-color: {colors['fill']};"
        sheet = f"QFrame#NotificationCard {{ {rule} }}"
        if self._notification.notification_type == NotificationType.ERROR:
            hover = mix(QColor(colors["fill"]), QColor(colors["title"]), 0.06).name()
            sheet += f" QFrame#NotificationCard:hover {{ background-color: {hover}; }}"
        if sheet == self.styleSheet():
            return
        self._restyling = True
        try:
            self.setStyleSheet(sheet)
        finally:
            self._restyling = False

    def showEvent(self, event) -> None:
        """Style the card against the theme of the panel it was placed in."""
        self.apply_theme()
        super().showEvent(event)

    def changeEvent(self, event: QEvent) -> None:
        """Follow theme switches of the panel."""
        if (
            event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange)
            and not self._restyling
            and not self._restyle_pending
        ):
            self._restyle_pending = True
            QTimer.singleShot(0, self.apply_theme)
        super().changeEvent(event)


class NotificationsPanel(PanelShell):
    """
    IDE sidebar panel for displaying user-facing notifications.
    """

    PANEL_OBJECT_NAME = "NotificationsPanel"
    FRAME_OBJECT_NAME = "NotificationsFrame"
    TITLE_OBJECT_NAME = "NotificationsTitle"
    TITLE_TEXT = "Notifications"

    def __init__(self, parent=None):
        """Initialize the Notifications panel."""
        self._notification_manager = get_notification_manager()
        self._cards: dict[int, NotificationCard] = {}
        super().__init__(parent)
        self.setMinimumWidth(235)

        self._notification_manager.notification_added.connect(self._on_notification_added)
        self._notification_manager.notification_removed.connect(self._on_notification_removed)
        self._notification_manager.notifications_cleared.connect(self._on_notifications_cleared)

    def _build_body(self) -> None:
        """Construct the panel body."""
        header_row = QHBoxLayout()
        header_row.setContentsMargins(8, 4, 8, 4)
        header_row.setSpacing(8)

        self._count_label = QLabel("0 notifications")
        self._count_label.setObjectName("NotificationsCountLabel")
        header_row.addWidget(self._count_label)
        header_row.addStretch()

        self._clear_btn = QPushButton("Clear All")
        self._clear_btn.setObjectName("NotificationsClearBtn")
        self._clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clear_btn.clicked.connect(self._on_clear_all)
        header_row.addWidget(self._clear_btn)

        self._frame_layout.addLayout(header_row)

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self._notifications_container = QWidget()
        self._notifications_layout = QVBoxLayout(self._notifications_container)
        self._notifications_layout.setContentsMargins(0, 0, 0, 0)
        self._notifications_layout.setSpacing(0)
        self._notifications_layout.addStretch()

        scroll_area.setWidget(self._notifications_container)
        self._frame_layout.addWidget(scroll_area)

        self._empty_placeholder = QLabel("No new notifications")
        self._empty_placeholder.setObjectName("NotificationsEmpty")
        self._empty_placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._notifications_layout.insertWidget(0, self._empty_placeholder)

        self._update_count_label()

    def _on_notification_added(self, notification: Notification) -> None:
        """Handle new notification added."""
        if self._empty_placeholder.isVisible():
            self._empty_placeholder.setVisible(False)

        card = NotificationCard(notification)
        card.close_clicked.connect(self._on_dismiss_notification)
        self._cards[notification.id] = card

        self._notifications_layout.insertWidget(0, card)
        self._update_count_label()

    def _on_notification_removed(self, notification_id: int) -> None:
        """Handle notification dismissed."""
        card = self._cards.pop(notification_id, None)
        if card:
            self._notifications_layout.removeWidget(card)
            card.deleteLater()

        if not self._notification_manager.get_notifications():
            self._empty_placeholder.setVisible(True)

        self._update_count_label()

    def _on_notifications_cleared(self) -> None:
        """Handle all notifications cleared."""
        for card in self._cards.values():
            self._notifications_layout.removeWidget(card)
            card.deleteLater()
        self._cards.clear()
        self._empty_placeholder.setVisible(True)
        self._update_count_label()

    def _on_dismiss_notification(self, notification_id: int) -> None:
        """Handle dismiss button click."""
        self._notification_manager.dismiss_notification(notification_id)

    def _on_clear_all(self) -> None:
        """Handle clear all button click."""
        self._notification_manager.clear_all()

    def _update_count_label(self) -> None:
        """Update the notification count label."""
        count = self._notification_manager.notification_count()
        if count == 1:
            self._count_label.setText("1 notification")
        else:
            self._count_label.setText(f"{count} notifications")

    def _header_right_widgets(self) -> list[QWidget]:
        """Provide header widgets."""
        return []
