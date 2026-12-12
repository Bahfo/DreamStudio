"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Message pane of the Problems panel: a read-only, editor-coloured view that shows the full text of
the diagnostic (or file) selected in the tree, with a slim vertical action strip on its right edge
(soft wrap and scroll to end).
"""

from editor import *

from editor.analysis.types import Problem, ProblemSeverity
from editor.debugger.problems.classify import severity_color

_ACTION_ICON_PX = 16
_ACTION_BUTTON_PX = 24
_PLACEHOLDER = "Select a problem to view its message."


def glyph_icon(kind: str, color: QColor, size: int = _ACTION_ICON_PX) -> QIcon:
    """
    Draw a small line-art action icon in *color*.

    Args:
        kind: ``"wrap"`` (soft wrap) or ``"scroll_end"`` (scroll to the end).
        color: Stroke colour, normally the theme's muted text colour.
        size: Edge length of the square icon in pixels.

    Returns:
        The drawn icon (a null icon for an unknown *kind*).
    """
    if kind not in ("wrap", "scroll_end"):
        return QIcon()
    ratio = 2
    pixmap = QPixmap(size * ratio, size * ratio)
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color), 1.4)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    s = float(size)
    if kind == "wrap":
        painter.drawLine(QPointF(s * 0.18, s * 0.25), QPointF(s * 0.82, s * 0.25))
        path = QPainterPath(QPointF(s * 0.18, s * 0.5))
        path.lineTo(s * 0.70, s * 0.5)
        path.arcTo(QRectF(s * 0.58, s * 0.5, s * 0.24, s * 0.24), 90, -180)
        path.lineTo(s * 0.50, s * 0.74)
        painter.drawPath(path)
        painter.drawLine(QPointF(s * 0.50, s * 0.74), QPointF(s * 0.58, s * 0.66))
        painter.drawLine(QPointF(s * 0.50, s * 0.74), QPointF(s * 0.58, s * 0.82))
        painter.drawLine(QPointF(s * 0.18, s * 0.74), QPointF(s * 0.34, s * 0.74))
    else:
        painter.drawLine(QPointF(s * 0.18, s * 0.22), QPointF(s * 0.50, s * 0.22))
        painter.drawLine(QPointF(s * 0.18, s * 0.42), QPointF(s * 0.50, s * 0.42))
        painter.drawLine(QPointF(s * 0.18, s * 0.62), QPointF(s * 0.50, s * 0.62))
        painter.drawLine(QPointF(s * 0.18, s * 0.84), QPointF(s * 0.82, s * 0.84))
        painter.drawLine(QPointF(s * 0.70, s * 0.18), QPointF(s * 0.70, s * 0.68))
        painter.drawLine(QPointF(s * 0.70, s * 0.68), QPointF(s * 0.60, s * 0.58))
        painter.drawLine(QPointF(s * 0.70, s * 0.68), QPointF(s * 0.80, s * 0.58))
    painter.end()
    return QIcon(pixmap)


class ProblemDetailsView(QFrame):
    """
    Read-only message pane shown next to the Problems tree.

    The text area uses the editor background and a monospace font; a diagnostic's message is
    written in its severity colour, followed by its location, code and source in the muted colour.
    A narrow strip on the right holds the soft-wrap and scroll-to-end toggles. Colours come from the
    theme through ``qproperty-mutedColor`` (strip icons and secondary lines).

    Attributes:
        text_view: The ``QPlainTextEdit`` showing the message.
        wrap_button: Toggles soft wrapping of long lines (on by default).
        scroll_end_button: Keeps the view scrolled to the last line while checked.
    """

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("ProblemsDetails")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._muted = QColor("#808080")
        self._problem: Optional[Problem] = None

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.text_view = QPlainTextEdit(self)
        self.text_view.setObjectName("ProblemsDetailView")
        self.text_view.setReadOnly(True)
        self.text_view.setFrameShape(QFrame.Shape.NoFrame)
        self.text_view.setPlaceholderText(_PLACEHOLDER)
        self.text_view.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        self.text_view.document().setDocumentMargin(8)
        self.text_view.setFont(self._monospace_font())
        layout.addWidget(self.text_view, 1)

        strip = QFrame(self)
        strip.setObjectName("ProblemsDetailActions")
        strip.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        strip_layout = QVBoxLayout(strip)
        strip_layout.setContentsMargins(3, 4, 3, 4)
        strip_layout.setSpacing(2)
        self.wrap_button = self._action_button(strip, "Soft-Wrap")
        self.wrap_button.setChecked(True)
        self.wrap_button.toggled.connect(self._apply_wrap)
        self.scroll_end_button = self._action_button(strip, "Scroll to the End")
        self.scroll_end_button.toggled.connect(self._on_scroll_end_toggled)
        strip_layout.addWidget(self.wrap_button)
        strip_layout.addWidget(self.scroll_end_button)
        strip_layout.addStretch(1)
        layout.addWidget(strip, 0)

        self._apply_wrap(True)
        self._refresh_icons()

    def _action_button(self, parent: QWidget, tooltip: str) -> QToolButton:
        """Create one checkable, icon-only toggle of the action strip."""
        button = QToolButton(parent)
        button.setObjectName("ProblemsDetailAction")
        button.setProperty("problemsToggle", True)
        button.setCheckable(True)
        button.setAutoRaise(True)
        button.setToolTip(tooltip)
        button.setIconSize(QSize(_ACTION_ICON_PX, _ACTION_ICON_PX))
        button.setFixedSize(QSize(_ACTION_BUTTON_PX, _ACTION_BUTTON_PX))
        return button

    @staticmethod
    def _monospace_font() -> QFont:
        """Return the bundled monospace font used by the code editor (or the system fixed font)."""
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        try:
            from assets.fonts.font_strapper import Fonts

            font.setFamily(Fonts.resolve_family("JetBrains Mono", monospace=True))
        except Exception:
            pass
        font.setPointSize(10)
        return font

    def get_muted_color(self) -> QColor:
        """Return the colour of secondary lines and strip icons."""
        return QColor(self._muted)

    def set_muted_color(self, color: QColor) -> None:
        """
        Set the colour of secondary lines and strip icons (``qproperty-mutedColor``).

        Args:
            color: Theme muted text colour.
        """
        self._muted = QColor(color)
        self._refresh_icons()
        if self._problem is not None:
            self.show_problem(self._problem)

    mutedColor = pyqtProperty(QColor, fget=get_muted_color, fset=set_muted_color)

    def _refresh_icons(self) -> None:
        """Redraw the strip icons in the muted colour."""
        self.wrap_button.setIcon(glyph_icon("wrap", self._muted))
        self.scroll_end_button.setIcon(glyph_icon("scroll_end", self._muted))

    def _apply_wrap(self, enabled: bool) -> None:
        """Switch soft wrapping of long lines on or off."""
        mode = (
            QPlainTextEdit.LineWrapMode.WidgetWidth
            if enabled
            else QPlainTextEdit.LineWrapMode.NoWrap
        )
        self.text_view.setLineWrapMode(mode)

    def _on_scroll_end_toggled(self, enabled: bool) -> None:
        """Jump to the last line when scroll-to-end is switched on."""
        if enabled:
            self._scroll_to_end()

    def _scroll_to_end(self) -> None:
        """Scroll the text view to its last line."""
        bar = self.text_view.verticalScrollBar()
        bar.setValue(bar.maximum())

    def text(self) -> str:
        """
        Return the plain text currently shown.

        Returns:
            The pane's text (empty when nothing is selected).
        """
        return self.text_view.toPlainText()

    def current_problem(self) -> Optional[Problem]:
        """
        Return the diagnostic shown in the pane.

        Returns:
            The problem, or ``None`` when the pane is empty or shows a file summary.
        """
        return self._problem

    def clear(self) -> None:
        """Empty the pane so its placeholder shows."""
        self._problem = None
        self.text_view.clear()

    def show_problem(self, problem: Problem) -> None:
        """
        Show *problem*'s message in its severity colour, then its location, code and source.

        Args:
            problem: The diagnostic selected in the tree.
        """
        self._problem = problem
        self.text_view.clear()
        cursor = self.text_view.textCursor()
        self._append(cursor, problem.message or "", self._severity_color(problem.severity))
        details = [self._location(problem)]
        tags = [part for part in (problem.code, problem.source) if part]
        if tags:
            details.append(" · ".join(str(tag) for tag in tags))
        self._append(cursor, "\n\n" + "\n".join(details), self._muted)
        self._finish()

    def show_file(self, file_path: str, problems: List[Problem]) -> None:
        """
        Show every diagnostic of one file, one per line, each in its severity colour.

        Args:
            file_path: The file whose header row is selected.
            problems: The file's visible diagnostics, in display order.
        """
        self._problem = None
        self.text_view.clear()
        cursor = self.text_view.textCursor()
        count = len(problems)
        self._append(
            cursor, f"{file_path}\n{count} problem{'s' if count != 1 else ''}\n", self._muted
        )
        for problem in problems:
            location = f"{problem.line}:{problem.column}" if problem.column else f"{problem.line}"
            self._append(cursor, f"\n{location:>8}  ", self._muted)
            self._append(cursor, problem.message or "", self._severity_color(problem.severity))
        self._finish()

    def _finish(self) -> None:
        """Scroll to the top (or to the end while scroll-to-end is on)."""
        if self.scroll_end_button.isChecked():
            self._scroll_to_end()
        else:
            self.text_view.verticalScrollBar().setValue(0)

    @staticmethod
    def _location(problem: Problem) -> str:
        """Return ``path:line:column`` for *problem*."""
        if problem.column:
            return f"{problem.file_path}:{problem.line}:{problem.column}"
        return f"{problem.file_path}:{problem.line}"

    @staticmethod
    def _severity_color(severity: ProblemSeverity) -> QColor:
        """Return the theme's diagnostic colour for *severity*."""
        return QColor(severity_color(ProblemSeverity.coerce(severity)))

    @staticmethod
    def _append(cursor: QTextCursor, text: str, color: QColor) -> None:
        """Insert *text* at *cursor* in *color*."""
        fmt = QTextCharFormat()
        fmt.setForeground(QBrush(color))
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(text, fmt)
