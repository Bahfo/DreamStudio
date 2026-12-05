"""
(C) COPYRIGHT 2026 Gizmo Microsystems
Terminal Emulator Logic for DreamStudio.
"""

from editor import *

from editor.utils.platform_support import KILL_SIGNAL

try:
    import pty

    _HAVE_PTY = True
except ImportError:
    _HAVE_PTY = False


def _default_shell() -> str:
    """Return platform-correct default shell without hardcoding POSIX."""
    if sys.platform == "win32":
        for candidate in (
            os.environ.get("COMSPEC"),
            r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",
            "powershell.exe",
        ):
            if candidate and (
                os.path.isfile(candidate) or candidate == "powershell.exe"
            ):
                return candidate
        return "powershell.exe"
    return os.environ.get("SHELL", "/bin/bash")


def shell_name(shell: str) -> str:
    """Return the lower-case executable name of *shell*, for Windows or POSIX paths alike.

    Args:
        shell: Shell path or name (``C:\\Windows\\System32\\cmd.exe``, ``/bin/bash``, ``pwsh``).

    Returns:
        The file name, e.g. ``cmd.exe`` or ``bash``.
    """
    return re.split(r"[\\/]", shell or "")[-1].lower()


def _default_shell_args(shell: str) -> list[str]:
    """Return spawn args matching the shell family."""
    base = shell_name(shell)
    if base in ("powershell.exe", "powershell", "pwsh.exe", "pwsh", "cmd.exe", "cmd"):
        return [shell]
    if "zsh" in base:
        return [shell, "-i", "+Z", "+zle"]
    return [shell, "-i"]


class BasePty(ABC):
    """Abstract pseudo-terminal backend."""

    @abstractmethod
    def spawn(
        self,
        argv: list[str],
        cwd: str | None,
        env: dict,
        rows: int = 24,
        cols: int = 80,
    ) -> int:
        """Spawn a child process connected to the PTY."""

    @abstractmethod
    def read(self, size: int = 65536) -> bytes:
        """Read from PTY master."""

    @abstractmethod
    def write(self, data: bytes) -> int:
        """Write to PTY master."""

    @abstractmethod
    def setwinsize(self, rows: int, cols: int) -> None:
        """Inform the kernel of new terminal dimensions."""

    @abstractmethod
    def close(self) -> None:
        """Close the PTY master fd only (idempotent)."""

    @abstractmethod
    def killpg(self, sig: int = KILL_SIGNAL) -> None:
        """Send a signal to the child's process group."""

    @abstractmethod
    def poll(self) -> int | None:
        """Non-blocking:"""

    @property
    @abstractmethod
    def fd(self) -> int:
        """PTY master file descriptor."""

    @property
    @abstractmethod
    def pid(self) -> int:
        """Child process pid."""


