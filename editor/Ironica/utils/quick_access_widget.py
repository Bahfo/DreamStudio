"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Quick-access strip pinned to the top-right corner of the code editor: a small, permanent card of
icon buttons that features register into.
"""

from __future__ import annotations

from editor import *

logger = logging.getLogger(__name__)


class QuickAccessWidget(QFrame):
    """
    Small permanent button strip floating over the top-right corner of a code editor.

    The strip has no close affordance: it lives as long as its editor, follows the editor's
    viewport on every resize (staying clear of the scrollbar) and is only collapsed while none
    of its buttons are visible. Features add their buttons through :meth:`add_button`.

    Attributes:
        MARGIN: Gap in pixels between the strip and the viewport's top-right corner.
        BUTTON_SIZE: Edge of each square icon button.
        ICON_SIZE: Edge of the icon drawn inside a button.
    """

    MARGIN = 6
    BUTTON_SIZE = 22
    ICON_SIZE = 14
    PADDING = 2
    SPACING = 2
    BORDER_RADIUS = 4

    def __init__(self, editor: QWidget) -> None:
        """
        Create the strip as a child of *editor* and start tracking its geometry.

        Args:
            editor: The code editor the strip floats over.
        """
        super().__init__(editor)
        self._editor = editor
        self._buttons: dict[str, QToolButton] = {}
        self._source_icons: dict[str, QIcon] = {}
        self._hidden_keys: set[str] = set()
        self._colors: Optional[tuple[str, str, str]] = None
        self._restyling = False
        self._restyle_pending = False

        self.setObjectName("QuickAccessWidget")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setAutoFillBackground(False)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.ArrowCursor)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(self.PADDING, self.PADDING, self.PADDING, self.PADDING)
        layout.setSpacing(self.SPACING)
        self._layout = layout

        self._apply_button_style()
        editor.installEventFilter(self)
        viewport = self._viewport()
        if viewport is not None:
            viewport.installEventFilter(self)
        self.hide()

    # ------------------------------------------------------------------
    # Buttons
    # ------------------------------------------------------------------

    def add_button(
        self,
        key: str,
        icon: QIcon,
        tooltip: str,
        on_clicked: Optional[Callable[[bool], None]] = None,
        checkable: bool = False,
    ) -> QToolButton:
        """
        Add an icon-only button, or return the existing one registered under *key*.

        Args:
            key: Unique identifier of the button.
            icon: Icon drawn in the button.
            tooltip: Text shown when the button is hovered.
            on_clicked: Called with the button's checked state on every click.
            checkable: Make the button a toggle.

        Returns:
            The button.
        """
        existing = self._buttons.get(key)
        if existing is not None:
            return existing
        button = QToolButton(self)
        button.setObjectName(f"QuickAccessButton_{key}")
        self._source_icons[key] = QIcon(icon)
        button.setIcon(self._tinted_icon(icon))
        button.setIconSize(QSize(self.ICON_SIZE, self.ICON_SIZE))
        button.setFixedSize(self.BUTTON_SIZE, self.BUTTON_SIZE)
        button.setToolTip(tooltip)
        button.setCheckable(bool(checkable))
        button.setAutoRaise(True)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        if on_clicked is not None:
            button.clicked.connect(on_clicked)
        self._layout.addWidget(button)
        self._buttons[key] = button
        self._refresh()
        return button

    def button(self, key: str) -> Optional[QToolButton]:
        """
        Return the button registered under *key*.

        Args:
            key: Identifier given to :meth:`add_button`.

        Returns:
            The button, or ``None`` when no such button exists.
        """
        return self._buttons.get(key)

    def button_keys(self) -> list[str]:
        """Return the keys of every registered button, in display order."""
        return list(self._buttons)

    def set_button_visible(self, key: str, visible: bool) -> None:
        """
        Show or hide one button; the strip collapses while no button is visible.

        Args:
            key: Identifier given to :meth:`add_button`.
            visible: Whether the button is shown.
        """
        if key not in self._buttons:
            return
        if visible:
            self._hidden_keys.discard(key)
        else:
            self._hidden_keys.add(key)
        self._refresh()

    def is_button_visible(self, key: str) -> bool:
        """Return ``True`` when the button registered under *key* is shown."""
        return key in self._buttons and key not in self._hidden_keys

    def visible_button_count(self) -> int:
        """Return how many buttons the strip currently shows."""
        return sum(1 for key in self._buttons if key not in self._hidden_keys)

    # ------------------------------------------------------------------
    # Geometry
    # ------------------------------------------------------------------

    def _viewport(self) -> Optional[QWidget]:
        """Return the editor's text viewport, when the editor has one."""
        getter = getattr(self._editor, "viewport", None)
        try:
            return getter() if callable(getter) else None
        except RuntimeError:
            return None

    def _refresh(self) -> None:
        """Sync button visibility, the strip's size, its place and whether it shows."""
        for key, button in self._buttons.items():
            button.setVisible(key not in self._hidden_keys)
        if self.visible_button_count() == 0:
            self.hide()
            return
        self.adjustSize()
        self.reposition()
        self.show()
        self.raise_()

    def reposition(self) -> None:
        """Pin the strip to the top-right corner of the editor's viewport."""
        viewport = self._viewport()
        area = viewport.geometry() if viewport is not None else self._editor.rect()
        size = self.sizeHint()
        x = area.x() + area.width() - size.width() - self.MARGIN
        y = area.y() + self.MARGIN
        self.setGeometry(max(0, x), max(0, y), size.width(), size.height())

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Follow the editor and its viewport whenever they move or resize."""
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.Move):
            if self.visible_button_count() > 0:
                self.reposition()
                self.raise_()
        return False

    # ------------------------------------------------------------------
    # Painting
    # ------------------------------------------------------------------

    def _surface_color(self) -> QColor:
        """Return the editor surface the strip is drawn on top of."""
        return QColor(self._editor.palette().color(QPalette.ColorRole.Base))

    def colors(self) -> tuple[str, str, str]:
        """
        Return the strip's ``(fill, border, hover)`` colours, derived from the editor surface.

        Returns:
            Hex colour names (the hover colour carries an alpha channel).
        """
        if self._colors is not None:
            return self._colors
        surface = self._surface_color()
        lift = QColor("#ffffff") if surface.lightness() < 128 else QColor("#000000")
        fill = self._mix(surface, lift, 0.06)
        border = self._mix(surface, lift, 0.20)
        hover = QColor(lift)
        hover.setAlpha(40)
        self._colors = (fill.name(), border.name(), hover.name(QColor.NameFormat.HexArgb))
        return self._colors

    def _apply_button_style(self) -> None:
        """Style the buttons as flat icons with a soft hover and checked tint."""
        _fill, _border, hover = self.colors()
        hover_color = QColor(hover)
        checked = QColor(hover_color)
        checked.setAlpha(max(1, int(hover_color.alpha() * 0.6)))
        rgba = "rgba({}, {}, {}, {})"
        self._restyling = True
        try:
            self._set_style(
                "QToolButton { border: none; border-radius: 3px; background: transparent;"
                " padding: 0px; }"
                "QToolButton:hover { background: "
                + rgba.format(hover_color.red(), hover_color.green(), hover_color.blue(), hover_color.alpha())
                + "; }"
                "QToolButton:checked { background: "
                + rgba.format(checked.red(), checked.green(), checked.blue(), checked.alpha())
                + "; }"
            )
        finally:
            self._restyling = False

    def _set_style(self, sheet: str) -> None:
        """Apply *sheet* only when it differs, since every setStyleSheet() re-polishes."""
        if sheet != self.styleSheet():
            self.setStyleSheet(sheet)

    def refresh_theme(self) -> None:
        """Re-derive the card and button colours from the editor's current surface."""
        self._restyle_pending = False
        self._colors = None
        self._apply_button_style()
        for key, button in self._buttons.items():
            button.setIcon(self._tinted_icon(self._source_icons[key]))
        self.update()

    def icon_color(self) -> QColor:
        """Return the theme foreground the button icons are drawn in."""
        surface = self._surface_color()
        lift = QColor("#ffffff") if surface.lightness() < 128 else QColor("#000000")
        return self._mix(lift, surface, 0.30)

    def _tinted_icon(self, icon: QIcon) -> QIcon:
        """Redraw *icon*'s shape in :meth:`icon_color` so it stays crisp on every theme."""
        if icon.isNull():
            return QIcon(icon)
        scale = max(1.0, self.devicePixelRatioF())
        edge = int(round(self.ICON_SIZE * scale * 2))
        source = icon.pixmap(edge, edge)
        if source.isNull():
            return QIcon(icon)
        tinted = QPixmap(source.size())
        tinted.fill(Qt.GlobalColor.transparent)
        painter = QPainter(tinted)
        painter.drawPixmap(0, 0, source)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        painter.fillRect(tinted.rect(), self.icon_color())
        painter.end()
        return QIcon(tinted)

    def changeEvent(self, event: QEvent) -> None:
        """Follow theme changes (palette or style sheet) of the editor."""
        kind = event.type()
        # NOTE: setStyleSheet() itself sends StyleChange, so the restyle is deferred and never
        # re-entered; an unchanged sheet is not applied again, which ends the cycle.
        if (
            kind in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange)
            and not self._restyling
            and not self._restyle_pending
        ):
            self._colors = None
            self._restyle_pending = True
            QTimer.singleShot(0, self.refresh_theme)
        super().changeEvent(event)

    def paintEvent(self, event) -> None:
        """Draw the rounded card behind the buttons."""
        fill, border, _hover = self.colors()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QPen(QColor(border), 1.0))
        painter.setBrush(QColor(fill))
        painter.drawRoundedRect(rect, self.BORDER_RADIUS, self.BORDER_RADIUS)
        painter.end()

    @staticmethod
    def _mix(base: QColor, target: QColor, ratio: float) -> QColor:
        """Blend *ratio* of *target* into *base*."""
        ratio = max(0.0, min(1.0, ratio))
        return QColor(
            round(base.red() + (target.red() - base.red()) * ratio),
            round(base.green() + (target.green() - base.green()) * ratio),
            round(base.blue() + (target.blue() - base.blue()) * ratio),
        )
