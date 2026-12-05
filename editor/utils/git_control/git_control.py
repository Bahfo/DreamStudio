"""
(C) COPYRIGHT - 2026 Gizmo Microsystems Cooperation - All Rights Reserved
Background module to control GIT actions for DreamStudio.
"""

from editor import *

try:
    from git import Repo
except Exception:
    Repo = None

from editor.utils.notifications.notification_manager import get_notification_manager
from editor.utils.platform_support import hidden_console_kwargs

logger = logging.getLogger(__name__)

#: Configuration forced on every Git process the IDE starts (the ``git -c`` equivalent). A repository's
#: own ``.git/config`` must not make background status scans start a filesystem-monitor program.
SAFE_GIT_CONFIG: tuple[tuple[str, str], ...] = (("core.fsmonitor", "false"),)

#: Repository-config keys naming programs Git runs by itself during status and diff operations.
_RISKY_CONFIG_KEYS = (
    re.compile(r"^diff\.external$"),
    re.compile(r"^diff\..+\.(command|textconv)$"),
    re.compile(r"^filter\..+\.(clean|smudge|process)$"),
)

#: Filter drivers installed by Git LFS, which are trusted tooling rather than repository content.
_TRUSTED_FILTER_PREFIXES = ("git-lfs ", "git lfs ")

_CONFIG_TIMEOUT_SECONDS = 10

_blocked_lock = threading.Lock()
_blocked_cache: dict[str, tuple[tuple, list[str]]] = {}
_blocked_notified: set[str] = set()


def safe_git_environment(base: Optional[Mapping[str, str]] = None) -> dict[str, str]:
    """Return environment variables that apply :data:`SAFE_GIT_CONFIG` to a Git process.

    Existing ``GIT_CONFIG_COUNT`` entries in *base* are kept; the safe entries are appended after them.

    Args:
        base: Environment the Git process would otherwise inherit (defaults to ``os.environ``).

    Returns:
        The ``GIT_CONFIG_COUNT`` / ``GIT_CONFIG_KEY_n`` / ``GIT_CONFIG_VALUE_n`` variables to set.
    """
    source = os.environ if base is None else base
    try:
        start = int(source.get("GIT_CONFIG_COUNT", "0") or 0)
    except ValueError:
        start = 0
    env = {"GIT_CONFIG_COUNT": str(start + len(SAFE_GIT_CONFIG))}
    for offset, (key, value) in enumerate(SAFE_GIT_CONFIG):
        env[f"GIT_CONFIG_KEY_{start + offset}"] = key
        env[f"GIT_CONFIG_VALUE_{start + offset}"] = value
    return env


def safe_git_args() -> list[str]:
    """Return ``-c key=value`` arguments applying :data:`SAFE_GIT_CONFIG` to a ``git`` command line.

    Returns:
        Arguments to place right after the ``git`` executable.
    """
    args: list[str] = []
    for key, value in SAFE_GIT_CONFIG:
        args += ["-c", f"{key}={value}"]
    return args


def _repository_config_files(git_dir: str) -> list[str]:
    """Return the repository-local configuration files Git reads for *git_dir*."""
    return [
        path
        for path in (os.path.join(git_dir, "config"), os.path.join(git_dir, "config.worktree"))
        if os.path.isfile(path)
    ]


def _config_signature(files: list[str]) -> tuple:
    """Return a cache key that changes whenever one of *files* changes."""
    signature = []
    for path in files:
        try:
            info = os.stat(path)
            signature.append((path, info.st_mtime_ns, info.st_size))
        except OSError:
            signature.append((path, 0, 0))
    return tuple(signature)


