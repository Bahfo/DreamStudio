"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Loads and validates the declarative keyboard-shortcut catalogue (`editor/base/json/shortcuts.json`).
The catalogue is the single source of truth for every key binding the IDE shows or dispatches.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from typing import Iterable, Optional

from PyQt6.QtGui import QKeySequence

from editor.utils.resource_path import resource_path

logger = logging.getLogger(__name__)

SHORTCUTS_JSON = "editor/base/json/shortcuts.json"

SCOPE_GLOBAL = "global"
SCOPE_EDITOR = "editor"
SCOPE_TERMINAL = "terminal"
SCOPE_EXPLORER = "explorer"
SCOPES = (SCOPE_GLOBAL, SCOPE_EDITOR, SCOPE_TERMINAL, SCOPE_EXPLORER)

BINDING_DISPATCH = "dispatch"
BINDING_BUILTIN = "builtin"
BINDINGS = (BINDING_DISPATCH, BINDING_BUILTIN)

TARGET_WINDOW = "window"
TARGET_EDITOR = "editor"
TARGET_EXPLORER = "explorer"
TARGETS = (TARGET_WINDOW, TARGET_EDITOR, TARGET_EXPLORER)

REQUIREMENT_FLAGS = frozenset(
    {
        "editor",
        "editable",
        "selection",
        "provider",
        "folds",
        "workspace",
        "repo",
        "runnable",
        "debug_running",
        "debug_paused",
        "not_debug_running",
        "not_debug_paused",
    }
)

# NOTE: A paused session is always a running one, so "debug_paused" excludes "not_debug_running".
_EXCLUSIVE_REQUIREMENTS = frozenset(
    {
        frozenset({"debug_paused", "not_debug_paused"}),
        frozenset({"debug_running", "not_debug_running"}),
        frozenset({"debug_paused", "not_debug_running"}),
    }
)

SCOPE_LABELS = {
    SCOPE_GLOBAL: "Anywhere",
    SCOPE_EDITOR: "Code editor",
    SCOPE_TERMINAL: "Integrated terminal",
    SCOPE_EXPLORER: "Solution Explorer",
}

REQUIREMENT_LABELS = {
    "editor": "Editor open",
    "editable": "Editable file",
    "selection": "Text selected",
    "provider": "Language service active",
    "folds": "File has folds",
    "workspace": "Workspace open",
    "repo": "Git repository",
    "runnable": "Saved Python file",
    "debug_running": "Debugging",
    "debug_paused": "Paused at breakpoint",
    "not_debug_running": "Not debugging",
    "not_debug_paused": "Not paused at breakpoint",
}


class ShortcutRegistryError(ValueError):
    """Raised when the shortcut catalogue is malformed or contains overlapping key bindings."""


@dataclass(frozen=True)
class ShortcutCategory:
    """A titled group of shortcuts shown together in menus and the reference view.

    Attributes:
        category_id: Stable identifier referenced by each shortcut entry.
        title: Human-readable heading.
    """

    category_id: str
    title: str


@dataclass(frozen=True)
class ShortcutEntry:
    """One command and the key sequences that trigger it.

    Attributes:
        shortcut_id: Stable dotted identifier, e.g. ``file.save``.
        category: Identifier of the owning :class:`ShortcutCategory`.
        command: Human-readable command name.
        keys: Portable key-sequence strings (``Ctrl+K, Ctrl+S`` for chords).
        scope: Where the keys are live: ``global``, ``editor``, ``terminal`` or ``explorer``.
        binding: ``dispatch`` when the shortcut subsystem installs the keys, ``builtin`` when the
            owning widget already handles them natively.
        target: Object that owns ``action`` for dispatched entries.
        action: Method or command name invoked on ``target``.
        requires: State flags that must all hold for the command to run.
        terminal: ``True`` when a global shortcut still reaches the IDE while the terminal has focus.
        menu_actions: Title-bar menu actions that display these keys.
        context_menu: Editor right-click menu keys that display these keys.
        explorer_menu: Solution Explorer context-menu ids that display these keys.
    """

    shortcut_id: str
    category: str
    command: str
    keys: tuple[str, ...]
    scope: str
    binding: str
    target: str = ""
    action: str = ""
    requires: tuple[str, ...] = ()
    terminal: bool = False
    menu_actions: tuple[str, ...] = ()
    context_menu: tuple[str, ...] = ()
    explorer_menu: tuple[str, ...] = field(default_factory=tuple)

    def sequences(self) -> list[QKeySequence]:
        """Return the parsed key sequences in declaration order.

        Returns:
            One ``QKeySequence`` per declared key string.
        """
        return [QKeySequence(text) for text in self.keys]

    def display_keys(self) -> list[str]:
        """Return the key sequences rendered for the host platform.

        Returns:
            Native-text renderings such as ``Ctrl+Shift+P``.
        """
        return [
            sequence.toString(QKeySequence.SequenceFormat.NativeText)
            for sequence in self.sequences()
        ]

    def where_text(self) -> str:
        """Describe where the keys are live.

        Returns:
            The scope label, e.g. ``Anywhere, incl. terminal`` or ``Code editor``.
        """
        label = SCOPE_LABELS.get(self.scope, self.scope)
        if self.scope == SCOPE_GLOBAL and self.terminal:
            return f"{label}, incl. terminal"
        return label

    def when_text(self) -> str:
        """Describe the state the command needs.

        Returns:
            Comma-separated requirement labels, or ``Always``.
        """
        if not self.requires:
            return "Always"
        return ", ".join(REQUIREMENT_LABELS.get(flag, flag) for flag in self.requires)

    def condition_text(self) -> str:
        """Describe where and when the shortcut is active in one sentence.

        Returns:
            A short sentence combining :meth:`where_text` and :meth:`when_text`.
        """
        if not self.requires:
            return self.where_text()
        return f"{self.where_text()}; {self.when_text().lower()}"


