"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Installs the keyboard shortcuts declared in the shortcut catalogue
on the main window, on every code editor and on the Solution Explorer
tree, and dispatches them to the owning commands.
"""

from __future__ import annotations

from editor import *
from editor.utils.shortcuts.editor_commands import EDITOR_COMMANDS
from editor.utils.shortcuts.registry import (
    BINDING_DISPATCH,
    SCOPE_EDITOR,
    SCOPE_EXPLORER,
    SCOPE_GLOBAL,
    TARGET_EDITOR,
    ShortcutEntry,
    ShortcutRegistry,
    get_shortcut_registry,
)

logger = logging.getLogger(__name__)

_NEGATED_FLAGS = {
    "not_debug_running": "debug_running",
    "not_debug_paused": "debug_paused",
}


def _group_by_sequence(entries: list[ShortcutEntry]) -> dict[str, list[ShortcutEntry]]:
    """Group entries by their portable key-sequence text, keeping declaration order.

    Args:
        entries: Dispatched entries of one scope.

    Returns:
        Mapping of portable key text to the entries bound to it.
    """
    grouped: dict[str, list[ShortcutEntry]] = {}
    for entry in entries:
        for sequence in entry.sequences():
            text = sequence.toString(QKeySequence.SequenceFormat.PortableText)
            grouped.setdefault(text, []).append(entry)
    return grouped


def _report_failure(entry: ShortcutEntry, exc: Exception) -> None:
    """Log a command that raised, so a Qt slot never propagates the exception.

    Args:
        entry: The shortcut whose command failed.
        exc: The raised exception.
    """
    logger.error("Shortcut '%s' (%s) failed: %s", entry.shortcut_id, entry.command, exc)


def window_state_flags(window) -> dict[str, bool]:
    """Return the live requirement flags of the IDE window.

    Args:
        window: The DreamStudio main window, or ``None``.

    Returns:
        Flag name to state, including the ``not_*`` negations.
    """
    flags: dict[str, bool] = {}
    title_bar = getattr(window, "title_bar", None) if window is not None else None
    provider = getattr(title_bar, "_editor_action_flags", None)
    if callable(provider):
        try:
            flags.update(provider())
        except Exception as exc:
            logger.debug("Shortcut state flags unavailable: %s", exc)
    for negated, flag in _NEGATED_FLAGS.items():
        flags[negated] = not flags.get(flag, False)
    return flags


def requirements_met(entry: ShortcutEntry, flags: dict[str, bool]) -> bool:
    """Return ``True`` when every requirement of *entry* holds.

    Args:
        entry: The shortcut entry.
        flags: Live requirement flags.

    Returns:
        Whether the command may run now.
    """
    return all(flags.get(flag, False) for flag in entry.requires)


def _make_shortcut(
    parent: QWidget,
    sequence_text: str,
    context: Qt.ShortcutContext,
    slot: Callable[[], None],
) -> QShortcut:
    """Create one ``QShortcut`` bound to *slot*.

    Args:
        parent: Widget that owns the shortcut.
        sequence_text: Portable key-sequence text.
        context: Shortcut context.
        slot: Callable run on activation.

    Returns:
        The created shortcut.
    """
    shortcut = QShortcut(QKeySequence(sequence_text), parent)
    shortcut.setContext(context)
    shortcut.setAutoRepeat(False)
    shortcut.activated.connect(slot)
    return shortcut


class ShortcutManager(QObject):
    """Owns the window-wide shortcuts of one DreamStudio main window.

    Attributes:
        registry: The shortcut catalogue in use.
        shortcuts: Installed window shortcuts keyed by portable key text.
    """

    def __init__(
        self, window: QWidget, registry: Optional[ShortcutRegistry] = None
    ) -> None:
        """Install every dispatched global shortcut on *window*.

        Args:
            window: The DreamStudio main window.
            registry: Catalogue to use; defaults to the shared registry.
        """
        super().__init__(window)
        self._window = window
        self.registry = registry or get_shortcut_registry()
        self.shortcuts: dict[str, QShortcut] = {}
        self._candidates = _group_by_sequence(
            self.registry.entries_for(SCOPE_GLOBAL, BINDING_DISPATCH)
        )
        for text in self._candidates:
            self.shortcuts[text] = _make_shortcut(
                window,
                text,
                Qt.ShortcutContext.WindowShortcut,
                lambda key=text: self._activate(key),
            )

    def flags(self) -> dict[str, bool]:
        """Return the live requirement flags of the window.

        Returns:
            Flag name to state.
        """
        return window_state_flags(self._window)

    def _activate(self, key_text: str) -> None:
        """Run the first command bound to *key_text* whose requirements hold.

        Args:
            key_text: Portable key-sequence text that was pressed.
        """
        flags = self.flags()
        for entry in self._candidates.get(key_text, []):
            if requirements_met(entry, flags):
                self.run(entry)
                return

    def run(self, entry: ShortcutEntry) -> bool:
        """Invoke the window command of *entry*.

        Args:
            entry: A dispatched entry that targets the window.

        Returns:
            ``True`` when the command was found and ran without raising.
        """
        handler = getattr(self._window, entry.action, None)
        if not callable(handler):
            logger.warning(
                "Shortcut '%s' has no handler '%s'", entry.shortcut_id, entry.action
            )
            return False
        try:
            handler()
        except Exception as exc:
            _report_failure(entry, exc)
            return False
        return True

    def trigger(self, shortcut_id: str) -> bool:
        """Run a global shortcut by id when its requirements hold.

        Args:
            shortcut_id: Dotted shortcut identifier.

        Returns:
            ``True`` when the command ran.
        """
        entry = self.registry.get(shortcut_id)
        if (
            entry is None
            or entry.scope != SCOPE_GLOBAL
            or entry.binding != BINDING_DISPATCH
        ):
            return False
        if not requirements_met(entry, self.flags()):
            return False
        return self.run(entry)


def _main_window_of(widget: QWidget):
    """Return the DreamStudio main window that hosts *widget*, or ``None``.

    Args:
        widget: Any widget inside the IDE.

    Returns:
        The top-level window exposing the menu API, if any.
    """
    try:
        window = widget.window()
    except RuntimeError:
        return None
    return window if hasattr(window, "title_bar") else None


def run_editor_entry(editor: QWidget, entry: ShortcutEntry) -> bool:
    """Run a dispatched editor-scope entry against *editor*.

    Args:
        editor: The focused code editor.
        entry: Editor-scope entry.

    Returns:
        ``True`` when a command ran without raising.
    """
    try:
        if entry.target == TARGET_EDITOR:
            command = EDITOR_COMMANDS.get(entry.action)
            if command is None:
                logger.warning("Unknown editor command '%s'", entry.action)
                return False
            command(editor)
            return True

        window = _main_window_of(editor)
        if window is None or not requirements_met(entry, window_state_flags(window)):
            return False
        handler = getattr(window, entry.action, None)
        if not callable(handler):
            logger.warning(
                "Shortcut '%s' has no handler '%s'", entry.shortcut_id, entry.action
            )
            return False
        handler()
        return True
    except Exception as exc:
        _report_failure(entry, exc)
        return False


def _release_scintilla_keys(editor: QWidget, claimed: frozenset[int]) -> None:
    """Unbind QScintilla's own commands from keys the IDE claims.

    QScintilla accepts ``ShortcutOverride`` for every key in its keymap, which would otherwise
    shadow the IDE shortcut (e.g. ``Ctrl+L`` cuts the line, ``Ctrl+Shift+U`` upper-cases).

    Args:
        editor: The code editor.
        claimed: Combined key codes the IDE binds.
    """
    try:
        commands = editor.standardCommands().commands()
    except (AttributeError, RuntimeError):
        return
    for command in commands:
        if command.key() in claimed:
            command.setKey(0)
        if command.alternateKey() in claimed:
            command.setAlternateKey(0)


def install_editor_shortcuts(
    editor: QWidget, registry: Optional[ShortcutRegistry] = None
) -> None:
    """Install the dispatched editor-scope shortcuts on one code editor.

    Args:
        editor: The ``CodeEditor`` widget.
        registry: Catalogue to use; defaults to the shared registry.
    """
    registry = registry or get_shortcut_registry()
    _release_scintilla_keys(editor, registry.editor_claimed_keys())

    installed: list[QShortcut] = []
    grouped = _group_by_sequence(registry.entries_for(SCOPE_EDITOR, BINDING_DISPATCH))
    for text, entries in grouped.items():

        def _activate(candidates=tuple(entries)) -> None:
            for candidate in candidates:
                if run_editor_entry(editor, candidate):
                    return

        installed.append(
            _make_shortcut(
                editor, text, Qt.ShortcutContext.WidgetWithChildrenShortcut, _activate
            )
        )
    editor._ide_shortcuts = installed


def install_explorer_shortcuts(
    explorer, registry: Optional[ShortcutRegistry] = None
) -> None:
    """Install the dispatched Solution Explorer shortcuts on its tree view.

    Args:
        explorer: The ``SolutionExplorer`` panel exposing ``tree_view`` and the action handlers.
        registry: Catalogue to use; defaults to the shared registry.
    """
    registry = registry or get_shortcut_registry()
    tree = getattr(explorer, "tree_view", None)
    if tree is None:
        return

    installed: list[QShortcut] = []
    for entry in registry.entries_for(SCOPE_EXPLORER, BINDING_DISPATCH):
        handler = getattr(explorer, entry.action, None)
        if not callable(handler):
            logger.warning("Explorer shortcut '%s' has no handler", entry.shortcut_id)
            continue

        def _activate(item=entry, run=handler) -> None:
            try:
                run()
            except Exception as exc:
                _report_failure(item, exc)

        for sequence in entry.sequences():
            installed.append(
                _make_shortcut(
                    tree,
                    sequence.toString(QKeySequence.SequenceFormat.PortableText),
                    Qt.ShortcutContext.WidgetShortcut,
                    _activate,
                )
            )
    explorer._ide_shortcuts = installed


def apply_action_shortcut(action, entry: Optional[ShortcutEntry]) -> None:
    """Show *entry*'s keys on a menu ``QAction`` without registering a second live binding.

    The ``WidgetShortcut`` context keeps the keys visible in the menu while the dispatcher stays the
    only owner of the live binding.

    Args:
        action: The menu action.
        entry: The matching shortcut entry, or ``None``.
    """
    if entry is None:
        return
    action.setShortcuts(entry.sequences())
    action.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
