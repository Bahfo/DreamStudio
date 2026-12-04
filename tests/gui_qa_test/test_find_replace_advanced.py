"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Advanced Find/Replace tests: line/column occurrences, grouped results with elided line text,
search scopes (document, open documents, directory, project), folder filters, the inline
replacement preview, and Replace All that respects scope, undo and on-disk formats.
"""

from pathlib import Path

import pytest

from harness import assert_alive, pump, pump_until

pytestmark = [pytest.mark.gui, pytest.mark.e2e]

SEARCH_WAIT_MS = 3000


def _options(term: str, **kwargs):
    """Return search options for *term*.

    Args:
        term: Search term.
        kwargs: Extra ``SearchOptions`` fields.

    Returns:
        The options.
    """
    from editor.utils.find_replace.search_engine import SearchOptions

    return SearchOptions(term=term, **kwargs)


def _popup(qapp, window, workspace: Path):
    """Open the Find/Replace popup bound to *workspace*.

    Args:
        qapp: Live application.
        window: The DreamStudio main window.
        workspace: Project root.

    Returns:
        The FindReplace popup.
    """
    popup = window._ensure_search_widget()
    popup.current_directory = str(workspace)
    popup._show()
    pump(qapp, 100)
    return popup


def _search(qapp, popup, term: str) -> None:
    """Run a search and wait until it has finished.

    Args:
        qapp: Live application.
        popup: The FindReplace popup.
        term: Search term.
    """
    popup.search_input.setText(term)
    popup.start_search()
    assert pump_until(
        qapp,
        lambda: (
            "Searching" not in popup.results_list.item(0).text()
            if popup.results_list.count()
            else True
        ),
        SEARCH_WAIT_MS,
    ), "search did not finish"
    pump(qapp, 50)


def _rows(popup) -> list[tuple[str, str]]:
    """Return ``(kind, text)`` for every result row.

    Args:
        popup: The FindReplace popup.

    Returns:
        Row kinds and texts in order.
    """
    from editor.utils.find_replace.results_view import ROLE_KIND

    results = popup.results_list
    return [
        (results.item(i).data(ROLE_KIND), results.item(i).text())
        for i in range(results.count())
    ]


def _open(qapp, window, path: Path):
    """Open *path* in an editor tab and return its editor.

    Args:
        qapp: Live application.
        window: The DreamStudio main window.
        path: File to open.

    Returns:
        The ``CodeEditor``.
    """
    tabs = window.tab_editors
    tabs.open_file_at_line(str(path), 0)
    pump(qapp, 150)
    editor = tabs.get_editor_for_path(str(path))
    assert editor is not None, f"{path.name} did not open"
    return editor


class TestEngine:
    """Pure search/replace engine behaviour."""

    def test_find_in_text_reports_every_occurrence_with_columns(self):
        """Two matches on one line give two occurrences with 1-based columns."""
        from editor.utils.find_replace.search_engine import (
            compile_pattern,
            find_in_text,
        )

        text = "alpha\r\n  beta beta\n"
        found = find_in_text(text, compile_pattern(_options("beta")))
        assert [(o.line, o.column, o.length) for o in found] == [(2, 3, 4), (2, 8, 4)]
        assert found[0].snippet == "  beta beta", "CR leaked into the line text"

    def test_long_lines_keep_the_match_inside_the_snippet(self):
        """A very long line is cut to a window that still contains the match."""
        from editor.utils.find_replace.search_engine import (
            MAX_SNIPPET_CHARS,
            compile_pattern,
            find_in_text,
        )

        line = "x" * 5000 + "needle" + "y" * 5000
        (found,) = find_in_text(line, compile_pattern(_options("needle")))
        assert found.column == 5001
        assert len(found.snippet) <= MAX_SNIPPET_CHARS
        assert found.snippet[found.start : found.start + found.length] == "needle"

    def test_regex_replacement_expands_groups(self):
        """Regex replacements expand group references; empty matches are ignored."""
        from editor.utils.find_replace.search_engine import (
            compile_pattern,
            replace_in_text,
        )

        pattern = compile_pattern(_options(r"(\w+)@(\w+)", is_regex=True))
        text, count = replace_in_text("a@b c@d", pattern, r"\2@\1", True)
        assert (text, count) == ("b@a d@c", 2)

    def test_folder_filters(self, tmp_path):
        """Folder includes, folder excludes and ``dir/`` file excludes shape the file walk."""
        from editor.utils.find_replace.search_engine import PathFilter

        for rel in (
            "src/app.py",
            "src/core/engine.py",
            "tests/test_app.py",
            "docs/readme.md",
            "root.py",
            "node_modules/pkg/index.js",
            ".github/workflow.yml",
        ):
            path = tmp_path / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x\n", encoding="utf-8")

        def walk(**kwargs) -> set[str]:
            """Return the relative paths the filter lets through."""
            files = PathFilter(_options("x", **kwargs)).iter_files(str(tmp_path))
            return {Path(f).relative_to(tmp_path).as_posix() for f in files}

        assert walk() == {
            "src/app.py",
            "src/core/engine.py",
            "tests/test_app.py",
            "docs/readme.md",
            "root.py",
        }, "default-ignored folders leaked"
        assert walk(folder_includes=("src",)) == {"src/app.py", "src/core/engine.py"}
        assert walk(folder_includes=("src/core",)) == {"src/core/engine.py"}
        assert "tests/test_app.py" not in walk(folder_excludes=("tests",))
        assert "src/core/engine.py" not in walk(file_excludes=("core/",))
        assert walk(file_includes=("*.md",)) == {"docs/readme.md"}
        assert walk(folder_includes=(".github",)) == {".github/workflow.yml"}

    def test_elision_uses_three_dots_and_fits(self, qapp):
        """Cut text is marked with ``...`` and never exceeds the available width."""
        from PyQt6.QtGui import QFont, QFontMetrics

        from editor.utils.find_replace.results_view import fit_left, fit_right

        metrics = QFontMetrics(QFont())
        text = "abcdefghijklmnopqrstuvwxyz" * 4
        width = metrics.horizontalAdvance("abcdefghij")
        left = fit_left(text, width, metrics)
        right = fit_right(text, width, metrics)
        assert left.startswith("...") and text.endswith(left[3:])
        assert right.endswith("...") and text.startswith(right[:-3])
        assert metrics.horizontalAdvance(left) <= width
        assert metrics.horizontalAdvance(right) <= width
        assert fit_right("short", 1000, metrics) == "short"


class TestResultsDisplay:
    """Results are grouped per file with line/column occurrence rows."""

    def test_results_group_occurrences_under_their_file(
        self, qapp, qa_window, sample_tree
    ):
        """A file row precedes its occurrence rows, which carry line and column."""
        from editor.utils.find_replace.results_view import (
            KIND_FILE,
            KIND_OCCURRENCE,
            ROLE_COLUMN,
            ROLE_KIND,
            ROLE_LINE,
            ROLE_OCCURRENCE,
        )

        popup = _popup(qapp, qa_window, sample_tree)
        _search(qapp, popup, "greet")
        rows = _rows(popup)
        assert rows[0] == (KIND_FILE, "main.py")
        occurrences = [
            popup.results_list.item(i)
            for i in range(popup.results_list.count())
            if popup.results_list.item(i).data(ROLE_KIND) == KIND_OCCURRENCE
        ]
        located = {
            (item.data(ROLE_LINE), item.data(ROLE_COLUMN)) for item in occurrences
        }
        assert {(6, 5), (7, 17)} <= located
        for item in occurrences:
            occurrence = item.data(ROLE_OCCURRENCE)
            snippet = occurrence.snippet
            assert snippet[occurrence.start :].lower().startswith("greet")
        assert "Found 2 matches in 1 file" in popup.tip_label.text()

    def test_file_rows_collapse_their_occurrences(self, qapp, qa_window, sample_tree):
        """Toggling a file row hides and shows its occurrence rows."""
        popup = _popup(qapp, qa_window, sample_tree)
        _search(qapp, popup, "greet")
        header = popup.results_list.item(0)
        popup.results_list.toggle_file(header)
        assert popup.results_list.is_collapsed(header)
        assert popup.results_list.item(1).isHidden()
        popup.results_list.toggle_file(header)
        assert not popup.results_list.item(1).isHidden()

    def test_activating_occurrence_selects_the_match(
        self, qapp, qa_window, sample_tree
    ):
        """Opening an occurrence selects the match at its line and column."""
        popup = _popup(qapp, qa_window, sample_tree)
        _search(qapp, popup, "greeting")
        item = popup.results_list.item(1)
        popup._on_result_clicked(item)
        pump(qapp, 300)
        editor = qa_window.tab_editors.get_editor_for_path(str(sample_tree / "main.py"))
        assert editor is not None
        assert editor.selectedText() == "greeting"
        assert editor.getSelection()[:2] == (6, 16)


class TestScopes:
    """The scope selector decides which documents are searched."""

    def test_scope_buttons_are_exclusive_with_project_default(
        self, qapp, qa_window, sample_tree
    ):
        """Four exclusive scopes exist and Project is checked by default."""
        from editor.utils.find_replace.search_engine import SCOPE_PROJECT, SCOPES

        popup = _popup(qapp, qa_window, sample_tree)
        assert set(popup.scope_buttons) == set(SCOPES)
        assert popup.current_scope() == SCOPE_PROJECT
        assert popup.scope_buttons[SCOPE_PROJECT].isChecked()
        popup.set_scope("document")
        assert [s for s, b in popup.scope_buttons.items() if b.isChecked()] == [
            "document"
        ]

    def test_document_scope_searches_the_unsaved_buffer(
        self, qapp, qa_window, sample_tree
    ):
        """The Document scope finds text that exists only in the editor buffer."""
        editor = _open(qapp, qa_window, sample_tree / "helpers.py")
        editor.insertAt("unsaved_marker = 1\n", 0, 0)
        popup = _popup(qapp, qa_window, sample_tree)
        popup.set_scope("document")
        _search(qapp, popup, "unsaved_marker")
        kinds = [kind for kind, _text in _rows(popup)]
        assert kinds == ["file", "occurrence"], _rows(popup)
        assert "unsaved_marker" not in (sample_tree / "helpers.py").read_text()

    def test_document_scope_ignores_other_files(self, qapp, qa_window, sample_tree):
        """The Document scope does not search files other than the active one."""
        _open(qapp, qa_window, sample_tree / "helpers.py")
        popup = _popup(qapp, qa_window, sample_tree)
        popup.set_scope("document")
        _search(qapp, popup, "greet")
        assert any("No matches" in text for _kind, text in _rows(popup))

    def test_open_documents_scope(self, qapp, qa_window, sample_tree):
        """Open Documents searches every open tab and nothing else."""
        (sample_tree / "closed.py").write_text("def greet_closed():\n    pass\n")
        _open(qapp, qa_window, sample_tree / "main.py")
        _open(qapp, qa_window, sample_tree / "helpers.py")
        popup = _popup(qapp, qa_window, sample_tree)
        popup.set_scope("open_documents")
        _search(qapp, popup, "greet")
        files = [text for kind, text in _rows(popup) if kind == "file"]
        assert files == ["main.py"]

    def test_project_scope_prefers_dirty_buffers(self, qapp, qa_window, sample_tree):
        """Project searches use the unsaved text of open documents instead of the disk copy."""
        editor = _open(qapp, qa_window, sample_tree / "helpers.py")
        editor.insertAt("project_buffer_marker = 1\n", 0, 0)
        popup = _popup(qapp, qa_window, sample_tree)
        _search(qapp, popup, "project_buffer_marker")
        files = [text for kind, text in _rows(popup) if kind == "file"]
        assert files == ["helpers.py"]

    def test_directory_scope_uses_the_folder_of_the_current_document(
        self, qapp, qa_window, sample_tree
    ):
        """Directory searches the active document's folder only."""
        nested = sample_tree / "pkg"
        nested.mkdir()
        (nested / "inner.py").write_text("token_here = 1\n")
        (sample_tree / "outer.py").write_text("token_here = 2\n")
        _open(qapp, qa_window, nested / "inner.py")
        popup = _popup(qapp, qa_window, sample_tree)
        popup.set_scope("directory")
        _search(qapp, popup, "token_here")
        files = [text for kind, text in _rows(popup) if kind == "file"]
        assert files == ["inner.py"]
        assert "pkg/" in popup.tip_label.text()

    def test_folder_filters_apply_to_project_search(self, qapp, qa_window, sample_tree):
        """Folder include and exclude fields narrow a project search."""
        for folder in ("keep", "drop"):
            (sample_tree / folder).mkdir()
            (sample_tree / folder / f"{folder}.py").write_text("folder_token = 1\n")
        popup = _popup(qapp, qa_window, sample_tree)
        popup.folder_exclude_input.setText("drop")
        _search(qapp, popup, "folder_token")
        assert [t for k, t in _rows(popup) if k == "file"] == ["keep.py"]
        popup.folder_exclude_input.clear()
        popup.folder_include_input.setText("drop")
        _search(qapp, popup, "folder_token")
        assert [t for k, t in _rows(popup) if k == "file"] == ["drop.py"]


