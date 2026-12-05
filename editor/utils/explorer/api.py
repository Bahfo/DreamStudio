"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.
Filesystem operation APIs for the DreamStudio Solution Explorer.
"""

from __future__ import annotations

from editor import *

from editor.widgets.QExitDialog import ConfirmDialog, RenameDialog
from editor.utils.notifications.notification_manager import get_notification_manager
from editor.utils.platform_support import rename_no_replace


class ExplorerAPI:
    """Stateless helper class that groups all Solution-Explorer file operations."""

    _clipboard: dict[str, str] = {}
    _clipboard_workspace: str = ""

    @staticmethod
    def _contained_path(directory: str, name: str) -> str | None:
        """Join and verify *name* stays inside *directory*; None if escape."""
        base = os.path.abspath(directory)
        target = os.path.abspath(os.path.join(base, name.strip()))
        if target != base and not target.startswith(base + os.sep):
            return None
        if os.path.basename(target) in ("", ".", ".."):
            return None
        return target

    @staticmethod
    def _renamed_path(path: str, new_name: str) -> str | None:
        """Return the sibling path *path* gets when renamed to *new_name*, or ``None`` if invalid.

        A rename stays in the same folder: names containing a separator, ``.`` or ``..`` are refused.

        Args:
            path: Item being renamed.
            new_name: Name typed by the user.

        Returns:
            The new path, or ``None`` when *new_name* is not a plain name.
        """
        name = new_name.strip()
        separators = {os.sep, "/"} | ({os.altsep} if os.altsep else set())
        if not name or name in (".", "..") or any(sep in name for sep in separators):
            return None
        return ExplorerAPI._contained_path(ExplorerAPI.parent_dir(path), name)

    @staticmethod
    def _is_same_or_inside(path: str, folder: str) -> bool:
        """Return ``True`` when *path* is *folder* itself or lies somewhere inside it.

        Args:
            path: Candidate path (need not exist).
            folder: Folder to compare against.

        Returns:
            Whether *path* equals or is nested under *folder*, after resolving symlinks.
        """
        real_path = os.path.normcase(os.path.realpath(path))
        real_folder = os.path.normcase(os.path.realpath(folder))
        try:
            return os.path.commonpath([real_path, real_folder]) == real_folder
        except ValueError:
            return False

    @staticmethod
    def _notify_vcs(reason: str = "explorer:api") -> None:
        """Request a VCS rescan after a mutating filesystem operation."""
        try:
            from editor.utils.git_control.status_service import get_status_service

            get_status_service().request_scan(reason)
        except Exception:
            pass

    @staticmethod
    def source_index(tree_view: QTreeView, proxy_index):
        """Resolve a proxy-model index back to its source-model index."""
        model = tree_view.model()
        if hasattr(model, "mapToSource"):
            return model.mapToSource(proxy_index)
        return proxy_index

    @staticmethod
    def selected_source_path(tree_view: QTreeView) -> str | None:
        """Return the absolute filesystem path of the currently selected item,
        or ``None`` if nothing is selected."""
        proxy_index = tree_view.currentIndex()
        if not proxy_index.isValid():
            return None

        source_model = (
            tree_view.model().sourceModel()
            if hasattr(tree_view.model(), "sourceModel")
            else tree_view.model()
        )

        source_index = ExplorerAPI.source_index(tree_view, proxy_index)
        return source_model.filePath(source_index)

    @staticmethod
    def parent_dir(path: str) -> str:
        """Return the parent directory of *path*."""
        return os.path.dirname(path)

    @staticmethod
    def item_name(path: str) -> str:
        """Return the file / folder name (basename) of *path*."""
        return os.path.basename(path)

    @staticmethod
    def new_file(
        parent: QWidget, directory: str, suggested_name: str = ""
    ) -> str | None:
        """Create a new empty file inside *directory*."""
        name, ok = QInputDialog.getText(
            parent,
            "New File",
            "File name:",
            QLineEdit.EchoMode.Normal,
            suggested_name.strip(),
        )
        if not ok or not name.strip():
            return None

        name = name.strip()
        file_path = ExplorerAPI._contained_path(directory, name)
        if file_path is None:
            get_notification_manager().add_error(
                "Invalid Name", f"Name escapes workspace: {name}", "Explorer"
            )
            return None

        if os.path.exists(file_path):
            ConfirmDialog(
                parent,
                title="Cannot Create File",
                message=f"'{name}' already exists.",
                confirm_text="OK",
                cancel_text="",
            ).exec()
            return None

        try:
            with open(file_path, "w", encoding="utf-8") as fh:
                fh.write("")
        except OSError as exc:
            print(f"[explorer] new_file error: {exc}")
            get_notification_manager().add_error(
                "File Creation Failed",
                f"Could not create file: {exc}",
                "Explorer",
            )
            return None

        ExplorerAPI._notify_vcs("explorer:api:new_file")
        return file_path

    @staticmethod
    def new_folder(parent: QWidget, directory: str) -> str | None:
        """Create a new folder inside *directory*."""
        name, ok = QInputDialog.getText(
            parent,
            "New Folder",
            "Folder name:",
            QLineEdit.EchoMode.Normal,
        )
        if not ok or not name.strip():
            return None

        name = name.strip()
        folder_path = ExplorerAPI._contained_path(directory, name)
        if folder_path is None:
            get_notification_manager().add_error(
                "Invalid Name", f"Name escapes workspace: {name}", "Explorer"
            )
            return None

        if os.path.exists(folder_path):
            ConfirmDialog(
                parent,
                title="Cannot Create",
                message=f"'{name}' already exists.",
                confirm_text="OK",
                cancel_text="",
            ).exec()
            return None

        try:
            os.makedirs(folder_path, exist_ok=True)
        except OSError as exc:
            print(f"[explorer] new_folder error: {exc}")
            get_notification_manager().add_error(
                "Folder Creation Failed",
                f"Could not create folder: {exc}",
                "Explorer",
            )
            return None

        ExplorerAPI._notify_vcs("explorer:api:new_folder")
        return folder_path

    @staticmethod
    def delete_item(parent: QWidget, path: str) -> bool:
        """Permanently delete a file or folder after user confirmation."""
        if not os.path.exists(path):
            return False

        kind = "folder" if os.path.isdir(path) else "file"
        name = ExplorerAPI.item_name(path)

        dialog = ConfirmDialog(
            parent,
            title=f"Delete {kind.title()}",
            message=f"Are you sure you want to permanently delete '{name}'?",
            confirm_text="DELETE",
            cancel_text="CANCEL",
            destructive=True,
        )
        if dialog.exec() != ConfirmDialog.DialogCode.Accepted:
            return False

        try:
            if os.path.isdir(path):
                shutil.rmtree(path)
            else:
                os.remove(path)
        except OSError as exc:
            print(f"[explorer] delete error: {exc}")
            get_notification_manager().add_error(
                "Delete Failed",
                f"Could not delete '{name}': {exc}",
                "Explorer",
            )
            return False

        ExplorerAPI._notify_vcs("explorer:api:delete")
        return True

    @staticmethod
    def rename_item(parent: QWidget, path: str) -> str | None:
        """Rename a file or folder via a confirmation dialog."""
        if not os.path.exists(path):
            return None

        current_name = ExplorerAPI.item_name(path)
        dialog = RenameDialog(
            parent,
            title="Rename",
            message="Enter new name:",
            current_text=current_name,
        )
        new_name = dialog.get_name()
        if new_name is None or new_name == current_name:
            return None

        new_path = ExplorerAPI._renamed_path(path, new_name)
        if new_path is None:
            ConfirmDialog(
                parent,
                title="Cannot Rename",
                message=f"'{new_name}' is not a valid name. A name cannot contain a folder separator.",
                confirm_text="OK",
                cancel_text="",
            ).exec()
            return None

        try:
            rename_no_replace(path, new_path)
        except FileExistsError:
            ConfirmDialog(
                parent,
                title="Cannot Rename",
                message=f"'{new_name}' already exists.",
                confirm_text="OK",
                cancel_text="",
            ).exec()
            return None
        except OSError as exc:
            print(f"[explorer] rename error: {exc}")
            get_notification_manager().add_error(
                "Rename Failed",
                f"Could not rename '{current_name}': {exc}",
                "Explorer",
            )
            return None

        ExplorerAPI._notify_vcs("explorer:api:rename")
        return new_path

    @classmethod
    def copy_item(cls, path: str, workspace: str = "") -> None:
        """Copy *path* to the internal clipboard (does not modify filesystem)."""
        if not os.path.exists(path):
            return
        cls._clipboard.clear()
        cls._clipboard["action"] = "copy"
        cls._clipboard["path"] = path
        cls._clipboard_workspace = os.path.abspath(workspace) if workspace else ""

    @classmethod
    def cut_item(cls, path: str, workspace: str = "") -> None:
        """Mark *path* for moving on the next ``paste_item`` call."""
        if not os.path.exists(path):
            return
        cls._clipboard.clear()
        cls._clipboard["action"] = "cut"
        cls._clipboard["path"] = path
        cls._clipboard_workspace = os.path.abspath(workspace) if workspace else ""

    @classmethod
    def clear_clipboard_for_workspace(cls, workspace: str) -> None:
        """Drop clipboard when switching away from its workspace."""
        try:
            if (
                cls._clipboard_workspace
                and os.path.abspath(workspace) != cls._clipboard_workspace
            ):
                cls._clipboard.clear()
                cls._clipboard_workspace = ""
        except Exception:
            cls._clipboard.clear()

    @classmethod
    def paste_item(cls, parent: QWidget, destination_dir: str) -> str | None:
        """Paste the clipboard contents into *destination_dir*."""
        if not cls._clipboard:
            return None

        action = cls._clipboard.get("action", "")
        src_path = cls._clipboard.get("path", "")

        if not src_path or not os.path.exists(src_path):
            cls._clipboard.clear()
            return None

        if not os.path.isdir(destination_dir):
            return None

        name = ExplorerAPI.item_name(src_path)
        dest_path = ExplorerAPI._contained_path(destination_dir, name)
        if dest_path is None:
            return None

        if os.path.isdir(src_path) and ExplorerAPI._is_same_or_inside(destination_dir, src_path):
            get_notification_manager().add_error(
                "Paste Failed",
                f"Cannot paste folder '{name}' into itself or one of its sub-folders.",
                "Explorer",
            )
            return None

        if os.path.exists(dest_path):
            base, ext = os.path.splitext(name)
            counter = 1
            while os.path.exists(dest_path):
                dest_path = os.path.join(destination_dir, f"{base} ({counter}){ext}")
                counter += 1

        try:
            if action == "cut":
                shutil.move(src_path, dest_path)
                cls._clipboard.clear()
            elif action == "copy":
                if os.path.isdir(src_path):
                    shutil.copytree(src_path, dest_path)
                else:
                    shutil.copy2(src_path, dest_path)
        except OSError as exc:
            print(f"[explorer] paste error: {exc}")
            get_notification_manager().add_error(
                "Paste Failed",
                f"Could not paste item: {exc}",
                "Explorer",
            )
            return None

        cls._notify_vcs("explorer:api:paste")
        return dest_path

    @staticmethod
    def copy_path(path: str) -> None:
        """Copy the absolute filesystem path of *path* to the system clipboard."""
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(path)

    @staticmethod
    def open_in_system_explorer(path: str) -> None:
        """Open *path* in the operating system's default file manager."""
        target = path if os.path.isdir(path) else ExplorerAPI.parent_dir(path)
        if not target or not os.path.exists(target):
            get_notification_manager().add_error(
                "Open Failed", f"Path does not exist: {target}", "Explorer"
            )
            return
        try:
            if sys.platform == "win32":
                try:
                    os.startfile(target)
                except OSError as exc:
                    raise OSError(str(exc)) from exc
            else:
                cmd = (
                    ["open", target]
                    if sys.platform == "darwin"
                    else ["xdg-open", target]
                )

                def _launch() -> None:
                    try:
                        proc = subprocess.Popen(
                            cmd,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            stdin=subprocess.DEVNULL,
                            close_fds=True,
                            start_new_session=True,
                        )
                        try:
                            proc.wait(timeout=10)
                        except Exception:
                            pass
                    except OSError as exc:
                        get_notification_manager().add_error(
                            "Open Failed",
                            f"Could not open in file manager: {exc}",
                            "Explorer",
                        )

                import threading as _threading

                _threading.Thread(target=_launch, daemon=True).start()
        except OSError as exc:
            get_notification_manager().add_error(
                "Open Failed",
                f"Could not open in file manager: {exc}",
                "Explorer",
            )

    @staticmethod
    def refresh_tree(tree_view: QTreeView) -> None:
        """Force the underlying ``QFileSystemModel`` to rescan the filesystem."""
        model = tree_view.model()
        source = model.sourceModel() if hasattr(model, "sourceModel") else model
        if hasattr(source, "setRootPath"):
            root = source.rootPath()
            source.setRootPath("")
            source.setRootPath(root)

    @staticmethod
    def collapse_all(tree_view: QTreeView) -> None:
        """Collapse every expanded node in the tree view."""
        tree_view.collapseAll()

    @staticmethod
    def expand_all(tree_view: QTreeView) -> None:
        """Expand every collapsed node in the tree view."""
        tree_view.expandAll()

    @staticmethod
    def safe_search(
        proxy_model: QSortFilterProxyModel,
        text: str,
        *,
        root_path: str = "",
    ) -> None:
        """Filter the tree view using *text* as a fixed-string match."""
        query = (text or "").strip()
        if root_path and os.path.isabs(query):
            try:
                if os.path.commonpath(
                    [os.path.abspath(query), os.path.abspath(root_path)]
                ) != os.path.abspath(root_path):
                    query = ""
            except ValueError:
                query = ""

        if hasattr(proxy_model, "set_search_text"):
            proxy_model.set_search_text(query)
        else:
            proxy_model.setFilterFixedString(query)
