"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.
Jedi integration adapter for DreamStudio.
"""

import functools
import logging
import os
import sys
import threading
from typing import List, Optional

import jedi

from .domain_models import (
    PythonContext,
    HoverDetails,
    ParameterInfo,
    DefinitionLocation,
    CompletionDetails,
)
from .interfaces import IJediAdapter

logger = logging.getLogger("DreamStudio.PythonSupport.JediAdapter")

#: Upper bound on returned references, so a ubiquitous name cannot flood the picker.
_MAX_REFERENCES = 500


_OPENERS = {"(": ")", "[": "]", "{": "}"}


def _top_level_positions(text: str, targets: str) -> dict[str, int]:
    """Return the first top-level index of each character in *targets*.

    Characters nested inside brackets or string literals are ignored, so defaults such as
    ``{"k": 1}`` or ``"a=b"`` and annotations such as ``dict[str, int]`` are not split.
    """
    found: dict[str, int] = {}
    depth = 0
    quote = ""
    index = 0
    while index < len(text):
        char = text[index]
        if quote:
            if char == "\\":
                index += 2
                continue
            if char == quote:
                quote = ""
        elif char in ("'", '"'):
            quote = char
        elif char in _OPENERS:
            depth += 1
        elif char in _OPENERS.values():
            depth = max(0, depth - 1)
        elif depth == 0 and char in targets and char not in found:
            found[char] = index
        index += 1
    return found


def _split_rendered_param(rendered: str) -> tuple[str, Optional[str], Optional[str]]:
    """Split Jedi's ``name: annotation=default`` rendering of one parameter.

    Args:
        rendered: Text from ``ParamName.to_string()``, e.g. ``"b: dict[str, int]={}"``.

    Returns:
        ``(name, annotation, default)``; missing parts are ``None``.
    """
    text = (rendered or "").strip()
    if not text:
        return "", None, None
    positions = _top_level_positions(text, ":=")
    colon = positions.get(":", len(text))
    equals = positions.get("=", len(text))
    if colon < equals:
        name = text[:colon]
        annotation = text[colon + 1 : equals].strip() or None
    else:
        name = text[:equals]
        annotation = None
    default = text[equals + 1 :].strip() if equals < len(text) else None
    return name.strip(), annotation, default or None


def _return_annotation(signature: str) -> Optional[str]:
    """Return the ``-> type`` part of a rendered signature, if present.

    Args:
        signature: Text from ``Signature.to_string()``, e.g. ``"f(a: int) -> str"``.

    Returns:
        The return annotation, or ``None``.
    """
    text = signature or ""
    start = text.find("(")
    if start < 0:
        return None
    depth = 0
    quote = ""
    for index in range(start, len(text)):
        char = text[index]
        if quote:
            if char == quote:
                quote = ""
            continue
        if char in ("'", '"'):
            quote = char
        elif char in _OPENERS:
            depth += 1
        elif char in _OPENERS.values():
            depth -= 1
            if depth == 0:
                rest = text[index + 1 :].strip()
                if rest.startswith("->"):
                    return rest[2:].strip() or None
                return None
    return None


#: Folder names searched for a project virtual environment.
_VENV_DIR_NAMES = ("venv", ".venv", "env", ".env")

#: Upward folders checked for a virtualenv, starting at the edited file's folder.
_VENV_SEARCH_DEPTH = 8


def _venv_interpreter(venv_root: str) -> Optional[str]:
    """Return the interpreter inside *venv_root*, if it is a real virtualenv."""
    if os.name == "nt":
        names = (os.path.join("Scripts", "python.exe"),)
    else:
        names = (os.path.join("bin", "python"), os.path.join("bin", "python3"))
    if not os.path.isfile(os.path.join(venv_root, "pyvenv.cfg")):
        return None
    for name in names:
        candidate = os.path.join(venv_root, name)
        if os.path.isfile(candidate):
            return candidate
    return None


def find_project_interpreter(
    file_dir: Optional[str], project_root: Optional[str]
) -> Optional[str]:
    """Return the virtualenv interpreter that owns the edited code.

    The edited file's folder and its parents (up to the project root) are searched for
    ``venv``/``.venv``/``env``/``.env``. An activated ``$VIRTUAL_ENV`` is used only when
    it is not DreamStudio's own environment.

    Args:
        file_dir: Folder of the edited file.
        project_root: Workspace root, when known.

    Returns:
        The interpreter path, or ``None`` to let Jedi use its default environment.
    """
    stop = os.path.abspath(project_root) if project_root else None
    start = file_dir or project_root
    current = os.path.abspath(start) if start else ""
    for _ in range(_VENV_SEARCH_DEPTH):
        if not current:
            break
        for name in _VENV_DIR_NAMES:
            interpreter = _venv_interpreter(os.path.join(current, name))
            if interpreter:
                return interpreter
        parent = os.path.dirname(current)
        if current == stop or parent == current:
            break
        current = parent
    activated = os.environ.get("VIRTUAL_ENV", "")
    if activated and os.path.abspath(activated) != os.path.abspath(sys.prefix):
        return _venv_interpreter(activated)
    return None


def project_for_path(file_path: Optional[str], project_root: Optional[str] = None):
    """Return the venv-aware ``jedi.Project`` for *file_path* (``None`` when unsaved).

    Args:
        file_path: Edited file, or ``None`` for an untitled buffer.
        project_root: Workspace root, when known.

    Returns:
        A cached project, or ``None`` when nothing anchors the buffer on disk.
    """
    file_dir = os.path.dirname(os.path.abspath(file_path)) if file_path else None
    candidates = tuple(
        dict.fromkeys(
            path for path in (file_dir, project_root) if path and os.path.isdir(path)
        )
    )
    if not candidates:
        return None
    root = os.path.abspath(project_root) if project_root else file_dir
    return _cached_project(root, candidates, find_project_interpreter(file_dir, project_root))


@functools.lru_cache(maxsize=32)
def _cached_project(root: str, added_sys_path: tuple, environment: Optional[str]):
    """Return a reusable ``jedi.Project`` (creating one spawns the interpreter once)."""
    try:
        return jedi.Project(
            path=root,
            environment_path=environment,
            added_sys_path=list(added_sys_path),
        )
    except Exception as exc:
        logger.warning("Jedi project for %s (env %s) failed: %s", root, environment, exc)
        try:
            return jedi.Project(path=root, added_sys_path=list(added_sys_path))
        except Exception:
            return None


# NOTE: Jedi's inference state is not thread-safe; hover runs on a worker thread while
# go-to-definition runs on the UI thread, so every adapter entry point is serialized.
_JEDI_LOCK = threading.RLock()


def _serialized(method):
    """Run *method* while holding the process-wide Jedi lock."""

    @functools.wraps(method)
    def wrapper(*args, **kwargs):
        with _JEDI_LOCK:
            return method(*args, **kwargs)

    return wrapper


def _in_buffer(name, context: PythonContext) -> bool:
    """Tell whether Jedi *name* lies in the buffer of an unsaved *context*.

    Jedi gives such names no module path; compiled modules have none either, so the name
    must also come from the script's own ``__main__`` module.

    Args:
        name: A Jedi ``Name``.
        context: The request's buffer snapshot.

    Returns:
        True for a name in the unsaved buffer being analysed.
    """
    if context.file_path or getattr(name, "module_path", None):
        return False
    try:
        return name.module_name == "__main__" and not name.in_builtin_module()
    except AttributeError:
        return False


class JediAdapter(IJediAdapter):
    """An adapter that translates between the DreamStudio domain layer and Jedi."""

    def __init__(self) -> None:
        super().__init__()

    @staticmethod
    def _extract_default_from_signature(param) -> Optional[str]:
        """Extract default value from a Jedi parameter's signature string."""
        try:
            param_str = param.to_string()
            if "=" in param_str:
                default_part = param_str.split("=", 1)[1].strip()
                if default_part:
                    return default_part
        except Exception:
            pass
        return None

    def _get_script(self, context: PythonContext) -> Optional[jedi.Script]:
        """Safely instantiates a Jedi Script from an immutable context."""
        try:
            project = self._resolve_project(context)
            if project is not None:
                return jedi.Script(
                    code=context.source_code,
                    path=context.file_path,
                    project=project,
                )
            return jedi.Script(
                code=context.source_code,
                path=context.file_path,
            )
        except Exception as e:
            logger.error(
                "Failed to instantiate Jedi Script. Context file_path: %s. Error: %s",
                context.file_path,
                str(e),
                exc_info=True,
            )
            return None

    @staticmethod
    def _resolve_project(context: PythonContext):
        """Build a Jedi project rooted at the user's project, using its virtualenv."""
        return project_for_path(context.file_path, getattr(context, "project_root", None))

    @_serialized
    def get_hover(self, context: PythonContext) -> Optional[HoverDetails]:
        """
        Queries Jedi to parse detailed tooltip and signature data at the cursor position.
        """
        script = self._get_script(context)
        if not script:
            return None

        try:
            try:
                jedi_line = context.line
                definitions = script.help(line=jedi_line, column=context.column)
                if not definitions:
                    definitions = script.infer(line=jedi_line, column=context.column)
            except Exception as e:
                logger.warning("Jedi subprocess hover failed: %s", e)
                return None

            if not definitions:
                return None

            primary_def = definitions[0]

            parameters: List[ParameterInfo] = []
            signature_str = ""
            return_type = None

            try:
                signatures = primary_def.get_signatures()
                if signatures:
                    sig = signatures[0]
                    signature_str = sig.to_string()

                    # NOTE: Jedi 0.20 has no annotation/default attributes; they are read
                    # from the rendered signature, keeping attributes when an API offers them.
                    return_type = getattr(sig, "annotation", None) or _return_annotation(
                        signature_str
                    )
                    return_type = str(return_type) if return_type else None

                    for param in sig.params:
                        try:
                            rendered = param.to_string()
                        except Exception:
                            rendered = ""
                        _name, parsed_type, parsed_default = _split_rendered_param(rendered)
                        annotation = getattr(param, "annotation", None) or parsed_type
                        default = getattr(param, "default", None)
                        if default is None:
                            default = parsed_default
                        parameters.append(
                            ParameterInfo(
                                name=param.name,
                                type_hint=str(annotation) if annotation else None,
                                default_value=str(default) if default else None,
                            )
                        )
                else:
                    signature_str = primary_def.description
            except ValueError as e:
                # Jedi bug: "not enough values to unpack" for some builtins
                logger.debug(
                    "Jedi get_signatures failed for %r: %s", primary_def.name, e
                )
                signature_str = primary_def.description
            except Exception as e:
                logger.warning("Jedi get_signatures unexpected error: %s", e)
                return None

            return HoverDetails(
                name=primary_def.name,
                kind=primary_def.type,
                signature=signature_str,
                parameters=parameters,
                return_type=return_type,
                docstring=primary_def.docstring() or None,
            )

        except Exception as e:
            logger.error("Jedi hover analysis failed: %s", str(e), exc_info=True)
            return None

    @_serialized
    def get_definition(self, context: PythonContext) -> Optional[DefinitionLocation]:
        """
        Traces the execution back to the target definition location.
        """
        script = self._get_script(context)
        if not script:
            return None

        try:
            try:
                try:
                    definitions = script.goto(
                        line=context.line,
                        column=context.column,
                        follow_imports=True,
                    )
                except TypeError:
                    definitions = script.goto(line=context.line, column=context.column)
                if not definitions:
                    definitions = script.infer(line=context.line, column=context.column)
            except Exception as e:
                logger.warning("Jedi subprocess goto failed: %s", e)
                return None

            if not definitions:
                return None

            target = definitions[0]

            file_path = str(target.module_path) if target.module_path else None

            context_line = None
            try:
                context_line = target.get_line_code()
            except Exception:
                pass

            return DefinitionLocation(
                file_path=file_path,
                line=int(target.line) if target.line else 1,
                column=int(target.column) if target.column else 0,
                context_line=context_line,
                in_buffer=_in_buffer(target, context),
            )

        except Exception as e:
            logger.error("Jedi goto definition trace failed: %s", str(e), exc_info=True)
            return None

    @_serialized
    def get_references(self, context: PythonContext) -> List[DefinitionLocation]:
        """Return every usage of the symbol at the cursor across the project.

        Builtins and stdlib stubs are excluded, duplicates are dropped, and the list is ordered
        with the current file first, then by path and position. At most ``_MAX_REFERENCES``
        results are returned.

        Args:
            context: Buffer snapshot with a 1-based line and 0-based column.

        Returns:
            The references as 1-based-line locations; empty when the cursor is not on a name.
            Locations in an unsaved buffer have no ``file_path`` and ``in_buffer`` set.
        """
        script = self._get_script(context)
        if not script:
            return []
        try:
            names = script.get_references(
                line=context.line, column=context.column, include_builtins=False
            )
        except Exception as exc:
            logger.warning("Jedi references failed: %s", exc)
            return []

        current = os.path.abspath(context.file_path) if context.file_path else None
        seen: set = set()
        locations: List[DefinitionLocation] = []
        for name in names:
            if name.line is None:
                continue
            in_buffer = _in_buffer(name, context)
            if name.module_path:
                module_path = str(name.module_path)
            elif in_buffer:
                module_path = None
            else:
                continue
            key = (module_path, name.line, name.column)
            if key in seen:
                continue
            seen.add(key)
            try:
                context_line = name.get_line_code().strip()
            except Exception:
                context_line = None
            locations.append(
                DefinitionLocation(
                    file_path=module_path,
                    line=int(name.line),
                    column=int(name.column or 0),
                    context_line=context_line,
                    in_buffer=in_buffer,
                )
            )
        locations.sort(
            key=lambda loc: (
                not loc.in_buffer and loc.file_path != current,
                loc.file_path or "",
                loc.line,
                loc.column,
            )
        )
        return locations[:_MAX_REFERENCES]

    @_serialized
    def get_signatures(self, context: PythonContext):
        """Return the signatures of the call at the cursor as a ``SignatureHelp``.

        Args:
            context: Buffer snapshot with a 1-based line and 0-based column.

        Returns:
            A ``SignatureHelp``, or None outside a call.
        """
        from editor.Ironica.utils.signature_help import (
            SignatureHelp,
            SignatureInformation,
            parameter_offsets,
        )

        script = self._get_script(context)
        if script is None:
            return None
        try:
            signatures = script.get_signatures(line=context.line, column=context.column)
        except Exception as exc:
            logger.debug("Jedi signature lookup failed: %s", exc)
            return None
        if not signatures:
            return None

        infos = []
        active_parameter = -1
        for signature in signatures:
            try:
                label = signature.to_string()
                params = [param.to_string() for param in signature.params]
                doc = signature.docstring(raw=True).strip().split("\n\n", 1)[0]
            except Exception:
                continue
            open_paren = label.find("(")
            infos.append(
                SignatureInformation(
                    label=label,
                    parameters=parameter_offsets(label, params, max(open_paren, 0)),
                    documentation=" ".join(doc.split()),
                )
            )
            if active_parameter < 0 and signature.index is not None:
                active_parameter = int(signature.index)
        if not infos:
            return None
        return SignatureHelp(
            signatures=tuple(infos), active_signature=0, active_parameter=active_parameter
        )

    @_serialized
    def get_completions(self, context: PythonContext) -> List[CompletionDetails]:
        """Return code-completion suggestions at the cursor position."""
        script = self._get_script(context)
        if not script:
            return []

        try:
            jedi_completions = script.complete(
                line=context.line,
                column=context.column,
            )
        except Exception as e:
            logger.warning("Jedi complete failed: %s", e)
            return []

        results: List[CompletionDetails] = []
        for comp in jedi_completions:
            try:
                sig_parts: List[str] = []
                for sig in comp.get_signatures():
                    sig_parts.append(sig.to_string())
                signature = ", ".join(sig_parts)
            except Exception:
                signature = ""

            results.append(
                CompletionDetails(
                    text=comp.name,
                    # NOTE: comp.complete is only the missing suffix; callers
                    insert_text=comp.name,
                    kind=comp.type or "",
                    signature=signature,
                )
            )

        return results
