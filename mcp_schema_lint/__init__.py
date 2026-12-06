"""mcp-schema-lint: static linter for MCP tool schemas and LLM tool definitions."""

from __future__ import annotations

from .loader import LintError, Tool, load_tools
from .rules import Diagnostic, lint_tools
from .tokens import estimate_tokens

__version__ = "0.1.0"

__all__ = [
    "Diagnostic",
    "LintError",
    "Tool",
    "estimate_tokens",
    "lint_tools",
    "load_tools",
    "__version__",
]
