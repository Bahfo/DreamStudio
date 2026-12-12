"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Prompt-X command tests: ``help``, ``commands``, ``count``, ``snfo``, the ``-h`` / ``--help`` option and
unknown commands.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from editor.promptx.engine import HELP, CommandLine


@pytest.fixture
def shell(tmp_path: Path) -> CommandLine:
    """Return a shell rooted at a temporary folder.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        A fresh interpreter.
    """
    return CommandLine(str(tmp_path))


def test_every_command_has_a_handler(shell: CommandLine) -> None:
    """Each listed command has a ``do_<name>`` method."""
    assert set(CommandLine.COMMANDS) == {"help", "commands", "count", "snfo"}
    for name in CommandLine.COMMANDS:
        assert callable(getattr(shell, f"do_{name}"))


@pytest.mark.parametrize("name", sorted(CommandLine.COMMANDS))
@pytest.mark.parametrize("flag", ["-h", "--help"])
def test_help_flag_shows_command_help(shell: CommandLine, name: str, flag: str) -> None:
    """``<command> -h`` and ``help <command>`` return the same help."""
    result = shell.onecmd(f"{name} {flag}")

    assert result.startswith(f"{name} - {CommandLine.COMMANDS[name]}")
    assert f"{name} -h | --help" in result
    assert result == shell.onecmd(f"help {name}")


def test_help_without_argument_returns_banner(shell: CommandLine) -> None:
    """``help`` alone returns the banner."""
    assert shell.onecmd("help") == HELP


def test_help_errors(shell: CommandLine) -> None:
    """Unknown topics and extra arguments are errors."""
    assert shell.onecmd("help erase") == "Error 3: No help available for 'erase'."
    assert shell.onecmd("help count snfo").startswith("Error 2")


def test_commands_lists_every_command(shell: CommandLine) -> None:
    """``commands`` shows every command and its description."""
    result = shell.onecmd("commands")

    for name, description in CommandLine.COMMANDS.items():
        assert name in result and description in result


@pytest.mark.parametrize("name", ["commands", "count", "snfo"])
def test_no_argument_commands_reject_arguments(shell: CommandLine, name: str) -> None:
    """Commands without arguments reject extra tokens."""
    assert shell.onecmd(f"{name} extra") == f"Error 2: {name} takes no arguments. See '{name} --help'."


def test_count_and_snfo(shell: CommandLine) -> None:
    """``count`` and ``snfo`` report the lines entered before them."""
    shell.onecmd("help")
    shell.onecmd("nope")

    assert shell.onecmd("count") == "Number of commands: 2 per this session."
    assert "Number of commands typed: 3." in shell.onecmd("snfo")


def test_unknown_and_malformed_lines(shell: CommandLine) -> None:
    """Unknown commands and unclosed quotes are errors; empty lines do nothing."""
    assert shell.onecmd("quit") == (
        "Error 1: Unknown command 'quit'. Type 'commands' to list the available commands."
    )
    assert shell.onecmd('help "count').startswith("Error 4")
    assert shell.onecmd("   ") is None
    assert shell.onecmd("HELP COUNT") == shell.onecmd("count -h")
