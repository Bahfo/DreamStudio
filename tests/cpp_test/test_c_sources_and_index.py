"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tests for C-versus-C++ parsing, cached compile databases, precompiled-header validity and the
incremental C++ indexer.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from editor.Ironica.plugins.cpp.diagnostic_backend import CppDiagnosticBackend
from editor.Ironica.plugins.cpp.intellisense import args as cpp_args
from editor.Ironica.plugins.cpp.intellisense import pch


def _solution(root: Path) -> Path:
    """Mark *root* as a DreamStudio solution and return it."""
    (root / ".ds").mkdir(parents=True, exist_ok=True)
    (root / ".ds" / "solution.yaml").write_text("name: test\n", encoding="utf-8")
    return root


def _value_after(flags: list, flag: str) -> list:
    """Return every value that follows *flag* in *flags*."""
    return [flags[i + 1] for i, item in enumerate(flags[:-1]) if item == flag]


class TestCSourcesAreParsedAsC:
    """``.c`` files get C defaults and C include folders; C++ is unchanged."""

    def test_c_file_uses_c_language_and_standard(self, tmp_path):
        """A ``.c`` source is parsed as C17."""
        source = tmp_path / "main.c"
        source.write_text("int main(void) { return 0; }\n", encoding="utf-8")

        flags = cpp_args.args_for_file(str(source))

        assert _value_after(flags, "-x") == ["c"]
        assert "-std=c17" in flags
        assert "-std=c++20" not in flags

    def test_c_file_does_not_see_libstdcxx_headers(self, tmp_path):
        """C must not resolve ``<math.h>`` to libstdc++'s C++ wrapper."""
        source = tmp_path / "main.c"
        source.write_text("int main(void) { return 0; }\n", encoding="utf-8")

        system_dirs = _value_after(cpp_args.args_for_file(str(source)), "-isystem")

        assert not any(f"{os.sep}c++{os.sep}" in path for path in system_dirs)

    def test_cpp_and_header_files_stay_cpp(self, tmp_path):
        """``.cpp`` and ``.h`` keep the C++20 defaults."""
        for name in ("main.cpp", "api.h"):
            path = tmp_path / name
            path.write_text("int x;\n", encoding="utf-8")

            flags = cpp_args.args_for_file(str(path))

            assert _value_after(flags, "-x") == ["c++"]
            assert "-std=c++20" in flags

    def test_valid_c_has_no_cpp_errors(self, tmp_path):
        """C idioms that are errors in C++ produce no diagnostics in a ``.c`` file."""
        source = tmp_path / "idioms.c"
        text = (
            "#include <stdlib.h>\n"
            "#include <math.h>\n"
            "int main(void) {\n"
            "    int class = 1;\n"
            "    int *p = malloc(sizeof(int));\n"
            "    double r = sqrt(4.0);\n"
            "    free(p);\n"
            "    return class + (int)r;\n"
            "}\n"
        )
        source.write_text(text, encoding="utf-8")

        problems = CppDiagnosticBackend().analyze_buffer(str(source), text, None)

        assert [p.message for p in problems if p.severity.value == "error"] == []


class TestCompileDatabaseCache:
    """A compile database is parsed once per change, not once per lookup."""

    def test_database_is_parsed_once_and_reloaded_after_change(self, tmp_path, monkeypatch):
        """Repeated lookups reuse the table; editing the file refreshes it."""
        source = tmp_path / "a.cpp"
        source.write_text("int a;\n", encoding="utf-8")
        database = tmp_path / "compile_commands.json"
        entry = {"directory": str(tmp_path), "file": "a.cpp", "command": "c++ -DONE -c a.cpp"}
        database.write_text(json.dumps([entry]), encoding="utf-8")
        loads = []
        real_load = json.load
        monkeypatch.setattr(cpp_args.json, "load", lambda fh: loads.append(1) or real_load(fh))

        for _ in range(5):
            assert cpp_args._db_args_for_file(str(database), str(source)) == ["-DONE"]
        assert len(loads) == 1

        entry["command"] = "c++ -DTWO -c a.cpp"
        database.write_text(json.dumps([entry]), encoding="utf-8")
        stamp = time.time() + 5
        os.utime(database, (stamp, stamp))

        assert cpp_args._db_args_for_file(str(database), str(source)) == ["-DTWO"]
        assert len(loads) == 2


@pytest.fixture
def pch_project(tmp_path, monkeypatch):
    """Return a solution with one header and one source, with a built PCH."""
    monkeypatch.setattr(pch, "_FRESHNESS_TTL_SECONDS", 0.0)
    monkeypatch.setattr(pch, "_MIN_REBUILD_SECONDS", 0)
    root = _solution(tmp_path / "proj")
    (root / "common.h").write_text("#pragma once\nint shared(int value);\n", encoding="utf-8")
    source = root / "a.cpp"
    source.write_text('#include "common.h"\nint main() { return shared(1); }\n', encoding="utf-8")
    assert pch.ensure_for_root(str(root), [str(source)])
    return root, source


