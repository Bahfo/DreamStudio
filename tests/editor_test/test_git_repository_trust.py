"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Git hardening tests: background status scans and the commit hover statistics must never run programs
named by a repository's own ``.git/config``. Every attack command below only appends to a marker file,
so a regression is detected by the marker existing.
"""

from __future__ import annotations

import os
import shlex
import subprocess
from pathlib import Path

import pytest

from editor.utils.git_control import git_control
from editor.utils.git_control.commit_popup import compute_commit_stats


def _git(repo: Path, *args: str) -> str:
    """Run git in *repo* with an isolated identity and home folder.

    Args:
        repo: Repository directory.
        args: Git arguments.

    Returns:
        Standard output of the command.
    """
    env = {
        **os.environ,
        "HOME": str(repo.parent),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "QA",
        "GIT_AUTHOR_EMAIL": "qa@example.com",
        "GIT_COMMITTER_NAME": "QA",
        "GIT_COMMITTER_EMAIL": "qa@example.com",
    }
    return subprocess.run(
        ["git", *args], cwd=repo, env=env, check=True, capture_output=True, text=True
    ).stdout


@pytest.fixture
def repo(tmp_path: Path, monkeypatch) -> Path:
    """Create a repository with one commit and one modified tracked file."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    path = tmp_path / "repo"
    path.mkdir()
    _git(path, "init", "-q")
    (path / "a.txt").write_text("one\n", encoding="utf-8")
    _git(path, "add", "a.txt")
    _git(path, "commit", "-qm", "first")
    (path / "a.txt").write_text("one\ntwo\n", encoding="utf-8")
    _git(path, "commit", "-qam", "second")
    (path / "a.txt").write_text("one\ntwo\nthree\n", encoding="utf-8")
    return path


def _attack(marker: Path) -> str:
    """Return a shell command that records its execution in *marker* and fails."""
    return f"echo ran >> {shlex.quote(str(marker))}; false"


class TestRepositoryTrust:
    """Repository-defined programs are neutralised or the repository is refused."""

    def test_fsmonitor_hook_is_never_started(self, repo: Path, tmp_path: Path) -> None:
        """A repository ``core.fsmonitor`` command does not run during the status scan."""
        marker = tmp_path / "fsmonitor.marker"
        _git(repo, "config", "core.fsmonitor", _attack(marker))

        opened = git_control.return_repository(str(repo))
        statuses = git_control.get_status_map(opened)
        changed = git_control.get_changed_files(opened)

        assert statuses == {"a.txt": "M"}
        assert [entry["path"] for entry in changed] == ["a.txt"]
        assert not marker.exists(), "core.fsmonitor from the repository config was executed"

    @pytest.mark.parametrize(
        ("key", "attributes"),
        [
            ("filter.evil.clean", "a.txt filter=evil\n"),
            ("diff.evil.textconv", "a.txt diff=evil\n"),
            ("diff.evil.command", "a.txt diff=evil\n"),
            ("diff.external", ""),
        ],
    )
    def test_repository_defining_automatic_commands_is_refused(
        self, repo: Path, tmp_path: Path, key: str, attributes: str
    ) -> None:
        """A repository whose config names filter or diff programs is not opened at all."""
        marker = tmp_path / "attack.marker"
        _git(repo, "config", key, _attack(marker))
        if attributes:
            (repo / ".gitattributes").write_text(attributes, encoding="utf-8")

        assert git_control.return_repository(str(repo)) is None
        reason = git_control.blocked_reason_for_path(str(repo))
        assert reason is not None and key in reason
        assert not marker.exists()

    def test_included_config_file_is_inspected(self, repo: Path, tmp_path: Path) -> None:
        """A dangerous key hidden in an ``include.path`` file still blocks the repository."""
        included = tmp_path / "extra.gitconfig"
        included.write_text(f"[filter \"evil\"]\n\tclean = {_attack(tmp_path / 'm')}\n", encoding="utf-8")
        _git(repo, "config", "include.path", str(included))

        assert git_control.return_repository(str(repo)) is None
        assert "filter.evil.clean" in (git_control.blocked_reason_for_path(str(repo)) or "")

    def test_git_lfs_filters_are_trusted(self, repo: Path) -> None:
        """The filter drivers Git LFS installs do not block a repository."""
        _git(repo, "config", "filter.lfs.clean", "git-lfs clean -- %f")
        _git(repo, "config", "filter.lfs.process", "git-lfs filter-process")

        assert git_control.return_repository(str(repo)) is not None
        assert git_control.blocked_reason_for_path(str(repo)) is None

    def test_block_reason_follows_config_changes(self, repo: Path, tmp_path: Path) -> None:
        """Removing the dangerous key lifts the block (the cache follows the config file)."""
        _git(repo, "config", "diff.external", _attack(tmp_path / "m"))
        assert git_control.return_repository(str(repo)) is None

        _git(repo, "config", "--unset", "diff.external")

        assert git_control.return_repository(str(repo)) is not None

    def test_commit_statistics_ignore_repository_diff_programs(self, repo: Path, tmp_path: Path) -> None:
        """The hover-card statistics never run ``diff.external`` or textconv drivers."""
        marker = tmp_path / "stats.marker"
        _git(repo, "config", "diff.external", _attack(marker))
        _git(repo, "config", "diff.evil.textconv", _attack(marker))
        (repo / ".gitattributes").write_text("a.txt diff=evil\n", encoding="utf-8")
        head = _git(repo, "rev-parse", "HEAD").strip()
        parent = _git(repo, "rev-parse", "HEAD~1").strip()
        root = _git(repo, "rev-parse", "HEAD~1").strip()

        assert compute_commit_stats(str(repo), head, [parent]) == {"files": 1, "added": 1, "removed": 0}
        assert compute_commit_stats(str(repo), root, []) == {"files": 1, "added": 1, "removed": 0}
        assert not marker.exists()


class TestSafeGitEnvironment:
    """The forced configuration is appended to whatever the caller already set."""

    def test_entries_are_appended_after_existing_ones(self) -> None:
        """Existing ``GIT_CONFIG_COUNT`` entries keep their slots."""
        env = git_control.safe_git_environment(
            {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "x.y", "GIT_CONFIG_VALUE_0": "1"}
        )

        assert env == {
            "GIT_CONFIG_COUNT": "2",
            "GIT_CONFIG_KEY_1": "core.fsmonitor",
            "GIT_CONFIG_VALUE_1": "false",
        }

    def test_command_line_form(self) -> None:
        """The ``-c`` form carries the same settings."""
        assert git_control.safe_git_args() == ["-c", "core.fsmonitor=false"]
