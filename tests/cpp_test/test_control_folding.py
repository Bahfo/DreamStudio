"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Fold regions for C/C++ control statements (if/else, for, range-for, while, do, switch, try/catch):
each braced body folds from its header, and a closing line shared with the next clause stays visible.
"""

from pathlib import Path

import pytest

from editor.Ironica.plugins.cpp.folding.regions import (
    _continues_after_brace,
    compute_fold_regions,
)

clang = pytest.importorskip("clang.cindex")

_SOURCE = """\
int f(int x) {
    if (x > 0) {
        x += 1;
        x += 2;
    } else if (x < 0) {
        x -= 1;
        x -= 2;
    } else {
        x = 0;
        x = 1;
    }
    for (int i = 0; i < 3; ++i) {
        x += i;
        x *= 2;
    }
    int values[3] = {1, 2, 3};
    for (int value : values)
    {
        x += value;
    }
    while (x > 100) {
        x /= 2;
        x -= 1;
    }
    do {
        x--;
        x--;
    } while (x > 10);
    switch (x) {
        case 1: break;
        default: break;
    }
    try {
        x = 1;
        x = 2;
    } catch (...) {
        x = 3;
        x = 4;
    }
    if (x)
    {
        x = 5;
    }
    else
    {
        x = 6;
    }
    if (x) return 1;
    return x;
}
"""


@pytest.fixture(scope="module")
def blocks(tmp_path_factory) -> list[tuple[int, int, str]]:
    """Parse the sample with libclang and return its control-block regions.

    Args:
        tmp_path_factory: Pytest factory for a scratch directory.

    Returns:
        1-based ``(start, end, first-line)`` triples of every ``block`` region.
    """
    path = str(Path(tmp_path_factory.mktemp("fold")) / "sample.cpp")
    try:
        tu = clang.Index.create().parse(
            path, args=["-std=c++20", "-xc++"], unsaved_files=[(path, _SOURCE)]
        )
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"libclang cannot parse: {exc}")
    lines = _SOURCE.splitlines()
    return [
        (region.start_line + 1, region.end_line + 1, lines[region.start_line].strip())
        for region in compute_fold_regions(_SOURCE, tu, path)
        if region.kind == "block"
    ]


class TestControlStatementFolding:
    """Each control statement body becomes its own fold region."""

    def test_if_else_chain_keeps_every_clause_visible(self, blocks) -> None:
        """``} else if`` and ``} else`` lines stay visible when the previous body folds."""
        assert (2, 4, "if (x > 0) {") in blocks
        assert (5, 7, "} else if (x < 0) {") in blocks
        assert (8, 11, "} else {") in blocks

    def test_loops_fold_from_their_header(self, blocks) -> None:
        """for, range-for and while bodies fold from the loop header."""
        assert (12, 15, "for (int i = 0; i < 3; ++i) {") in blocks
        assert (17, 20, "for (int value : values)") in blocks
        assert (21, 24, "while (x > 100) {") in blocks

    def test_do_while_keeps_its_condition_visible(self, blocks) -> None:
        """The ``} while (...);`` line is not hidden by the do body."""
        assert (25, 27, "do {") in blocks

    def test_switch_folds(self, blocks) -> None:
        """A switch body folds from the switch line."""
        assert (29, 32, "switch (x) {") in blocks

    def test_try_and_catch_fold_separately(self, blocks) -> None:
        """try and catch bodies are separate regions."""
        assert (33, 35, "try {") in blocks
        assert (36, 39, "} catch (...) {") in blocks

    def test_allman_else_folds_from_the_else_line(self, blocks) -> None:
        """With braces on their own lines, the else body folds from ``else``."""
        assert (40, 43, "if (x)") in blocks
        assert (44, 47, "else") in blocks

    def test_single_line_statement_does_not_fold(self, blocks) -> None:
        """``if (x) return 1;`` has no body to fold."""
        assert not any(text == "if (x) return 1;" for _, _, text in blocks)


class TestClosingLineContinuation:
    """``_continues_after_brace`` spots code that shares the closing-brace line."""

    @pytest.mark.parametrize(
        ("line", "expected"),
        [
            ("    }", False),
            ("    };", False),
            ("    } // end", False),
            ("    } /* end */", False),
            ("    } else {", True),
            ("    } while (x);", True),
            ("    } catch (...) {", True),
        ],
    )
    def test_detects_following_clause(self, line: str, expected: bool) -> None:
        """Only real code after the brace counts as a continuation."""
        assert _continues_after_brace([line], 0, line.index("}") + 1) is expected
