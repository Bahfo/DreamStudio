# Shortcuts Test Suite (shortcuts)

## Overview
Keyboard shortcut subsystem: the declarative catalogue (`editor/base/json/shortcuts.json`), its
validator and overlap check, the code-editor line commands bound to keys, the Help > View Shortcuts
reference tab, and how the integrated terminal routes keys between the shell and the IDE.

## Scope
- `editor/utils/shortcuts/registry.py`: schema validation, chord-prefix and scope-aware conflict
  detection, VS Code-style core bindings, pre-existing bindings kept, menu/explorer references.
- `editor/utils/shortcuts/editor_commands.py` + `manager.install_editor_shortcuts`: real key presses on
  a `CodeEditor` (toggle/add/remove comment, move/duplicate/delete lines, insert line, indent, select
  line), language-aware comment markers, read-only protection, QScintilla key release.
- `editor/utils/shortcuts/shortcuts_view.py`: every entry listed under its category, Command /
  Keybinding / Where / When columns, key-cap tokens, search by words and by key combinations.
- `editor/terminal/Emulator/terminal_display.py`: readline keys stay in the shell, flagged IDE keys
  pass through, `Ctrl+Shift+C` copies instead of sending SIGINT.

Live-window dispatch (keys pressed on the real main window) is covered by
`tests/gui_qa_test/test_shortcuts_live.py`.

## Run
QT_QPA_PLATFORM=offscreen ./venv/bin/python -m pytest tests/shortcuts_test/ -p no:cacheprovider -q
