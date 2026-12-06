"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

TODO Search panel live tests: TODOs are scanned off the GUI thread and grouped by file (file
icon, name, count, TODO rows with line numbers), and the toolbar filters by name and file type,
refreshes, and expands or collapses every file.
"""

from pathlib import Path

import pytest

from harness import assert_alive, code_editor, pump, pump_until

pytestmark = [pytest.mark.gui, pytest.mark.e2e]


def _panel(window):
    """Return the TODO Search panel, shown."""
    window.hero_window._vertical_menus_api.activate_panel("todo_search")
    return window.hero_window._todo_search


def _write_todos(workspace: Path) -> None:
    """Create files with TODOs in several languages (and one without any)."""
    (workspace / "todo_main.py").write_text(
        "def run():\n    # TODO: handle errors\n    return 1  # todo cache result\n",
        encoding="utf-8",
    )
    (workspace / "engine.cpp").write_text(
        "int main() {\n    // TODO(alex): free buffers\n    return 0;\n}\n", encoding="utf-8"
    )
    src = workspace / "src"
    src.mkdir(exist_ok=True)
    (src / "layout.h").write_text("/* TODO: split header */\nint layout();\n", encoding="utf-8")
    (workspace / "clean.py").write_text("x = 1  # nothing to do here\n", encoding="utf-8")


def _scan(qapp, panel) -> None:
    """Run a search and wait for its results."""
    panel.execute_search()
    assert pump_until(qapp, lambda: not panel.is_scanning(), 10000), "scan never finished"
    pump(qapp, 50)


def _file_rows(panel) -> dict:
    """Return ``{file name: [todo texts]}`` from the tree."""
    rows = {}
    for index in range(panel.tree.topLevelItemCount()):
        item = panel.tree.topLevelItem(index)
        rows[item.text(0)] = [item.child(i).text(0) for i in range(item.childCount())]
    return rows


class TestTodoTree:
    """Results are grouped per file with icons, counts and line numbers."""

    def test_todos_are_grouped_by_file(self, qapp, qa_window, sample_tree):
        """Each file is a header row with its TODOs (and line numbers) as children."""
        _write_todos(sample_tree)
        panel = _panel(qa_window)
        _scan(qapp, panel)
        rows = _file_rows(panel)
        assert rows["todo_main.py"] == ["# TODO: handle errors", "return 1  # todo cache result"]
        assert rows["engine.cpp"] == ["// TODO(alex): free buffers"]
        assert rows["layout.h"] == ["/* TODO: split header */"]
        assert "clean.py" not in rows

        header = next(
            panel.tree.topLevelItem(i)
            for i in range(panel.tree.topLevelItemCount())
            if panel.tree.topLevelItem(i).text(0) == "todo_main.py"
        )
        assert header.text(1) == "2"
        assert not header.icon(0).isNull(), "file row has no file-type icon"
        assert header.isExpanded()
        assert [header.child(i).text(1) for i in range(2)] == ["2", "3"]
        assert panel.status_label.text().startswith(f"{len(panel.visible_results())} TODOs in")

    def test_scan_runs_off_the_gui_thread(self, qapp, qa_window, sample_tree):
        """The scan reports progress and the buttons are disabled until it finishes."""
        _write_todos(sample_tree)
        panel = _panel(qa_window)
        panel.execute_search()
        assert panel.is_scanning()
        assert not panel.scan_btn.isEnabled() and not panel.refresh_btn.isEnabled()
        assert pump_until(qapp, lambda: not panel.is_scanning(), 10000)
        assert panel.scan_btn.isEnabled() and panel.refresh_btn.isEnabled()

    def test_root_outside_workspace_is_rejected(self, qapp, qa_window, sample_tree, tmp_path):
        """A directory outside the workspace is refused with an error border."""
        panel = _panel(qa_window)
        outside = tmp_path / "elsewhere"
        outside.mkdir()
        panel.path_input.setText(str(outside))
        panel.execute_search()
        assert not panel.is_scanning()
        assert "E81123" in panel.path_input.styleSheet()

    def test_activating_a_todo_opens_its_line(self, qapp, qa_window, sample_tree):
        """Double-clicking a TODO opens the file with the cursor on that line."""
        _write_todos(sample_tree)
        panel = _panel(qa_window)
        _scan(qapp, panel)
        header = next(
            panel.tree.topLevelItem(i)
            for i in range(panel.tree.topLevelItemCount())
            if panel.tree.topLevelItem(i).text(0) == "engine.cpp"
        )
        panel.tree.itemDoubleClicked.emit(header.child(0), 0)
        tabs = qa_window.hero_window._text_editor_center.tabs
        assert pump_until(
            qapp,
            lambda: (getattr(code_editor(tabs.currentWidget()), "current_file_path", "") or "")
            .endswith("engine.cpp"),
            4000,
        ), "TODO file did not open"
        editor = code_editor(tabs.currentWidget())
        assert editor.getCursorPosition()[0] == 1
        assert_alive(qapp, qa_window)


class TestTodoToolbar:
    """Name and file-type filters, refresh, expand and collapse."""

    def test_name_filter_matches_file_names_and_text(self, qapp, qa_window, sample_tree):
        """The name filter keeps TODOs whose file name or text contains the query."""
        _write_todos(sample_tree)
        panel = _panel(qa_window)
        _scan(qapp, panel)
        panel.set_name_filter("ENGINE")
        assert list(_file_rows(panel)) == ["engine.cpp"]
        panel.set_name_filter("cache")
        assert _file_rows(panel) == {"todo_main.py": ["return 1  # todo cache result"]}
        panel.set_name_filter("no such todo")
        assert _file_rows(panel) == {}
        assert panel.status_label.text() == "No TODOs match the filter."
        panel.set_name_filter("")
        assert len(_file_rows(panel)) == 3

    def test_typing_in_the_filter_is_debounced(self, qapp, qa_window, sample_tree):
        """Typing applies the filter after a short pause."""
        _write_todos(sample_tree)
        panel = _panel(qa_window)
        _scan(qapp, panel)
        panel.filter_input.setText("layout")
        assert pump_until(qapp, lambda: list(_file_rows(panel)) == ["layout.h"], 2000)

    def test_file_type_filter_lists_found_types(self, qapp, qa_window, sample_tree):
        """The type filter offers the scanned extensions with counts and narrows the tree."""
        _write_todos(sample_tree)
        panel = _panel(qa_window)
        _scan(qapp, panel)
        combo = panel.type_combo
        labels = [combo.itemText(i) for i in range(combo.count())]
        assert labels == ["All Types", ".cpp (1)", ".h (1)", ".py (2)"]
        panel.set_file_type_filter(".py")
        assert list(_file_rows(panel)) == ["todo_main.py"]
        panel.set_name_filter("engine")
        assert _file_rows(panel) == {}
        panel.set_name_filter("")
        panel.set_file_type_filter("")
        assert len(_file_rows(panel)) == 3

    def test_refresh_picks_up_new_todos(self, qapp, qa_window, sample_tree):
        """Refresh rescans the last root and shows TODOs added since."""
        _write_todos(sample_tree)
        panel = _panel(qa_window)
        _scan(qapp, panel)
        (sample_tree / "late.py").write_text("# TODO: added later\n", encoding="utf-8")
        panel.refresh_btn.click()
        assert pump_until(qapp, lambda: not panel.is_scanning(), 10000)
        assert _file_rows(panel)["late.py"] == ["# TODO: added later"]

    def test_collapse_and_expand_all(self, qapp, qa_window, sample_tree):
        """Collapse All and Expand All toggle every file row; collapse survives filtering."""
        _write_todos(sample_tree)
        panel = _panel(qa_window)
        _scan(qapp, panel)

        def states():
            return [
                panel.tree.topLevelItem(i).isExpanded()
                for i in range(panel.tree.topLevelItemCount())
            ]

        panel.collapse_btn.click()
        assert states() == [False, False, False]
        panel.set_name_filter("TODO")
        assert states() == [False, False, False], "filtering re-expanded collapsed files"
        panel.expand_btn.click()
        assert states() == [True, True, True]

    def test_new_workspace_clears_results(self, qapp, qa_window, sample_tree):
        """Switching workspace drops the previous results and filters' options."""
        _write_todos(sample_tree)
        panel = _panel(qa_window)
        _scan(qapp, panel)
        panel.set_base_dir(str(sample_tree / "src"))
        assert _file_rows(panel) == {}
        assert panel.status_label.text() == "Press Search TODOs to scan the workspace."