class TestReplacementPreview:
    """Typing a replacement previews it before anything is written."""

    def test_preview_appears_without_touching_files(self, qapp, qa_window, sample_tree):
        """The preview and the Replace All count appear; disk content is unchanged."""
        popup = _popup(qapp, qa_window, sample_tree)
        _search(qapp, popup, "greet")
        before = (sample_tree / "main.py").read_text()
        assert popup.results_list.preview_replacement is None
        popup.replace_input.setText("salute")
        pump(qapp, 50)
        assert popup.results_list.preview_replacement == "salute"
        assert popup.btn_replace_all.text() == "Replace All (2)"
        assert "'greet' → 'salute'" in popup.btn_replace_all.toolTip()
        assert (sample_tree / "main.py").read_text() == before

    def test_regex_preview_expands_groups(self, qapp, qa_window, sample_tree):
        """The preview shows the expanded regex replacement for each occurrence."""
        from editor.utils.find_replace.results_view import ROLE_OCCURRENCE

        popup = _popup(qapp, qa_window, sample_tree)
        popup.btn_regex.setChecked(True)
        _search(qapp, popup, r"def (\w+)\(name")
        popup.replace_input.setText(r"def \1_v2(name")
        pump(qapp, 50)
        item = popup.results_list.item(1)
        preview = popup.results_list.preview_text(item.data(ROLE_OCCURRENCE))
        assert preview == "def greet_v2(name"

    def test_clear_resets_the_preview(self, qapp, qa_window, sample_tree):
        """Clearing the popup removes the preview and resets Replace All."""
        popup = _popup(qapp, qa_window, sample_tree)
        _search(qapp, popup, "greet")
        popup.replace_input.setText("salute")
        popup._clear_all()
        pump(qapp, 50)
        assert popup.results_list.preview_replacement is None
        assert popup.btn_replace_all.text() == "Replace All"


