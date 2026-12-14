"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Theme-derived colours and icons shared by the notification toasts and the notifications panel, so
both follow the active IDE theme instead of carrying fixed colours.
"""

from __future__ import annotations

from editor import *

from editor.utils.notifications.notification_manager import NotificationType
from editor.utils.resource_path import resource_path

logger = logging.getLogger(__name__)

SEVERITY_PALETTE_KEYS = {
    NotificationType.ERROR: "ERROR",
    NotificationType.WARNING: "WARNING",
    NotificationType.INFO: "INFO",
}

SUCCESS_DARK = "#5FB36A"
SUCCESS_LIGHT = "#3E8F4A"

SEVERITY_ICONS = {
    NotificationType.ERROR: "problem.png",
    NotificationType.WARNING: "warning.png",
    NotificationType.INFO: "info.png",
    NotificationType.SUCCESS: "check.png",
}

_ICON_CACHE: dict[str, QIcon] = {}


def mix(base: QColor, target: QColor, ratio: float) -> QColor:
    """
    Blend *ratio* of *target* into *base*.

    Args:
        base: Starting colour.
        target: Colour blended in.
        ratio: Share of *target*, clamped to ``0..1``.

    Returns:
        The opaque blended colour.
    """
    ratio = max(0.0, min(1.0, ratio))
    return QColor(
        round(base.red() + (target.red() - base.red()) * ratio),
        round(base.green() + (target.green() - base.green()) * ratio),
        round(base.blue() + (target.blue() - base.blue()) * ratio),
    )


def is_dark(surface: QColor) -> bool:
    """Return ``True`` when *surface* is a dark background."""
    return QColor(surface).lightness() < 128


def severity_color(notification_type: NotificationType, surface: QColor) -> QColor:
    """
    Return the active theme's colour for a notification severity.

    Errors, warnings and infos reuse the theme's diagnostic palette; successes use a green
    tuned for the surface brightness.

    Args:
        notification_type: Severity of the notification.
        surface: Background the colour is shown on.

    Returns:
        The severity colour.
    """
    key = SEVERITY_PALETTE_KEYS.get(notification_type)
    if key is None:
        return QColor(SUCCESS_DARK if is_dark(surface) else SUCCESS_LIGHT)
    try:
        from editor.Ironica.retheme import diagnostic_palette

        color = QColor(diagnostic_palette().get(key, ""))
    except Exception:
        color = QColor()
    if not color.isValid():
        from editor.Ironica.retheme import DEFAULT_DIAGNOSTIC_PALETTE

        color = QColor(DEFAULT_DIAGNOSTIC_PALETTE[key])
    return color


def severity_icon(notification_type: NotificationType) -> QIcon:
    """
    Return the icon of a notification severity (cached).

    Args:
        notification_type: Severity of the notification.

    Returns:
        The icon, or a null icon when the asset is missing.
    """
    asset = SEVERITY_ICONS.get(notification_type, "info.png")
    icon = _ICON_CACHE.get(asset)
    if icon is None:
        path = resource_path(f"assets/menus/{asset}")
        icon = QIcon(path) if os.path.isfile(path) else QIcon()
        _ICON_CACHE[asset] = icon
    return icon


def balloon_colors(surface: QColor, notification_type: NotificationType) -> dict[str, str]:
    """
    Derive a notification card's colours from the surface it floats over.

    The card is a slight lift of the surface with a stronger border; errors get a soft tint of
    the theme's error colour so they stand out without shouting.

    Args:
        surface: Background colour of the window or panel.
        notification_type: Severity of the notification.

    Returns:
        Hex colours keyed ``fill``, ``border``, ``title``, ``text``, ``muted``, ``hover``
        and ``accent``.
    """
    surface = QColor(surface)
    dark = is_dark(surface)
    lift = QColor("#ffffff") if dark else QColor("#000000")
    accent = severity_color(notification_type, surface)
    fill = mix(surface, lift, 0.07) if dark else mix(surface, QColor("#ffffff"), 0.6)
    border = mix(surface, lift, 0.22 if dark else 0.20)
    if notification_type == NotificationType.ERROR:
        fill = mix(fill, accent, 0.14 if dark else 0.08)
        border = mix(border, accent, 0.45)
    title = mix(lift, surface, 0.12 if dark else 0.10)
    text = mix(lift, surface, 0.25 if dark else 0.22)
    muted = mix(lift, surface, 0.48)
    hover = QColor(lift)
    hover.setAlpha(36 if dark else 22)
    return {
        "fill": fill.name(),
        "border": border.name(),
        "title": title.name(),
        "text": text.name(),
        "muted": muted.name(),
        "hover": f"rgba({hover.red()}, {hover.green()}, {hover.blue()}, {hover.alpha()})",
        "accent": accent.name(),
    }