def _key_chords(text: str) -> tuple[int, ...]:
    """Return the combined key codes of every chord in a portable key-sequence string.

    Args:
        text: Portable key-sequence text.

    Returns:
        A tuple with one integer per chord.
    """
    sequence = QKeySequence(text)
    return tuple(sequence[index].toCombined() for index in range(sequence.count()))


def _scopes_overlap(first: str, second: str) -> bool:
    """Return ``True`` when keys in the two scopes can be live at the same time.

    Args:
        first: Scope of the first entry.
        second: Scope of the second entry.

    Returns:
        Whether a key shared by the two scopes would be ambiguous.
    """
    return first == second or SCOPE_GLOBAL in (first, second)


def _requirements_exclusive(first: Iterable[str], second: Iterable[str]) -> bool:
    """Return ``True`` when the two requirement sets can never hold together.

    Args:
        first: Requirements of the first entry.
        second: Requirements of the second entry.

    Returns:
        Whether the entries are mutually exclusive.
    """
    for left in first:
        for right in second:
            if frozenset({left, right}) in _EXCLUSIVE_REQUIREMENTS:
                return True
    return False


def _tuple_field(raw: dict, name: str) -> tuple[str, ...]:
    """Read an optional list-of-strings field as a tuple.

    Args:
        raw: Raw JSON object of one entry.
        name: Field name.

    Returns:
        The field value as a tuple of strings.

    Raises:
        ShortcutRegistryError: When the field is not a list of strings.
    """
    value = raw.get(name, [])
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ShortcutRegistryError(f"'{raw.get('id', '?')}': '{name}' must be a list of strings")
    return tuple(value)


