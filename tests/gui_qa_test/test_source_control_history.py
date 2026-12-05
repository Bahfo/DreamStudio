"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Source Control history tests: the commit graph layout stays connected across branches and merges, the
history table fits the panel width, both history views share one commit hover card (hash, copy button,
author, date, message, changed lines), and the changes list shows file icons with themed +/- counts.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest
from harness import assert_alive, pump, pump_until
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QColor, QGuiApplication

from editor.utils.git_control.commit_history import GitGraph, compute_commit_graph
from editor.utils.git_control.commit_popup import (
    CommitInfoPopup,
    build_commit_info,
    compute_commit_stats,
    relative_time,
)
from editor.utils.git_control.source_control import (
    CHANGES_COL_ADDED,
    CHANGES_COL_NAME,
    CHANGES_COL_REMOVED,
    HISTORY_COL_AUTHOR,
    HISTORY_COL_DATE,
    HISTORY_COL_HASH,
    HISTORY_COL_SUMMARY,
    HISTORY_REF_ROLE,
)

pytestmark = [pytest.mark.gui, pytest.mark.e2e]

ROOT = Path(__file__).resolve().parents[2]
THEMES = (
    "acrylic",
    "dark",
    "dark_hc",
    "davy",
    "light",
    "light_hc",
    "material_dark",
    "material_light",
    "monokai",
    "moses",
    "solarized_dark",
    "solarized_light",
)
STATS_TIMEOUT_MS = 10000


def _git(workspace: Path, *args: str) -> str:
    """Run git inside *workspace* with a fixed identity.

    Args:
        workspace: Repository directory.
        args: Git arguments.

    Returns:
        The standard output of the command.
    """
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "QA",
        "GIT_AUTHOR_EMAIL": "qa@example.com",
        "GIT_COMMITTER_NAME": "QA",
        "GIT_COMMITTER_EMAIL": "qa@example.com",
        "HOME": str(workspace),
    }
    result = subprocess.run(
        ["git", *args], cwd=workspace, env=env, check=True, capture_output=True, text=True
    )
    return result.stdout


def _commit(workspace: Path, name: str) -> None:
    """Append to a file named after *name* and commit it.

    Args:
        workspace: Repository directory.
        name: File name and commit message.
    """
    target = workspace / f"{name}.txt"
    target.write_text(f"{name}\n", encoding="utf-8")
    _git(workspace, "add", "-A")
    _git(workspace, "commit", "-q", "-m", name)


@pytest.fixture
def branchy_repo(tmp_path: Path) -> Path:
    """Build a repository with feature branches, a fast-forward and two real merges.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        The repository directory.
    """
    repo = tmp_path / "branchy"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _commit(repo, "a")
    _commit(repo, "b")
    _git(repo, "checkout", "-q", "-b", "f1")
    _commit(repo, "f1a")
    _git(repo, "checkout", "-q", "main")
    _commit(repo, "c")
    _git(repo, "checkout", "-q", "-b", "f2")
    _commit(repo, "f2a")
    _git(repo, "checkout", "-q", "f1")
    _commit(repo, "f1b")
    _git(repo, "checkout", "-q", "main")
    _git(repo, "merge", "-q", "--no-ff", "--no-edit", "f2")
    _commit(repo, "d")
    _git(repo, "merge", "-q", "--no-ff", "--no-edit", "f1")
    _git(repo, "checkout", "-q", "-b", "f3", "HEAD~2")
    _commit(repo, "f3a")
    _git(repo, "checkout", "-q", "main")
    _commit(repo, "e")
    _git(repo, "merge", "-q", "--no-ff", "--no-edit", "f3")
    return repo


def _graph_rows(repo_dir: Path) -> list[dict]:
    """Lay out the graph of *repo_dir* the way the panel does.

    Args:
        repo_dir: Repository directory.

    Returns:
        Rows produced by :func:`compute_commit_graph`.
    """
    from git import Repo

    repo = Repo(str(repo_dir))
    commits = list(repo.iter_commits(all=True, date_order=True))
    return compute_commit_graph(commits, repo.head.commit.hexsha)


def _panel(window):
    """Return the source-control panel of *window*.

    Args:
        window: The DreamStudio main window.

    Returns:
        The GitVersionControl panel.
    """
    return window.hero_window._source_control


def _activate(qapp, window):
    """Open the source-control panel and reload it.

    Args:
        qapp: Live QApplication instance.
        window: The DreamStudio main window.

    Returns:
        The GitVersionControl panel.
    """
    window.hero_window._vertical_menus_api.activate_panel("source_control")
    panel = _panel(window)
    panel._refresh()
    pump(qapp, 400)
    return panel