class UnixPty(BasePty):
    def __init__(self):
        self._master_fd = -1
        self._process: subprocess.Popen | None = None
        self._close_lock = threading.Lock()

    def spawn(
        self,
        argv: list[str],
        cwd: str | None,
        env: dict,
        rows: int = 24,
        cols: int = 80,
    ) -> int:
        try:
            master_fd, slave_fd = pty.openpty()
        except OSError as exc:
            raise RuntimeError(f"Failed to allocate PTY: {exc}") from exc
        self._master_fd = master_fd
        try:
            self._process = subprocess.Popen(
                argv,
                stdin=slave_fd,
                stdout=slave_fd,
                stderr=slave_fd,
                cwd=cwd,
                env=env,
                close_fds=True,
                # NOTE: unlike preexec_fn=os.setsid this is safe in a multithreaded process.
                start_new_session=True,
            )
        except Exception:
            try:
                os.close(slave_fd)
            except OSError:
                pass
            try:
                os.close(master_fd)
            except OSError:
                pass
            self._master_fd = -1
            raise
        else:
            try:
                os.close(slave_fd)
            except OSError:
                pass
        try:
            self.setwinsize(rows, cols)
        except (OSError, ValueError):
            pass
        return self._process.pid

    def read(self, size: int = 65536) -> bytes:
        return os.read(self._master_fd, size)

    def write(self, data: bytes) -> int:
        return os.write(self._master_fd, data)

    def setwinsize(self, rows: int, cols: int) -> None:
        import struct
        import fcntl
        import termios

        size = struct.pack("HHHH", rows, cols, 0, 0)
        fcntl.ioctl(self._master_fd, termios.TIOCSWINSZ, size)

    def close(self) -> None:
        """Close the master descriptor once; later calls (from any thread) do nothing."""
        with self._close_lock:
            fd, self._master_fd = self._master_fd, -1
        if fd >= 0:
            try:
                os.close(fd)
            except OSError:
                pass

    def killpg(self, sig: int = KILL_SIGNAL) -> None:
        """Send *sig* to the child's process group."""
        if self._process is None:
            return
        try:
            pgid = os.getpgid(self._process.pid)
            if pgid != os.getpgid(0):
                os.killpg(pgid, sig)
            else:
                os.kill(self._process.pid, sig)
        except (ProcessLookupError, OSError, PermissionError):
            try:
                os.kill(self._process.pid, sig)
            except (ProcessLookupError, OSError):
                pass
        try:
            self._process.wait(timeout=2.0)
        except Exception:
            pass

    def poll(self) -> int | None:
        return self._process.poll() if self._process else None

    @property
    def fd(self) -> int:
        return self._master_fd

    @property
    def pid(self) -> int:
        return self._process.pid if self._process else -1


def _import_winpty_process():
    """Return pywinpty's ``PtyProcess`` class.

    The ``pywinpty`` distribution installs the importable module ``winpty``.

    Returns:
        The ``PtyProcess`` class.

    Raises:
        RuntimeError: When pywinpty is not installed.
    """
    for module_name in ("winpty", "pywinpty"):
        try:
            module = importlib.import_module(module_name)
        except ImportError:
            continue
        process = getattr(module, "PtyProcess", None)
        if process is not None:
            return process
    raise RuntimeError(
        "pywinpty is required on Windows for terminal emulation. "
        "Install it via: pip install pywinpty"
    )


class WinPty(BasePty):
    """
    Windows specific emulator behavior (Using BasePty)
    """

    def __init__(self):
        self._proc = None

    def spawn(
        self,
        argv: list[str],
        cwd: str | None,
        env: dict,
        rows: int = 24,
        cols: int = 80,
    ) -> int:
        """Spawn the child under Windows pywinpty."""
        PtyProcess = _import_winpty_process()
        # NOTE: pywinpty's API is spawn(argv, cwd, env, dimensions=(rows, cols)); it backs the
        # terminal with ConPTY on Windows 10 1809+ / Windows 11 and WinPTY on older systems.
        self._proc = PtyProcess.spawn(
            [argv[0]] + list(argv[1:]),
            cwd=cwd,
            env=env,
            dimensions=(rows, cols),
        )
        return self._proc.pid

    def read(self, size: int = 65536) -> bytes:
        # NOTE: pywinpty returns already-decoded text; the reader thread expects raw bytes.
        data = self._proc.read(size)
        if isinstance(data, str):
            return data.encode("utf-8", errors="replace")
        return data

    def write(self, data: bytes) -> int:
        text = data.decode("utf-8", errors="replace")
        self._proc.write(text)
        return len(data)

    def setwinsize(self, rows: int, cols: int) -> None:
        self._proc.setwinsize(rows, cols)

    def close(self) -> None:
        if self._proc is not None:
            try:
                self._proc.close()
            except OSError:
                pass
            self._proc = None

    def killpg(self, sig: int = KILL_SIGNAL) -> None:
        if self._proc is not None:
            try:
                self._proc.terminate()
            except OSError:
                pass

    def poll(self) -> int | None:
        if self._proc is None:
            return None
        try:
            if hasattr(self._proc, "isalive") and not self._proc.isalive():
                return getattr(self._proc, "exitstatus", -1)
            if hasattr(self._proc, "poll"):
                return self._proc.poll()
        except Exception:
            pass
        return None

    @property
    def fd(self) -> int:
        return getattr(self._proc, "fd", -1) if self._proc else -1

    @property
    def pid(self) -> int:
        return self._proc.pid if self._proc else -1


