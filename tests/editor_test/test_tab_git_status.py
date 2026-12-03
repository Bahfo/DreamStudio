"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tests that editor tabs are coloured by the git status of their files.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from PyQt6.QtGui import QColor

_GIT_ENV = {
    "GIT_AUTHOR_NAME": "QA",
    "GIT_AUTHOR_EMAIL": "qa@example.com",
    "GIT_COMMITTER_NAME": "QA",
    "GIT_COMMITTER_EMAIL": "qa@example.com",
}


def _git(repo: Path, *args: str) -> None:
    """Run one git command inside *repo*."""
    env = dict(os.environ, HOME=str(repo), **_GIT_ENV)
    subprocess.run(["git", *args], cwd=repo, env=env, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """Return a repository with committed ``tracked.py`` and ``clean.py``."""
    (tmp_path / "tracked.py").write_text("a = 1\n", encoding="utf-8")
    (tmp_path / "clean.py").write_text("c = 1\n", encoding="utf-8")
    _git(tmp_path, "init")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-m", "initial")
    return tmp_path


@pytest.fixture
def tabs_for(qapp):
    """Return a factory hosting editors for *paths* in the IDE tab bar."""
    from PyQt6.QtWidgets import QTabWidget

    from editor.Ironica.code_editor import CodeEditor
    from editor.widgets.QDreamTabEditor import DreamStudioIDETabBar

    widgets = []

    def make(paths):
        tabs = QTabWidget()
        bar = DreamStudioIDETabBar(tabs)
        tabs.setTabBar(bar)
        tabs.tab_file_path = lambda index: tabs.widget(index).current_file_path
        for path in paths:
            editor = CodeEditor()
            editor.load_from_file(str(path))
            tabs.addTab(editor, path.name)
        tabs.resize(600, 200)
        tabs.show()
        qapp.processEvents()
        widgets.append(tabs)
        return tabs, bar

    yield make
    for tabs in widgets:
        tabs.hide()
        tabs.deleteLater()
    qapp.processEvents()


def _apply_real_status(bar, repo_path: Path) -> None:
    """Feed the bar the snapshot git reports for *repo_path*."""
    from git import Repo

    from editor.utils.git_control.git_control import get_status_map

    repo = Repo(repo_path)
    bar.apply_git_statuses(repo.working_dir, get_status_map(repo))


def _title_has_colour(bar, index: int, colour: QColor) -> bool:
    """Return whether tab *index*'s title area contains pixels close to *colour*."""
    image = bar.grab().toImage()
    rect = bar.tabRect(index)
    for x in range(rect.left(), rect.right()):
        for y in range(rect.top(), rect.bottom()):
            pixel = QColor(image.pixel(x, y))
            if (
                abs(pixel.red() - colour.red()) < 12
                and abs(pixel.green() - colour.green()) < 12
                and abs(pixel.blue() - colour.blue()) < 12
            ):
                return True
    return False


class TestGitStatusKinds:
    """The tab bar classifies each tab from the repository status."""

    def test_modified_new_and_clean_files(self, qapp, repo, tabs_for):
        """Modified is orange-kind, untracked is added-kind, unchanged has none."""
        (repo / "tracked.py").write_text("a = 2\n", encoding="utf-8")
        (repo / "fresh.py").write_text("n = 1\n", encoding="utf-8")
        _tabs, bar = tabs_for([repo / "tracked.py", repo / "fresh.py", repo / "clean.py"])

        _apply_real_status(bar, repo)

        assert [bar.git_status_kind(i) for i in range(3)] == ["modified", "added", None]

    def test_staged_new_file_is_added(self, qapp, repo, tabs_for):
        """A newly created file stays green after ``git add``."""
        (repo / "fresh.py").write_text("n = 1\n", encoding="utf-8")
        _git(repo, "add", "fresh.py")
        _tabs, bar = tabs_for([repo / "fresh.py"])

        _apply_real_status(bar, repo)

        assert bar.git_status_kind(0) == "added"

    def test_committing_clears_the_mark(self, qapp, repo, tabs_for):
        """After a commit the tab returns to its normal colour."""
        (repo / "tracked.py").write_text("a = 2\n", encoding="utf-8")
        _tabs, bar = tabs_for([repo / "tracked.py"])
        _apply_real_status(bar, repo)
        assert bar.git_status_kind(0) == "modified"

        _git(repo, "commit", "-am", "update")
        _apply_real_status(bar, repo)

        assert bar.git_status_kind(0) is None

    def test_empty_snapshot_clears_every_mark(self, qapp, repo, tabs_for):
        """Leaving the repository removes all git colouring."""
        (repo / "tracked.py").write_text("a = 2\n", encoding="utf-8")
        _tabs, bar = tabs_for([repo / "tracked.py"])
        _apply_real_status(bar, repo)

        bar.apply_git_statuses("", {})

        assert bar.git_status_kind(0) is None


class TestGitStatusPainting:
    """Titles are painted in the themed git colours."""

    def test_titles_use_modified_and_added_colours(self, qapp, repo, tabs_for):
        """Modified titles are orange and new-file titles are green."""
        (repo / "tracked.py").write_text("a = 2\n", encoding="utf-8")
        (repo / "fresh.py").write_text("n = 1\n", encoding="utf-8")
        _tabs, bar = tabs_for([repo / "tracked.py", repo / "fresh.py", repo / "clean.py"])
        _apply_real_status(bar, repo)

        assert _title_has_colour(bar, 0, bar.git_modified_color)
        assert _title_has_colour(bar, 1, bar.git_added_color)
        assert not _title_has_colour(bar, 2, bar.git_modified_color)
        assert not _title_has_colour(bar, 2, bar.git_added_color)

    def test_deleted_mark_wins_over_git_colour(self, qapp, repo, tabs_for):
        """A deleted modified file shows the red strike-out, not orange."""
        (repo / "tracked.py").write_text("a = 2\n", encoding="utf-8")
        tabs, bar = tabs_for([repo / "tracked.py"])
        _apply_real_status(bar, repo)
        tabs.widget(0).set_file_deleted(True)

        assert _title_has_colour(bar, 0, bar.deleted_color)
        assert not _title_has_colour(bar, 0, bar.git_modified_color)
