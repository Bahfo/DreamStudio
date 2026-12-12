"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Prompt-X interpreter: parses one command line at a time and returns the command's output as text.
"""

import shlex

from editor import *

logger = logging.getLogger(__name__)

HELP = r"""
DREAMSTUDIO IDE — PROMPT-X INTERACTIVE SHELL
(C) Gizmo Microsystems

• Display help documentation:              help
• Display help of one command:             help <command>   or   <command> -h
• List every available command:            commands

NOTE:
All command inputs are processed sequentially by the terminal's core
interpreter. Invalid or malformed syntax may result in undefined
behavior or ignored operations.

A DreamStudio commands shell powered by command-type language 'Prompt-X'.
Prompt-X is a one-line shell command language for executing various
system level commands, and various input/output user commands.
"""


class CommandLine(cmd.Cmd):
    """Prompt-X command interpreter built on :class:`cmd.Cmd`.

    Lines are split with ``shlex``. Every command accepts ``-h`` / ``--help``. Commands return their output
    instead of printing it.

    Attributes:
        COMMANDS: Every command name and its one-line description.
        currentDirectory: The shell's working directory.
        prompt: The prompt text shown before each command line.
    """

    COMMANDS: dict[str, str] = {
        "commands": "Lists every available command",
        "count": "Shows how many commands were entered in this session",
        "help": "Displays the shell help, or the help of one command",
        "snfo": "Shows information about this Prompt-X session",
    }

    def __init__(self, currentDir: str, stdout: Optional[TextIO] = None) -> None:
        """Create an interpreter rooted at *currentDir*.

        Args:
            currentDir: The initial working directory.
            stdout: Stream handed to :class:`cmd.Cmd`; Prompt-X commands never write to it.
        """
        super().__init__(stdout=stdout)

        self.currentDirectory = currentDir
        self.sessionDateTime = datetime.datetime.now()
        self.prompt = f"{self.currentDirectory}$ "
        self.longest_time_of_command = 0.0
        self.commandsCounter = 0
        self.elapsed_time = 0.0
        self.timer = time.perf_counter()
        self._history: list[str] = []
        self._history_index = 0

    def preloop(self) -> None:
        """
        Called once before terminal initialization and interactive commands loop.

        It initializes the PROMPT-X Session, clears previous session variables, initializing logging, and
        displaying startup information.
        """

    def precmd(self, line: str) -> str:
        """
        Called before each command is parsed.

        Checks for command aliases, inputs normalization, commands filtering and logging, and pre-execution
        validation.
        """
        self.timer = time.perf_counter()
        return line

    def postcmd(self, stop: bool, line: str) -> bool:
        """
        Called after end of a command.
        """
        self.commandsCounter += 1
        self.elapsed_time = time.perf_counter() - self.timer

        if self.elapsed_time > self.longest_time_of_command:
            self.longest_time_of_command = self.elapsed_time

        return stop

    def postloop(self) -> None:
        """
        Called once at the end of a user session in PROMPT-X.
        """

    def onecmd(self, line: str) -> Optional[str]:
        """Run one command line; ``precmd`` and ``postcmd`` run around it.

        Args:
            line: The command line as typed.

        Returns:
            The command's output, or ``None`` for an empty line.
        """
        line = line.strip()
        if not line:
            return None
        self._history.append(line)
        self._history_index = len(self._history)

        line = self.precmd(line)
        try:
            try:
                tokens = shlex.split(line)
            except ValueError as exc:
                return f"Error 4: Cannot parse the command line: {exc}."
            name, args = tokens[0].lower(), tokens[1:]
            if name not in self.COMMANDS:
                return self.default(tokens[0])
            if "-h" in args or "--help" in args:
                return self._command_help(name)
            return getattr(self, f"do_{name}")(args)
        finally:
            self.postcmd(False, line)

    def default(self, line: str) -> str:
        """Report a command that does not exist.

        Args:
            line: The unknown command name.

        Returns:
            An error line.
        """
        return f"Error 1: Unknown command '{line}'. Type 'commands' to list the available commands."

    def _command_help(self, name: str) -> str:
        """Build the help of one command.

        Args:
            name: A name from ``COMMANDS``.

        Returns:
            The help text.
        """
        usage = "help [<command>]" if name == "help" else name
        return f"{name} - {self.COMMANDS[name]}\n\nUsage:\n    {usage}\n    {name} -h | --help"

    def _no_arguments(self, name: str, args: list[str]) -> Optional[str]:
        """Reject arguments given to a command that takes none.

        Args:
            name: The command name.
            args: The tokens after the name.

        Returns:
            An error line, or ``None`` when *args* is empty.
        """
        if args:
            return f"Error 2: {name} takes no arguments. See '{name} --help'."
        return None

    def do_help(self, args: list[str]) -> str:
        """Show the shell help, or the help of one command.

        Args:
            args: Optional single command name.

        Returns:
            The help text, or an error line.
        """
        if not args:
            return HELP
        if len(args) > 1:
            return "Error 2: help takes at most one command name. See 'help --help'."
        name = args[0].lower()
        if name not in self.COMMANDS:
            return f"Error 3: No help available for '{args[0]}'."
        return self._command_help(name)

    def do_commands(self, args: list[str]) -> str:
        """List every available command.

        Args:
            args: Must be empty.

        Returns:
            The command list, or an error line.
        """
        error = self._no_arguments("commands", args)
        if error:
            return error
        lines = [
            f"    {name:<12}{description}"
            for name, description in sorted(self.COMMANDS.items())
        ]
        return "All Available Commands:\n" + "\n".join(lines)

    def do_count(self, args: list[str]) -> str:
        """
        Should display the number of commands entered in this session.

        Doesn't count how many `clear` commands are used since `clear` isn't a native PROMPT-X command.
        """
        error = self._no_arguments("count", args)
        if error:
            return error
        return f"Number of commands: {self.commandsCounter} per this session."

    def do_snfo(self, args: list[str]) -> str:
        """
        Displays this PROMPT-X session information.

        Should return the elapsed time of longest command, per-session number of commands, date, time, etc.
        """
        error = self._no_arguments("snfo", args)
        if error:
            return error
        return (
            "Per Session PROMPT-X Information: \n"
            f"Number of commands typed: {self.commandsCounter}.\n"
            f"Longest execution time: {self.longest_time_of_command} seconds.\n"
            f"Time and Date of Session Start: {self.sessionDateTime}.\n"
            f"Time and Date Now: {datetime.datetime.now()}."
        )

    def get_previous_command(self) -> str:
        """Step back through the history (Up arrow).

        Returns:
            The previous command, or ``""`` when there is none.
        """
        if self._history and self._history_index > 0:
            self._history_index -= 1
            return self._history[self._history_index]
        return ""

    def get_next_command(self) -> str:
        """Step forward through the history (Down arrow).

        Returns:
            The next command, or ``""`` past the newest entry.
        """
        if self._history_index < len(self._history) - 1:
            self._history_index += 1
            return self._history[self._history_index]
        self._history_index = len(self._history)
        return ""

    def set_directory(self, path: str) -> str:
        """Point this shell's working directory at *path* (no ``os.chdir``).

        Args:
            path: The new working directory.

        Returns:
            A message describing the change.
        """
        path = os.path.join(self.currentDirectory, os.path.expanduser(path))
        self.currentDirectory = os.path.normpath(path)
        self.prompt = f"{self.currentDirectory}$ "
        return f"Changed directory to {self.currentDirectory}"
