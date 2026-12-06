"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Hover documentation popup: a definition block with the highlighted signature, the description,
a labelled sections table (parameters, return value, exceptions) and a footer with the symbol
kind and Go to Source, Pin and Close actions. Colours come from the active theme.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QEvent, QPoint, QTimer, Qt, pyqtProperty, pyqtSignal
from PyQt6.QtGui import QColor, QTextDocument
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QTextBrowser,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from assets.fonts.font_strapper import Fonts
from editor.base.window_frame import (
    bind_popup_to_anchor,
    popup_window_flags,
    window_can_show_popups,
)
from editor.Ironica.retheme import active_theme_name, theme_palette
from editor.Ironica.utils.hover_document import (
    HoverColors,
    HoverDocument,
    parse_hover,
    render_hover,
)

_SYNTAX_KEYS = {
    "keyword": "KEYWORD_COLOR",
    "name": "DEFINITION_COLOR",
    "param": "ADDITIONAL_COLOR",
    "type": "CLASS_COLOR",
    "string": "STRING_COLOR",
    "number": "NUMBER_COLOR",
    "operator": "OPERATOR_COLOR",
}


class DocumentationFlyout(QFrame):
    """Scrollable documentation popup with an optional pinned mode.

    Attributes:
        browser: Rendered documentation.
        btn_source: Footer action that requests navigation to the symbol's source.
        btn_pin: Footer toggle keeping the popup open while the pointer moves away.
        btn_dismiss: Footer action closing the popup.
        document: The parsed documentation currently shown.
    """

    navigate_back_requested = pyqtSignal()
    navigate_forward_requested = pyqtSignal()
    jump_to_source_requested = pyqtSignal()
    pin_toggled = pyqtSignal(bool)
    dismissed = pyqtSignal()

    WIDTH = 520
    MIN_HEIGHT = 48
    MAX_HEIGHT = 460
    BORDER = 1

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(
            parent,
            popup_window_flags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint),
        )
        self.setObjectName("documentationFlyout")
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self._is_pinned = False
        self.document: Optional[HoverDocument] = None
        self._mono_family = Fonts.monospace().family()

        self._definition_bg = QColor("#2B2B2B")
        self._body_bg = QColor("#3C3F41")
        self._text_color = QColor("#BBBBBB")
        self._dim_color = QColor("#808080")
        self._link_color = QColor("#4A88C7")
        self._code_color = QColor("#A9B7C6")
        self._rule_color = QColor("#515151")

        self._layout_timer = QTimer(self)
        self._layout_timer.setSingleShot(True)
        self._layout_timer.timeout.connect(self._update_size)

        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.timeout.connect(self._render)

        self._build_ui()

    # ------------------------------------------------------------------
    # Theme properties
    # ------------------------------------------------------------------

    def _colour_property(name: str):  # noqa: N805 - class-body helper
        """Build a QColor pyqtProperty that re-renders the popup when set."""
        attr = f"_{name}"

        def getter(self) -> QColor:
            return getattr(self, attr)

        def setter(self, colour: QColor) -> None:
            setattr(self, attr, QColor(colour))
            self.refresh_theme()

        return pyqtProperty(QColor, getter, setter)

    definition_bg = _colour_property("definition_bg")
    body_bg = _colour_property("body_bg")
    text_color = _colour_property("text_color")
    dim_color = _colour_property("dim_color")
    link_color = _colour_property("link_color")
    code_color = _colour_property("code_color")
    rule_color = _colour_property("rule_color")
    del _colour_property

    def colors(self) -> HoverColors:
        """Return the rendering palette: theme properties plus the editor's syntax colours."""
        palette = {}
        try:
            palette = theme_palette(active_theme_name())
        except Exception:
            palette = {}
        code = self._code_color.name()
        syntax = {
            key: palette.get(source, code) for key, source in _SYNTAX_KEYS.items()
        }
        syntax["plain"] = code
        return HoverColors(
            definition_bg=self._definition_bg.name(),
            body_bg=self._body_bg.name(),
            text=self._text_color.name(),
            dim=self._dim_color.name(),
            link=self._link_color.name(),
            code=code,
            rule=self._rule_color.name(),
            syntax=syntax,
        )

    def retheme(self, _theme_name: str = "") -> None:
        """Follow an editor theme switch (syntax colours come from the active theme).

        Args:
            _theme_name: Theme being applied; the active theme is read at render time.
        """
        self.refresh_theme()

    def refresh_theme(self) -> None:
        """Re-render the current documentation with the active theme's colours."""
        if self.document is not None:
            self._render_timer.start(0)

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        """Create the browser and the footer bar."""
        root = QVBoxLayout(self)
        root.setContentsMargins(self.BORDER, self.BORDER, self.BORDER, self.BORDER)
        root.setSpacing(0)

        self.browser = QTextBrowser(self)
        self.browser.setObjectName("documentationFlyoutBrowser")
        self.browser.setFrameShape(QFrame.Shape.NoFrame)
        self.browser.setReadOnly(True)
        self.browser.setOpenExternalLinks(True)
        self.browser.setMouseTracking(True)
        self.browser.setLineWrapMode(QTextBrowser.LineWrapMode.WidgetWidth)
        self.browser.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.browser.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.browser.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.LinksAccessibleByMouse
        )
        self.browser.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored
        )
        self.browser.document().setDocumentMargin(0)
        root.addWidget(self.browser, 1)

        self._footer = QFrame(self)
        self._footer.setObjectName("documentationFlyoutFooter")
        self._footer.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        footer = QHBoxLayout(self._footer)
        footer.setContentsMargins(9, 2, 4, 2)
        footer.setSpacing(2)

        self._kind_label = QLabel(self._footer)
        self._kind_label.setObjectName("documentationFlyoutKind")
        footer.addWidget(self._kind_label)
        footer.addStretch(1)

        self.btn_source = self._footer_button(
            "Go to Source", "Navigate to the definition (F12)"
        )
        self.btn_source.clicked.connect(self.jump_to_source_requested.emit)
        footer.addWidget(self.btn_source)

        self.btn_pin = self._footer_button("Pin", "Keep the documentation open")
        self.btn_pin.setCheckable(True)
        self.btn_pin.toggled.connect(self._on_pin_toggled)
        footer.addWidget(self.btn_pin)

        self.btn_dismiss = self._footer_button("✕", "Close documentation (Esc)")
        self.btn_dismiss.setObjectName("documentationFlyoutDismiss")
        self.btn_dismiss.clicked.connect(self._on_dismiss_clicked)
        footer.addWidget(self.btn_dismiss)

        root.addWidget(self._footer)

    def _footer_button(self, text: str, tooltip: str) -> QToolButton:
        """Create a flat footer button."""
        button = QToolButton(self._footer)
        button.setObjectName("documentationFlyoutAction")
        button.setText(text)
        button.setToolTip(tooltip)
        button.setAutoRaise(True)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        return button

    # ------------------------------------------------------------------
    # Content
    # ------------------------------------------------------------------

    def set_documentation(self, title_markdown: str, body_markdown: str) -> None:
        """Show provider hover content.

        Args:
            title_markdown: Title Markdown (``## name (Kind)``).
            body_markdown: Body Markdown.
        """
        self.document = parse_hover(title_markdown, body_markdown)
        self._render()

    def _render(self) -> None:
        """Render :attr:`document` into the browser and refresh the footer."""
        doc = self.document
        if doc is None:
            return
        self.browser.setHtml(render_hover(doc, self.colors(), self._mono_family))
        self.browser.document().setDocumentMargin(0)
        kind = doc.kind or ""
        self._kind_label.setText(kind)
        self._kind_label.setVisible(bool(kind))
        self.btn_source.setVisible(doc.fallback_markdown is None or bool(doc.signature))
        self._schedule_update_size()

    def clear_documentation(self) -> None:
        """Remove the current content."""
        self.document = None
        self.browser.clear()
        self._kind_label.clear()
        self._schedule_update_size()

    # ------------------------------------------------------------------
    # Geometry and display
    # ------------------------------------------------------------------

    def _schedule_update_size(self) -> None:
        """Resize once pending layout work has run."""
        if not self._layout_timer.isActive():
            self._layout_timer.start(0)

    def content_height(self, width: int) -> int:
        """Return the rendered documentation height at *width* pixels.

        Args:
            width: Browser width.

        Returns:
            Document height in pixels.
        """
        measure: QTextDocument = self.browser.document().clone()
        measure.setDocumentMargin(0)
        measure.setTextWidth(max(100, width))
        return int(measure.documentLayout().documentSize().height())

    def _update_size(self) -> None:
        """Fit the popup height to its content, up to :attr:`MAX_HEIGHT`."""
        self.setFixedWidth(self.WIDTH)
        inner = self.WIDTH - 2 * self.BORDER
        target = (
            self.content_height(inner)
            + self._footer.sizeHint().height()
            + 2 * self.BORDER
        )
        self.setFixedHeight(max(self.MIN_HEIGHT, min(self.MAX_HEIGHT, target)))

    def show_at(self, global_pos: QPoint) -> None:
        """Show the popup at *global_pos*, kept inside the screen that contains it.

        The popup opens below the anchor when it fits and above it otherwise; a point in a gap
        between screens falls back to the primary screen.

        Args:
            global_pos: Anchor position in global coordinates.
        """
        if not window_can_show_popups(self.parentWidget()):
            self.hide()
            return
        self._update_size()
        bind_popup_to_anchor(self)

        screen = QApplication.screenAt(global_pos) or QApplication.primaryScreen()
        if screen is None:
            self.move(global_pos)
            self.show()
            self.raise_()
            return

        area = screen.availableGeometry()
        margin = 8
        width = self.width()
        height = self.height()
        max_x = area.right() - width - margin + 1
        x = max(area.left() + margin, min(global_pos.x(), max_x))
        if global_pos.y() + height <= area.bottom() - margin + 1:
            y = global_pos.y()
        else:
            above = global_pos.y() - height - margin + 1
            if above >= area.top() + margin:
                y = above
            else:
                y = max(area.top() + margin, area.bottom() - height - margin + 1)

        self.move(x, y)
        self.show()
        self.raise_()

    def contains_global_pos(self, global_pos: QPoint) -> bool:
        """Return ``True`` when the visible popup covers *global_pos*."""
        if not self.isVisible():
            return False
        try:
            return bool(self.frameGeometry().contains(global_pos))
        except Exception:
            return bool(self.rect().contains(self.mapFromGlobal(global_pos)))

    # ------------------------------------------------------------------
    # Pin and dismiss
    # ------------------------------------------------------------------

    @property
    def is_pinned(self) -> bool:
        """Return ``True`` while the popup is pinned open."""
        return self._is_pinned

    def set_pinned(self, pinned: bool) -> None:
        """Pin or unpin the popup.

        Args:
            pinned: New state.
        """
        pinned = bool(pinned)
        if self.btn_pin.isChecked() != pinned:
            self.btn_pin.setChecked(pinned)
        else:
            self._set_pinned_state(pinned)

    def _on_pin_toggled(self, checked: bool) -> None:
        """Forward the pin button state."""
        self._set_pinned_state(bool(checked))

    def _set_pinned_state(self, checked: bool) -> None:
        """Record the pinned state and update the pin button."""
        self._is_pinned = bool(checked)
        self.btn_pin.setText("Pinned" if self._is_pinned else "Pin")
        self.btn_pin.setToolTip(
            "Unpin documentation" if self._is_pinned else "Keep the documentation open"
        )
        self.pin_toggled.emit(self._is_pinned)

    def _on_dismiss_clicked(self) -> None:
        """Close from the footer, even while pinned."""
        self.set_pinned(False)
        self.dismiss(force=True)
        self.dismissed.emit()

    def dismiss(self, force: bool = False) -> None:
        """Hide the popup unless it is pinned (or *force* is set).

        Args:
            force: Hide even while pinned.
        """
        if self._is_pinned and not force:
            return
        self.hide()

    # ------------------------------------------------------------------
    # Events
    # ------------------------------------------------------------------

    def keyPressEvent(self, event) -> None:
        """Close with Esc unless pinned."""
        if event.key() == Qt.Key.Key_Escape and not self._is_pinned:
            self.dismiss(force=True)
            event.accept()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event) -> None:
        """Keep clicks inside the popup from reaching the editor."""
        event.accept()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        """Keep clicks inside the popup from reaching the editor."""
        event.accept()
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        """Keep double clicks inside the popup from reaching the editor."""
        event.accept()
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event) -> None:
        """Keep wheel scrolling inside the popup."""
        event.accept()
        super().wheelEvent(event)

    def changeEvent(self, event) -> None:
        """Re-render when the stylesheet changes the popup's fonts."""
        if event.type() == QEvent.Type.FontChange:
            self.refresh_theme()
        super().changeEvent(event)
