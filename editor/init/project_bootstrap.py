from editor import *
import yaml
from editor.utils.platform_support import (
    process_group_kwargs,
    terminate_process_tree,
    text_output_kwargs,
)

logger = logging.getLogger(__name__)


class CancellationRequested(Exception):
    """Raised inside the worker when the user asks to stop scaffolding."""


def _drain_stream(stream, chunks: list[str]) -> None:
    """Read *stream* until it closes, appending every chunk to *chunks*.

    Args:
        stream: A text-mode pipe of a running process.
        chunks: Receives the text read from the pipe.
    """
    try:
        for chunk in iter(lambda: stream.read(8192), ""):
            chunks.append(chunk)
    except (OSError, ValueError):
        pass
    finally:
        try:
            stream.close()
        except (OSError, ValueError):
            pass


class ProjectBootstrapWorker(QObject):
    step_changed = pyqtSignal(str, str)
    step_progress = pyqtSignal(str)
    step_failed = pyqtSignal(str, str)
    cancelled = pyqtSignal()
    finished = pyqtSignal(bool)

    def __init__(
        self,
        manifest_path: str,
        target_path: str,
        requested_project_type: str,
        python_version: Optional[str] = None,
        interpreter_location: Optional[str] = None,
    ):
        super().__init__()
        self._manifest_path = manifest_path
        self._target_path = target_path
        self._requested_project_type = requested_project_type
        self._python_version = python_version
        self._interpreter_location = interpreter_location

        self._manifest: Optional[dict] = None
        self._created_dirs: list[str] = []
        self._created_files: list[str] = []
        self._overwritten_backups: dict[str, bytes] = {}
        self._is_windows = platform.system() == "Windows"

        self._events: deque = deque()
        self._events_lock = threading.Lock()
        self._poll_timer = QTimer(self)
        self._poll_timer.timeout.connect(self._poll_events)
        self._cancel_event = threading.Event()

    def _poll_events(self):
        while True:
            with self._events_lock:
                try:
                    kind, args = self._events.popleft()
                except IndexError:
                    break
            if kind == "step_changed":
                self.step_changed.emit(*args)
            elif kind == "step_progress":
                self.step_progress.emit(*args)
            elif kind == "step_failed":
                self.step_failed.emit(*args)
            elif kind == "cancelled":
                self.cancelled.emit()
            elif kind == "finished":
                self.finished.emit(*args)
                self._poll_timer.stop()
                return

    def _emit_event(self, kind, args):
        with self._events_lock:
            self._events.append((kind, args))

    def request_cancel(self) -> None:
        """Ask the worker to stop as soon as it reaches the next safe point."""
        self._cancel_event.set()

    def _cancellation_requested(self) -> bool:
        return self._cancel_event.is_set()

    def run(self):
        success = False
        try:
            self._check_cancellation()

            self._emit_step("load_manifest", "Loading project manifest")
            self._load_manifest()

            self._emit_step("check_python", "Checking Python environment")
            self._check_languages()

            self._emit_step("check_project_type", "Verifying project type")
            self._check_project_type()

            self._emit_step("initialization", "Creating project structure")
            self._initialize()

            self._emit_step("post_lifecycle", "Running post-lifecycle steps")
            self._run_post_lifecycle()

            success = True
        except CancellationRequested:
            logger.info("Bootstrap cancelled by user; partial structure kept")
            self._emit_event("cancelled", ())
        except Exception:
            error = traceback.format_exc()
            logger.error("Bootstrap failed: %s", error)
            current_step = getattr(self, "_current_step", "unknown")
            self._emit_event("step_failed", (current_step, error))
            self._rollback()
        finally:
            self._emit_event("finished", (success,))

    def _check_cancellation(self) -> None:
        if self._cancellation_requested():
            raise CancellationRequested()

    def _emit_step(self, name: str, description: str) -> None:
        self._current_step = name
        self._emit_event("step_changed", (name, description))

    def _load_manifest(self) -> None:
        if not os.path.isfile(self._manifest_path):
            raise FileNotFoundError(f"Manifest file not found: {self._manifest_path}")
        with open(self._manifest_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        if not isinstance(data, dict):
            raise ValueError("Manifest is not a valid YAML dictionary")
        self._manifest = data

    def _check_languages(self) -> None:
        """Accept only languages supplied by an installed plugin."""
        langs = self._manifest.get("languages", "")
        if isinstance(langs, str):
            langs = [langs] if langs else []
        try:
            from editor.Ironica.language_engine import LanguageRegistry

            supported = set(LanguageRegistry.list_languages())
        except Exception:
            supported = set()
        installed = ", ".join(sorted(supported)) or "none"
        for lang in langs:
            if lang not in supported:
                raise ValueError(
                    f"Unsupported language: '{lang}'. "
                    f"Installed languages: {installed}."
                )

        manifest_version = self._manifest.get("version", "")
        if manifest_version and manifest_version != "studio_default_version":
            actual = sys.version_info
            actual_str = f"{actual.major}.{actual.minor}.{actual.micro}"
            if self._python_version and self._python_version != manifest_version:
                self._emit_event(
                    "step_progress",
                    (
                        f"Requested Python {self._python_version}, "
                        f"manifest specifies {manifest_version}, "
                        f"actual runtime is {actual_str}",
                    ),
                )
            else:
                self._emit_event("step_progress", (f"Python runtime: {actual_str}",))
        else:
            self._emit_event(
                "step_progress",
                (
                    f"Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
                ),
            )

        manifest_interp = self._manifest.get("interpreter_location", "")
        if manifest_interp and manifest_interp != "studio_interpreter_defined_location":
            check_path = self._interpreter_location or manifest_interp
            if not os.path.isfile(check_path):
                raise FileNotFoundError(
                    f"Python interpreter not found at: {check_path}"
                )
            self._emit_event("step_progress", (f"Interpreter verified: {check_path}",))
        else:
            try:
                from editor.debugger.run.python_resolver import resolve_project_python

                target = getattr(self, "_project_path", "") or ""
                reported = resolve_project_python(target) if target else sys.executable
            except Exception:
                reported = sys.executable
            self._emit_event("step_progress", (f"Using interpreter: {reported}",))

    def _check_project_type(self) -> None:
        manifest_type = self._manifest.get("project_type")
        if manifest_type != self._requested_project_type:
            raise ValueError(
                f"Project type mismatch: manifest specifies '{manifest_type}', "
                f"but '{self._requested_project_type}' was requested"
            )
        self._emit_event("step_progress", (f"Project type verified: {manifest_type}",))

    def _initialize(self) -> None:
        init_data = self._manifest.get("initialization", {})
        if not isinstance(init_data, dict):
            raise ValueError("Manifest 'initialization' section is invalid")

        project_path = self._target_path
        self._ensure_dir(project_path)

        for rel_dir in init_data.get("directories", []):
            dir_path = os.path.join(project_path, rel_dir)
            self._ensure_dir(dir_path)
            self._emit_event("step_progress", (f"Created directory: {rel_dir}",))

        created_as_template: set[str] = set()
        for tmpl in init_data.get("templates", []):
            if not isinstance(tmpl, dict):
                continue
            target = tmpl.get("target", "")
            contents = tmpl.get("contents", "")
            if not target:
                continue
            file_path = os.path.join(project_path, target)
            parent = os.path.dirname(file_path)
            if parent:
                self._ensure_dir(parent)
            if os.path.isfile(file_path) and file_path not in self._created_files:
                try:
                    with open(file_path, "rb") as existing:
                        self._overwritten_backups[file_path] = existing.read()
                except OSError as exc:
                    logger.warning("Could not back up %s: %s", file_path, exc)
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(contents)
            if file_path not in self._created_files:
                self._created_files.append(file_path)
            created_as_template.add(target)
            self._emit_event("step_progress", (f"Created file: {target}",))

        for rel_file in init_data.get("files", []):
            if rel_file in created_as_template:
                continue
            file_path = os.path.join(project_path, rel_file)
            parent = os.path.dirname(file_path)
            if parent:
                self._ensure_dir(parent)
            if not os.path.isfile(file_path):
                with open(file_path, "w", encoding="utf-8") as f:
                    f.write("")
                self._created_files.append(file_path)
                self._emit_event("step_progress", (f"Created file: {rel_file}",))

    def _ensure_dir(self, path: str) -> None:
        if os.path.isdir(path):
            return
        ancestors: list[str] = []
        current = path
        while current and not os.path.isdir(current):
            ancestors.append(current)
            current = os.path.dirname(current)
        for ancestor in reversed(ancestors):
            os.makedirs(ancestor, exist_ok=True)
            self._created_dirs.append(ancestor)

    def _run_post_lifecycle(self) -> None:
        steps = self._manifest.get("post_lifecycle", [])
        if not isinstance(steps, list):
            return

        project_path = self._target_path

        for step_data in steps:
            if not isinstance(step_data, dict):
                continue
            step_name = step_data.get("step", "unknown")
            desc = step_data.get("desc", "")
            self._emit_event("step_changed", (f"post_{step_name}", desc))

            self._check_cancellation()

            cmd = step_data.get("wind") if self._is_windows else step_data.get("unix")
            if not cmd:
                raise RuntimeError(
                    f"No command defined for post_lifecycle step "
                    f"'{step_name}' on {platform.system()}"
                )

            if step_name == "create_venv":
                venv_path = os.path.join(project_path, "venv")
                self._created_dirs.append(venv_path)

            self._emit_event("step_progress", (f"Running: {cmd}",))
            try:
                stdout, stderr, returncode = self._run_cancellable(
                    cmd, cwd=project_path, timeout=600
                )
            except TimeoutError as exc:
                raise RuntimeError(f"Step '{step_name}' timed out: {exc}")
            except CancellationRequested:
                raise

            if returncode != 0:
                parts = [
                    (stderr or "").strip(),
                    (stdout or "").strip(),
                ]
                detail = "\n".join(p for p in parts if p) or "no output"
                if len(detail) > 2000:
                    detail = detail[-2000:]
                raise RuntimeError(
                    f"Step '{step_name}' failed (exit {returncode}): {detail}"
                )

            output = (stdout or "").strip()
            if output:
                self._emit_event("step_progress", (output,))

    def _run_cancellable(self, cmd: str, cwd: str, timeout: float = 600.0) -> tuple[str, str, int]:
        """Run shell *cmd* in *cwd* with cancellation and timeout support.

        Both output pipes are drained on reader threads while the command runs, so a step that prints
        more than the operating-system pipe buffer cannot block forever. The command runs in its own
        process group so cancellation and timeouts stop every process it started.

        Args:
            cmd: Shell command line from the project manifest.
            cwd: Working directory of the command.
            timeout: Seconds the command may run.

        Returns:
            The captured standard output, standard error and exit code.

        Raises:
            CancellationRequested: When the user cancels while the command runs.
            TimeoutError: When the command runs longer than *timeout*.
        """
        import time as _time

        proc = subprocess.Popen(
            cmd,
            cwd=cwd,
            shell=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            **text_output_kwargs(),
            **process_group_kwargs(),
        )
        stdout_chunks: list[str] = []
        stderr_chunks: list[str] = []
        readers = [
            threading.Thread(
                target=_drain_stream,
                args=(proc.stdout, stdout_chunks),
                name="bootstrap-stdout",
                daemon=True,
            ),
            threading.Thread(
                target=_drain_stream,
                args=(proc.stderr, stderr_chunks),
                name="bootstrap-stderr",
                daemon=True,
            ),
        ]
        for reader in readers:
            reader.start()
        try:
            start = _time.monotonic()
            while proc.poll() is None:
                if self._cancellation_requested():
                    terminate_process_tree(proc)
                    raise CancellationRequested()
                if _time.monotonic() - start > timeout:
                    terminate_process_tree(proc)
                    raise TimeoutError(f"command exceeded {timeout}s: {cmd}")
                _time.sleep(0.05)
            for reader in readers:
                reader.join(timeout=5)
            return "".join(stdout_chunks), "".join(stderr_chunks), proc.returncode
        finally:
            if proc.poll() is None:
                terminate_process_tree(proc)

    def _rollback(self) -> None:
        self._emit_event("step_progress", ("Rolling back created resources...",))

        for file_path in reversed(self._created_files):
            try:
                if file_path in self._overwritten_backups:
                    with open(file_path, "wb") as restored:
                        restored.write(self._overwritten_backups[file_path])
                    self._emit_event("step_progress", (f"Restored file: {file_path}",))
                elif os.path.isfile(file_path) or os.path.islink(file_path):
                    os.remove(file_path)
                    self._emit_event("step_progress", (f"Removed file: {file_path}",))
            except OSError as e:
                logger.warning("Rollback: could not remove file %s: %s", file_path, e)

        for dir_path in reversed(self._created_dirs):
            try:
                if os.path.isdir(dir_path) and not os.listdir(dir_path):
                    os.rmdir(dir_path)
                    self._emit_event(
                        "step_progress", (f"Removed directory: {dir_path}",)
                    )
                elif os.path.isdir(dir_path):
                    logger.warning("Rollback: keeping non-empty directory %s", dir_path)
            except OSError as e:
                logger.warning(
                    "Rollback: could not remove directory %s: %s", dir_path, e
                )

        self._created_files.clear()
        self._created_dirs.clear()
        self._overwritten_backups.clear()
        self._emit_event("step_progress", ("Rollback complete",))


class ProjectBootstrap:
    def __init__(
        self,
        manifest_path: str,
        target_path: str,
        requested_project_type: str,
        python_version: Optional[str] = None,
        interpreter_location: Optional[str] = None,
    ):
        self._worker = ProjectBootstrapWorker(
            manifest_path=manifest_path,
            target_path=target_path,
            requested_project_type=requested_project_type,
            python_version=python_version,
            interpreter_location=interpreter_location,
        )
        self._thread = threading.Thread(
            target=self._worker.run,
            name="bootstrap_thread",
            daemon=True,
        )

    @property
    def worker(self) -> ProjectBootstrapWorker:
        return self._worker

    @property
    def step_changed(self):
        return self._worker.step_changed

    @property
    def step_progress(self):
        return self._worker.step_progress

    @property
    def step_failed(self):
        return self._worker.step_failed

    @property
    def cancelled(self):
        return self._worker.cancelled

    @property
    def finished(self):
        return self._worker.finished

    def request_cancel(self) -> None:
        self._worker.request_cancel()

    def start(self) -> None:
        if not self._thread.is_alive():
            if not self._worker._poll_timer.isActive():
                self._worker._poll_timer.start(50)
            self._thread.start()

    def stop(self) -> None:
        self._worker._poll_timer.stop()

    def wait(self, timeout: float = 600.0, unit: str = "s") -> bool:
        """Join worker thread."""
        if unit == "ms":
            timeout = timeout / 1000.0
        elif timeout > 1000:
            import warnings

            warnings.warn("wait() timeout assumed seconds; large value given")
        self._thread.join(timeout)
        return not self._thread.is_alive()
