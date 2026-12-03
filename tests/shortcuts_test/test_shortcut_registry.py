"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Shortcut catalogue tests: schema validation, the no-overlap guarantee, VS Code-style key choices, and
the consistency between the catalogue and every menu that displays its keys.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytestmark = [pytest.mark.unit]

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_MENUS_JSON = _PROJECT_ROOT / "editor" / "base" / "json" / "menus.json"
_EXPLORER_MENU_JSON = _PROJECT_ROOT / "editor" / "utils" / "explorer" / "menu.json"


@pytest.fixture
def registry(qapp):
    """Load the bundled shortcut catalogue.

    Args:
        qapp: Live QApplication (QKeySequence parsing needs it).

    Returns:
        The validated registry.
    """
    from editor.utils.shortcuts.registry import ShortcutRegistry

    return ShortcutRegistry.load()


def _menu_action_names() -> set[str]:
    """Return every action name declared in the title-bar menus.

    Returns:
        Action callback names from ``menus.json``.
    """
    names: set[str] = set()

    def walk(items: list) -> None:
        for entry in items:
            if not entry:
                continue
            if entry.get("submenu"):
                walk(entry["submenu"])
            elif entry.get("action"):
                names.add(entry["action"])

    for items in json.loads(_MENUS_JSON.read_text(encoding="utf-8")).values():
        walk(items)
    return names


class TestShortcutCatalogue:
    """The bundled catalogue is well formed and free of overlapping bindings."""

    def test_catalogue_loads_with_entries_in_every_category(self, registry) -> None:
        """Every declared category holds at least one shortcut."""
        assert len(registry.entries) >= 60
        for category in registry.categories:
            assert registry.entries_in_category(category.category_id), category.title

    def test_catalogue_has_no_overlapping_keys(self, registry) -> None:
        """No two shortcuts that can be live together share a key or a chord prefix."""
        assert registry.find_conflicts() == []

    def test_vscode_style_core_bindings(self, registry) -> None:
        """The core bindings follow VS Code's default keymap."""
        expected = {
            "terminal.toggle": "Ctrl+`",
            "terminal.new": "Ctrl+Shift+`",
            "workbench.showCommands": "Ctrl+Shift+P",
            "file.newFile": "Ctrl+N",
            "file.save": "Ctrl+S",
            "file.closeEditor": "Ctrl+W",
            "find.find": "Ctrl+F",
            "find.replace": "Ctrl+H",
            "find.inFiles": "Ctrl+Shift+F",
            "lines.toggleComment": "Ctrl+/",
            "lines.moveUp": "Alt+Up",
            "navigation.definition": "F12",
            "navigation.goToLine": "Ctrl+G",
            "view.toggleLeftBar": "Ctrl+B",
            "view.problems": "Ctrl+Shift+M",
            "run.debug": "F5",
            "run.toggleBreakpoint": "F9",
            "workbench.keyboardShortcuts": "Ctrl+K, Ctrl+S",
        }
        for shortcut_id, key in expected.items():
            entry = registry.get(shortcut_id)
            assert entry is not None, shortcut_id
            assert key in entry.keys, f"{shortcut_id}: {entry.keys}"

    def test_pre_existing_bindings_are_kept(self, registry) -> None:
        """The shortcuts DreamStudio already shipped keep working."""
        for shortcut_id, key in {
            "file.save": "Ctrl+S",
            "file.saveAs": "Ctrl+Shift+S",
            "file.saveAll": "Ctrl+Alt+S",
            "code.format": "Ctrl+Alt+F",
            "edit.zoomReset": "Ctrl+0",
            "navigation.definition": "F12",
            "explorer.rename": "F2",
        }.items():
            assert key in registry.get(shortcut_id).keys, shortcut_id

    def test_every_menu_reference_exists(self, registry) -> None:
        """Entries only reference title-bar actions and explorer items that exist."""
        menu_actions = _menu_action_names()
        explorer_ids = {
            item.get("id")
            for item in json.loads(_EXPLORER_MENU_JSON.read_text(encoding="utf-8"))
            if item.get("id")
        }
        for entry in registry.entries:
            for name in entry.menu_actions:
                assert name in menu_actions, f"{entry.shortcut_id}: unknown menu action {name}"
            for item_id in entry.explorer_menu:
                assert item_id in explorer_ids, f"{entry.shortcut_id}: unknown explorer id {item_id}"

    def test_explorer_menu_declares_no_private_keys(self) -> None:
        """The explorer menu takes its keys from the catalogue, never from its own JSON."""
        for item in json.loads(_EXPLORER_MENU_JSON.read_text(encoding="utf-8")):
            assert "shortcut" not in item, item.get("id")

    def test_help_menu_has_view_shortcuts(self) -> None:
        """Help > View Shortcuts is declared and bound to the reference tab."""
        help_items = json.loads(_MENUS_JSON.read_text(encoding="utf-8"))["Help"]
        assert {"text": "View Shortcuts", "icon": None, "action": "show_shortcuts"} in help_items

    def test_dispatched_editor_commands_exist(self, registry) -> None:
        """Every editor-target command named in the catalogue is implemented."""
        from editor.utils.shortcuts.editor_commands import EDITOR_COMMANDS
        from editor.utils.shortcuts.registry import TARGET_EDITOR

        for entry in registry.entries:
            if entry.target == TARGET_EDITOR:
                assert entry.action in EDITOR_COMMANDS, entry.shortcut_id

    def test_main_window_implements_every_window_command(self, registry) -> None:
        """Every window-target command named in the catalogue exists on the main window class."""
        from editor.utils.shortcuts.registry import TARGET_WINDOW
        from ui_build import DreamStudio

        for entry in registry.entries:
            if entry.target == TARGET_WINDOW:
                assert callable(getattr(DreamStudio, entry.action, None)), entry.shortcut_id