class TestCommitGraphLayout:
    """The lane layout yields segments that meet between consecutive rows."""

    def test_every_row_boundary_is_connected(self, branchy_repo):
        """Columns leaving a row at the bottom are exactly the columns entering the next row."""
        rows = _graph_rows(branchy_repo)
        assert len(rows) >= 10
        for upper, lower in zip(rows, rows[1:]):
            leaving = {to for _f, to, _c in upper["through"]} | {to for to, _c in upper["bottom_edges"]}
            entering = {fr for fr, _t, _c in lower["through"]} | {fr for fr, _c in lower["top_edges"]}
            assert (
                leaving == entering
            ), f"disconnected lanes between {upper['message']!r} and {lower['message']!r}"

    def test_last_row_leaves_no_dangling_lane(self, branchy_repo):
        """The root commit closes every lane."""
        last = _graph_rows(branchy_repo)[-1]
        assert last["bottom_edges"] == [] and last["through"] == []

    def test_branch_tip_has_no_incoming_stub(self, branchy_repo):
        """The newest commit has no segment entering from above."""
        first = _graph_rows(branchy_repo)[0]
        assert first["top_edges"] == []
        assert first["is_head"]

    def test_merge_commits_fan_out_to_both_parents(self, branchy_repo):
        """Every merge commit draws one bottom edge per distinct parent lane."""
        merges = [row for row in _graph_rows(branchy_repo) if len(row["info"]["parents"]) == 2]
        assert len(merges) == 3
        for row in merges:
            columns = {column for column, _c in row["bottom_edges"]}
            assert len(columns) == 2, f"merge {row['message']!r} lost a parent edge: {row['bottom_edges']}"

    def test_lanes_are_compacted(self, branchy_repo):
        """No row reserves more columns than the branches alive at that row."""
        for row in _graph_rows(branchy_repo):
            columns = [to for _f, to, _c in row["through"]] + [to for to, _c in row["bottom_edges"]]
            assert set(columns) == set(range(len(set(columns)))), f"gap in lanes: {sorted(set(columns))}"


class TestCommitPopup:
    """The shared hover card shows hash, copy button, author, date, message and line counts."""

    def test_card_fields_and_copy(self, qapp, branchy_repo):
        """The card shows the full hash and copies it to the clipboard."""
        from git import Repo

        commit = Repo(str(branchy_repo)).head.commit
        info = build_commit_info(commit)
        card = CommitInfoPopup()
        card.set_commit(info)
        assert card.hash_label.text() == commit.hexsha
        assert card.author_label.text() == "QA"
        assert "ago" in card.date_label.text() or "just now" in card.date_label.text()
        assert card.message_label.text().startswith("Merge branch")
        card.copy_hash()
        assert QGuiApplication.clipboard().text() == commit.hexsha
        card.set_stats({"files": 2, "added": 7, "removed": 3})
        assert card.files_label.text() == "2 files changed"
        assert card.added_label.text() == "+7"
        assert card.removed_label.text().endswith("3")
        card.deleteLater()

    def test_message_is_plain_text(self, qapp):
        """Markup inside a commit message is never interpreted."""
        card = CommitInfoPopup()
        card.set_commit({"sha": "f" * 40, "message": "<b>bold</b>", "timestamp": 0, "parents": []})
        assert card.message_label.textFormat() == Qt.TextFormat.PlainText
        assert card.message_label.text() == "<b>bold</b>"
        card.deleteLater()

    def test_stats_count_lines_against_first_parent(self, tmp_path):
        """Line statistics compare the commit with its first parent, and root commits with nothing."""
        repo = tmp_path / "stats"
        repo.mkdir()
        _git(repo, "init", "-q")
        (repo / "x.txt").write_text("1\n2\n3\n", encoding="utf-8")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "root")
        (repo / "x.txt").write_text("1\nchanged\n3\n4\n", encoding="utf-8")
        _git(repo, "commit", "-q", "-am", "edit")
        head = _git(repo, "rev-parse", "HEAD").strip()
        root = _git(repo, "rev-parse", "HEAD~1").strip()
        assert compute_commit_stats(str(repo), head, [root]) == {"files": 1, "added": 2, "removed": 1}
        assert compute_commit_stats(str(repo), root, []) == {"files": 1, "added": 3, "removed": 0}

    def test_relative_time_units(self):
        """Relative ages use singular and plural units."""
        assert relative_time(1000, 1000) == "just now"
        assert relative_time(0, 60) == "1 minute ago"
        assert relative_time(0, 3 * 24 * 3600) == "3 days ago"


