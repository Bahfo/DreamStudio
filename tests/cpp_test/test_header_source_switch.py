"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Switch Header/Source: counterpart resolution (same folder, include/src mirrors, workspace search),
the provider capability, and the background lookup that returns results to the GUI thread.
"""

import time
from pathlib import Path

import pytest

from editor.Ironica.language_engine import BaseLanguageProvider
from editor.Ironica.plugins.cpp.navigation.header_source import (
    counterpart_suffixes,
    find_counterpart,
)


def _touch(root: Path, relative: str) -> Path:
    """Create an empty file below *root*.

    Args:
        root: Base directory.
        relative: Path relative to *root*.

    Returns:
        The created file path.
    """
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("", encoding="utf-8")
    return path


class TestCounterpartSuffixes:
    """Suffix preference follows the file's own convention."""

    @pytest.mark.parametrize(
        ("name", "first"),
        [
            ("a.hpp", ".cpp"),
            ("a.cpp", ".hpp"),
            ("a.hh", ".cc"),
            ("a.cc", ".hh"),
            ("a.c", ".h"),
            ("a.h", ".cpp"),
        ],
    )
    def test_preferred_suffix_comes_first(self, name: str, first: str) -> None:
        """The matching-convention counterpart is tried first."""
        assert counterpart_suffixes(name)[0] == first

    @pytest.mark.parametrize("name", ["a.py", "CMakeLists.txt", "a"])
    def test_non_c_files_have_no_counterpart(self, name: str) -> None:
        """Files outside C/C++ have no suffixes to try."""
        assert counterpart_suffixes(name) == ()


class TestFindCounterpart:
    """Resolution order: same folder, mirrored layout, then workspace search."""

    def test_same_directory_both_ways(self, tmp_path: Path) -> None:
        """A header and source side by side resolve to each other."""
        header = _touch(tmp_path, "widget.h")
        source = _touch(tmp_path, "widget.cpp")
        assert find_counterpart(str(header), str(tmp_path)) == str(source)
        assert find_counterpart(str(source), str(tmp_path)) == str(header)

    def test_c_source_prefers_dot_h(self, tmp_path: Path) -> None:
        """A ``.c`` file pairs with ``.h`` even when a ``.hpp`` exists."""
        source = _touch(tmp_path, "io.c")
        header = _touch(tmp_path, "io.h")
        _touch(tmp_path, "io.hpp")
        assert find_counterpart(str(source), str(tmp_path)) == str(header)

    def test_matching_convention_wins(self, tmp_path: Path) -> None:
        """``.hpp`` resolves to ``.cpp`` before ``.cc``."""
        header = _touch(tmp_path, "net.hpp")
        _touch(tmp_path, "net.cc")
        source = _touch(tmp_path, "net.cpp")
        assert find_counterpart(str(header), str(tmp_path)) == str(source)

    def test_mirrored_include_and_src(self, tmp_path: Path) -> None:
        """``include/proj/x.h`` and ``src/proj/x.cpp`` resolve to each other."""
        header = _touch(tmp_path, "include/proj/parser.h")
        source = _touch(tmp_path, "src/proj/parser.cpp")
        assert find_counterpart(str(header), str(tmp_path)) == str(source)
        assert find_counterpart(str(source), str(tmp_path)) == str(header)

    def test_mirrored_layout_flattened_source(self, tmp_path: Path) -> None:
        """A namespaced header finds a source stored directly in ``src/``."""
        header = _touch(tmp_path, "include/proj/lexer.hpp")
        source = _touch(tmp_path, "src/lexer.cpp")
        assert find_counterpart(str(header), str(tmp_path)) == str(source)

    def test_workspace_search_prefers_the_closest_candidate(
        self, tmp_path: Path
    ) -> None:
        """With several matches elsewhere, the one sharing the longest path wins."""
        source = _touch(tmp_path, "modules/audio/engine/mixer.cpp")
        near = _touch(tmp_path, "modules/audio/api/mixer.h")
        _touch(tmp_path, "third_party/other/mixer.h")
        assert find_counterpart(str(source), str(tmp_path)) == str(near)

    def test_excluded_directories_are_not_searched(self, tmp_path: Path) -> None:
        """Build output and VCS folders never provide a counterpart."""
        source = _touch(tmp_path, "src/app.cpp")
        _touch(tmp_path, "build/generated/app.h")
        _touch(tmp_path, ".git/app.h")
        assert find_counterpart(str(source), str(tmp_path)) is None

    def test_missing_counterpart_returns_none(self, tmp_path: Path) -> None:
        """A lone file has no counterpart."""
        source = _touch(tmp_path, "main.cpp")
        assert find_counterpart(str(source), str(tmp_path)) is None

    def test_without_workspace_only_local_lookups_run(self, tmp_path: Path) -> None:
        """No workspace root still finds a same-folder counterpart."""
        header = _touch(tmp_path, "solo.h")
        source = _touch(tmp_path, "solo.cc")
        assert find_counterpart(str(header)) == str(source)

    def test_non_c_file_returns_none(self, tmp_path: Path) -> None:
        """Python files are not paired."""
        script = _touch(tmp_path, "tool.py")
        _touch(tmp_path, "tool.h")
        assert find_counterpart(str(script), str(tmp_path)) is None