class PtyReader(QObject):
    """Background reader that pulls data from a PTY fd and delivers it to the
    Qt event loop via queued signal connections."""

    raw_output_received = pyqtSignal(str)
    finished = pyqtSignal()

    def __init__(self, pty: BasePty, parent=None):
        super().__init__(parent)
        self._pty = pty
        self._running = True
        self._decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self._thread = threading.Thread(
            target=self._run, name="pty_reader", daemon=True
        )

    def start(self):
        self._thread.start()

    def _run(self) -> None:
        """Entry point for the background reading thread."""
        if sys.platform == "win32":
            self._run_windows()
        else:
            self._run_unix()
        self.finished.emit()

    def _run_unix(self) -> None:
        import select

        try:
            while self._running:
                fd = self._pty.fd
                if fd < 0:
                    break
                r, _, _ = select.select([fd], [], [], 0.15)
                if r:
                    try:
                        data = self._pty.read()
                    except OSError:
                        break
                    if not data:
                        break
                    decoded = self._decoder.decode(data)
                    if decoded:
                        self.raw_output_received.emit(decoded)
        except (OSError, ValueError):
            pass
        finally:
            self._pty.close()

    def _run_windows(self) -> None:
        try:
            while self._running:
                data = self._pty.read()
                if not data:
                    break
                decoded = self._decoder.decode(data)
                if decoded:
                    self.raw_output_received.emit(decoded)
        except Exception:
            pass
        finally:
            self._pty.close()

    def stop(self) -> None:
        """Signal the reader thread to stop.

        On POSIX the reader polls with a short ``select`` timeout and closes the descriptor itself when
        it exits, so the descriptor is never closed underneath a ``select``/``read`` (where its number
        could be reused by an unrelated file). pywinpty reads block without a timeout, so on Windows
        closing is the only way to unblock the reader.
        """
        self._running = False
        if sys.platform == "win32":
            try:
                self._pty.close()
            except Exception:
                pass

    def wait(self, timeout: float = 1.0) -> bool:
        """Block the calling (main) thread until the reader thread exits or *timeout* seconds elapse."""
        self._thread.join(timeout=timeout)
        return not self._thread.is_alive()


