"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Dependency-declaration tests: the requirement files must be readable by pip on every platform, pin every
package, keep Windows-only packages behind a marker, and keep test/packaging tools out of the runtime set.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from packaging.requirements import Requirement

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_WINDOWS_ONLY = {"pywinpty", "pywin32-ctypes", "pefile"}
_DEV_ONLY = {"pytest", "pluggy", "iniconfig", "pyinstaller", "pyinstaller-hooks-contrib", "altgraph"}
_UNUSED = {"pyqt5", "pyqt5-qt5", "pyqt5-sip", "playwright", "pyee", "greenlet"}


def _requirements(name: str) -> list[Requirement]:
    """Parse the requirement lines of *name* (comments and ``-r`` includes skipped)."""
    text = (_PROJECT_ROOT / name).read_bytes().decode("utf-8")
    assert "\r" not in text, f"{name} must use LF line endings"
    lines = [line.strip() for line in text.splitlines()]
    return [Requirement(line) for line in lines if line and not line.startswith(("#", "-r"))]


def _canonical(requirement: Requirement) -> str:
    return re.sub(r"[-_.]+", "-", requirement.name).lower()


@pytest.mark.parametrize("name", ["requirements.txt", "requirements-dev.txt"])
def test_every_requirement_is_pinned(name: str) -> None:
    """Every line is an exact ``==`` pin that ``packaging`` (and therefore pip) can parse."""
    for requirement in _requirements(name):
        specifiers = list(requirement.specifier)
        assert len(specifiers) == 1 and specifiers[0].operator == "==", str(requirement)


@pytest.mark.parametrize("name", ["requirements.txt", "requirements-dev.txt"])
def test_windows_only_packages_have_a_marker(name: str) -> None:
    """Windows-only packages never install on Linux or macOS."""
    for requirement in _requirements(name):
        if _canonical(requirement) in _WINDOWS_ONLY:
            assert requirement.marker is not None, str(requirement)
            assert requirement.marker.evaluate({"sys_platform": "win32"})
            assert not requirement.marker.evaluate({"sys_platform": "linux"})


def test_runtime_set_excludes_tools_and_unused_packages() -> None:
    """The runtime file holds neither test/packaging tools nor the unused Qt5/Playwright stack."""
    names = {_canonical(requirement) for requirement in _requirements("requirements.txt")}

    assert not names & _DEV_ONLY
    assert not names & _UNUSED
    assert {"pyqt6", "gitpython", "jedi", "ruff", "black"} <= names


def test_dev_file_includes_the_runtime_set() -> None:
    """``requirements-dev.txt`` installs the runtime set plus the tools."""
    text = (_PROJECT_ROOT / "requirements-dev.txt").read_text(encoding="utf-8")
    names = {_canonical(requirement) for requirement in _requirements("requirements-dev.txt")}

    assert "-r requirements.txt" in text.splitlines()
    assert {"pytest", "pyinstaller"} <= names