class ShortcutRegistry:
    """The validated shortcut catalogue with lookups for menus, widgets and the reference view.

    Attributes:
        categories: Categories in display order.
        entries: Every shortcut entry in declaration order.
    """

    def __init__(self, categories: list[ShortcutCategory], entries: list[ShortcutEntry]) -> None:
        """Build the lookup tables.

        Args:
            categories: Categories in display order.
            entries: Validated shortcut entries.
        """
        self.categories = list(categories)
        self.entries = list(entries)
        self._by_id = {entry.shortcut_id: entry for entry in self.entries}
        self._by_menu_action: dict[str, ShortcutEntry] = {}
        self._by_context_menu: dict[str, ShortcutEntry] = {}
        self._by_explorer_menu: dict[str, ShortcutEntry] = {}
        for entry in self.entries:
            for name in entry.menu_actions:
                self._by_menu_action.setdefault(name, entry)
            for name in entry.context_menu:
                self._by_context_menu.setdefault(name, entry)
            for name in entry.explorer_menu:
                self._by_explorer_menu.setdefault(name, entry)

    @classmethod
    def from_dict(cls, data: dict) -> "ShortcutRegistry":
        """Parse and validate a catalogue object.

        Args:
            data: The decoded JSON catalogue.

        Returns:
            The validated registry.

        Raises:
            ShortcutRegistryError: When the catalogue is malformed.
        """
        if not isinstance(data, dict):
            raise ShortcutRegistryError("the shortcut catalogue must be a JSON object")

        categories = []
        for raw in data.get("categories", []):
            if not isinstance(raw, dict) or not raw.get("id") or not raw.get("title"):
                raise ShortcutRegistryError(f"invalid category: {raw!r}")
            categories.append(ShortcutCategory(str(raw["id"]), str(raw["title"])))
        category_ids = {category.category_id for category in categories}

        entries: list[ShortcutEntry] = []
        seen_ids: set[str] = set()
        for raw in data.get("shortcuts", []):
            entry = cls._parse_entry(raw, category_ids)
            if entry.shortcut_id in seen_ids:
                raise ShortcutRegistryError(f"duplicate shortcut id '{entry.shortcut_id}'")
            seen_ids.add(entry.shortcut_id)
            entries.append(entry)
        return cls(categories, entries)

    @staticmethod
    def _parse_entry(raw: dict, category_ids: set[str]) -> ShortcutEntry:
        """Validate and convert one raw entry.

        Args:
            raw: Raw JSON object.
            category_ids: Known category identifiers.

        Returns:
            The parsed entry.

        Raises:
            ShortcutRegistryError: When a field is missing or invalid.
        """
        if not isinstance(raw, dict):
            raise ShortcutRegistryError(f"invalid shortcut entry: {raw!r}")
        shortcut_id = str(raw.get("id", ""))
        if not shortcut_id or not raw.get("command"):
            raise ShortcutRegistryError(f"shortcut entry needs 'id' and 'command': {raw!r}")
        if raw.get("category") not in category_ids:
            raise ShortcutRegistryError(f"'{shortcut_id}': unknown category {raw.get('category')!r}")

        keys = _tuple_field(raw, "keys")
        if not keys:
            raise ShortcutRegistryError(f"'{shortcut_id}': at least one key is required")
        for text in keys:
            sequence = QKeySequence(text)
            if sequence.isEmpty() or sequence.toString() == "":
                raise ShortcutRegistryError(f"'{shortcut_id}': unparsable key sequence {text!r}")

        scope = raw.get("scope")
        binding = raw.get("binding")
        if scope not in SCOPES:
            raise ShortcutRegistryError(f"'{shortcut_id}': unknown scope {scope!r}")
        if binding not in BINDINGS:
            raise ShortcutRegistryError(f"'{shortcut_id}': unknown binding {binding!r}")

        target = str(raw.get("target", ""))
        action = str(raw.get("action", ""))
        if binding == BINDING_DISPATCH:
            if target not in TARGETS or not action:
                raise ShortcutRegistryError(
                    f"'{shortcut_id}': dispatched shortcuts need a valid 'target' and 'action'"
                )
            if scope == SCOPE_TERMINAL:
                raise ShortcutRegistryError(f"'{shortcut_id}': terminal shortcuts must be builtin")
            allowed_scopes = {
                TARGET_WINDOW: (SCOPE_GLOBAL, SCOPE_EDITOR),
                TARGET_EDITOR: (SCOPE_EDITOR,),
                TARGET_EXPLORER: (SCOPE_EXPLORER,),
            }[target]
            if scope not in allowed_scopes:
                raise ShortcutRegistryError(f"'{shortcut_id}': target does not match the scope")

        requires = _tuple_field(raw, "requires")
        unknown = set(requires) - REQUIREMENT_FLAGS
        if unknown:
            raise ShortcutRegistryError(f"'{shortcut_id}': unknown requirements {sorted(unknown)}")

        return ShortcutEntry(
            shortcut_id=shortcut_id,
            category=str(raw["category"]),
            command=str(raw["command"]),
            keys=keys,
            scope=scope,
            binding=binding,
            target=target,
            action=action,
            requires=requires,
            terminal=bool(raw.get("terminal", False)),
            menu_actions=_tuple_field(raw, "menu_actions"),
            context_menu=_tuple_field(raw, "context_menu"),
            explorer_menu=_tuple_field(raw, "explorer_menu"),
        )

    @classmethod
    def load(cls, path: Optional[str] = None) -> "ShortcutRegistry":
        """Load the catalogue from disk.

        Args:
            path: Catalogue path; defaults to the bundled ``shortcuts.json``.

        Returns:
            The validated registry.

        Raises:
            ShortcutRegistryError: When the file is missing, unreadable or malformed.
        """
        target = path or resource_path(SHORTCUTS_JSON)
        try:
            with open(target, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, json.JSONDecodeError) as exc:
            raise ShortcutRegistryError(f"cannot read {os.path.basename(target)}: {exc}") from exc
        return cls.from_dict(data)

    def get(self, shortcut_id: str) -> Optional[ShortcutEntry]:
        """Return the entry with *shortcut_id*, or ``None``.

        Args:
            shortcut_id: Dotted shortcut identifier.

        Returns:
            The entry, if declared.
        """
        return self._by_id.get(shortcut_id)

    def for_menu_action(self, action_name: str) -> Optional[ShortcutEntry]:
        """Return the entry whose keys a title-bar menu action displays.

        Args:
            action_name: Callback name from ``menus.json``.

        Returns:
            The matching entry, or ``None``.
        """
        return self._by_menu_action.get(action_name)

    def for_context_menu(self, key: str) -> Optional[ShortcutEntry]:
        """Return the entry whose keys an editor right-click item displays.

        Args:
            key: Item key used by ``RightClickMenu``.

        Returns:
            The matching entry, or ``None``.
        """
        return self._by_context_menu.get(key)

    def for_explorer_menu(self, item_id: str) -> Optional[ShortcutEntry]:
        """Return the entry whose keys a Solution Explorer context item displays.

        Args:
            item_id: Item id from the explorer ``menu.json``.

        Returns:
            The matching entry, or ``None``.
        """
        return self._by_explorer_menu.get(item_id)

    def entries_for(self, scope: str, binding: Optional[str] = None) -> list[ShortcutEntry]:
        """Return the entries of one scope, optionally narrowed to one binding kind.

        Args:
            scope: Scope name.
            binding: Optional binding kind filter.

        Returns:
            Matching entries in declaration order.
        """
        return [
            entry
            for entry in self.entries
            if entry.scope == scope and (binding is None or entry.binding == binding)
        ]

    def entries_in_category(self, category_id: str) -> list[ShortcutEntry]:
        """Return the entries of one category in declaration order.

        Args:
            category_id: Category identifier.

        Returns:
            Matching entries.
        """
        return [entry for entry in self.entries if entry.category == category_id]

    def terminal_passthrough_keys(self) -> frozenset[int]:
        """Return the first-chord key codes of global shortcuts that must bypass the terminal.

        Returns:
            Combined key codes the integrated terminal leaves to the IDE.
        """
        codes: set[int] = set()
        for entry in self.entries:
            if entry.scope != SCOPE_GLOBAL or not entry.terminal:
                continue
            for text in entry.keys:
                chords = _key_chords(text)
                if chords:
                    codes.add(chords[0])
        return frozenset(codes)

    def editor_claimed_keys(self) -> frozenset[int]:
        """Return the key codes the code editor must not consume itself.

        These are the keys of dispatched editor shortcuts and the first chord of every global
        shortcut; QScintilla's own bindings for them would otherwise shadow the IDE command.

        Returns:
            Combined key codes.
        """
        codes: set[int] = set()
        for entry in self.entries:
            if entry.binding != BINDING_DISPATCH:
                continue
            if entry.scope not in (SCOPE_EDITOR, SCOPE_GLOBAL):
                continue
            for text in entry.keys:
                chords = _key_chords(text)
                if chords:
                    codes.add(chords[0])
        return frozenset(codes)

    def find_conflicts(self) -> list[str]:
        """Return a description of every pair of entries whose keys overlap.

        Two entries overlap when their scopes can be live together, their requirements are not
        mutually exclusive, and one key sequence equals or is a chord prefix of the other.

        Returns:
            Human-readable conflict descriptions; empty when the catalogue is consistent.
        """
        conflicts: list[str] = []
        keyed = [
            (entry, text, _key_chords(text)) for entry in self.entries for text in entry.keys
        ]
        for index, (first, first_text, first_chords) in enumerate(keyed):
            for second, second_text, second_chords in keyed[index + 1 :]:
                if first is second:
                    if first_chords == second_chords:
                        conflicts.append(f"'{first.shortcut_id}' declares {first_text} twice")
                    continue
                if not _scopes_overlap(first.scope, second.scope):
                    continue
                if _requirements_exclusive(first.requires, second.requires):
                    continue
                shorter = min(len(first_chords), len(second_chords))
                if first_chords[:shorter] != second_chords[:shorter]:
                    continue
                conflicts.append(
                    f"'{first.shortcut_id}' ({first_text}) overlaps "
                    f"'{second.shortcut_id}' ({second_text})"
                )
        return conflicts


_REGISTRY: Optional[ShortcutRegistry] = None


def get_shortcut_registry() -> ShortcutRegistry:
    """Return the process-wide shortcut registry, loading it on first use.

    A broken catalogue is logged and replaced by an empty registry so the IDE still starts.

    Returns:
        The shared registry.
    """
    global _REGISTRY
    if _REGISTRY is None:
        try:
            _REGISTRY = ShortcutRegistry.load()
        except ShortcutRegistryError as exc:
            logger.error("Keyboard shortcuts unavailable: %s", exc)
            _REGISTRY = ShortcutRegistry([], [])
            return _REGISTRY
        for conflict in _REGISTRY.find_conflicts():
            logger.error("Keyboard shortcut conflict: %s", conflict)
    return _REGISTRY
