"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Native OS terminal launcher for DreamStudio: detects an installed terminal
emulator for the current platform and starts it detached in a workspace
directory.
"""

from __future__ import annotations

from editor import *

logger = logging.getLogger(__name__)

LINUX_TERMINALS: tuple[str, ...] = (
    "x-terminal-emulator",
    "gnome-terminal",
    "konsole",
    "xfce4-terminal",
    "alacritty",
    "kitty",
    "wezterm",
    "tilix",
    "terminator",
    "urxvt",
    "xterm",
)

MACOS_APPS: tuple[str, ...] = ("Terminal", "iTerm")

WINDOWS_TERMINALS: tuple[str, ...] = ("wt.exe", "cmd.exe", "powershell.exe")

MACOS_APP_PATHS: tuple[str, ...] = (
    "/Applications/{app}.app",
    "/System/Applications/Utilities/{app}.app",
    "/Applications/Utilities/{app}.app",
)

#: Windows process-creation flags; hard-coded because ``subprocess`` only
#: exposes them on a Windows host.
WINDOWS_DETACHED_PROCESS = 0x00000008
WINDOWS_CREATE_NEW_CONSOLE = 0x00000010
WINDOWS_CREATE_NEW_PROCESS_GROUP = 0x00000200


@dataclass(frozen=True)
class NativeTerminalResult:
    """Outcome of a native-terminal launch attempt.

    Attributes:
        ok: True when a terminal process was started.
        command: Argument vector that was launched; empty on failure.
        working_dir: Directory the terminal was started in.
        error: Human-readable reason for a failure; empty on success.
    """

    ok: bool = False
    command: tuple[str, ...] = ()
    working_dir: str = ""
    error: str = ""


def _macos_app_installed(app: str) -> bool:
    """Return ``True`` when the macOS application bundle *app* exists.

    Args:
        app: Application name without the ``.app`` suffix.

    Returns:
        True when at least one known bundle location exists.
    """
    return any(os.path.isdir(path.format(app=app)) for path in MACOS_APP_PATHS)


def terminal_candidates(platform: str) -> list[list[str]]:
    """Return the ordered terminal command candidates for *platform*.

    Args:
        platform: A ``sys.platform``-style string.

    Returns:
        List of argument vectors, most preferred first.
    """
    if platform.startswith("linux"):
        return [[name] for name in LINUX_TERMINALS]
    if platform == "darwin":
        return [["open", "-a", app] for app in MACOS_APPS]
    if platform.startswith("win") or platform == "cygwin":
        return [[name] for name in WINDOWS_TERMINALS]
    return []


def find_terminal_command(
    platform: Optional[str] = None,
    which: Optional[Callable[[str], Optional[str]]] = None,
) -> Optional[list[str]]:
    """Return the argument vector of the first usable terminal emulator.

    Args:
        platform: Platform string to probe; defaults to ``sys.platform``.
        which: Executable lookup function; defaults to :func:`shutil.which`.

    Returns:
        The argument vector to launch, or None when no terminal is available.
    """
    resolved_platform = platform if platform is not None else sys.platform
    lookup = which or shutil.which
    for candidate in terminal_candidates(resolved_platform):
        if resolved_platform == "darwin" and not _macos_app_installed(candidate[-1]):
            continue
        if lookup(candidate[0]) is None:
            continue
        return list(candidate)
    return None


def resolve_working_dir(working_dir: str = "") -> str:
    """Return the directory a terminal should be started in.

    Args:
        working_dir: Requested directory; may be empty or invalid.

    Returns:
        The requested directory when it exists, otherwise the current
        working directory of the process.
    """
    candidate = ""
    if working_dir:
        candidate = os.path.abspath(os.path.expanduser(working_dir.strip()))
    if candidate and os.path.isdir(candidate):
        return candidate
    return os.getcwd()


def _spawn_kwargs(platform: str, cwd: str) -> dict:
    """Return the subprocess keyword arguments that detach the terminal.

    Args:
        platform: Platform string deciding the detachment flags.
        cwd: Directory the terminal is started in.

    Returns:
        Keyword arguments for :func:`subprocess.Popen`.
    """
    kwargs: dict = {
        "cwd": cwd,
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
    }
    if platform.startswith("win") or platform == "cygwin":
        # NOTE: CreateProcess rejects DETACHED_PROCESS combined with CREATE_NEW_CONSOLE. A new
        # console plus a new process group gives the terminal its own window and keeps its
        # Ctrl+C from reaching the IDE.
        kwargs["creationflags"] = WINDOWS_CREATE_NEW_CONSOLE | WINDOWS_CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    return kwargs


def open_native_terminal(
    working_dir: str = "",
    platform: Optional[str] = None,
    which: Optional[Callable[[str], Optional[str]]] = None,
    popen: Optional[Callable[..., subprocess.Popen]] = None,
) -> NativeTerminalResult:
    """Start a native terminal emulator detached in *working_dir*.

    Args:
        working_dir: Directory the terminal should start in; the process
            working directory is used when it is missing or invalid.
        platform: Platform string to probe; defaults to ``sys.platform``.
        which: Executable lookup function; defaults to :func:`shutil.which`.
        popen: Process factory used to spawn the terminal; defaults to
            :func:`subprocess.Popen`.

    Returns:
        A :class:`NativeTerminalResult` describing the attempt.
    """
    resolved_platform = platform if platform is not None else sys.platform
    cwd = resolve_working_dir(working_dir)
    command = find_terminal_command(resolved_platform, which)
    if command is None:
        return NativeTerminalResult(
            ok=False,
            working_dir=cwd,
            error="No native terminal emulator was found on this system.",
        )

    argv = list(command)
    if resolved_platform == "darwin":
        argv.append(cwd)
    elif os.path.basename(argv[0]).lower() == "wt.exe":
        # Windows Terminal opens its profile's starting directory unless told otherwise.
        argv += ["-d", cwd]

    spawn = popen or subprocess.Popen
    try:
        spawn(argv, **_spawn_kwargs(resolved_platform, cwd))
    except (OSError, ValueError) as exc:
        logger.warning("Native terminal launch failed: %s", exc)
        return NativeTerminalResult(
            ok=False,
            command=tuple(argv),
            working_dir=cwd,
            error=f"Could not start {argv[0]}: {exc}",
        )

    logger.info("Native terminal started: %s (cwd=%s)", " ".join(argv), cwd)
    return NativeTerminalResult(ok=True, command=tuple(argv), working_dir=cwd)
