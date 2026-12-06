"""Load tool definitions from JSON or TOML files, directories or stdin.

Three definition formats are understood and normalised into :class:`Tool`:

* OpenAI chat-completions function tool: ``{"type": "function", "function": {...}}``
* Anthropic tool: ``{"name": ..., "input_schema": {...}}``
* MCP ``tools/list`` entry: ``{"name": ..., "inputSchema": {...}}``

Containers may be a bare list, ``{"tools": [...]}``, ``{"functions": [...]}`` or an
MCP ``tools/list`` response ``{"result": {"tools": [...]}}``.

``.toml`` files hold the same shapes as TOML tables (``[[tools]]`` arrays of tables) and
need Python 3.11+ for the standard-library ``tomllib`` parser; older interpreters get a
clear error instead of a wrong guess.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

try:  # Python 3.11+
    import tomllib

    TOML_SUPPORTED = True
except ModuleNotFoundError:  # pragma: no cover - only on Python 3.9/3.10
    tomllib = None  # type: ignore[assignment]
    TOML_SUPPORTED = False

TOML_HINT = (
    "TOML input needs Python 3.11+ (the standard-library tomllib parser); "
    "run this command with Python 3.11 or later, or convert the file to JSON"
)

FORMAT_OPENAI = "openai"
FORMAT_ANTHROPIC = "anthropic"
FORMAT_MCP = "mcp"
FORMAT_UNKNOWN = "unknown"

CONTAINER_LIST = "list"
CONTAINER_TOOLS = "tools"
CONTAINER_FUNCTIONS = "functions"
CONTAINER_MCP_RESULT = "mcp_result"
CONTAINER_SINGLE = "single"

_SCHEMA_KEY_BY_FORMAT = {
    FORMAT_OPENAI: "function.parameters",
    FORMAT_ANTHROPIC: "input_schema",
    FORMAT_MCP: "inputSchema",
    FORMAT_UNKNOWN: "",
}


class LintError(Exception):
    """Raised when input cannot be read or is not a tool definition document."""


@dataclass
class Tool:
    """One normalised tool definition."""

    name: str
    description: Optional[str]
    schema: Dict[str, Any]
    format: str
    container: str
    source: str
    index: int
    raw: Dict[str, Any] = field(default_factory=dict)
    item_path: str = "$"

    @property
    def schema_path(self) -> str:
        suffix = _SCHEMA_KEY_BY_FORMAT.get(self.format, "")
        if not suffix:
            return self.item_path
        return self.item_path + "." + suffix


def _item_path(container: str, index: int) -> str:
    if container == CONTAINER_LIST:
        return "$[%d]" % index
    if container == CONTAINER_TOOLS:
        return "$.tools[%d]" % index
    if container == CONTAINER_FUNCTIONS:
        return "$.functions[%d]" % index
    if container == CONTAINER_MCP_RESULT:
        return "$.result.tools[%d]" % index
    return "$"


def detect_format(obj: Any) -> Tuple[str, Dict[str, Any], Any, Optional[str]]:
    """Return ``(format, holder, schema, description)`` for one tool object.

    ``holder`` is the object that carries ``name``/``description`` for the format.
    """
    if not isinstance(obj, dict):
        raise LintError("tool definition must be a JSON object, got %s" % type(obj).__name__)
    fn = obj.get("function")
    if isinstance(fn, dict):
        schema = fn.get("parameters", {})
        return FORMAT_OPENAI, fn, schema, fn.get("description")
    if "input_schema" in obj:
        return FORMAT_ANTHROPIC, obj, obj.get("input_schema", {}), obj.get("description")
    if "inputSchema" in obj:
        return FORMAT_MCP, obj, obj.get("inputSchema", {}), obj.get("description")
    if "parameters" in obj:
        return FORMAT_OPENAI, obj, obj.get("parameters", {}), obj.get("description")
    raise LintError(
        "cannot detect tool format: expected 'function', 'input_schema', 'inputSchema' "
        "or 'parameters' (keys: %s)" % ", ".join(sorted(obj)[:8])
    )


def _make_tool(obj: Any, container: str, index: int, source: str) -> Tool:
    fmt, holder, schema, description = detect_format(obj)
    if schema is None:
        schema = {}
    if not isinstance(schema, dict):
        raise LintError(
            "%s: schema for tool %r is %s, expected a JSON object"
            % (source, holder.get("name", "<unnamed>"), type(schema).__name__)
        )
    name = holder.get("name")
    if not isinstance(name, str) or not name:
        name = "<unnamed>"
    return Tool(
        name=name,
        description=description if isinstance(description, str) else None,
        schema=schema,
        format=fmt,
        container=container,
        source=source,
        index=index,
        raw=obj,
        item_path=_item_path(container, index),
    )


def parse_document(doc: Any, source: str = "<stdin>") -> List[Tool]:
    """Turn a parsed JSON document into a list of :class:`Tool`."""
    container = None
    items: List[Any] = []
    if isinstance(doc, list):
        container = CONTAINER_LIST
        items = doc
    elif isinstance(doc, dict):
        if isinstance(doc.get("tools"), list):
            container = CONTAINER_TOOLS
            items = doc["tools"]
        elif isinstance(doc.get("functions"), list):
            container = CONTAINER_FUNCTIONS
            items = doc["functions"]
        elif isinstance(doc.get("result"), dict) and isinstance(doc["result"].get("tools"), list):
            container = CONTAINER_MCP_RESULT
            items = doc["result"]["tools"]
        elif "error" in doc and "tools" not in doc:
            raise LintError(
                "%s: document is an MCP error response, not a tools/list result" % source
            )
        else:
            container = CONTAINER_SINGLE
            items = [doc]
    else:
        raise LintError("%s: top-level JSON must be an object or a list" % source)

    if not items:
        return []
    tools = []
    for index, item in enumerate(items):
        tools.append(_make_tool(item, container, index, source))
    return tools


def load_json_file(path: str) -> Any:
    try:
        with open(path, encoding="utf-8-sig") as fh:
            text = fh.read()
    except OSError as exc:
        raise LintError("cannot read %s: %s" % (path, exc)) from exc
    if not text.strip():
        raise LintError("%s: file is empty" % path)
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise LintError("%s: invalid JSON: %s" % (path, exc)) from exc


def _expand_paths(paths: List[str]) -> List[str]:
    files: List[str] = []
    for path in paths:
        if os.path.isdir(path):
            found = []
            for root, _dirs, names in os.walk(path):
                for name in sorted(names):
                    if name.lower().endswith((".json", ".toml")):
                        found.append(os.path.join(root, name))
            files.extend(sorted(found))
        else:
            files.append(path)
    return files


def load_toml_file(path: str) -> Any:
    """Parse a TOML file into the same JSON-like document shapes as JSON input."""
    if tomllib is None:  # pragma: no cover - only on Python 3.9/3.10
        raise LintError("%s: %s" % (path, TOML_HINT))
    try:
        with open(path, "rb") as fh:
            return tomllib.load(fh)
    except OSError as exc:
        raise LintError("cannot read %s: %s" % (path, exc)) from exc
    except tomllib.TOMLDecodeError as exc:
        raise LintError("%s: invalid TOML: %s" % (path, exc)) from exc


def load_document(path: str) -> Any:
    """Load one input file, choosing the parser from its extension."""
    if path.lower().endswith(".toml"):
        return load_toml_file(path)
    return load_json_file(path)


def load_tools(paths: Optional[List[str]] = None, stdin_text: Optional[str] = None) -> List[Tool]:
    """Load tools from files, directories, or stdin.

    ``paths`` containing ``"-"`` reads stdin.  With no paths at all, ``stdin_text`` is
    used when provided; otherwise an error is raised so the CLI can decide.
    """
    paths = list(paths or [])
    tools: List[Tool] = []
    if not paths:
        if stdin_text is None:
            raise LintError("no input: pass JSON file or directory paths, or pipe JSON on stdin")
        tools.extend(parse_document(json.loads(stdin_text), "<stdin>"))
        return tools

    files = _expand_paths(paths)
    if not files:
        raise LintError("no .json or .toml files found under: %s" % ", ".join(paths))
    for path in files:
        if path == "-":
            if stdin_text is None:
                raise LintError("'-' given for stdin but no stdin text was supplied")
            doc = json.loads(stdin_text)
            tools.extend(parse_document(doc, "<stdin>"))
        elif not os.path.exists(path):
            raise LintError("cannot read %s: no such file or directory" % path)
        else:
            tools.extend(parse_document(load_document(path), path))
    return tools
