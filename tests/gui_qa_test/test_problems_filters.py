"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Problems panel filters: diagnostics can be narrowed by severity (icon-only header buttons,
including Typos & Hints), by language (the Python and C++ side-panel toggles, whose tooltips carry
the counts) and by name (file name, message or code), and the filters combine, survive incremental
updates and explain an empty result.
"""

import pytest

from harness import pump, pump_until

from PyQt6.QtWidgets import QComboBox, QFrame, QLabel

from editor.analysis.types import Problem
from editor.debugger.problems import ALL_LANGUAGES, OTHER_LANGUAGE, ProblemsWidget

pytestmark = [pytest.mark.gui]


@pytest.fixture
def languages(qapp):
    """Register the bundled language plugins (as at IDE startup)."""
    from editor.Ironica.plugins.registration import register_all_languages

    register_all_languages()


@pytest.fixture
def panel(qapp, languages):
    """A Problems panel holding diagnostics from Python, C/C++ and an unknown file type."""
    widget = ProblemsWidget()
    widget.set_problems(
        [
            Problem("/w/main.py", "error", "undefined name 'foo'", 3, 1, code="F821"),
            Problem("/w/util.py", "warning", "line too long", 9, 1, code="E501"),
            Problem("/w/engine.cpp", "error", "use of undeclared identifier 'bar'", 12, 4),
            Problem("/w/engine.h", "typo", "spelling: recieve", 2, 1),
            Problem("/w/notes.txt", "warning", "trailing whitespace", 1, 1),
        ]
    )
    pump(qapp, 20)
    yield widget
    widget.close()
    widget.deleteLater()
    pump(qapp, 20)


def _files(widget) -> list:
    """Return the file rows shown in the tree."""
    tree = widget._tree
    return [tree.topLevelItem(i).text(0) for i in range(tree.topLevelItemCount())]


class TestLanguageFilter:
    """The Python and C++ side-panel toggles narrow the tree to one language."""

    def test_language_combo_is_gone(self, panel):
        """The "All Languages" selector no longer exists."""
        assert not hasattr(panel, "_language_combo")
        assert panel.findChild(QComboBox, "ProblemsLanguageCombo") is None

    def test_toggle_tooltips_carry_counts(self, panel):
        """Each language toggle reports how many diagnostics its files have."""
        assert panel.python_filter.toolTip() == "Show Only Python Diagnostics (2 in Python files)"
        assert panel.cpp_filter.toolTip() == "Show Only C++ Diagnostics (2 in C++ files)"

    def test_cpp_toggle_filters_the_tree(self, qapp, panel):
        """Clicking C++ keeps only C/C++ files (headers included) and checks the toggle."""
        panel.cpp_filter.click()
        pump(qapp, 20)
        assert panel.language_filter() == "cpp"
        assert panel.cpp_filter.isChecked() and not panel.python_filter.isChecked()
        assert _files(panel) == ["engine.cpp", "engine.h"]
        assert panel._summary_label.text().startswith("C/C++: ")

    def test_toggles_are_exclusive_and_uncheck_clears(self, qapp, panel):
        """Python replaces C++; clicking the checked toggle again shows every language."""
        panel.cpp_filter.click()
        panel.python_filter.click()
        pump(qapp, 20)
        assert panel.language_filter() == "python"
        assert not panel.cpp_filter.isChecked()
        assert _files(panel) == ["main.py", "util.py"]
        panel.python_filter.click()
        pump(qapp, 20)
        assert panel.language_filter() == ALL_LANGUAGES
        assert not panel.python_filter.isChecked()
        assert len(_files(panel)) == 5

    def test_api_filter_checks_the_toggle(self, panel):
        """``set_language_filter`` keeps the side-panel toggles in sync."""
        panel.set_language_filter("python")
        assert panel.python_filter.isChecked()
        panel.set_language_filter(ALL_LANGUAGES)
        assert not panel.python_filter.isChecked()

    def test_other_groups_unrecognised_files(self, panel):
        """``OTHER_LANGUAGE`` keeps files no language plugin claims."""
        panel.set_language_filter(OTHER_LANGUAGE)
        assert _files(panel) == ["notes.txt"]
        panel.set_language_filter(ALL_LANGUAGES)
        assert len(_files(panel)) == 5


class TestNameFilter:
    """The name filter matches file names, messages and codes."""

    @pytest.mark.parametrize(
        "query, expected",
        [
            ("ENGINE", ["engine.cpp", "engine.h"]),
            ("undeclared", ["engine.cpp"]),
            ("e501", ["util.py"]),
            ("util", ["util.py"]),
        ],
    )
    def test_name_filter_targets(self, panel, query, expected):
        """File names, messages and codes all match, case-insensitively."""
        panel.set_name_filter(query)
        assert _files(panel) == expected

    def test_typing_is_debounced(self, qapp, panel):
        """Typing in the box applies the filter after a short pause."""
        panel._name_filter_edit.setText("trailing")
        assert pump_until(qapp, lambda: _files(panel) == ["notes.txt"], 2000)
        assert panel.name_filter() == "trailing"


class TestSeverityFilter:
    """Five icon-only header buttons replace the "Filter by" selector."""

    def test_filter_selector_and_custom_are_gone(self, panel):
        """No "Filter by" label or combo remains, and there is no Custom entry."""
        assert not hasattr(panel, "_filter_combo")
        assert panel.findChild(QComboBox, "ProblemsFilterCombo") is None
        assert panel.findChild(QLabel, "ProblemsFilterLabel") is None
        assert "custom" not in panel._severity_buttons

    def test_buttons_are_icon_only_with_tooltips(self, panel):
        """Problems, Warnings, Checks, Typos & Hints and All, in that order, icons only."""
        buttons = panel._severity_buttons
        assert list(buttons) == ["errors", "warnings", "checks", "typos", "all"]
        tips = [button.toolTip() for button in buttons.values()]
        assert tips == [
            "Show Only Problems",
            "Show Only Warnings",
            "Show Only Checks",
            "Show Only Typos & Hints",
            "Show All Diagnostics",
        ]
        for button in buttons.values():
            assert button.text() == ""
            assert not button.icon().isNull()

    def test_buttons_sit_right_of_the_stretch(self, panel):
        """The severity buttons are laid out on the right side of the header."""
        header = panel.findChild(QFrame, "ProblemsHeader")
        layout = header.layout()
        stretch = next(i for i in range(layout.count()) if layout.itemAt(i).spacerItem()
                       and layout.itemAt(i).spacerItem().expandingDirections())
        positions = [layout.indexOf(button) for button in panel._severity_buttons.values()]
        assert min(positions) > stretch

    def test_typos_button_filters_the_tree(self, qapp, panel):
        """Typos & Hints narrows the tree to typo diagnostics and is the only checked button."""
        panel._severity_buttons["typos"].click()
        pump(qapp, 20)
        assert _files(panel) == ["engine.h"]
        checked = [g for g, b in panel._severity_buttons.items() if b.isChecked()]
        assert checked == ["typos"]

    def test_all_button_restores_every_group(self, qapp, panel):
        """All shows every group again."""
        panel._severity_buttons["errors"].click()
        panel._severity_buttons["all"].click()
        pump(qapp, 20)
        assert panel.enabled_groups() == frozenset(panel.severity_groups())
        assert panel._severity_buttons["all"].isChecked()

    def test_mixed_groups_check_no_button(self, panel):
        """A mix set through the API (status-bar menu) leaves every button unchecked."""
        panel.set_enabled_groups({"errors", "warnings"})
        assert not any(b.isChecked() for b in panel._severity_buttons.values())


class TestHeaderLayout:
    """The name filter sits on the left, right after the summary label."""

    def test_name_filter_follows_summary(self, panel):
        """Summary label, then the name filter, then the stretch."""
        layout = panel.findChild(QFrame, "ProblemsHeader").layout()
        widgets = [layout.itemAt(i).widget() for i in range(layout.count())]
        widgets = [w for w in widgets if w is not None]
        assert widgets[0] is panel._summary_label
        assert widgets[1] is panel._name_filter_edit


class TestFileIcons:
    """File rows show the explorer's file-type icon."""

    @pytest.mark.parametrize("name", ["main.py", "engine.cpp", "engine.h"])
    def test_file_rows_use_explorer_icons(self, panel, name):
        """Python, C++ source and header rows carry the solution explorer's icon."""
        from PyQt6.QtCore import QFileInfo, QSize
        from editor.utils.explorer.icons import DreamStudioIconProvider

        tree = panel._tree
        item = next(tree.topLevelItem(i) for i in range(tree.topLevelItemCount())
                    if tree.topLevelItem(i).text(0) == name)
        expected = DreamStudioIconProvider().icon(QFileInfo(f"/w/{name}"))
        size = QSize(16, 16)
        assert not item.icon(0).isNull()
        assert item.icon(0).pixmap(size).toImage() == expected.pixmap(size).toImage()

    def test_python_and_header_icons_differ(self, panel):
        """A Python file and a C header are told apart by their icons."""
        from PyQt6.QtCore import QSize

        tree = panel._tree
        icons = {tree.topLevelItem(i).text(0): tree.topLevelItem(i).icon(0)
                 for i in range(tree.topLevelItemCount())}
        size = QSize(16, 16)
        assert icons["main.py"].pixmap(size).toImage() != icons["engine.h"].pixmap(size).toImage()