class TestReplaceAll:
    """Replace All honours scope, undo and the on-disk document format."""

    def test_document_scope_replaces_in_buffer_undoably(
        self, qapp, qa_window, sample_tree
    ):
        """A Document-scope replace edits only the buffer and can be undone in one step."""
        editor = _open(qapp, qa_window, sample_tree / "main.py")
        original = editor.text()
        on_disk = (sample_tree / "main.py").read_text()
        popup = _popup(qapp, qa_window, sample_tree)
        popup.set_scope("document")
        _search(qapp, popup, "greet")
        popup.replace_input.setText("salute")
        assert popup._do_replace_all() == 2
        assert "salute" in editor.text() and "greet" not in editor.text()
        assert (
            sample_tree / "main.py"
        ).read_text() == on_disk, "document scope wrote disk"
        editor.undo()
        assert editor.text() == original, "replace was not a single undo step"
        assert_alive(qapp, qa_window)

    def test_closed_file_keeps_crlf_and_bom(self, qapp, qa_window, sample_tree):
        """Replacing in a closed file keeps its BOM and CRLF line endings."""
        target = sample_tree / "windows.txt"
        target.write_bytes(b"\xef\xbb\xbfone crlf_token\r\ntwo crlf_token\r\n")
        popup = _popup(qapp, qa_window, sample_tree)
        popup.include_input.setText("windows.txt")
        _search(qapp, popup, "crlf_token")
        popup.replace_input.setText("done")
        assert popup._do_replace_all() == 2
        assert target.read_bytes() == b"\xef\xbb\xbfone done\r\ntwo done\r\n"

    def test_folder_excludes_protect_files_from_replace(
        self, qapp, qa_window, sample_tree
    ):
        """Replace All skips files below an excluded folder."""
        guarded = sample_tree / "vendor"
        guarded.mkdir()
        (guarded / "lib.py").write_text("shared_token = 1\n")
        (sample_tree / "app.py").write_text("shared_token = 2\n")
        popup = _popup(qapp, qa_window, sample_tree)
        popup.folder_exclude_input.setText("vendor")
        _search(qapp, popup, "shared_token")
        popup.replace_input.setText("renamed")
        assert popup._do_replace_all() == 1
        assert (guarded / "lib.py").read_text() == "shared_token = 1\n"
        assert (sample_tree / "app.py").read_text() == "renamed = 2\n"

    def test_undecodable_file_is_not_rewritten(self, qapp, qa_window, sample_tree):
        """A file that only decodes lossily is skipped instead of being corrupted."""
        from editor.Ironica.document_io import read_document

        target = sample_tree / "mixed.dat"
        raw = b"lossy_token \xff\xfe\xfd tail\n"
        target.write_bytes(raw)
        if not read_document(str(target))[1].lossy:
            pytest.skip(
                "this platform's fallback codec decodes the sample without loss"
            )
        popup = _popup(qapp, qa_window, sample_tree)
        popup.include_input.setText("mixed.dat")
        _search(qapp, popup, "lossy_token")
        popup.replace_input.setText("x")
        popup._do_replace_all()
        assert target.read_bytes() == raw


class TestWorkerLifecycle:
    """Regression: a finished search worker is deleted and must never be touched again."""

    def test_search_again_after_worker_was_deleted(self, qapp, qa_window, sample_tree):
        """Searching after a finished (and deleted) search neither raises nor aborts."""
        from PyQt6 import sip

        popup = _popup(qapp, qa_window, sample_tree)
        _search(qapp, popup, "greet")
        first = popup.searchWorker
        assert pump_until(qapp, lambda: popup.searchWorker is None, SEARCH_WAIT_MS)
        pump(qapp, 100)
        assert first is None or sip.isdeleted(first), "finished worker was not released"

        _search(qapp, popup, "greeting")
        popup._clear_all()
        _search(qapp, popup, "greet")
        popup.search_input.setText("gree")
        popup.start_search()
        popup.start_search()
        pump(qapp, 800)
        assert not popup._retired_workers or all(
            not sip.isdeleted(w) for w in popup._retired_workers
        ), "a deleted worker is still referenced"
        assert_alive(qapp, qa_window)
