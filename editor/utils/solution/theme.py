"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.
Shared theming and screen-centering helpers for the solution-management
widgets (start window, create dialog, scaffold dialog, confirm boxes).
"""

import logging
import re

from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QApplication, QWidget

from editor.utils.resource_path import resource_path

logger = logging.getLogger(__name__)

_STARTUP_QSS_FILES = {
    "dark": "editor/qss/startup_dark.qss",
    "light": "editor/qss/startup_light.qss",
}

_DIALOG_QSS_FILE = "editor/qss/create_dialog.qss"

_HIGHLIGHT_COLORS = {
    "dark": "#214283",
    "light": "#2675BF",
}

_CANVAS_PATTERN = re.compile(
    r"QMainWindow\s*,\s*QWidget\s*\{[^}]*?background-color\s*:\s*(#[0-9A-Fa-f]{3,8})",
    re.DOTALL,
)


def normalize_theme_mode(mode: str = "dark") -> str:
    """Normalize a theme mode to ``"dark"`` or ``"light"``."""
    return "light" if str(mode).strip().lower() == "light" else "dark"


def theme_mode_from_qss(content: str) -> str:
    """Classify an IDE theme stylesheet as dark or light.

    Uses the same rule as the main window (``EditorAPI._apply_theme_content``): the lightness of
    the ``QMainWindow, QWidget`` canvas colour.

    Args:
        content: IDE theme QSS text.

    Returns:
        ``"dark"`` or ``"light"``, or ``""`` when the canvas colour cannot be found.
    """
    match = _CANVAS_PATTERN.search(content or "")
    if match is None:
        return ""
    color = QColor(match.group(1))
    if not color.isValid():
        return ""
    return "dark" if color.lightness() < 128 else "light"


def _registry_get(registry, name: str):
    """Return the *name* service from *registry*, or ``None`` when unavailable."""
    if registry is None:
        return None
    try:
        if hasattr(registry, "has") and not registry.has(name):
            return None
        return registry.get(name)
    except Exception:
        return None


def _configured_theme_name(registry) -> str:
    """Return the IDE theme name stored in the configuration, or ``""``."""
    config = _registry_get(registry, "config")
    if not isinstance(config, dict):
        service = _registry_get(registry, "config_service")
        config = getattr(service, "data", None)
    if not isinstance(config, dict):
        return ""
    editor_cfg = config.get("editor", {})
    if not isinstance(editor_cfg, dict):
        return ""
    return str(editor_cfg.get("theme", "") or "")


def resolve_ide_theme_mode(registry=None) -> str:
    """Return the dark/light mode of the theme the IDE is booting with.

    Args:
        registry: Bootstrap ``ServiceRegistry`` holding ``theme_content`` and ``config``.

    Returns:
        ``"dark"`` or ``"light"``; ``"dark"`` when nothing is known.
    """
    content = _registry_get(registry, "theme_content")
    if isinstance(content, str):
        mode = theme_mode_from_qss(content)
        if mode:
            return mode
    name = _configured_theme_name(registry).lower()
    return "light" if "light" in name else "dark"


def persist_ide_theme_mode(registry, mode: str) -> bool:
    """Make the IDE boot with the *mode* theme chosen on the start window.

    Writes ``editor.theme`` to the configuration and refreshes ``theme_content`` in the registry,
    so the main window that opens after the start window uses the same theme. A configured theme
    that already has the requested mode (e.g. ``solarized_light`` for light) is kept.

    Args:
        registry: Bootstrap ``ServiceRegistry``; nothing is persisted when ``None``.
        mode: ``"dark"`` or ``"light"``.

    Returns:
        True when the IDE theme now matches *mode*.
    """
    mode = normalize_theme_mode(mode)
    if registry is None:
        return False
    if resolve_ide_theme_mode(registry) == mode:
        return True

    resources = _registry_get(registry, "resource_manager")
    content = ""
    if resources is not None and hasattr(resources, "load_theme"):
        try:
            content = resources.load_theme(mode) or ""
        except Exception as exc:
            logger.warning("Could not load the %s IDE theme: %s", mode, exc)
            content = ""
    if not content:
        content = _read_qss(f"editor/qss/{mode}.qss")
    if not content:
        return False

    service = _registry_get(registry, "config_service")
    if service is not None and hasattr(service, "set"):
        try:
            editor_cfg = dict(service.get("editor", {}) or {})
            editor_cfg["theme"] = mode
            service.set("editor", editor_cfg)
        except Exception as exc:
            logger.warning("Could not persist the IDE theme: %s", exc)

    config = _registry_get(registry, "config")
    if isinstance(config, dict):
        editor_cfg = config.get("editor")
        if not isinstance(editor_cfg, dict):
            editor_cfg = {}
            config["editor"] = editor_cfg
        editor_cfg["theme"] = mode

    try:
        registry.register("theme_content", content)
    except Exception as exc:
        logger.warning("Could not refresh the IDE theme content: %s", exc)
        return False
    return True


def _read_qss(relative_path: str) -> str:
    """Read a QSS resource file, returning ``""`` when unavailable."""
    try:
        with open(resource_path(relative_path), encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return ""


def configured_font_family(registry=None) -> str:
    """Return the IDE font family from the configuration, or ``""``.

    Args:
        registry: Bootstrap ``ServiceRegistry`` holding ``config``.

    Returns:
        The configured ``editor.font_family`` value.
    """
    config = _registry_get(registry, "config")
    if not isinstance(config, dict):
        return ""
    editor_cfg = config.get("editor", {})
    if not isinstance(editor_cfg, dict):
        return ""
    return str(editor_cfg.get("font_family", "") or "")


def with_font_family(qss: str, family: str) -> str:
    """Inject *family* into the start-window QSS global ``QWidget`` rule.

    Uses the same fallback chain as the main window's font injection.

    Args:
        qss: Start-window stylesheet text.
        family: Font family name; *qss* is returned unchanged when empty.

    Returns:
        The stylesheet with the font family applied.
    """
    if not qss or not family:
        return qss
    from assets.fonts.font_strapper import Fonts

    family = Fonts.match_installed_family(family) or family
    value = f'"{family}", "Segoe UI", "Inter", Arial, sans-serif'
    return re.sub(
        r"(^QWidget\s*\{)\s*\n",
        lambda match: f"{match.group(1)}\n    font-family: {value};\n",
        qss,
        count=1,
        flags=re.MULTILINE,
    )


def load_startup_qss(mode: str = "dark", font_family: str = "") -> str:
    """Load the standalone start-window QSS for *mode*.

    Args:
        mode: ``"dark"`` or ``"light"``.
        font_family: Optional IDE font family to apply to every widget.

    Returns:
        The stylesheet text, falling back to the dark variant when *mode* is missing.
    """
    content = _read_qss(_STARTUP_QSS_FILES[normalize_theme_mode(mode)])
    if not content:
        content = _read_qss(_STARTUP_QSS_FILES["dark"])
    return with_font_family(content, font_family)


def load_dialog_qss() -> str:
    """Load the create-dialog fallback QSS."""
    return _read_qss(_DIALOG_QSS_FILE)


def startup_highlight(mode: str = "dark") -> str:
    """Return the search-match highlight color for *mode*."""
    return _HIGHLIGHT_COLORS[normalize_theme_mode(mode)]


def apply_theme(widget: QWidget, registry=None) -> bool:
    """Apply the boot theme's QSS to *widget* when one is available."""
    theme_content = None
    try:
        if registry is not None:
            theme_content = registry.get("theme_content")
    except Exception:
        theme_content = None
    if theme_content:
        widget.setStyleSheet(theme_content)
        return True
    return False