class TestProviderCapability:
    """The capability is optional and declared by overriding ``get_alternate_file``."""

    def test_base_provider_does_not_support_it(self) -> None:
        """A provider without the override reports no support."""

        class Plain(BaseLanguageProvider):
            """Minimal provider for the default contract."""

            def get_hover_hint(self, text, line, col):
                """Return nothing."""
                return None

            def get_definition_location(self, text, line, col):
                """Return nothing."""
                return None

            def format_source(self, source_code):
                """Return the source unchanged."""
                return source_code

        provider = Plain()
        assert provider.supports_alternate_file() is False
        assert provider.get_alternate_file("x.h") is None

    def test_cpp_provider_resolves_counterparts(self, tmp_path: Path) -> None:
        """The C/C++ provider advertises and implements the capability."""
        from editor.Ironica.plugins.cpp.provider import CppProvider

        header = _touch(tmp_path, "shape.h")
        source = _touch(tmp_path, "shape.cpp")
        provider = CppProvider()
        assert provider.supports_alternate_file() is True
        assert provider.get_alternate_file(str(header), str(tmp_path)) == str(source)


class TestAlternateFileLookup:
    """The background lookup returns only the newest result, on the GUI thread."""

    @staticmethod
    def _wait(qapp, predicate, timeout: float = 3.0) -> None:
        """Process events until *predicate* holds or *timeout* elapses.

        Args:
            qapp: Live QApplication.
            predicate: Condition to wait for.
            timeout: Seconds to wait.
        """
        deadline = time.monotonic() + timeout
        while not predicate() and time.monotonic() < deadline:
            qapp.processEvents()
            time.sleep(0.01)

    def test_result_reaches_the_handler(self, qapp, tmp_path: Path) -> None:
        """A resolved companion is handed to the handler on the GUI thread."""
        import threading

        from editor.Ironica.utils.alternate_file import AlternateFileLookup
        from editor.Ironica.plugins.cpp.provider import CppProvider

        header = _touch(tmp_path, "unit.h")
        source = _touch(tmp_path, "unit.cpp")
        results: list[tuple[str, str, bool]] = []
        lookup = AlternateFileLookup()
        lookup.request(
            CppProvider(),
            str(header),
            str(tmp_path),
            lambda path, companion: results.append(
                (path, companion, threading.current_thread() is threading.main_thread())
            ),
        )
        self._wait(qapp, lambda: results)
        assert results == [(str(header), str(source), True)]

    def test_superseded_request_is_dropped(self, qapp, tmp_path: Path) -> None:
        """Only the newest request's handler runs."""
        from editor.Ironica.utils.alternate_file import AlternateFileLookup
        from editor.Ironica.plugins.cpp.provider import CppProvider

        first = _touch(tmp_path, "a.h")
        _touch(tmp_path, "a.cpp")
        second = _touch(tmp_path, "b.h")
        second_source = _touch(tmp_path, "b.cpp")
        stale: list[str] = []
        fresh: list[str] = []
        lookup = AlternateFileLookup()
        lookup.request(CppProvider(), str(first), None, lambda _p, c: stale.append(c))
        lookup.request(CppProvider(), str(second), None, lambda _p, c: fresh.append(c))
        self._wait(qapp, lambda: fresh)
        qapp.processEvents()
        assert fresh == [str(second_source)]
        assert stale == []