class ShellEmulator(QObject):
    raw_output_received = pyqtSignal(str)
    process_started = pyqtSignal()
    process_finished = pyqtSignal(int)
    process_errored = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pty: BasePty | None = None
        self._reader: PtyReader | None = None
        self.shell: str = _default_shell()
        self._running = False
        self._buf_lock = threading.Lock()
        self._buf: list[str] = []
        self._batch_timer = QTimer(self)
        self._batch_timer.setInterval(15)
        self._batch_timer.timeout.connect(self._drain_buffer)

    def start(
        self,
        cwd: str | None = None,
        rows: int = 24,
        cols: int = 80,
        shell: str | None = None,
    ) -> None:
        """Spawn the shell and begin reading from its PTY.

        Args:
            cwd: Working directory of the shell.
            rows: Initial terminal height in rows.
            cols: Initial terminal width in columns.
            shell: Shell executable to run (e.g. ``powershell.exe``); the platform default
                (``$SHELL`` on Linux/macOS, ``%COMSPEC%`` on Windows) when omitted.
        """
        if self._running or (self._pty is not None and self._pty.poll() is None):
            try:
                self.kill()
            except Exception:
                pass
            try:
                if self._reader is not None:
                    self._reader.wait(timeout=0.5)
            except Exception:
                pass
        if sys.platform == "win32":
            self._pty = WinPty()
        else:
            self._pty = UnixPty()

        shell = shell or _default_shell()
        shell_args = _default_shell_args(shell)
        self.shell = shell

        env = os.environ.copy()
        env.setdefault("TERM", "xterm-256color")
        if cwd:
            env["PWD"] = cwd
            try:
                from editor.debugger.run.python_resolver import find_venv_python

                venv_py = find_venv_python(cwd)
                if venv_py:
                    bindir = os.path.dirname(venv_py)
                    env["PATH"] = bindir + os.pathsep + env.get("PATH", "")
                    env["VIRTUAL_ENV"] = os.path.dirname(bindir)
            except Exception:
                pass

        if cwd is not None and not os.path.isdir(cwd):
            raise RuntimeError(f"Terminal working directory does not exist: {cwd}")

        try:
            self._pty.spawn(shell_args, cwd, env, rows=rows, cols=cols)
        except (OSError, RuntimeError) as exc:
            raise RuntimeError(f"Failed to spawn terminal shell: {exc}") from exc
        self._running = True
        self.process_started.emit()

        self._reader = PtyReader(self._pty)
        self._reader.raw_output_received.connect(self._on_raw_output)
        self._reader.finished.connect(self._on_reader_finished)
        self._reader.start()
        self._batch_timer.start()

    def _on_raw_output(self, text: str) -> None:
        """Receiver slot:"""
        with self._buf_lock:
            self._buf.append(text)

    def _drain_buffer(self) -> None:
        """Timer callback on the main GUI thread:"""
        with self._buf_lock:
            if not self._buf:
                return
            chunks = self._buf[:]
            self._buf.clear()
        merged = "".join(chunks)
        if merged:
            self.raw_output_received.emit(merged)

    def write(self, text: str | bytes) -> None:
        if self._pty is not None and self._running:
            try:
                if isinstance(text, bytes):
                    self._pty.write(text)
                else:
                    self._pty.write(text.encode("utf-8"))
            except OSError:
                pass

    def resize(self, rows: int, cols: int) -> None:
        if self._pty is not None and self._running:
            try:
                self._pty.setwinsize(rows, cols)
            except (OSError, ValueError):
                pass

    def stop(self) -> None:
        """Graceful stop:"""
        self._running = False
        self._batch_timer.stop()
        if self._pty is not None:
            try:
                self._pty.killpg(signal.SIGTERM)
            except Exception:
                pass
        if self._reader is not None:
            self._reader.stop()
            self._reader.wait(timeout=2.0)
        self._drain_buffer()
        if self._pty is not None:
            try:
                self._pty.poll()
            except Exception:
                pass

    def kill(self) -> None:
        """Brutal kill:"""
        self._running = False
        self._batch_timer.stop()
        if self._pty is not None:
            try:
                self._pty.killpg(KILL_SIGNAL)
            except Exception:
                pass
        if self._reader is not None:
            self._reader.stop()
            self._reader.wait(timeout=1.0)
        self._drain_buffer()
        if self._pty is not None:
            try:
                self._pty.poll()
            except Exception:
                pass

    def _on_reader_finished(self) -> None:
        """Called on the main thread when the PtyReader's background thread exits."""
        self._running = False
        self._batch_timer.stop()
        self._drain_buffer()
        rc = None
        if self._pty is not None:
            try:
                rc = self._pty.poll()
            except Exception:
                pass
        self.process_finished.emit(rc if rc is not None else -1)
        if self._reader is not None:
            self._reader.wait(timeout=1.0)
            try:
                self._reader.deleteLater()
            except Exception:
                pass
            self._reader = None

    def is_running(self) -> bool:
        return self._running
