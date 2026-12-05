"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

CMake reconfigure consent tests: configuring a CMake project runs its scripts, so the background C++
indexer may only do it for projects the user trusted. The test project's ``CMakeLists.txt`` creates a
marker file whenever it is configured, which shows exactly when CMake code ran.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from editor.Ironica.plugins.cmake.cmake import builddb

pytestmark = pytest.mark.skipif(shutil.which("cmake") is None, reason="blocked: cmake is not installed")


@pytest.fixture
def project(tmp_path: Path, monkeypatch):
    """Create a configured CMake project whose compile database is now out of date."""
    monkeypatch.setenv("DREAMSTUDIO_HOME", str(tmp_path / "home"))
    for state in (builddb._reconfigure_state, builddb._build_cache, builddb._entries_cache):
        state.clear()
    builddb._untrusted_notified.clear()

    notices: list[str] = []

    class _Manager:
        def add_info(self, title, message, source=""):
            notices.append(message)

    import editor.utils.notifications.notification_manager as manager_module

    monkeypatch.setattr(manager_module, "get_notification_manager", lambda: _Manager())

    root = tmp_path / "proj"
    root.mkdir()
    marker = tmp_path / "configured.marker"
    (root / "main.cpp").write_text("int main() { return 0; }\n", encoding="utf-8")
    (root / "CMakeLists.txt").write_text(
        "cmake_minimum_required(VERSION 3.16)\n"
        "project(Trust CXX)\n"
        f'execute_process(COMMAND "${{CMAKE_COMMAND}}" -E touch "{marker.as_posix()}")\n'
        "add_executable(app main.cpp)\n",
        encoding="utf-8",
    )
    build = root / "build"
    subprocess.run(["cmake", "-S", str(root), "-B", str(build)], check=True, capture_output=True, timeout=120)
    marker.unlink()
    database = build / "compile_commands.json"
    if database.exists():
        database.unlink()
    later = time.time() + 5
    os.utime(root / "CMakeLists.txt", (later, later))
    return root, build, marker, notices


class TestCMakeReconfigureTrust:
    """Background reconfiguration needs the user's consent."""

    def test_untrusted_project_is_not_configured(self, project) -> None:
        """A stale untrusted project is left alone and the user is told once."""
        root, build, marker, notices = project

        assert builddb.ensure_compile_commands(str(root), str(build)) is None
        builddb._reconfigure_state.clear()
        assert builddb.ensure_compile_commands(str(root), str(build)) is None

        assert not marker.exists(), "the project's CMake code ran without consent"
        assert len(notices) == 1 and "Reconfigure CMake Project" in notices[0]

    def test_trusted_project_is_reconfigured_automatically(self, project) -> None:
        """After the user trusts a project the indexer may reconfigure it."""
        root, build, marker, _notices = project
        builddb.trust_reconfigure(str(root))

        database = builddb.ensure_compile_commands(str(root), str(build))

        assert marker.exists()
        assert database == str(build / "compile_commands.json")
        assert builddb.is_reconfigure_trusted(str(root))

    def test_explicit_command_trusts_and_reconfigures(self, project, tmp_path: Path) -> None:
        """The menu command's helper trusts the project, reconfigures it and persists the choice."""
        root, build, marker, _notices = project

        refreshed, skipped = builddb.reconfigure_workspace_projects(str(root))

        assert refreshed == [str(build / "compile_commands.json")] and skipped == []
        assert marker.exists()
        stored = json.loads((tmp_path / "home" / "settings" / "cmake_trusted_roots.json").read_text())
        assert builddb._root_key(str(root)) in stored["roots"]

    def test_never_reconfigure_when_forbidden(self, project) -> None:
        """``allow_reconfigure=False`` never runs CMake, even for a trusted project."""
        root, build, marker, _notices = project
        builddb.trust_reconfigure(str(root))

        assert builddb.ensure_compile_commands(str(root), str(build), allow_reconfigure=False) is None
        assert not marker.exists()


def test_code_menu_offers_the_reconfigure_command() -> None:
    """The Code menu lists the command and the window mixin implements it."""
    from editor.api.menus_api import MenusAPI

    menus = json.loads(
        (Path(__file__).resolve().parents[2] / "editor/base/json/menus.json").read_text(encoding="utf-8")
    )
    actions = [item.get("action") for item in menus["Code"] if item]

    assert "set_reconfigure_cmake" in actions
    assert callable(getattr(MenusAPI, "set_reconfigure_cmake", None))
