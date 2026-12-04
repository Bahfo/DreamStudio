"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Command palette tests: the JSON catalogue maps onto the editor API, typing filters and ranks the
commands, keyboard navigation and execution work, unavailable commands do not run, and the
palette (like the Find/Replace popup) follows theme changes.
"""

import json

import pytest

from harness import assert_alive, pump, pump_until

pytestmark = [pytest.mark.gui, pytest.mark.e2e]


def _palette(qapp, window):
    """Open and return the title bar's command palette.

    Args:
        qapp: Live application.
        window: The DreamStudio main window.

    Returns:
        The ``CommandWindow``.
    """
    palette = window.title_bar._commands_window
    palette._show()
    pump(qapp, 100)
    return palette


class TestCatalogue:
    """``commands_list.json`` is a valid map onto the editor API."""

    def test_every_command_resolves_to_an_editor_api_method(self, qapp, qa_window):
        """Each command's action exists on its target."""
        palette = qa_window.title_bar._commands_window
        assert len(palette.commands) >= 80
        unresolved = [c.id for c in palette.commands if palette._resolve(c) is None]
        assert not unresolved, f"commands without an editor API target: {unresolved}"

    def test_ids_are_unique_and_categories_declared(self):
        """Ids are unique and every command names a declared category."""
        from editor.utils.resource_path import resource_path
        from editor.utils.tools.commands_window import COMMANDS_FILE

        with open(resource_path(COMMANDS_FILE), encoding="utf-8") as handle:
            data = json.load(handle)
        ids = [c["id"] for c in data["commands"]]
        assert len(ids) == len(set(ids))
        declared = {c["id"] for c in data["categories"]}
        assert {c["category"] for c in data["commands"]} <= declared
        assert "open-explorer" in ids

    def test_duplicate_ids_are_rejected(self, tmp_path):
        """A catalogue with a repeated id fails to load."""
        from editor.utils.tools.commands_window import load_commands

        bad = tmp_path / "commands.json"
        entry = {"id": "x", "title": "X", "category": "view", "action": "a"}
        bad.write_text(json.dumps({"categories": [], "commands": [entry, entry]}))
        with pytest.raises(ValueError):
            load_commands(str(bad))


class TestFiltering:
    """Typing filters and ranks the commands."""

    def test_empty_query_lists_every_command_by_category(self, qapp, qa_window):
        """With no query every command is listed under category headers."""
        palette = _palette(qapp, qa_window)
        assert len(palette.visible_commands()) == len(palette.commands)
        palette.hide()

    def test_query_filters_and_ranks_title_prefix_first(self, qapp, qa_window):
        """A query keeps matching commands only, with title prefixes ranked first."""
        palette = _palette(qapp, qa_window)
        palette.search_input.setText("save")
        ids = [c.id for c in palette.visible_commands()]
        assert ids and all(
            "save" in i or "save" in c.title.lower()
            for i, c in zip(ids, palette.visible_commands())
        )
        assert ids[0] == "save"
        palette.hide()

    def test_multi_token_and_keyword_queries(self, qapp, qa_window):
        """Every token must match; keywords and ids are searched too."""
        palette = _palette(qapp, qa_window)
        palette.search_input.setText("go def")
        assert palette.visible_commands()[0].id == "goto-definition"
        palette.search_input.setText("grep")
        assert "open-search" in [c.id for c in palette.visible_commands()]
        palette.search_input.setText("zzqqxx")
        assert palette.visible_commands() == []
        palette.hide()

    def test_down_and_enter_run_the_selected_command(self, qapp, qa_window):
        """Arrow keys move the selection and Enter runs the command through the editor API."""
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest

        api = qa_window.hero_window._vertical_menus_api
        before = api.is_visible("todo_search")
        palette = _palette(qapp, qa_window)
        palette.search_input.setText("todo")
        QTest.keyClick(palette.search_input, Qt.Key.Key_Down)
        QTest.keyClick(palette.search_input, Qt.Key.Key_Up)
        assert (
            palette.command_list.currentItem().data(Qt.ItemDataRole.UserRole + 1).id
            == "open-todo"
        )
        QTest.keyClick(palette.search_input, Qt.Key.Key_Return)
        assert pump_until(qapp, lambda: api.is_visible("todo_search") != before, 2000)
        assert not palette.isVisible()
        qa_window._toggle_todo_search()
        assert_alive(qapp, qa_window)

    def test_recent_commands_lead_the_empty_list(self, qapp, qa_window):
        """A command that ran is offered first under 'Recently Used'."""
        palette = _palette(qapp, qa_window)
        command = next(c for c in palette.commands if c.id == "open-properties")
        assert palette.execute(command)
        palette.execute(command)
        palette._show()
        pump(qapp, 50)
        assert palette.visible_commands()[0].id == "open-properties"
        palette.hide()


class TestAvailability:
    """Commands whose requirement is unmet are listed but do not run."""

    def test_unavailable_command_does_not_run(self, qapp, qa_window):
        """Source Control needs a git repository, which the sample workspace is not."""
        from PyQt6.QtCore import Qt

        palette = _palette(qapp, qa_window)
        palette.search_input.setText("source control")
        command = palette.visible_commands()[0]
        assert command.id == "open-git"
        assert not palette.is_enabled(command)
        assert palette.run_current() is False
        assert "not available" in palette.tip_label.text()
        item = palette.command_list.currentItem()
        assert item.data(Qt.ItemDataRole.UserRole + 2) is False
        palette.hide()


class TestTheming:
    """The palette and the Find/Replace popup follow theme changes."""

    def test_palette_follows_theme_changes(self, qapp, qa_window):
        """Switching themes after the palette exists recolours it."""
        palette = _palette(qapp, qa_window)
        dark = palette.command_list.title_color.name()
        palette.hide()
        qa_window._set_theme_by_name("light")
        pump(qapp, 100)
        palette = _palette(qapp, qa_window)
        assert palette.command_list.title_color.name() != dark
        assert palette.ide_window() is qa_window, "palette is outside the themed window"
        palette.hide()
        qa_window._set_theme_by_name("dark")

    def test_find_replace_follows_theme_changes(self, qapp, qa_window):
        """The Find/Replace popup is recoloured by a later theme switch."""
        popup = qa_window._ensure_search_widget()
        dark = popup.palette().window().color().name()
        qa_window._set_theme_by_name("light")
        pump(qapp, 100)
        assert popup.palette().window().color().name() != dark
        qa_window._set_theme_by_name("dark")
