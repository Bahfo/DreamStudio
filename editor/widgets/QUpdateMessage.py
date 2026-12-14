"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Inline "new version available" card shown under an outdated import in the code editor. It is a
:class:`QErrorMessage` card whose footer carries the installed/latest versions and two actions.
"""

from editor import *

from editor.widgets.QErrorMessage import QErrorMessage


class QUpdateMessage(QErrorMessage):
    """
    Package-update card anchored to an import, with "Update Now" and "Dismiss" buttons.

    It keeps the diagnostic card's look (theme-tinted fill, pointer, fade-in) and replaces the
    footer's right side with the two actions.

    Attributes:
        package: Distribution name the card is about.
        installed_version: Version installed in the file's interpreter.
        latest_version: Newest version published on the package index.
    """

    FOOTER_HEIGHT = 36
    BUTTON_HEIGHT = 24
    BUTTON_GAP = 6

    _SEVERITY_TITLES = {**QErrorMessage._SEVERITY_TITLES, "update": "Update"}
    SEVERITY_ACCENTS = {**QErrorMessage.SEVERITY_ACCENTS, "update": "#3898C1"}
    SEVERITY_ICONS = {**QErrorMessage.SEVERITY_ICONS, "update": "package.png"}

    update_requested = pyqtSignal(str)
    dismiss_requested = pyqtSignal(str)

    def __init__(self, parent=None) -> None:
        """
        Create the card hidden, with its two action buttons.

        Args:
            parent: Widget the card floats over (the code editor).
        """
        super().__init__("", parent)
        self.package = ""
        self.installed_version = ""
        self.latest_version = ""
        self.set_severity("update")

        self._update_button = QPushButton("Update Now", self)
        self._update_button.setObjectName("UpdateMessageUpdateButton")
        self._dismiss_button = QPushButton("Dismiss", self)
        self._dismiss_button.setObjectName("UpdateMessageDismissButton")
        for button in (self._update_button, self._dismiss_button):
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFixedHeight(self.BUTTON_HEIGHT)
        self._update_button.clicked.connect(lambda: self.update_requested.emit(self.package))
        self._dismiss_button.clicked.connect(lambda: self.dismiss_requested.emit(self.package))
        self._apply_button_style()

    def set_update(self, package: str, installed_version: str, latest_version: str) -> None:
        """
        Show the card for *package*.

        Args:
            package: Distribution name (``numpy``, ``PyQt6``...).
            installed_version: Version installed in the file's interpreter.
            latest_version: Newest version on the package index.
        """
        self.package = str(package)
        self.installed_version = str(installed_version)
        self.latest_version = str(latest_version)
        self.set_message(f"A new version of {self.package} is available.")
        self.set_details(f"{self.installed_version} → {self.latest_version}", "")

    def set_accent(self, color) -> None:
        """
        Tint the card (icon footer title and primary button) with *color*.

        Args:
            color: Accent colour, normally the editor's module highlight colour.
        """
        accent = self._as_color(color).name()
        self.SEVERITY_ACCENTS = {**type(self).SEVERITY_ACCENTS, "update": accent}
        self._apply_button_style()
        self.update()

    def update_button(self) -> QPushButton:
        """Return the "Update Now" button."""
        return self._update_button

    def dismiss_button(self) -> QPushButton:
        """Return the "Dismiss" button."""
        return self._dismiss_button

    def set_busy(self, busy: bool) -> None:
        """
        Disable the actions while an update of this package runs.

        Args:
            busy: Whether an update is in progress.
        """
        self._update_button.setEnabled(not busy)
        self._update_button.setText("Updating…" if busy else "Update Now")
        self._layout_buttons()

    def set_theme_color(self, color) -> None:
        """Adopt *color* as the editor surface and re-tint the buttons."""
        super().set_theme_color(color)
        self._apply_button_style()

    def set_arrow_up(self, up: bool) -> None:
        """Point the pointer up or down and keep the buttons inside the footer."""
        super().set_arrow_up(up)
        self._layout_buttons()

    def resizeEvent(self, event) -> None:
        """Keep the buttons right-aligned inside the footer."""
        super().resizeEvent(event)
        self._layout_buttons()

    def _layout_buttons(self) -> None:
        """Place the buttons at the right end of the footer, vertically centred."""
        body = self.body_rect()
        footer_top = body.bottom() - self.FOOTER_HEIGHT
        y = int(footer_top + (self.FOOTER_HEIGHT - self.BUTTON_HEIGHT) / 2.0) + 1
        right = int(body.right()) - self.PADDING + 4
        for button in (self._dismiss_button, self._update_button):
            width = max(button.sizeHint().width(), 64)
            right -= width
            button.setGeometry(right, y, width, self.BUTTON_HEIGHT)
            right -= self.BUTTON_GAP

    def _apply_button_style(self) -> None:
        """Tint the primary button with the accent and keep the other one quiet."""
        accent, fill, text = self.style_colors()
        border, _footer, muted = self.chrome_colors()
        accent_color = QColor(accent)
        hover = accent_color.lighter(112) if self.is_dark() else accent_color.darker(108)
        on_accent = "#ffffff" if accent_color.lightness() < 170 else "#000000"
        self._update_button.setStyleSheet(
            "QPushButton#UpdateMessageUpdateButton {"
            f" background: {accent}; color: {on_accent}; border: 1px solid {accent};"
            " border-radius: 3px; padding: 0px 10px; }"
            f"QPushButton#UpdateMessageUpdateButton:hover {{ background: {hover.name()}; }}"
            "QPushButton#UpdateMessageUpdateButton:disabled {"
            f" background: {border}; color: {muted}; border-color: {border}; }}"
        )
        self._dismiss_button.setStyleSheet(
            "QPushButton#UpdateMessageDismissButton {"
            f" background: transparent; color: {text}; border: 1px solid {border};"
            " border-radius: 3px; padding: 0px 10px; }"
            f"QPushButton#UpdateMessageDismissButton:hover {{ background: {fill}; }}"
        )
