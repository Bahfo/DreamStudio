"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Floating toast notifications for DreamStudio, styled from the active IDE theme.
"""

from editor import *

from editor.utils.notifications.notification_manager import (
    Notification,
    NotificationType,
)
from editor.utils.notifications.notification_style import balloon_colors, severity_icon


class ToastNotification(QFrame):
    """
    Individual toast: a rounded, theme-tinted card with a severity icon, a bold title, the
    message and its source. Hovering it keeps it on screen.

    Attributes:
        notification: The notification shown.
        duration: Milliseconds the toast stays before fading out.
    """

    dismissed = pyqtSignal(object)

    WIDTH = 340
    RADIUS = 6
    ICON_SIZE = 16
    ICON_GAP = 8

    def __init__(self, notification: Notification, duration: int = 4000, parent=None) -> None:
        super().__init__(parent)

        self.notification = notification
        self.duration = duration

        self.setObjectName("ToastNotification")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(self.WIDTH)
        self.setFrameShape(QFrame.Shape.NoFrame)

        self._setup_ui()
        self._setup_animation()

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.dismiss)

    def _surface_color(self) -> QColor:
        """Return the background of the window the toast floats over."""
        host = self.parentWidget() or self
        return QColor(host.palette().color(QPalette.ColorRole.Window))

    def colors(self) -> dict[str, str]:
        """Return the toast's theme-derived colours (see ``balloon_colors``)."""
        return balloon_colors(self._surface_color(), self.notification.notification_type)

    def _setup_ui(self) -> None:
        """Build the toast interface."""
        colors = self.colors()
        self.setStyleSheet(
            f"""
            QFrame#ToastNotification {{
                background-color: {colors["fill"]};
                border: 1px solid {colors["border"]};
                border-radius: {self.RADIUS}px;
            }}
            QLabel {{ background: transparent; border: none; }}
            QLabel#ToastTitle {{ color: {colors["title"]}; font-size: 13px; font-weight: 600; }}
            QLabel#ToastMessage {{ color: {colors["text"]}; font-size: 12px; }}
            QLabel#ToastSource {{ color: {colors["muted"]}; font-size: 11px; }}
            QToolButton#ToastCloseButton {{
                color: {colors["muted"]}; background: transparent; border: none;
                border-radius: 3px; font-size: 14px; padding: 0px;
            }}
            QToolButton#ToastCloseButton:hover {{ background: {colors["hover"]}; color: {colors["title"]}; }}
            """
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 10, 11)
        layout.setSpacing(4)

        header = QHBoxLayout()
        header.setSpacing(self.ICON_GAP)

        icon = QLabel()
        icon.setObjectName("ToastIcon")
        icon.setFixedSize(self.ICON_SIZE, self.ICON_SIZE)
        pixmap = severity_icon(self.notification.notification_type).pixmap(self.ICON_SIZE, self.ICON_SIZE)
        if not pixmap.isNull():
            icon.setPixmap(pixmap)

        title = QLabel(self.notification.title)
        title.setObjectName("ToastTitle")

        close_button = QToolButton()
        close_button.setObjectName("ToastCloseButton")
        close_button.setText("\u2715")
        close_button.setToolTip("Dismiss")
        close_button.setFixedSize(18, 18)
        close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        close_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        close_button.clicked.connect(self.dismiss)
        self.close_button = close_button

        header.addWidget(icon)
        header.addWidget(title)
        header.addStretch()
        header.addWidget(close_button)
        layout.addLayout(header)

        body = QVBoxLayout()
        body.setContentsMargins(self.ICON_SIZE + self.ICON_GAP, 0, 0, 0)
        body.setSpacing(4)

        message = QLabel(self.notification.message)
        message.setObjectName("ToastMessage")
        message.setWordWrap(True)
        body.addWidget(message)

        if self.notification.source:
            source = QLabel(self.notification.source)
            source.setObjectName("ToastSource")
            body.addWidget(source)
        layout.addLayout(body)

    def sizeHint(self) -> QSize:
        """Return the size that fits the wrapped message at the toast's fixed width."""
        layout = self.layout()
        if layout is None or not layout.hasHeightForWidth():
            return super().sizeHint()
        return QSize(self.WIDTH, layout.heightForWidth(self.WIDTH))

    def enterEvent(self, event) -> None:
        """Keep the toast on screen while the mouse is over it."""
        self.timer.stop()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        """Resume the countdown once the mouse leaves."""
        if self.fade_out.state() != QPropertyAnimation.State.Running:
            self.timer.start(self.duration)
        super().leaveEvent(event)

    def _setup_animation(self) -> None:
        """Configure opacity animations."""
        self.opacity_effect = QGraphicsOpacityEffect(self)
        self.opacity_effect.setOpacity(0.0)

        self.setGraphicsEffect(self.opacity_effect)

        self.fade_in = QPropertyAnimation(self.opacity_effect, b"opacity", self)
        self.fade_in.setDuration(180)
        self.fade_in.setStartValue(0.0)
        self.fade_in.setEndValue(1.0)
        self.fade_in.setEasingCurve(QEasingCurve.Type.OutCubic)

        self.fade_out = QPropertyAnimation(self.opacity_effect, b"opacity", self)
        self.fade_out.setDuration(160)
        self.fade_out.setStartValue(1.0)
        self.fade_out.setEndValue(0.0)
        self.fade_out.setEasingCurve(QEasingCurve.Type.InCubic)
        self.fade_out.finished.connect(self._finish_dismiss)

    def show_toast(self) -> None:
        """Display the toast with an entrance animation."""

        self.show()
        self.raise_()
        self.fade_in.start()
        self.timer.start(self.duration)

    def dismiss(self) -> None:
        """Dismiss the toast with an exit animation."""
        if self.fade_out.state() == QPropertyAnimation.State.Running:
            return

        self.timer.stop()
        self.fade_in.stop()

        self.fade_out.setStartValue(self.opacity_effect.opacity())
        self.fade_out.start()

    def _finish_dismiss(self) -> None:
        self.hide()
        self.dismissed.emit(self)
        self.deleteLater()


