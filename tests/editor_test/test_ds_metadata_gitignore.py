"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Regression tests for the ``.ds`` workspace footprint in git repositories: generated C++ caches are
ignored through ``.ds/.gitignore``, shared metadata stays committable, and opening a workspace no
longer writes ``.ds/pyproject.toml``.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from editor.utils.solution import paths

_GIT = shutil.which("git")


def _git(root: Path, *args: str) -> str:
    """Run git in *root* with a throwaway identity and return its stdout.

    Args:
        root: Repository directory.
        args: Git arguments.

    Returns:
        The command's standard output.
    """
    env = {
        "GIT_AUTHOR_NAME": "QA",
        "GIT_AUTHOR_EMAIL": "qa@example.com",
        "GIT_COMMITTER_NAME": "QA",
        "GIT_COMMITTER_EMAIL": "qa@example.com",
        "HOME": str(root),
        "PATH": os.environ.get("PATH", ""),
    }
    result = subprocess.run(
        [_GIT, *args], cwd=root, env=env, check=True, capture_output=True, text=True
    )
    return result.stdout


class TestEnsureDsGitignore:
    """``ensure_ds_gitignore`` writes the ignore file only where it belongs."""

    def test_skips_workspace_without_ds_directory(self, tmp_path: Path) -> None:
        """A plain folder gains no ``.ds`` directory."""
        assert paths.ensure_ds_gitignore(str(tmp_path)) is False
        assert not (tmp_path / paths.DS_DIR).exists()

    def test_writes_ignore_file_into_existing_ds(self, tmp_path: Path) -> None:
        """An existing ``.ds`` directory receives the generated ignore rules."""
        (tmp_path / paths.DS_DIR).mkdir()
        assert paths.ensure_ds_gitignore(str(tmp_path)) is True
        content = (tmp_path / paths.DS_DIR / paths.DS_GITIGNORE_FILENAME).read_text(
            encoding="utf-8"
        )
        assert content == paths.DS_GITIGNORE_CONTENT

    def test_keeps_user_edits(self, tmp_path: Path) -> None:
        """An ignore file the user changed is never overwritten."""
        ignore = tmp_path / paths.DS_DIR / paths.DS_GITIGNORE_FILENAME
        ignore.parent.mkdir()
        ignore.write_text("custom\n", encoding="utf-8")
        assert paths.ensure_ds_gitignore(str(tmp_path)) is True
        assert ignore.read_text(encoding="utf-8") == "custom\n"

    def test_cpp_directories_write_ignore_file(self, tmp_path: Path) -> None:
        """Creating the C++ cache directories also writes the ignore file."""
        paths.cpp_index_dir(str(tmp_path), ensure=True)
        assert (tmp_path / paths.DS_DIR / paths.DS_GITIGNORE_FILENAME).is_file()


@pytest.mark.skipif(_GIT is None, reason="git executable not available")
class TestCleanRepositoryStaysClean:
    """Generated ``.ds`` artefacts never show up as repository changes."""

    def test_generated_caches_are_ignored(self, tmp_path: Path) -> None:
        """Symbol index, compile database and PCH files are invisible to git."""
        (tmp_path / "main.cpp").write_text(
            "int main() { return 0; }\n", encoding="utf-8"
        )
        _git(tmp_path, "init")
        _git(tmp_path, "add", "-A")
        _git(tmp_path, "commit", "-m", "initial")

        root = str(tmp_path)
        paths.cpp_index_dir(root, ensure=True)
        Path(paths.cpp_symbol_index_path(root)).write_bytes(b"sqlite")
        Path(paths.compile_commands_path(root)).write_text("[]", encoding="utf-8")
        Path(paths.compile_flags_path(root)).write_text(
            "-std=c++20\n", encoding="utf-8"
        )

        assert _git(tmp_path, "status", "--porcelain", "--untracked-files=all") == ""

    def test_shared_metadata_stays_visible(self, tmp_path: Path) -> None:
        """Solution metadata outside ``cpp/`` remains committable."""
        _git(tmp_path, "init")
        paths.cpp_dir(str(tmp_path), ensure=True)
        (tmp_path / paths.DS_DIR / paths.SOLUTION_FILE).write_text(
            "name: qa\n", encoding="utf-8"
        )

        status = _git(tmp_path, "status", "--porcelain", "--untracked-files=all")
        assert f"{paths.DS_DIR}/{paths.SOLUTION_FILE}" in status
        assert paths.DS_GITIGNORE_FILENAME not in status


class TestPyprojectIsLazy:
    """Workspace analysis no longer writes ``.ds/pyproject.toml``."""

    def test_scanner_does_not_create_pyproject(self) -> None:
        """The workspace scanner leaves the analysis config to the user."""
        source = (
            Path(paths.__file__).resolve().parents[2] / "debugger/problems/scanning.py"
        )
        assert "ensure_pyproject" not in source.read_text(encoding="utf-8")

    def test_missing_pyproject_falls_back_to_defaults(self, tmp_path: Path) -> None:
        """Without the file, ruff and pyright use the default exclude list."""
        from editor.utils.solution.pyproject_config import (
            get_pyright_excludes,
            get_ruff_excludes,
        )

        expected = sorted(paths.DEFAULT_EXCLUDES)
        assert get_ruff_excludes(str(tmp_path)) == expected
        assert get_pyright_excludes(str(tmp_path)) == expected
        assert not (tmp_path / paths.DS_DIR).exists()
