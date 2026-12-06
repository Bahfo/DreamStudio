"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Problems panel filters: diagnostics can be narrowed by severity (including Typos & Hints), by
language (only languages present are offered, with counts) and by name (file name, message or
code), and the filters combine, survive incremental updates and explain an empty result.
"""

import pytest

from harness import pump, pump_until

from editor.analysis.types import Problem
from editor.debugger.problems_widget import ALL_LANGUAGES, OTHER_LANGUAGE, ProblemsWidget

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
    """The language selector lists the languages present and narrows the tree."""

    def test_selector_lists_present_languages_with_counts(self, panel):
        """Only languages that have diagnostics are offered, unknown files as Other."""
        combo = panel._language_combo
        labels = [combo.itemText(i) for i in range(combo.count())]
        assert labels == ["All Languages", "C/C++ (2)", "Python (2)", "Other (1)"]

    def test_choosing_a_language_filters_the_tree(self, qapp, panel):
        """Selecting C/C++ in the selector keeps only C/C++ files (headers included)."""
        combo = panel._language_combo
        combo.setCurrentIndex(combo.findData("cpp"))
        pump(qapp, 20)
        assert panel.language_filter() == "cpp"
        assert _files(panel) == ["engine.cpp", "engine.h"]
        assert panel._summary_label.text().startswith("C/C++: ")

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
    """The severity selector now includes Typos & Hints."""

    def test_typos_group_is_selectable(self, qapp, panel):
        """Typos & Hints is offered and narrows the tree to typo diagnostics."""
        combo = panel._filter_combo
        labels = [combo.itemText(i) for i in range(combo.count())]
        assert "Typos & Hints" in labels
        combo.setCurrentIndex(combo.findData("typos"))
        pump(qapp, 20)
        assert _files(panel) == ["engine.h"]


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
        assert panel._language_combo.currentIndex() == 0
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
        labels = [
            panel._language_combo.itemText(i) for i in range(panel._language_combo.count())
        ]
        assert "C/C++ (3)" in labels and "Python (3)" in labels