class ToastManager(QObject):
    """Manage floating toast notifications."""

    def __init__(self, parent: QWidget, duration: int = 4000, max_visible: int = 5) -> None:
        super().__init__(parent)

        self.window = parent
        self.duration = duration
        self.max_visible = max(1, max_visible)

        self.margin = 40
        self.spacing = 10

        self._toasts: list[ToastNotification] = []
        self.window.installEventFilter(self)

    def show_notification(self, notification: Notification) -> None:
        """Create and display a toast notification."""
        if len(self._toasts) >= self.max_visible:
            oldest = self._toasts.pop(0)
            oldest.dismiss()

        toast = ToastNotification(
            notification,
            duration=self.duration,
            parent=self.window,
        )

        toast.dismissed.connect(self._on_toast_dismissed)
        self._toasts.append(toast)
        toast.adjustSize()
        self._reposition_toasts()
        toast.show_toast()

    def _reposition_toasts(self) -> None:
        """Position notifications above the bottom-right corner."""
        bottom = self.window.height() - self.margin
        for toast in reversed(self._toasts):
            toast.adjustSize()
            bottom -= toast.height()

            x = self.window.width() - toast.width() - self.margin
            y = bottom

            toast.move(x, y)
            bottom -= self.spacing

    def _on_toast_dismissed(self, toast: ToastNotification) -> None:
        """Remove dismissed notifications and reposition remaining ones."""
        self._toasts = [item for item in self._toasts if item is not toast]
        self._reposition_toasts()

    def eventFilter(self, watched, event) -> bool:
        """Keep notifications positioned when the main window resizes."""
        if watched is self.window:
            if event.type() in (
                QEvent.Type.Resize,
                QEvent.Type.Show,
            ):
                self._reposition_toasts()

        return super().eventFilter(watched, event)
