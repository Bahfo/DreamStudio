"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Problems side panel: the fixed-size tool buttons (rescan, expand, collapse, clear, Python, C++) must
paint their icons at full size under every theme. The themes' global ``QToolButton`` padding
(``4px 8px``) would otherwise squeeze a 22 px button's icon down to a few pixels.
"""

from pathlib import Path

import pytest
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QMainWindow, QToolButton

from harness import pump

from editor.debugger.problems import ProblemsWidget
from editor.debugger.problems.constants import _SIDE_BUTTON_SIZE, _SIDE_ICON_SIZE

pytestmark = [pytest.mark.gui]

QSS_DIR = Path(__file__).resolve().parents[2] / "editor" / "qss"
THEMES = (
    "dark", "acrylic", "light_hc", "dark_hc", "davy", "light", "material_light", "monokai",
    "material_dark", "moses", "solarized_light", "solarized_dark",
)


def _side_buttons(panel) -> list:
    """Return the side-panel buttons in layout order."""
    layout = panel.left_side_panel
    widgets = [layout.itemAt(i).widget() for i in range(layout.count())]
    return [w for w in widgets if isinstance(w, QToolButton)]


def _painted_width(button) -> int:
    """Return the width of the area where *button* paints something other than its background.

    Args:
        button: The tool button to render.

    Returns:
        Horizontal extent, in pixels, of the painted icon.
    """
    image = button.grab().toImage()
    background = QColor(image.pixel(0, image.height() // 2))
    columns = [
        x for x in range(image.width())
        if any(QColor(image.pixel(x, y)) != background for y in range(image.height()))
    ]
    return (columns[-1] - columns[0] + 1) if columns else 0


@pytest.fixture(params=THEMES)
def themed_panel(request, qapp):
    """A Problems panel inside a window styled with one shipped theme."""
    window = QMainWindow()
    window.setStyleSheet((QSS_DIR / f"{request.param}.qss").read_text())
    panel = ProblemsWidget()
    window.setCentralWidget(panel)
    window.resize(700, 300)
    window.show()
    pump(qapp, 20)
    yield panel
    window.close()
    window.deleteLater()
    pump(qapp, 20)


def test_side_panel_has_six_fixed_buttons(themed_panel):
    """Rescan, expand, collapse, clear, Python and C++ are fixed squares."""
    buttons = _side_buttons(themed_panel)
    assert len(buttons) == 6
    for button in buttons:
        assert button.size().width() == _SIDE_BUTTON_SIZE
        assert button.size().height() == _SIDE_BUTTON_SIZE
        assert button.property("problemsSideButton") is True


def test_side_icons_are_painted_at_full_size(themed_panel):
    """Every side icon keeps (almost) its full size instead of being squeezed by the padding."""
    for button in _side_buttons(themed_panel):
        width = _painted_width(button)
        assert width >= _SIDE_ICON_SIZE - 4, f"{button.toolTip()}: icon only {width}px wide"
