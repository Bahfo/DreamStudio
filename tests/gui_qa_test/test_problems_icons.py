"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Problems-widget icon tests: every diagnostic row must show the icon that
matches its severity, never an icon of an unrelated type.
"""

from __future__ import annotations

import pytest
from PyQt6.QtGui import QIcon

from editor.analysis.types import Problem, ProblemSeverity
from editor.debugger.problems_widget import (
    CATEGORY_ICONS,
    CATEGORY_SEVERITIES,
    SEVERITY_ICONS,
    ProblemsWidget,
    _load_icon,
    icon_asset_for,
)

pytestmark = [pytest.mark.gui]


def _problem(severity, code: str = "", message: str = "message") -> Problem:
    """Build a diagnostic with the given severity and rule code.

    Args:
        severity: Severity of the diagnostic.
        code: Rule code used for the category classification.
        message: Human-readable diagnostic message.

    Returns:
        The diagnostic instance.
    """
    return Problem(
        file_path="/tmp/dreamstudio/sample.py",
        severity=severity,
        message=message,
        code=code,
        source="ruff",
    )


def _row_label(problem: Problem) -> str:
    """Return the tree label the widget paints for *problem*.

    Args:
        problem: The diagnostic shown in the tree.

    Returns:
        The expected row label.
    """
    if problem.code:
        return f"[{problem.code}] {problem.message}"
    return problem.message


def _same_icon(first: QIcon, second: QIcon) -> bool:
    """Return ``True`` when both icons paint the same pixels.

    Args:
        first: First icon.
        second: Second icon.

    Returns:
        True when the rendered images are identical.
    """
    return first.pixmap(16, 16).toImage() == second.pixmap(16, 16).toImage()


class TestIconClassification:
    """The icon of a diagnostic follows its severity."""

    def test_error_uses_the_error_icon(self):
        """An error is painted with the red error icon."""
        assert icon_asset_for(_problem(ProblemSeverity.ERROR, "E999")) == "problem.png"

    def test_undefined_name_error_is_not_a_bug_icon(self):
        """An undefined-name error is painted with the error icon."""
        asset = icon_asset_for(_problem(ProblemSeverity.ERROR, "F821"))
        assert asset == "problem.png", f"undefined name uses {asset}"

    def test_unused_import_error_is_not_an_info_icon(self):
        """An unused import is painted with the icon of its severity."""
        asset = icon_asset_for(_problem(ProblemSeverity.ERROR, "F401"))
        assert asset == "problem.png", f"unused import uses {asset}"

    def test_line_length_warning_is_not_a_spelling_icon(self):
        """A line-length warning is painted with the warning icon."""
        asset = icon_asset_for(_problem(ProblemSeverity.WARNING, "E501"))
        assert asset == "warning.png", f"line length uses {asset}"

    def test_check_uses_the_bug_icon(self):
        """A failed check is painted with the bug icon."""
        assert icon_asset_for(_problem(ProblemSeverity.CHECK, "E722")) == "bug.png"

    def test_typo_uses_the_spelling_icon(self):
        """A typo is painted with the spelling icon."""
        assert icon_asset_for(_problem(ProblemSeverity.TYPO, "")) == "spell_check.png"

    def test_info_uses_the_info_icon(self):
        """An informational diagnostic is painted with the info icon."""
        assert icon_asset_for(_problem(ProblemSeverity.INFO, "X999")) == "info.png"

    def test_every_category_icon_matches_its_severity_family(self):
        """No category icon points at an icon of another severity."""
        for category, severity in CATEGORY_SEVERITIES.items():
            asset = CATEGORY_ICONS[category]
            expected = SEVERITY_ICONS[severity]
            assert asset == expected, (
                f"category '{category}' uses {asset} but belongs to {severity} "
                f"which is painted with {expected}"
            )


class TestRenderedProblemIcons:
    """The tree rows paint the icon of the diagnostic they show."""

    def test_tree_rows_use_the_classified_icons(self, qapp):
        """Every rendered row shows the icon its diagnostic classifies to."""
        widget = ProblemsWidget()
        problems = [
            _problem(ProblemSeverity.ERROR, "E999", "invalid syntax"),
            _problem(ProblemSeverity.ERROR, "F821", "undefined name"),
            _problem(ProblemSeverity.WARNING, "E501", "line too long"),
            _problem(ProblemSeverity.CHECK, "E722", "bare except"),
            _problem(ProblemSeverity.TYPO, "", "spelling"),
            _problem(ProblemSeverity.INFO, "X999", "note"),
        ]
        widget.set_problems(problems)

        rows: dict = {}
        for index in range(widget._tree.topLevelItemCount()):
            parent = widget._tree.topLevelItem(index)
            for child in range(parent.childCount()):
                item = parent.child(child)
                rows[item.text(0)] = item.icon(0)

        assert rows, "the problems tree is empty"
        for problem in problems:
            label = _row_label(problem)
            assert label in rows, f"the row for '{label}' is missing"
            asset = icon_asset_for(problem)
            expected = _load_icon(asset)
            assert (
                not expected.isNull()
            ), f"the {asset} icon is missing from the asset directory"
            assert not rows[
                label
            ].isNull(), f"the row for '{label}' shows no icon at all"
            assert _same_icon(
                rows[label], expected
            ), f"the row for '{label}' does not show the {asset} icon"

        widget.close()
        widget.deleteLater()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