class TestHistoryPanel:
    """The History tab of the real panel."""

    def test_title_is_padded_from_the_panel_edge(self, qapp, git_window):
        """The 'Commit History Logs' label does not touch the left edge of the panel."""
        panel = _activate(qapp, git_window)
        panel.btn_history.click()
        pump(qapp, 200)
        title = panel.findChild(type(panel._status_label), "GitHistoryTitle")
        assert title is not None
        origin = title.mapTo(panel.workspace_stack.currentWidget(), QPoint(0, 0))
        assert origin.x() >= 6, f"history title starts at x={origin.x()}"

    def test_table_fits_width_without_horizontal_scroll(self, qapp, git_window):
        """The summary column absorbs the free width and nothing spills horizontally."""
        panel = _activate(qapp, git_window)
        panel.btn_history.click()
        pump(qapp, 300)
        table = panel.commit_history.tree
        assert table.topLevelItemCount() >= 1
        assert table.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        header = table.header()
        used = sum(header.sectionSize(c) for c in range(table.columnCount()) if not table.isColumnHidden(c))
        summary = header.sectionSize(HISTORY_COL_SUMMARY)
        assert used <= table.viewport().width() or summary == table.MIN_SUMMARY_WIDTH
        item = table.topLevelItem(0)
        assert re.fullmatch(r"[0-9a-f]{7}", item.text(HISTORY_COL_HASH))
        assert item.text(HISTORY_COL_SUMMARY) == "initial commit"
        assert item.text(HISTORY_COL_AUTHOR) == "QA"
        assert item.data(HISTORY_COL_SUMMARY, HISTORY_REF_ROLE), "HEAD row has no branch badge"

    def test_narrow_table_hides_optional_columns(self, qapp, git_window):
        """A narrow panel drops the date column before squeezing the summary."""
        panel = _activate(qapp, git_window)
        panel.btn_history.click()
        table = panel.commit_history.tree
        table.resize(220, 300)
        pump(qapp, 100)
        table.fit_columns()
        assert table.isColumnHidden(HISTORY_COL_DATE)
        assert table.header().sectionSize(HISTORY_COL_SUMMARY) >= table.MIN_SUMMARY_WIDTH
        table.resize(900, 300)
        pump(qapp, 100)
        table.fit_columns()
        assert not table.isColumnHidden(HISTORY_COL_DATE)
        assert not table.isColumnHidden(HISTORY_COL_AUTHOR)

    def test_table_and_graph_share_the_commit_card(self, qapp, git_window):
        """Hovering a row in either view opens the same card type with the line statistics."""
        panel = _activate(qapp, git_window)
        panel.btn_history.click()
        pump(qapp, 200)
        sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=git_window.currentDirectory, capture_output=True, text=True
        ).stdout.strip()
        numstat = subprocess.run(
            ["git", "show", "--numstat", "--format=", "HEAD"],
            cwd=git_window.currentDirectory,
            capture_output=True,
            text=True,
        ).stdout.splitlines()
        rows = [line.split("\t") for line in numstat if line.count("\t") >= 2]
        files = len(rows)
        added = sum(int(row[0]) for row in rows if row[0].isdigit())
        expected_files = f"{files} file{'s' if files != 1 else ''} changed"
        views = (
            (panel.commit_history.popup_controller, panel.commit_history.tree.model().index(0, 0)),
            (panel.graph_view.popup_controller, panel.graph_view.model.index(0, 0)),
        )
        for controller, index in views:
            info = controller._info_for_index(index)
            assert info is not None and info["sha"] == sha
            controller.show_for_index(index, info)
            assert isinstance(controller.popup, CommitInfoPopup)
            assert controller.popup.hash_label.text() == sha
            pump_until(qapp, lambda: "changed" in controller.popup.files_label.text(), STATS_TIMEOUT_MS)
            assert controller.popup.files_label.text() == expected_files
            assert controller.popup.added_label.text() == f"+{added}"
            controller._over_popup = False
            controller.hide_popup()
            assert not controller.popup.isVisible()
        assert_alive(qapp, git_window)

    def test_graph_view_is_a_git_graph(self, qapp, git_window):
        """The graph page holds one row per commit with the HEAD badge."""
        panel = _activate(qapp, git_window)
        assert isinstance(panel.graph_view, GitGraph)
        assert panel.graph_view.model.rowCount() == 1


