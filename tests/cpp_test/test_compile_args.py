"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tests for C++ compile-argument de-duplication.
"""

from __future__ import annotations

from editor.Ironica.plugins.cpp.intellisense.args import _dedupe_flags


class TestDedupeFlags:
    """Separate-value flags must keep their values when repeated."""

    def test_repeated_defines_keep_their_values(self):
        """``-D A -D B`` stays intact instead of collapsing to ``-D A B``."""
        assert _dedupe_flags(["-D", "A", "-D", "B"]) == ["-D", "A", "-D", "B"]

    def test_exact_duplicate_define_is_dropped(self):
        """An identical ``-D`` pair appears only once."""
        assert _dedupe_flags(["-D", "A", "-D", "A"]) == ["-D", "A"]

    def test_repeated_force_includes_survive(self):
        """Every ``-include`` keeps its own header."""
        flags = ["-include", "a.h", "-include", "b.h"]
        assert _dedupe_flags(flags) == flags

    def test_repeated_xclang_options_survive(self):
        """``-Xclang`` pairs are never split."""
        flags = ["-Xclang", "-foo", "-Xclang", "-bar"]
        assert _dedupe_flags(flags) == flags

    def test_include_dirs_are_deduplicated(self):
        """Duplicate ``-I`` directories collapse to one."""
        assert _dedupe_flags(["-I", "x", "-I", "x", "-I", "y"]) == [
            "-I",
            "x",
            "-I",
            "y",
        ]

    def test_language_flag_last_value_wins(self):
        """A later ``-x`` (e.g. from a compile database) overrides the default."""
        result = _dedupe_flags(["-x", "c++", "-Wall", "-x", "c"])
        assert result == ["-Wall", "-x", "c"]

    def test_plain_duplicate_flags_are_dropped(self):
        """Standalone repeated switches appear once."""
        assert _dedupe_flags(["-Wall", "-Wall", "-O2"]) == ["-Wall", "-O2"]