def inherit_theme(widget: QWidget) -> bool:
    """Copy the nearest ancestor's theme QSS onto *widget*."""
    qss = ""
    try:
        parent = (
            widget.parentWidget()
            if hasattr(widget, "parentWidget")
            else widget.parent()
        )
        while parent is not None and not qss:
            qss = parent.styleSheet() or ""
            parent = (
                parent.parentWidget()
                if hasattr(parent, "parentWidget")
                else parent.parent()
            )
    except Exception:
        qss = ""
    if qss:
        widget.setStyleSheet(qss)
        return True
    return False


def center_on_screen(widget: QWidget) -> None:
    """Move *widget* to the center of its current screen geometry."""
    try:
        screen = widget.screen() or QApplication.primaryScreen()
        if screen is None:
            return
        geometry = screen.availableGeometry()
        frame = widget.frameGeometry()
        widget.move(
            geometry.center().x() - frame.width() // 2,
            geometry.center().y() - frame.height() // 2,
        )
    except Exception:
        try:
            screen = QApplication.primaryScreen()
            if screen is None:
                return
            geometry = screen.availableGeometry()
            widget.move(
                geometry.center().x() - widget.width() // 2,
                geometry.center().y() - widget.height() // 2,
            )
        except Exception:
            pass


def center_on_screen_show(widget: QWidget, event) -> None:
    """Center a dialog from ``showEvent`` then pass the event through."""
    center_on_screen(widget)
    super(widget.__class__, widget).showEvent(event)