class TestConflictDetection:
    """The validator rejects ambiguous catalogues."""

    @staticmethod
    def _catalogue(*shortcuts: dict) -> dict:
        return {"categories": [{"id": "c", "title": "C"}], "shortcuts": list(shortcuts)}

    @staticmethod
    def _entry(shortcut_id: str, keys: list[str], scope: str = "global", **extra) -> dict:
        entry = {
            "id": shortcut_id,
            "category": "c",
            "command": shortcut_id,
            "keys": keys,
            "scope": scope,
            "binding": "builtin",
        }
        entry.update(extra)
        return entry

    def test_same_key_in_global_and_editor_conflicts(self, qapp) -> None:
        """A global key cannot be reused by a focused view."""
        from editor.utils.shortcuts.registry import ShortcutRegistry

        registry = ShortcutRegistry.from_dict(
            self._catalogue(self._entry("a", ["Ctrl+J"]), self._entry("b", ["Ctrl+J"], "editor"))
        )
        assert len(registry.find_conflicts()) == 1

    def test_chord_prefix_conflicts(self, qapp) -> None:
        """A single key that is the first chord of another binding is ambiguous."""
        from editor.utils.shortcuts.registry import ShortcutRegistry

        registry = ShortcutRegistry.from_dict(
            self._catalogue(self._entry("a", ["Ctrl+K"]), self._entry("b", ["Ctrl+K, Ctrl+S"]))
        )
        assert len(registry.find_conflicts()) == 1

    def test_separate_views_may_share_keys(self, qapp) -> None:
        """Editor and explorer keys never collide because only one view has focus."""
        from editor.utils.shortcuts.registry import ShortcutRegistry

        registry = ShortcutRegistry.from_dict(
            self._catalogue(
                self._entry("a", ["Ctrl+C"], "editor"), self._entry("b", ["Ctrl+C"], "explorer")
            )
        )
        assert registry.find_conflicts() == []

    def test_mutually_exclusive_debug_states_may_share_keys(self, qapp) -> None:
        """F5 can start or continue debugging because the two states never hold together."""
        from editor.utils.shortcuts.registry import ShortcutRegistry

        registry = ShortcutRegistry.from_dict(
            self._catalogue(
                self._entry("a", ["F5"], requires=["not_debug_running"]),
                self._entry("b", ["F5"], requires=["debug_paused"]),
            )
        )
        assert registry.find_conflicts() == []

    @pytest.mark.parametrize(
        "bad",
        [
            {"keys": []},
            {"scope": "nowhere"},
            {"binding": "dispatch"},
            {"requires": ["sunny_day"]},
            {"category": "missing"},
        ],
    )
    def test_malformed_entries_are_rejected(self, qapp, bad: dict) -> None:
        """Malformed entries raise instead of being silently installed."""
        from editor.utils.shortcuts.registry import ShortcutRegistry, ShortcutRegistryError

        entry = self._entry("a", ["Ctrl+J"])
        entry.update(bad)
        with pytest.raises(ShortcutRegistryError):
            ShortcutRegistry.from_dict(self._catalogue(entry))