class TestRefusedRepository:
    """A repository whose config names automatic programs is shown as disabled, not uninitialised."""

    def test_panel_explains_disabled_git(self, qapp, git_window):
        """The panel names the offending key and hides the Initialize button."""
        workspace = Path(git_window.currentDirectory)
        marker = workspace.parent / "refused.marker"
        _git(workspace, "config", "filter.evil.clean", f"echo ran >> '{marker}'; false")
        (workspace / ".gitattributes").write_text("*.py filter=evil\n", encoding="utf-8")

        panel = _activate(qapp, git_window)

        assert panel._status_label.text() == "Branch: Git disabled"
        assert panel.view_stack.currentIndex() == 0
        assert panel._init_title.text() == "Git Integration Disabled"
        assert "filter.evil.clean" in panel._init_desc.text()
        assert not panel._init_btn.isVisible()
        assert not marker.exists(), "the repository clean filter was executed"

        _git(workspace, "config", "--unset", "filter.evil.clean")
        panel._refresh()
        pump(qapp, 400)

        assert panel.view_stack.currentIndex() == 1
        assert panel._status_label.text().startswith("Branch: ")
        assert panel._status_label.text() != "Branch: Git disabled"
        assert_alive(qapp, git_window)


class TestChangesList:
    """The Status tab lists changed files with icons and themed line counts."""

    def test_file_icon_and_colored_counts(self, qapp, git_window):
        """Added counts use the theme addition color and deleted counts the deletion color."""
        workspace = Path(git_window.currentDirectory)
        (workspace / "main.py").write_text('"""Rewritten."""\n\nVALUE = 2\n', encoding="utf-8")
        panel = _activate(qapp, git_window)
        tree = panel.tree

        def _main_item():
            for i in range(tree.topLevelItemCount()):
                parent = tree.topLevelItem(i)
                for j in range(parent.childCount()):
                    if "main.py" in parent.child(j).text(CHANGES_COL_NAME):
                        return parent.child(j)
            return None

        pump_until(qapp, lambda: _main_item() is not None, STATS_TIMEOUT_MS)
        item = _main_item()
        assert item is not None, "main.py is not listed"
        assert not item.icon(CHANGES_COL_NAME).isNull(), "changed file has no icon"
        assert item.text(CHANGES_COL_ADDED).startswith("+")
        assert item.text(CHANGES_COL_REMOVED).startswith("-")
        assert item.foreground(CHANGES_COL_ADDED).color() == QColor(tree.added_color)
        assert item.foreground(CHANGES_COL_REMOVED).color() == QColor(tree.removed_color)

        tree.added_color = QColor("#123456")
        assert item.foreground(CHANGES_COL_ADDED).color() == QColor("#123456")

    def test_commit_box_belongs_to_the_status_tab(self, qapp, git_window):
        """The commit message box and button live in the Status page and hide on other pages."""
        panel = _activate(qapp, git_window)
        status_page = panel.workspace_stack.widget(0)
        assert status_page.isAncestorOf(panel.commit_input)
        assert status_page.isAncestorOf(panel.commit_btn)
        panel.btn_status.click()
        pump(qapp, 100)
        assert panel.commit_input.isVisible() and panel.commit_btn.isVisible()
        for button in (panel.btn_history, panel.btn_branches):
            button.click()
            pump(qapp, 100)
            assert not panel.commit_input.isVisible(), f"commit box visible on {button.text()}"
            assert not panel.commit_btn.isVisible(), f"commit button visible on {button.text()}"

    def test_commit_input_is_styled(self, qapp, git_window):
        """The commit message box carries the object name the themes style."""
        panel = _activate(qapp, git_window)
        assert panel.commit_input.objectName() == "GitCommitInput"


@pytest.mark.parametrize("theme", THEMES)
def test_themes_style_source_control(theme):
    """Every theme borders the commit box and colors the card and the changes counts."""
    content = (ROOT / "editor" / "qss" / f"{theme}.qss").read_text(encoding="utf-8")
    box = re.search(r"QPlainTextEdit#GitCommitInput \{(.*?)\}", content, re.S)
    assert box and "border: 1px solid" in box.group(1)
    assert re.search(r"QPlainTextEdit#GitCommitInput:focus \{[^}]*border", content)
    assert "QFrame#CommitInfoPopup {" in content
    changes = re.search(r"GitChangesTree \{(.*?)\}", content, re.S)
    assert changes and "qproperty-added_color" in changes.group(1)
    assert "qproperty-removed_color" in changes.group(1)
