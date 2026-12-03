"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

"""

from __future__ import annotations

import os

COMPOSER_EXTENSIONS: frozenset[str] = frozenset({".kv"})
COMPOSER_TAB_PREFIX = "UI Preview of "


def is_composer_file(file_path: str | None) -> bool:
    if not file_path:
        return False
    return os.path.splitext(str(file_path))[1].lower() in COMPOSER_EXTENSIONS


def composer_tab_title(file_name: str) -> str:
    return f"{COMPOSER_TAB_PREFIX}{file_name}"


__all__ = [
    "COMPOSER_EXTENSIONS",
    "COMPOSER_TAB_PREFIX",
    "composer_tab_title",
    "is_composer_file",
]
