"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Offline screenshot capture for the IDE UI audit.

Builds the real DreamStudio main window the same way the gui_qa suite does,
switches it through every shipped theme, and writes PNGs of the major
surfaces (window chrome, tool windows, menus, dialogs) so the audit and the
before/after comparison can be based on rendered pixels rather than on
source-code reading.

Run it directly::

    QT_QPA_PLATFORM=offscreen ./venv/bin/python tests/gui_qa_test/capture_ui.py \
        --stage before --themes dark light --sizes 1366x768
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
from pathlib import Path

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QApplication, QMenu, QWidget

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SUITE_DIR = Path(__file__).resolve().parent

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(SUITE_DIR) not in sys.path:
    sys.path.insert(0, str(SUITE_DIR))

SCREENSHOT_ROOT = PROJECT_ROOT / "docs" / "ui" / "screenshots"

ALL_THEMES = (
    "acrylic",
    "coffee_dark",
    "coffee_light",
    "dark",
    "dark_hc",
    "davy",
    "light",
    "light_hc",
    "material_dark",
    "material_light",
    "monokai",
    "moses",
    "solarized_dark",
    "solarized_light",
    "tokyonight",
)

ALL_SIZES = ((1366, 768), (1920, 1080))


# -----------------------------------------------------------------------------
# Sample workspace
# -----------------------------------------------------------------------------

SAMPLE_FILES = {
    "main.py": (
        '"""Sample module for the UI audit."""\n'
        "\n"
        "import os\n"
        "\n"
        "\n"
        "def greet(name: str) -> str:\n"
        '    """Return a greeting."""\n'
        '    accent = "#aabbcc"\n'
        '    return f"hello {name} {accent}"\n'
        "\n"
        "\n"
        "class Sample:\n"
        '    """Trivial class used by navigation tests."""\n'
        "\n"
        "    def method(self, value: int) -> int:\n"
        '        """Double the value."""\n'
        "        return value * 2\n"
    ),
    "helpers.py": (
        '"""Second sample file for tab switching."""\n'
        "\n"
        "\n"
        "def add(a: int, b: int) -> int:\n"
        '    """Sum two integers."""\n'
        "    return a + b\n"
    ),
    "notes.txt": "plain text notes\nsecond line\n",
    "README.md": "# Sample project\n\nUsed by the UI audit capture.\n",
}


def _make_sample_tree(root: Path) -> Path:
    """Populate *root* with the sample files the capture needs.

    Args:
        root: Empty directory that becomes the workspace.

    Returns:
        The workspace path.
    """
    for name, body in SAMPLE_FILES.items():
        (root / name).write_text(body, encoding="utf-8")
    (root / "package").mkdir(exist_ok=True)
    (root / "package" / "__init__.py").write_text("", encoding="utf-8")
    (root / "package" / "module.py").write_text(
        '"""Nested module."""\n\n\nVALUE = 1\n', encoding="utf-8"
    )
    return root


# -----------------------------------------------------------------------------
# Capture helpers
# -----------------------------------------------------------------------------


def _pump(qapp: QApplication, ms: int = 250) -> None:
    """Process Qt events for *ms* milliseconds.

    Args:
        qapp: The live QApplication instance.
        ms: Approximate duration to keep processing events.
    """
    from PyQt6.QtTest import QTest

    QTest.qWait(max(0, ms))


