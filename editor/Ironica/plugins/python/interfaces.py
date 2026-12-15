"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.
Abstract interface for the Python language support system.
"""

from abc import ABC, abstractmethod
from typing import List, Optional

from .domain_models import (
    CompletionDetails,
    DefinitionLocation,
    HoverDetails,
    PythonContext,
)


class IJediAdapter(ABC):
    """An abstract class bridge isolation interface."""

    @abstractmethod
    def get_hover(self, context: PythonContext) -> Optional[HoverDetails]:
        """Retrieves hovering signature and docstring information for the cursor location."""
        pass

    @abstractmethod
    def get_definition(self, context: PythonContext) -> Optional[DefinitionLocation]:
        """Locates the definition file and position coordinates of the symbol under the cursor."""
        pass

    @abstractmethod
    def get_completions(self, context: PythonContext) -> List["CompletionDetails"]:
        """Return code-completion suggestions at the cursor position."""
        pass

    def get_signatures(self, context: PythonContext):
        """Return the ``SignatureHelp`` of the call at the cursor, or None.

        Optional: adapters that do not implement it provide no signature help.
        """
        return None

    def get_references(self, context: PythonContext) -> List[DefinitionLocation]:
        """Return every reference to the symbol at the cursor, its definition included.

        Optional: adapters that do not implement it provide no references.
        """
        return []
