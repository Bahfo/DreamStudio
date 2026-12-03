"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Keyboard shortcut subsystem: the declarative shortcut catalogue, its dispatcher and its reference view.
"""

from editor.utils.shortcuts.registry import (
    ShortcutCategory,
    ShortcutEntry,
    ShortcutRegistry,
    ShortcutRegistryError,
    get_shortcut_registry,
)

__all__ = [
    "ShortcutCategory",
    "ShortcutEntry",
    "ShortcutRegistry",
    "ShortcutRegistryError",
    "get_shortcut_registry",
]
