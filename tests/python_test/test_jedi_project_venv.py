"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tests that Jedi resolves code against the project's own virtualenv, not DreamStudio's.
"""

from __future__ import annotations

import glob
import subprocess
import sys
from pathlib import Path

import pytest

from editor.Ironica.plugins.python.domain_models import PythonContext
from editor.Ironica.plugins.python.jedi_adapter import (
    JediAdapter,
    _cached_project,
    find_project_interpreter,
    project_for_path,
)


def _base_python() -> str:
    """Return a Python able to create a virtualenv outside the IDE's own venv."""
    return getattr(sys, "_base_executable", None) or sys.executable


@pytest.fixture(scope="module")
def project(tmp_path_factory) -> Path:
    """Create a project with a real ``.venv`` holding a module only it provides."""
    root = tmp_path_factory.mktemp("venv_project")
    subprocess.run(
        [_base_python(), "-m", "venv", "--without-pip", str(root / ".venv")],
        check=True,
        capture_output=True,
    )
    site = glob.glob(str(root / ".venv" / "lib" / "python*" / "site-packages"))
    if not site:
        site = glob.glob(str(root / ".venv" / "Lib" / "site-packages"))
    Path(site[0], "venv_only_lib.py").write_text(
        'def shout(text: str) -> str:\n    """Return *text* upper-cased."""\n'
        "    return text.upper()\n",
        encoding="utf-8",
    )
    (root / "pkg").mkdir()
    return root


@pytest.fixture(autouse=True)
def _fresh_projects():
    """Do not let cached Jedi projects leak between tests."""
    _cached_project.cache_clear()
    yield
    _cached_project.cache_clear()


def _complete(file_path: Path, source: str, root: Path | None) -> set[str]:
    """Return completion names at the end of *source*."""
    lines = source.split("\n")
    context = PythonContext(
        source_code=source,
        line=len(lines),
        column=len(lines[-1]),
        file_path=str(file_path),
        project_root=str(root) if root else None,
    )
    return {item.text for item in JediAdapter().get_completions(context)}


class TestInterpreterDiscovery:
    """The project virtualenv is found from any folder inside the project."""

    def test_found_from_a_nested_folder(self, project):
        """A file deep inside the project uses the root ``.venv``."""
        interpreter = find_project_interpreter(str(project / "pkg"), str(project))

        assert interpreter is not None
        assert Path(interpreter).parent.parent == project / ".venv"

    def test_plain_folder_without_venv_is_ignored(self, tmp_path, monkeypatch):
        """No venv and no activated environment means Jedi's default."""
        monkeypatch.delenv("VIRTUAL_ENV", raising=False)

        assert find_project_interpreter(str(tmp_path), str(tmp_path)) is None

    def test_ide_own_activated_env_is_not_used(self, tmp_path, monkeypatch):
        """``$VIRTUAL_ENV`` pointing at DreamStudio's own environment is skipped."""
        monkeypatch.setenv("VIRTUAL_ENV", sys.prefix)

        assert find_project_interpreter(str(tmp_path), str(tmp_path)) is None

    def test_unsaved_buffer_has_no_project(self):
        """An untitled buffer with no root is analysed with Jedi's defaults."""
        assert project_for_path(None, None) is None


class TestCompletionsUseTheProjectVenv:
    """Completions see the project's packages and not DreamStudio's."""

    def test_package_from_project_venv_completes(self, project):
        """A module installed only in the project venv is offered."""
        names = _complete(
            project / "pkg" / "main.py", "import venv_only_lib\nvenv_only_lib.sh", project
        )

        assert "shout" in names

    def test_ide_packages_are_not_visible(self, project):
        """PyQt6 lives in DreamStudio's venv, not the project's, so it is not offered."""
        names = _complete(project / "pkg" / "main.py", "import PyQ", project)

        assert "PyQt6" not in names
