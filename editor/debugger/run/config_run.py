"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.
Module to configure run options for DreamStudio for any file type.
"""

import os
import subprocess
from typing import Any, Dict, List, Optional, Tuple, Union

from editor.debugger.run.python_resolver import find_global_python
from editor.utils.io import load_json, save_json
from editor.utils.platform_support import background_process_kwargs


class ConfigRun:
    """Main module to configure run options, save options, and execute them."""

    def __init__(
        self,
        file_path: Optional[str] = None,
        config_name: str = "dsconfig",
        options: Optional[Dict[str, Any]] = None,
        config_file_path: Optional[str] = None,
    ):
        self.file_path = file_path
        self.config_name = config_name
        self.options = options if options is not None else {}
        self.config_file_path = config_file_path or f"{self.config_name}.json"

        if not self.options:
            self.options = {
                "config_name": self.config_name,
                "file_path": self.file_path or "",
                "Arg": "python3",
                "Parameters": [],
            }

    def save_config(self, save_path: Optional[str] = None, indent: int = 4) -> str:
        """Saves current run configurations into a JSON file."""
        target_path = save_path or self.config_file_path

        self.options["config_name"] = self.config_name
        if self.file_path:
            self.options["file_path"] = self.file_path

        save_json(target_path, self.options, indent=indent)

        self.config_file_path = target_path
        return target_path

    def load_config(self, source_path: Optional[str] = None) -> Dict[str, Any]:
        """Loads and extracts configuration options from a JSON file."""
        target_path = source_path or self.config_file_path

        if not os.path.exists(target_path):
            raise FileNotFoundError(f"Config file not found: {target_path}")

        self.options = load_json(target_path, default=None)
        if self.options is None:
            raise ValueError(f"Invalid run configuration: {target_path}")

        self.config_name = self.options.get("config_name", self.config_name)
        self.file_path = self.options.get("file_path", self.file_path)
        self.config_file_path = target_path

        return self.options

    def build_command(self, cwd: Optional[str] = None) -> Tuple[List[str], str]:
        """Resolves the configured executable, target file, and parameters into
        an argv sequence plus a working directory — without launching any
        process."""
        arg = (
            self.options.get("Arg")
            or self.options.get("interpreter")
            or find_global_python()
        )
        parameters = self.options.get("Parameters", self.options.get("args", []))
        file_to_run = (
            self.file_path
            or self.options.get("file_path")
            or self.options.get("target")
        )

        if not file_to_run:
            raise ValueError("No file path specified in configuration to run.")

        file_to_run = os.path.expanduser(str(file_to_run))

        cmd: List[str] = [str(arg), file_to_run]

        if isinstance(parameters, list):
            cmd.extend(map(str, parameters))
        elif isinstance(parameters, str) and parameters.strip():
            cmd.append(parameters)

        if cwd and os.path.isdir(cwd):
            return cmd, os.path.abspath(cwd)
        return cmd, os.path.dirname(os.path.abspath(file_to_run))

    def run(
        self, cwd: Optional[str] = None, async_mode: bool = True
    ) -> Union[subprocess.Popen, subprocess.CompletedProcess]:
        """Executes the target script using subprocess according to saved config options."""
        cmd, work_dir = self.build_command(cwd=cwd)

        if async_mode:
            return subprocess.Popen(
                cmd,
                cwd=work_dir,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                **background_process_kwargs(),
                bufsize=1,
            )
        else:
            return subprocess.run(
                cmd, cwd=work_dir, capture_output=True, **background_process_kwargs()
            )
