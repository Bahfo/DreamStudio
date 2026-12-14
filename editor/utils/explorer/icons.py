from editor import *
from editor.utils.resource_path import resource_path


class DreamStudioIconProvider(QFileIconProvider):
    """Provides file, name-based, and folder icons for the explorer tree."""

    _EXT_ICON = {
        "accdb": "accdb.png",
        "bash": "bash.png",
        "bat": "bat.png",
        "bazel": "bazel.png",
        "bin": "bin.png",
        "bsharp": "bsharp.png",
        "c": "c.png",
        "cpp": "cplusplus.png",
        "cmake": "make.png",
        "css": "css.png",
        "csv": "csv.png",
        "dart": "dart.png",
        "d": "dlang.png",
        "docker": "docker.png",
        "docx": "docx.png",
        "html": "html.png",
        "h": "h.png",
        "hpp": "hplusplus.png",
        "ipynb": "ipynb.png",
        "js": "javascript.png",
        "json": "json.png",
        "kv": "kivy.png",
        "kt": "kotlin.png",
        "png": "png.png",
        "jpeg": "png.png",
        "apng": "png.png",
        "avif": "png.png",
        "gif": "png.png",
        "webp": "png.png",
        "md": "md.png",
        "pdf": "pdf.png",
        "poly": "poly.png",
        "ps1": "powershell.png",
        "ps": "powershell.png",
        "pyc": "pyc.png",
        "pyx": "pyc.png",
        "pyz": "pyc.png",
        "py": "python.png",
        "qss": "qss.png",
        "sh": "shell.png",
        "svg": "svg.png",
        "sql": "data.png",
        "ts": "typescript.png",
        "toml": "toml.png",
        "yaml": "yaml.png",
    }

    _NAME_ICON = {
        "license": "license.png",
        "copyright": "license.png",
        "contributing": "contributing.png",
        "contribute": "contributing.png",
        "contributors": "contributing.png",
        "code_of_conduct": "code_of_conduct.png",
        "code of conduct": "code_of_conduct.png",
        ".gitignore": "git.png",
        ".gitattributes": "git.png",
        "makefile": "make.png",
        "cmakelists": "make.png",
        "cmakelists.txt": "make.png",
        "dockerfile": "docker.png",
        ".dockerignore": "docker.png",
        "security": "security.png",
        "readme": "readme.png",
    }

    _FOLDER_NAME_ICON = {
        "android": "android.png",
        "windows": "windows.png",
        "win32": "windows.png",
        "win": "windows.png",
        "linux": "linux.png",
        "bin": "bin_folder.png",
        "test": "test.png",
        "tests": "test.png",
        "config": "config.png",
        "configs": "config.png",
        "python": "pyfolder.png",
        "__pycache__": "pyfolder.png",
        "assets": "assets.png",
        "asset": "assets.png",
        "libs": "libs.png",
        "lib": "libs.png",
        "github": "github.png",
        "images": "images.png",
        "include": "include.png",
        "includes": "include.png",
        "media": "media.png",
        "package": "package.png",
        "packages": "packages.png",
        "scripts": "scripts.png",
        "script": "scripts.png",
        "src": "src.png",
        "source": "src.png",
        "sources": "src.png",
        "themes": "themes.png",
        "theme": "themes.png",
        "ui": "ui.png",
        ".vs": "vs.png",
        ".vscode": "vscode.png",
    }

    def icon(self, file_info: QFileInfo) -> QIcon:
        """Resolves the icon for a file or folder."""
        if not isinstance(file_info, QFileInfo):
            return super().icon(file_info)

        if file_info.isDir():
            folder_icon = self._FOLDER_NAME_ICON.get(file_info.fileName().lower())
            if folder_icon:
                candidate = resource_path(f"assets/types/{folder_icon}")
                if os.path.exists(candidate):
                    return QIcon(candidate)
            return QIcon(resource_path("assets/types/folder.png"))

        name_lower = file_info.fileName().lower()
        icon_file = self._NAME_ICON.get(name_lower)
        if icon_file is None:
            # NOTE: catches `CMakeLists.txt` (stem `cmakelists`) and variants
            try:
                stem_lower = file_info.completeBaseName().lower()
            except Exception:
                stem_lower = ""
            if stem_lower:
                icon_file = self._NAME_ICON.get(stem_lower)
        if icon_file:
            candidate = resource_path(f"assets/types/{icon_file}")
            if os.path.exists(candidate):
                return QIcon(candidate)

        ext = file_info.suffix().lower()
        icon_file = self._EXT_ICON.get(ext)
        if icon_file:
            return QIcon(resource_path(f"assets/types/{icon_file}"))

        return QIcon(resource_path("assets/types/file.png"))