def _read_config_entries(config_file: str) -> list[tuple[str, str]]:
    """Return ``(key, value)`` pairs of *config_file*, following its ``include`` directives.

    ``git config`` only parses configuration; it never runs the programs the entries name.
    """
    try:
        result = subprocess.run(
            ["git", "config", "--file", config_file, "--includes", "--list", "-z"],
            capture_output=True,
            timeout=_CONFIG_TIMEOUT_SECONDS,
            check=False,
            **hidden_console_kwargs(),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise OSError(f"cannot read {config_file}: {exc}") from exc
    if result.returncode != 0:
        raise OSError(f"cannot parse {config_file}: {result.stderr.decode(errors='replace').strip()}")
    entries = []
    for record in result.stdout.decode("utf-8", errors="replace").split("\0"):
        if not record:
            continue
        key, _, value = record.partition("\n")
        entries.append((key.lower(), value))
    return entries


def risky_config_entries(entries: list[tuple[str, str]]) -> list[str]:
    """Return the keys in *entries* that would make Git run a repository-defined program.

    Args:
        entries: ``(key, value)`` pairs with lower-cased keys.

    Returns:
        The offending keys, in order and without duplicates.
    """
    found: list[str] = []
    for key, value in entries:
        if not any(pattern.match(key) for pattern in _RISKY_CONFIG_KEYS):
            continue
        if key.startswith("filter.") and value.strip().startswith(_TRUSTED_FILTER_PREFIXES):
            continue
        if not value.strip():
            continue
        if key not in found:
            found.append(key)
    return found


def repository_block_reason(git_dir: str) -> Optional[str]:
    """Explain why Git integration is refused for the repository at *git_dir*.

    Args:
        git_dir: The repository's ``.git`` directory.

    Returns:
        A user-facing reason, or ``None`` when the repository configuration is safe to use.
    """
    files = _repository_config_files(git_dir)
    signature = _config_signature(files)
    with _blocked_lock:
        cached = _blocked_cache.get(git_dir)
    if cached is not None and cached[0] == signature:
        keys = cached[1]
    else:
        keys = []
        for config_file in files:
            try:
                entries = _read_config_entries(config_file)
                keys += [key for key in risky_config_entries(entries) if key not in keys]
            except OSError as exc:
                keys.append(f"unreadable configuration ({exc})")
        with _blocked_lock:
            _blocked_cache[git_dir] = (signature, keys)
    if not keys:
        return None
    return (
        "the repository configuration defines commands Git would run automatically "
        f"({', '.join(keys)})"
    )


def _notify_blocked(git_dir: str, reason: str) -> None:
    """Warn the user once per session that Git integration is off for *git_dir*."""
    with _blocked_lock:
        if git_dir in _blocked_notified:
            return
        _blocked_notified.add(git_dir)
    logger.warning("Git integration disabled for %s: %s", git_dir, reason)
    try:
        get_notification_manager().add_warning(
            "Git Integration Disabled",
            f"Git features are off for {os.path.dirname(git_dir) or git_dir}: {reason}. "
            "Review .git/config before trusting this repository.",
            "Git",
        )
    except Exception as exc:
        logger.debug("Blocked-repository notification failed: %s", exc)


def find_repository(path: str):
    """Return the GitPython repository for *path* without checking its configuration.

    Args:
        path: Working-tree directory.

    Returns:
        The repository, or ``None`` when *path* is not a repository or GitPython is unavailable.
    """
    if Repo is None or not path:
        return None
    try:
        return Repo(path)
    except Exception:
        return None


def blocked_reason_for_path(path: str) -> Optional[str]:
    """Return why Git integration is refused for the repository at *path*, or ``None``.

    Args:
        path: Working-tree directory.

    Returns:
        The reason from :func:`repository_block_reason`, or ``None`` when there is no repository or it
        is safe.
    """
    repo = find_repository(path)
    if repo is None:
        return None
    return repository_block_reason(os.path.abspath(repo.git_dir))


def return_repository(path: str):
    """Return the Git repository for *path*, or ``None`` when unavailable or refused.

    A repository whose own configuration names programs Git would run during status or diff is
    refused (see :func:`repository_block_reason`), and every Git process the returned repository starts
    runs with :data:`SAFE_GIT_CONFIG`.

    Args:
        path: Working-tree directory.

    Returns:
        The GitPython repository, or ``None``.
    """
    repo = find_repository(path)
    if repo is None:
        return None
    git_dir = os.path.abspath(repo.git_dir)
    reason = repository_block_reason(git_dir)
    if reason is not None:
        _notify_blocked(git_dir, reason)
        try:
            repo.close()
        except Exception:
            pass
        return None
    try:
        repo.git.update_environment(**safe_git_environment())
    except Exception as exc:
        logger.debug("Could not apply safe Git configuration: %s", exc)
    return repo


def check_last_commits(git_repo, count: int):
    prev_commits = list(git_repo.iter_commits(all=True, max_count=count))
    if not prev_commits:
        return [], None
    tree = prev_commits[0].tree
    return prev_commits, tree


def get_changed_files(repo: Repo) -> list[dict]:
    changed = {}

    try:
        diff = repo.index.diff(None)
        for d in diff:
            path = d.a_path
            ctype = d.change_type
            if ctype == "D":
                changed[path] = {
                    "path": path,
                    "status": "D",
                    "additions": 0,
                    "deletions": 0,
                }
            else:
                lines_added = 0
                lines_deleted = 0
                try:
                    diff_detail = repo.git.diff(
                        d.a_path, numstat=True, no_ext_diff=True, no_textconv=True
                    )
                    if diff_detail:
                        parts = diff_detail.split("\t")
                        if len(parts) >= 2:
                            try:
                                lines_added = int(parts[0])
                                lines_deleted = int(parts[1])
                            except ValueError:
                                pass
                except Exception:
                    pass
                changed[path] = {
                    "path": path,
                    "status": "M",
                    "additions": lines_added,
                    "deletions": lines_deleted,
                }
    except Exception:
        pass

    try:
        for ut in repo.untracked_files:
            changed[ut] = {
                "path": ut,
                "status": "U",
                "additions": 0,
                "deletions": 0,
            }
    except Exception:
        pass

    try:
        staged = repo.index.diff("HEAD")
        for d in staged:
            path = d.a_path
            ctype = d.change_type
            lines_added = 0
            lines_deleted = 0
            try:
                diff_detail = repo.git.diff(
                    "--staged", d.a_path, numstat=True, no_ext_diff=True, no_textconv=True
                )
                if diff_detail:
                    parts = diff_detail.split("\t")
                    if len(parts) >= 2:
                        try:
                            lines_added = int(parts[0])
                            lines_deleted = int(parts[1])
                        except ValueError:
                            pass
            except Exception:
                pass
            if path not in changed:
                status = "A" if ctype == "A" else "M"
                changed[path] = {
                    "path": path,
                    "status": status,
                    "additions": lines_added,
                    "deletions": lines_deleted,
                }
            else:
                changed[path]["additions"] += lines_added
                changed[path]["deletions"] += lines_deleted
    except Exception:
        pass

    return list(changed.values())


def stage_file(repo: Repo, file_path: str) -> bool:
    try:
        repo.index.add([file_path])
        return True
    except Exception as e:
        logger.error("Failed to stage file: %s", e)
        get_notification_manager().add_error(
            "Git Stage Failed",
            f"Could not stage file: {file_path}",
            "Git",
        )
        return False


def unstage_file(repo: Repo, file_path: str) -> bool:
    try:
        repo.index.remove([file_path], working_tree=True)
        return True
    except Exception:
        try:
            repo.git.reset("HEAD", file_path)
            return True
        except Exception as e:
            logger.error("Failed to unstage file: %s", e)
            get_notification_manager().add_error(
                "Git Unstage Failed",
                f"Could not unstage file: {file_path}",
                "Git",
            )
            return False


def commit(repo: Repo, message: str) -> tuple[bool, str]:
    try:
        repo.index.commit(message)
        get_notification_manager().add_success(
            "Commit Successful",
            "Changes committed successfully.",
            "Git",
        )
        return True, "Commit successful"
    except Exception as e:
        logger.error("Commit failed: %s", e)
        get_notification_manager().add_error(
            "Commit Failed",
            f"Commit failed: {e}",
            "Git",
        )
        return False, str(e)


def commit_staged(
    repo: Repo, message: str, files: list[str] | None = None
) -> tuple[bool, str]:
    try:
        repo_root = repo.working_dir or "."
        if files:
            to_add = []
            to_remove = []
            for f in files:
                abs_path = os.path.join(repo_root, f)
                if os.path.exists(abs_path):
                    to_add.append(f)
                else:
                    to_remove.append(f)
            if to_add:
                repo.index.add(to_add)
            for f in to_remove:
                try:
                    repo.index.remove([f])
                except Exception:
                    try:
                        repo.git.rm(f)
                    except Exception:
                        pass
        repo.index.commit(message)
        get_notification_manager().add_success(
            "Commit Successful",
            "Changes committed successfully.",
            "Git",
        )
        return True, "Commit successful"
    except Exception as e:
        logger.error("Staged commit failed: %s", e)
        get_notification_manager().add_error(
            "Commit Failed",
            f"Commit failed: {e}",
            "Git",
        )
        return False, str(e)


def get_blame_info(repo: Repo, file_path: str, line_number: int) -> dict | None:
    try:
        blame_result = repo.blame("HEAD", file_path)
        current_line = 0
        for commit, lines in blame_result:
            current_line += len(lines)
            if current_line > line_number:
                return {
                    "author": commit.author.name,
                    "email": commit.author.email,
                    "date": commit.authored_datetime.strftime("%Y-%m-%d %H:%M:%S"),
                    "summary": commit.message.strip().split("\n")[0],
                    "hexsha": commit.hexsha[:7],
                }
    except Exception:
        pass
    return None


def get_file_diff(repo: Repo, file_path: str) -> dict:
    try:
        old_content = repo.git.show(f"HEAD:{file_path}")
    except Exception:
        old_content = ""

    new_content = ""
    try:
        abs_path = os.path.join(repo.working_dir or ".", file_path)
        with open(abs_path, "r", encoding="utf-8") as f:
            new_content = f.read()
    except Exception:
        pass

    return {
        "old": old_content,
        "new": new_content,
        "path": file_path,
    }


def get_commit_history(repo: Repo, count: int = 50) -> dict:
    try:
        # NOTE: date order keeps every child before its parents for the graph layout.
        commits = list(repo.iter_commits(all=True, max_count=count, date_order=True))
        head_sha = repo.head.commit.hexsha
        branch = repo.active_branch.name
        return {
            "commits": commits,
            "head_sha": head_sha,
            "branch": branch,
        }
    except Exception as e:
        logger.warning("Failed to read commit history: %s", e)
        get_notification_manager().add_warning(
            "Git History Error",
            f"Failed to read commit history: {e}",
            "Git",
        )
        return {"commits": [], "head_sha": None, "branch": "unknown", "error": str(e)}


def get_local_branches(repo: Repo):
    local_branches = [r for r in repo.branches]
    return local_branches


def get_remote_branches(repo: Repo):
    remote_branches = [r for r in repo.remotes]
    return remote_branches


def get_all_branches(repo: Repo):
    all_refs = [ref.name for ref in repo.references]
    return all_refs


def switch_branch(
    repo: Repo, branch_to_switch: str, switch_and_create: bool = False
) -> None:
    try:
        if switch_and_create == False:
            repo.git.checkout(branch_to_switch)
        else:
            repo.git.checkout("-b", branch_to_switch)
    except Exception as e:
        logger.warning("Failed to switch branch: %s", e)
        get_notification_manager().add_warning(
            "Branch Switch Failed",
            f"Could not switch to branch '{branch_to_switch}'. "
            "Please commit your changes or stash them before switching branches.",
            "Git",
        )
        raise


def get_status_map(repo: Repo) -> dict[str, str]:
    """Collect a name-only working-tree status map for fast VCS coloring."""
    status_map: dict[str, str] = {}

    try:
        for diff in repo.index.diff(None):
            if diff.change_type == "D":
                continue
            key = diff.b_path or diff.a_path or ""
            if key:
                status_map[key] = "U" if diff.change_type == "R" else "M"
    except Exception:
        pass

    try:
        for path in repo.untracked_files:
            status_map[path] = "U"
    except Exception:
        pass

    try:
        # NOTE: R=True diffs HEAD -> index; without it a staged new file reads as "D".
        for diff in repo.index.diff("HEAD", R=True):
            if diff.change_type == "D":
                continue
            key = diff.b_path or diff.a_path or ""
            if key:
                status_map[key] = "A" if diff.change_type in ("A", "R") else "M"
    except Exception:
        pass

    return status_map


if __name__ == "__main__":
    repo = return_repository(None)
    commits, tree = check_last_commits(repo, 5)
    print(commits, tree)