class TestPrecompiledHeaderValidity:
    """A PCH is only handed out when it matches the TU's flags and its headers."""

    def test_matching_flags_receive_the_pch(self, pch_project):
        """A file compiled with the PCH's own flags gets ``-include-pch``."""
        root, source = pch_project

        assert "-include-pch" in cpp_args.args_for_file(str(source), solution_root=str(root))

    def test_edited_header_disables_the_pch(self, pch_project):
        """Changing a header the PCH includes makes it stale until rebuilt."""
        root, source = pch_project
        header = root / "common.h"
        header.write_text("#pragma once\nint shared(int value, int extra);\n", encoding="utf-8")
        stamp = time.time() + 5
        os.utime(header, (stamp, stamp))

        assert "-include-pch" not in cpp_args.args_for_file(str(source), solution_root=str(root))

    def test_different_macros_disable_the_pch(self, pch_project):
        """A TU with other ``-D`` flags never uses a mismatched PCH."""
        root, source = pch_project
        flags = cpp_args.args_for_file(str(source), solution_root=str(root), include_pch=False)

        assert pch.include_args(str(root), flags=flags + ["-DOTHER=1"]) == []

    def test_c_sources_never_get_the_pch(self, pch_project):
        """A C file in the same solution is parsed without the C++ PCH."""
        root, _source = pch_project
        c_file = root / "legacy.c"
        c_file.write_text("int legacy(void) { return 0; }\n", encoding="utf-8")

        assert "-include-pch" not in cpp_args.args_for_file(str(c_file), solution_root=str(root))

    def test_rejected_pch_is_retried_without_it(self, pch_project):
        """A PCH built with other flags makes libclang fail; the parse is retried without it."""
        from clang.cindex import Index, TranslationUnitLoadError

        root, source = pch_project
        pch_file = str(root / ".ds" / "cpp" / pch.PCH_FILENAME)
        mismatched = ["-x", "c++", "-std=c++11", "-I", str(root), "-include-pch", pch_file]
        with pytest.raises(TranslationUnitLoadError):
            Index.create().parse(str(source), args=mismatched)

        tu = pch.parse_with_pch_fallback(Index.create(), str(source), mismatched)

        assert pch.is_pch_failure(tu) is False
        assert [d.spelling for d in tu.diagnostics if d.severity >= 3] == []

    def test_diagnostics_survive_a_rejected_pch(self, pch_project, monkeypatch):
        """Live diagnostics still appear when the PCH handed out is unusable."""
        root, source = pch_project
        pch_file = str(root / ".ds" / "cpp" / pch.PCH_FILENAME)
        real = cpp_args.args_for_file

        def mismatched(path, source_text="", solution_root=None, include_pch=True):
            flags = real(path, source_text, solution_root=solution_root, include_pch=False)
            return flags + (["-std=c++11", "-include-pch", pch_file] if include_pch else [])

        monkeypatch.setattr(cpp_args, "args_for_file", mismatched)
        text = '#include "common.h"\nint main() { return undefined_name; }\n'

        problems = CppDiagnosticBackend().analyze_buffer(str(source), text, None)

        assert any("undefined_name" in p.message for p in problems)


class TestIncrementalIndexer:
    """The indexer records virtual methods and skips unchanged files."""

    @staticmethod
    def _indexer():
        from editor.Ironica.plugins.cpp.intellisense.index import CppIndexer

        return CppIndexer()

    def test_virtual_methods_are_flagged(self, tmp_path):
        """``is_virtual`` is stored for virtual member functions."""
        root = _solution(tmp_path / "proj")
        source = root / "shapes.cpp"
        source.write_text(
            "struct Shape { virtual int area() const; int id() const; };\n",
            encoding="utf-8",
        )

        _symbols, data = self._indexer()._index_file(str(root), str(source))

        flags = {symbol.name: symbol.is_virtual for symbol in data.symbols}
        assert flags["area"] is True
        assert flags["id"] is False

    def test_second_pass_skips_unchanged_files(self, tmp_path, monkeypatch):
        """Only files that changed since the last pass are parsed again."""
        root = _solution(tmp_path / "proj")
        first = root / "one.cpp"
        second = root / "two.cpp"
        first.write_text("int one() { return 1; }\n", encoding="utf-8")
        second.write_text("int two() { return 2; }\n", encoding="utf-8")
        indexer = self._indexer()
        monkeypatch.setattr(indexer, "_refresh_compile_db", lambda root: None)
        monkeypatch.setattr(indexer, "_refresh_pch", lambda root, files: None)
        monkeypatch.setattr(indexer, "_refresh_sysindex", lambda root, files, gen: None)
        parsed: list[str] = []
        real_index_file = indexer._index_file

        def counting(root_arg, path):
            parsed.append(os.path.basename(path))
            return real_index_file(root_arg, path)

        monkeypatch.setattr(indexer, "_index_file", counting)

        indexer._run_pass(str(root), indexer._generation)
        assert sorted(parsed) == ["one.cpp", "two.cpp"]

        parsed.clear()
        indexer._run_pass(str(root), indexer._generation)
        assert parsed == []
        assert {row.text for row in indexer.search(str(root), "t")} == {"two"}

        second.write_text("int two() { return 22; }\nint three() { return 3; }\n", encoding="utf-8")
        stamp = time.time() + 5
        os.utime(second, (stamp, stamp))
        indexer._run_pass(str(root), indexer._generation)
        assert parsed == ["two.cpp"]
