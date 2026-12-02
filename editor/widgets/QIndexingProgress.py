"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.
Indexing progress indicator for DreamStudio.
"""

from editor import *


class _ElidingLabel(QLabel):
    """Single-line label that elides its text instead of forcing its full width.

    The full text stays available through ``text()`` and the tooltip, so narrow
    screens never have to widen the window to fit a status message.
    """

    MIN_WIDTH = 40

    def minimumSizeHint(self) -> QSize:
        """Return a small minimum so the status bar can shrink.

        Returns:
            The minimum size, capped at ``MIN_WIDTH`` pixels wide.
        """
        hint = super().minimumSizeHint()
        return QSize(min(hint.width(), self.MIN_WIDTH), hint.height())

    def paintEvent(self, event: QPaintEvent) -> None:
        """Draw the text elided to the available width.

        Args:
            event: The paint event.
        """
        rect = self.contentsRect()
        text = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, rect.width())
        painter = QPainter(self)
        painter.setPen(self.palette().color(QPalette.ColorRole.WindowText))
        painter.drawText(rect, int((self.alignment() | Qt.AlignmentFlag.AlignVCenter).value), text)
        painter.end()


class IndexingProgress(QWidget):
    """Determinate progress indicator for background indexing jobs."""

    def __init__(self, parent=None) -> None:
        """Build a hidden label-plus-bar row."""
        super().__init__(parent)
        self.setObjectName("IndexingProgress")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.label = _ElidingLabel(self)
        self.label.setObjectName("IndexingProgressLabel")
        layout.addWidget(self.label)

        self.bar = QProgressBar(self)
        self.bar.setObjectName("IndexingProgressBar")
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setTextVisible(True)
        self.bar.setMinimumWidth(60)
        self.bar.setMaximumWidth(140)
        self.bar.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.bar.setFixedHeight(6)
        layout.addWidget(self.bar)

        self._total = 0
        self.hide()

    def start_indexing(self, total: int, message: str = "") -> None:
        """Show the indicator for a job covering *total* items."""
        self._total = max(1, int(total))
        self.label.setText(
            message or "Please wait while DreamStudio indexes the repository"
        )
        self.label.setToolTip(self.label.text())
        self.bar.setValue(0)
        self.show()

    def advance_indexing(self, done: int) -> None:
        """Move the bar to reflect *done* processed items."""
        done = max(0, min(int(done), self._total))
        self.bar.setValue(round(done / self._total * 100))

    def finish_indexing(self) -> None:
        """Fill the bar and hide the indicator."""
        self.bar.setValue(100)
        self.hide()
        self._total = 0
