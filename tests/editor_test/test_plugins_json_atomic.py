"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

``plugins.json`` persistence tests: the file holds the user's plugin enable/disable choices, so a write
that fails part-way must leave the previous file intact rather than truncated.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from editor.Ironica.plugins import registration


@pytest.fixture
def plugins_json(tmp_path: Path, monkeypatch) -> Path:
    """Point ``plugins.json`` at a temporary file holding a known configuration."""
    path = tmp_path / "plugins" / "plugins.json"
    path.parent.mkdir()
    path.write_text(json.dumps({"version": 1, "plugins": {"python": {"enabled": False}}}), encoding="utf-8")
    monkeypatch.setattr(registration, "_PLUGINS_JSON_PATH", path)
    return path


def test_failed_write_keeps_the_previous_file(plugins_json: Path) -> None:
    """A configuration that cannot be serialised leaves the old file untouched."""
    before = plugins_json.read_text(encoding="utf-8")

    with pytest.raises(TypeError):
        registration._persist_plugins_config({"version": 1, "plugins": {"broken": object()}})

    assert plugins_json.read_text(encoding="utf-8") == before
    assert [p.name for p in plugins_json.parent.iterdir()] == ["plugins.json"]


def test_successful_write_replaces_the_file(plugins_json: Path) -> None:
    """A valid configuration replaces the file completely."""
    registration._persist_plugins_config({"version": 1, "plugins": {"cpp": {"enabled": True}}})

    assert json.loads(plugins_json.read_text(encoding="utf-8")) == {
        "version": 1,
        "plugins": {"cpp": {"enabled": True}},
    }
