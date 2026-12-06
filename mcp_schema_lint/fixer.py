"""Canonical output: sorted keys plus the missing ``additionalProperties: false``."""

from __future__ import annotations

import json
from typing import Any, Dict, List

from .loader import (
    CONTAINER_FUNCTIONS,
    CONTAINER_LIST,
    CONTAINER_MCP_RESULT,
    CONTAINER_TOOLS,
    FORMAT_ANTHROPIC,
    FORMAT_MCP,
    FORMAT_OPENAI,
    Tool,
)

_MAP_KEYS = ("properties", "patternProperties", "$defs", "definitions", "dependentSchemas")
_LIST_KEYS = ("allOf", "anyOf", "oneOf", "prefixItems")
_SINGLE_KEYS = (
    "items",
    "additionalProperties",
    "additionalItems",
    "unevaluatedProperties",
    "unevaluatedItems",
    "not",
    "contains",
    "propertyNames",
    "if",
    "then",
    "else",
)


def _is_object_schema(node: Dict[str, Any]) -> bool:
    typ = node.get("type")
    if typ == "object" or (isinstance(typ, list) and "object" in typ):
        return True
    return "properties" in node


def canonicalize_schema(schema: Any) -> Any:
    """Return a copy with sorted keys and ``additionalProperties: false`` filled in."""
    if not isinstance(schema, dict):
        return schema
    out: Dict[str, Any] = {}
    for key, value in schema.items():
        if key in _MAP_KEYS and isinstance(value, dict):
            out[key] = {
                name: canonicalize_schema(sub) if isinstance(sub, dict) else sub
                for name, sub in value.items()
            }
        elif key in _LIST_KEYS and isinstance(value, list):
            out[key] = [canonicalize_schema(sub) if isinstance(sub, dict) else sub for sub in value]
        elif key in _SINGLE_KEYS and isinstance(value, dict):
            out[key] = canonicalize_schema(value)
        elif key == "items" and isinstance(value, list):
            out[key] = [canonicalize_schema(sub) if isinstance(sub, dict) else sub for sub in value]
        else:
            out[key] = value
    if _is_object_schema(out) and "additionalProperties" not in out:
        out["additionalProperties"] = False
    return {key: out[key] for key in sorted(out)}


def _render_tool(tool: Tool) -> Dict[str, Any]:
    fixed = canonicalize_schema(tool.schema)
    if tool.format == FORMAT_OPENAI and isinstance(tool.raw.get("function"), dict):
        rendered = dict(tool.raw)
        function = dict(tool.raw["function"])
        function["parameters"] = fixed
        rendered["function"] = function
    elif tool.format == FORMAT_ANTHROPIC:
        rendered = dict(tool.raw)
        rendered["input_schema"] = fixed
    elif tool.format == FORMAT_MCP:
        rendered = dict(tool.raw)
        rendered["inputSchema"] = fixed
    else:  # pragma: no cover - detect_format never returns unknown
        rendered = dict(tool.raw)
    return rendered


def _wrap(tools: List[Dict[str, Any]], container: str) -> Any:
    if container == CONTAINER_TOOLS:
        return {"tools": tools}
    if container == CONTAINER_FUNCTIONS:
        return {"functions": tools}
    if container == CONTAINER_MCP_RESULT:
        return {"result": {"tools": tools}}
    if len(tools) == 1 and container not in (CONTAINER_LIST,):
        return tools[0]
    return tools


def canonical_document(tools: List[Tool]) -> Any:
    """Build the fixed document, keeping the input container shape."""
    rendered = [_render_tool(tool) for tool in tools]
    containers = {tool.container for tool in tools}
    if len(containers) == 1:
        return _wrap(rendered, containers.pop())
    return rendered


def dumps(document: Any) -> str:
    return json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