class TestCombinedFilters:
    """Filters combine and are reported."""

    def test_filters_combine_and_show_in_the_summary(self, panel):
        """Severity, language and name intersect; the summary names each one."""
        panel.show_group("errors")
        panel.set_language_filter("cpp")
        panel.set_name_filter("bar")
        assert _files(panel) == ["engine.cpp"]
        summary = panel._summary_label.text()
        assert summary.startswith("Problems · C/C++ · “bar”: ")
        assert "1 Error" in summary

    def test_empty_result_explains_the_filters(self, panel):
        """When filters hide everything the panel says so instead of 'no problems'."""
        panel.set_name_filter("nothing matches this")
        assert _files(panel) == []
        assert panel._stack.currentIndex() == 1
        assert panel._empty_label.text() == "No problems match the current filters."
        assert panel._empty_detail.text() == "Clear the filters to see all 5 diagnostics."

    def test_clear_filters_restores_everything(self, panel):
        """``clear_filters`` removes every filter and empties the name box."""
        panel.show_group("warnings")
        panel.set_language_filter("python")
        panel.set_name_filter("long")
        panel.clear_filters()
        assert not panel.has_active_filters()
        assert panel._name_filter_edit.text() == ""
        assert not panel.python_filter.isChecked() and not panel.cpp_filter.isChecked()
        assert panel._severity_buttons["all"].isChecked()
        assert len(_files(panel)) == 5

    def test_reset_display_options_clears_filters(self, panel):
        """The status-bar "reset display options" also drops language and name filters."""
        panel.set_language_filter("cpp")
        panel.set_name_filter("bar")
        panel.reset_display_options()
        assert not panel.has_active_filters()
        assert len(_files(panel)) == 5

    def test_incremental_updates_respect_filters(self, qapp, panel):
        """A file refreshed through the diagnostic store is filtered like a full rebuild."""
        panel.set_language_filter("python")
        panel._store.set_disk_results(
            [
                ("/w/extra.cpp", [Problem("/w/extra.cpp", "error", "missing semicolon", 1, 1)]),
                ("/w/extra.py", [Problem("/w/extra.py", "error", "invalid syntax", 1, 1)]),
            ]
        )
        pump(qapp, 50)
        assert "extra.cpp" not in _files(panel)
        assert "extra.py" in _files(panel)
        assert panel.cpp_filter.toolTip().endswith("(3 in C++ files)")
        assert panel.python_filter.toolTip().endswith("(3 in Python files)")