def _save(widget: QWidget, path: Path) -> bool:
    """Grab *widget* and write the pixmap to *path*.

    Args:
        widget: Widget to render.
        path: Destination PNG path.

    Returns:
        True when the PNG was written, False when the grab failed.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    pixmap = widget.grab()
    if pixmap.isNull():
        return False
    return pixmap.save(str(path), "PNG")


def _region(widget: QWidget, name: str, out_dir: Path) -> None:
    """Write one named surface crop.

    Args:
        widget: Widget to render.
        name: Surface name used as the file stem.
        out_dir: Directory that receives the PNG.
    """
    if widget is None or not widget.isVisible():
        return
    _save(widget, out_dir / f"{name}.png")


def _surfaces(window: QWidget) -> list[tuple[str, QWidget | None]]:
    """Return the named surfaces that can be captured from *window*.

    Args:
        window: The DreamStudio main window.

    Returns:
        List of (surface name, widget) pairs.
    """
    hero = getattr(window, "hero_window", None)
    lower = getattr(hero, "_lower_widget", None)
    tabs = getattr(window, "tab_editors", None)

    return [
        ("title-bar", getattr(window, "title_bar", None)),
        ("options-bar", getattr(window, "options_menu", None)),
        ("left-sidebar", getattr(window, "left_sidebar", None)),
        ("right-sidebar", getattr(window, "right_sidebar", None)),
        ("status-bar", getattr(window, "status_bar", None)),
        ("editor-tabs", tabs.tabBar() if tabs is not None else None),
        ("explorer", getattr(hero, "_solution_explorer", None)),
        ("source-control", getattr(hero, "_source_control", None)),
        ("properties", getattr(hero, "_properties_explorer", None)),
        ("file-outline", getattr(hero, "_file_outline", None)),
        ("terminal", getattr(lower, "terminal_window", None)),
        ("problems", getattr(lower, "problems_window", None)),
        ("outputs", getattr(lower, "outputs_window", None)),
    ]


def _capture_context_menu(qapp: QApplication, window: QWidget, out_dir: Path) -> None:
    """Capture the explorer context menu of the active theme.

    Args:
        qapp: The live QApplication instance.
        window: The DreamStudio main window.
        out_dir: Directory that receives the PNG.
    """
    hero = getattr(window, "hero_window", None)
    explorer = getattr(hero, "_solution_explorer", None)
    tree = getattr(explorer, "tree_view", None)
    if tree is None or not tree.isVisible():
        return

    menu = QMenu(tree)
    menu.addAction("New File")
    menu.addAction("New Folder")
    menu.addSeparator()
    menu.addAction("Copy Path")
    menu.addAction("Rename")
    menu.addAction("Delete")
    menu.setObjectName("AuditContextMenu")
    menu.show()
    _pump(qapp, 120)
    _save(menu, out_dir / "context-menu.png")
    menu.close()
    menu.deleteLater()


def _capture_menubar(qapp: QApplication, window: QWidget, out_dir: Path) -> None:
    """Capture the expanded File menu of the active theme.

    Args:
        qapp: The live QApplication instance.
        window: The DreamStudio main window.
        out_dir: Directory that receives the PNG.
    """
    menubar = getattr(getattr(window, "title_bar", None), "menubar", None)
    if menubar is None or not menubar.isVisible():
        return
    actions = menubar.actions()
    if not actions:
        return

    menu = actions[0].menu()
    if menu is None:
        return
    menu.popup(menubar.mapToGlobal(QPoint(0, menubar.height())))
    _pump(qapp, 150)
    _save(menu, out_dir / "menubar-file-menu.png")
    menu.close()
    _pump(qapp, 50)


def _capture_button_states(qapp: QApplication, window: QWidget, out_dir: Path) -> None:
    """Capture hover, pressed, focus and disabled button states.

    Args:
        qapp: The live QApplication instance.
        window: The DreamStudio main window.
        out_dir: Directory that receives the PNG.
    """
    from PyQt6.QtTest import QTest

    options = getattr(window, "options_menu", None)
    if options is None:
        return

    buttons = [
        child
        for child in options.findChildren(QWidget)
        if child.metaObject().className() in ("QPushButton", "QToolButton")
    ]
    if not buttons:
        return

    button = buttons[0]
    button.setEnabled(True)
    button.setFocus()
    QTest.mouseMove(button, button.rect().center())
    _pump(qapp, 120)
    _save(button, out_dir / "state-button-hover.png")

    QTest.mousePress(button, Qt.MouseButton.LeftButton, pos=button.rect().center())
    _pump(qapp, 80)
    _save(button, out_dir / "state-button-pressed.png")
    QTest.mouseRelease(button, Qt.MouseButton.LeftButton, pos=button.rect().center())
    _pump(qapp, 80)

    button.setEnabled(False)
    _pump(qapp, 120)
    _save(button, out_dir / "state-button-disabled.png")
    button.setEnabled(True)
    _pump(qapp, 60)


def _capture_widget_states(qapp: QApplication, window: QWidget, out_dir: Path) -> None:
    """Capture input, tree and tab interaction states.

    Args:
        qapp: The live QApplication instance.
        window: The DreamStudio main window.
        out_dir: Directory that receives the PNG.
    """
    from PyQt6.QtTest import QTest

    search = getattr(getattr(window, "title_bar", None), "_ide_search", None)
    if search is not None and search.isVisible():
        search.setFocus()
        _pump(qapp, 120)
        _save(search, out_dir / "state-input-focus.png")
        search.clearFocus()
        _pump(qapp, 60)

    hero = getattr(window, "hero_window", None)
    tree = getattr(getattr(hero, "_solution_explorer", None), "tree_view", None)
    if tree is not None and tree.isVisible():
        QTest.mouseMove(tree.viewport(), QPoint(30, 20))
        _pump(qapp, 120)
        _save(tree, out_dir / "state-tree-hover.png")

    tabs = getattr(window, "tab_editors", None)
    if tabs is not None and tabs.count() > 0:
        bar = tabs.tabBar()
        QTest.mouseMove(bar, QPoint(20, bar.height() // 2))
        _pump(qapp, 120)
        _save(bar, out_dir / "state-tabs-hover.png")


# -----------------------------------------------------------------------------
# Main capture routine
# -----------------------------------------------------------------------------


def _build_window(qapp: QApplication, workspace: Path):
    """Build the DreamStudio window over *workspace*.

    Args:
        qapp: The live QApplication instance.
        workspace: Workspace directory opened by the IDE.

    Returns:
        The shown DreamStudio main window.
    """
    from config.config import ConfigurationService
    from config.registry import ServiceRegistry
    from config.resources import ResourceManager
    from editor.utils.solution.workspace_service import WorkspaceService
    from ui_build import DreamStudio

    scratch = Path(tempfile.mkdtemp(prefix="dreamstudio-ui-audit-"))
    registry = ServiceRegistry()
    config_service = ConfigurationService(str(scratch / "config_base"))
    cfg = config_service.load()
    resource_manager = ResourceManager(str(PROJECT_ROOT))

    registry.register("config", cfg)
    registry.register("config_service", config_service)
    registry.register("theme_content", resource_manager.load_theme("dark"))
    registry.register("resource_manager", resource_manager)
    registry.register("base_dir", str(PROJECT_ROOT))
    registry.register("workspace", WorkspaceService())

    window = DreamStudio(registry=registry, current_workspace=str(workspace))
    window.setEnabled(True)
    window.resize(1366, 768)

    from editor.Ironica.plugins.registration import register_all_languages

    register_all_languages()

    workspace_service = registry.get("workspace")
    try:
        workspace_service.attach_window(window)
        workspace_service.open_workspace(str(workspace))
    except Exception:
        window.currentDirectory = ""

    window.show()
    _pump(qapp, 700)
    window.ui_ready.emit()
    _pump(qapp, 700)
    return window


def _open_sample_tabs(window: QWidget) -> None:
    """Open the sample files so the tab bar is not empty.

    Args:
        window: The DreamStudio main window.
    """
    tabs = getattr(window, "tab_editors", None)
    if tabs is None:
        return
    for name in ("main.py", "helpers.py", "notes.txt"):
        path = Path(window.currentDirectory) / name
        if path.is_file():
            try:
                tabs.open_file_by_path(str(path))
            except Exception:
                continue
    _pump(QApplication.instance(), 400)


def capture(
    stage: str,
    themes: list[str],
    sizes: list[tuple[int, int]],
    out_root: Path | None = None,
    capture_states: bool = True,
) -> int:
    """Capture the audit screenshots.

    Args:
        stage: Output stage name ("before" or "after").
        themes: Theme names to capture.
        sizes: Window sizes to capture.
        out_root: Root directory that receives the stage folder.
        capture_states: Whether interaction-state crops are captured.

    Returns:
        The number of PNG files written.
    """
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setStyle("Fusion")

    root = out_root or SCREENSHOT_ROOT
    stage_dir = root / stage
    stage_dir.mkdir(parents=True, exist_ok=True)

    workspace = _make_sample_tree(Path(tempfile.mkdtemp(prefix="dreamstudio-ws-")))
    window = _build_window(app, workspace)
    _open_sample_tabs(window)

    written = 0

    for width, height in sizes:
        window.resize(width, height)
        _pump(app, 500)

        for theme in themes:
            window._set_theme_by_name(theme)
            _pump(app, 600)

            size_dir = stage_dir / f"{width}x{height}"
            size_dir.mkdir(parents=True, exist_ok=True)

            if _save(window, size_dir / f"window-{theme}.png"):
                written += 1

            for name, widget in _surfaces(window):
                before = len(list(size_dir.glob("*.png")))
                _region(widget, name, size_dir)
                written += len(list(size_dir.glob("*.png"))) - before

        # Interaction states are captured once per size in the default theme.
        window._set_theme_by_name(themes[0])
        _pump(app, 500)
        state_dir = stage_dir / f"{width}x{height}" / "states"
        state_dir.mkdir(parents=True, exist_ok=True)

        before = len(list(state_dir.glob("*.png")))
        _capture_button_states(app, window, state_dir)
        _capture_widget_states(app, window, state_dir)
        written += len(list(state_dir.glob("*.png"))) - before

        before = len(list(state_dir.glob("*.png")))
        _capture_context_menu(app, window, state_dir)
        _capture_menubar(app, window, state_dir)
        written += len(list(state_dir.glob("*.png"))) - before

    try:
        window.close()
        window.deleteLater()
        _pump(app, 120)
    except Exception:
        pass

    return written


def main() -> int:
    """Parse the command line and run the capture.

    Returns:
        The process exit code.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stage",
        default="before",
        help="Output stage folder name (default: before).",
    )
    parser.add_argument(
        "--themes",
        nargs="*",
        default=list(ALL_THEMES),
        help="Theme names to capture (default: every shipped theme).",
    )
    parser.add_argument(
        "--sizes",
        nargs="*",
        default=[f"{w}x{h}" for w, h in ALL_SIZES],
        help="Window sizes to capture (default: 1366x768 and 1920x1080).",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="Screenshot root directory (default: docs/ui/screenshots).",
    )
    parser.add_argument(
        "--no-states",
        action="store_true",
        help="Skip the interaction-state crops.",
    )
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Remove the stage folder before capturing.",
    )
    args = parser.parse_args()

    sizes = []
    for raw in args.sizes:
        width, _, height = raw.lower().partition("x")
        sizes.append((int(width), int(height)))

    out_root = Path(args.out).resolve() if args.out else SCREENSHOT_ROOT
    stage_dir = out_root / args.stage
    if args.clean and stage_dir.exists():
        shutil.rmtree(stage_dir)

    count = capture(
        stage=args.stage,
        themes=list(args.themes),
        sizes=sizes,
        out_root=out_root,
        capture_states=not args.no_states,
    )
    print(f"Captured {count} screenshots into {stage_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
