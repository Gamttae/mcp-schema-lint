"""Lint rules MCP001..MCP009.

Every diagnostic carries a rule id, a severity (``error``/``warn``/``info``) and a
JSON path rooted at the parsed input document, for example
``$.tools[0].inputSchema.properties.query``.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Dict, Iterator, List, Optional, Tuple

from .loader import Tool

SEVERITY_ORDER = {"info": 0, "warn": 1, "error": 2}
MAX_DESCRIPTION_CHARS = 300
MAX_SCHEMA_DEPTH = 4

_IDENT = re.compile(r"^[A-Za-z_$][A-Za-z0-9_$]*$")

_DYNAMIC_PATTERNS = (
    (re.compile(r"\b\d{4}-\d{2}-\d{2}\b"), "an ISO date"),
    (re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b"), "a clock time"),
    (
        re.compile(
            r"\b(?:last updated|updated at|generated at|as of|timestamp|current date|"
            r"today is|now:)\b",
            re.IGNORECASE,
        ),
        "dynamic wording",
    ),
    (re.compile(r"\b1[67]\d{8}\b|\b\d{10,13}\b"), "an epoch-like number"),
)


@dataclass(frozen=True)
class Diagnostic:
    rule: str
    severity: str
    path: str
    message: str

    def as_dict(self) -> Dict[str, str]:
        return {
            "rule": self.rule,
            "severity": self.severity,
            "path": self.path,
            "message": self.message,
        }


def key_path(path: str, key: str) -> str:
    """Append a JSON object key to a path, using dot form when unambiguous."""
    if _IDENT.match(key):
        return "%s.%s" % (path, key)
    return "%s[%s]" % (path, json.dumps(key, ensure_ascii=False))


def _index_path(path: str, index: int) -> str:
    return "%s[%d]" % (path, index)


_SCHEMA_MAP_KEYS = ("properties", "patternProperties", "$defs", "definitions", "dependentSchemas")
_SCHEMA_LIST_KEYS = ("allOf", "anyOf", "oneOf", "prefixItems")
_SCHEMA_SINGLE_KEYS = (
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


def walk_schema(node: Any, path: str, depth: int = 1) -> Iterator[Tuple[Dict[str, Any], str, int]]:
    """Yield every schema node (dict) with its JSON path and depth.

    The root schema has depth 1.  Only schema-valued keywords are followed, so
    ``enum``/``default``/``const`` payloads are never mistaken for schemas.
    """
    if not isinstance(node, dict):
        return
    yield node, path, depth
    for key in _SCHEMA_MAP_KEYS:
        container = node.get(key)
        if isinstance(container, dict):
            for name, sub in container.items():
                if isinstance(sub, dict):
                    yield from walk_schema(sub, key_path(key_path(path, key), str(name)), depth + 1)
    for key in _SCHEMA_LIST_KEYS:
        container = node.get(key)
        if isinstance(container, list):
            for index, sub in enumerate(container):
                if isinstance(sub, dict):
                    yield from walk_schema(sub, _index_path(key_path(path, key), index), depth + 1)
    for key in _SCHEMA_SINGLE_KEYS:
        sub = node.get(key)
        if isinstance(sub, dict):
            yield from walk_schema(sub, key_path(path, key), depth + 1)
        elif isinstance(sub, list) and key == "items":
            for index, item in enumerate(sub):
                if isinstance(item, dict):
                    yield from walk_schema(item, _index_path(key_path(path, key), index), depth + 1)


def _is_object_schema(node: Dict[str, Any]) -> bool:
    typ = node.get("type")
    if typ == "object":
        return True
    if isinstance(typ, list) and "object" in typ:
        return True
    return "properties" in node


def _optional_hint(prop: Dict[str, Any]) -> bool:
    desc = prop.get("description")
    if isinstance(desc, str) and re.search(r"\b(optional|nullable)\b", desc, re.IGNORECASE):
        return True
    typ = prop.get("type")
    if typ == "null" or (isinstance(typ, list) and "null" in typ):
        return True
    if "default" in prop:
        return True
    for combinator in ("anyOf", "oneOf"):
        branches = prop.get(combinator)
        if isinstance(branches, list):
            for branch in branches:
                if isinstance(branch, dict) and branch.get("type") == "null":
                    return True
    return False


def _local_refs(node: Any) -> Iterator[str]:
    for sub, _path, _depth in walk_schema(node, "$", 1):
        ref = sub.get("$ref")
        if isinstance(ref, str) and ref.startswith(("#/$defs/", "#/definitions/")):
            yield ref.split("/", 1)[1]


def _ref_name(ref: str) -> str:
    return ref.split("/")[-1].replace("~1", "/").replace("~0", "~")


def _visit_defs(
    name: str,
    graph: Dict[str, List[str]],
    state: Dict[str, int],
    stack: List[str],
    found: List[Tuple[str, List[str]]],
) -> None:
    state[name] = 1
    stack.append(name)
    for target in graph.get(name, []):
        if target not in graph:
            continue
        if state.get(target) == 1:
            found.append((name, stack[stack.index(target) :] + [target]))
        elif state.get(target, 0) == 0:
            _visit_defs(target, graph, state, stack, found)
    stack.pop()
    state[name] = 2


def _circular_refs(schema: Dict[str, Any], base: str) -> List[Tuple[str, str]]:
    out: List[Tuple[str, str]] = []
    for container_key in ("$defs", "definitions"):
        defs = schema.get(container_key)
        if not isinstance(defs, dict):
            continue
        graph: Dict[str, List[str]] = {}
        for name, sub in defs.items():
            if isinstance(sub, dict):
                graph[str(name)] = [_ref_name(r) for r in _local_refs(sub)]
        state: Dict[str, int] = {}
        cycles: List[Tuple[str, List[str]]] = []
        for name in graph:
            if state.get(name, 0) == 0:
                _visit_defs(name, graph, state, [], cycles)
        for name, cycle in cycles:
            out.append((key_path(key_path(base, container_key), name), " -> ".join(cycle)))
    return out


def _description_drift(path: str, text: str, label: str) -> List[Diagnostic]:
    """MCP008: wording that changes between builds breaks the cached prefix."""
    out: List[Diagnostic] = []
    for pattern, what in _DYNAMIC_PATTERNS:
        match = pattern.search(text)
        if match:
            out.append(
                Diagnostic(
                    "MCP008",
                    "info",
                    path,
                    "%s description contains %s (%r); changing text breaks prompt-cache prefixes"
                    % (label, what, match.group(0)),
                )
            )
    return out


def _tool_description_diagnostics(path: str, text: Optional[str]) -> List[Diagnostic]:
    """MCP004: the tool description itself — missing, or over the token budget."""
    out: List[Diagnostic] = []
    if not isinstance(text, str) or not text.strip():
        out.append(
            Diagnostic(
                "MCP004",
                "warn",
                path,
                "tool description is missing; models guess the intent and call it wrongly",
            )
        )
        return out
    if len(text) > MAX_DESCRIPTION_CHARS:
        out.append(
            Diagnostic(
                "MCP004",
                "warn",
                path,
                "tool description is %d chars (>%d); trim it to save context tokens"
                % (len(text), MAX_DESCRIPTION_CHARS),
            )
        )
    out.extend(_description_drift(path, text, "tool"))
    return out


def _parameter_description_diagnostics(path: str, text: Optional[str]) -> List[Diagnostic]:
    """MCP009: one property's description — missing, or over the same token budget."""
    out: List[Diagnostic] = []
    if not isinstance(text, str) or not text.strip():
        out.append(
            Diagnostic(
                "MCP009",
                "info",
                path,
                "parameter description is missing; models guess the intent and call it wrongly",
            )
        )
        return out
    if len(text) > MAX_DESCRIPTION_CHARS:
        out.append(
            Diagnostic(
                "MCP009",
                "info",
                path,
                "parameter description is %d chars (>%d); trim it to save context tokens"
                % (len(text), MAX_DESCRIPTION_CHARS),
            )
        )
    out.extend(_description_drift(path, text, "parameter"))
    return out


def lint_tool(tool: Tool) -> List[Diagnostic]:
    """Run every rule against one tool."""
    out: List[Diagnostic] = []
    schema = tool.schema
    spath = tool.schema_path

    # ---- MCP001: top level must be an object schema -------------------------
    if not isinstance(schema, dict) or not schema:
        out.append(
            Diagnostic(
                "MCP001",
                "error",
                spath,
                'top-level schema is empty; expected {"type": "object", "properties": {...}}',
            )
        )
    else:
        typ = schema.get("type")
        if typ is None:
            out.append(
                Diagnostic(
                    "MCP001",
                    "error",
                    spath,
                    'top-level schema has no "type"; expected "object"',
                )
            )
        elif typ != "object" and not (isinstance(typ, list) and "object" in typ):
            out.append(
                Diagnostic(
                    "MCP001",
                    "error",
                    key_path(spath, "type"),
                    "top-level type is %s; MCP tools must accept a JSON object" % json.dumps(typ),
                )
            )

    # ---- schema walks -------------------------------------------------------
    max_depth = 0
    unordered: List[str] = []
    anyof_paths: List[Tuple[str, int, str]] = []
    for node, path, depth in walk_schema(schema, spath, 1):
        max_depth = max(max_depth, depth)
        keys = list(node)
        if len(keys) >= 2 and keys != sorted(keys):
            unordered.append(path)

        # MCP002: additionalProperties
        if _is_object_schema(node) and "additionalProperties" not in node:
            out.append(
                Diagnostic(
                    "MCP002",
                    "warn" if depth == 1 else "info",
                    path,
                    'missing "additionalProperties": false; strict/structured-output '
                    "mode rejects undeclared keys",
                )
            )
        elif node.get("additionalProperties") is True:
            out.append(
                Diagnostic(
                    "MCP002",
                    "warn" if depth == 1 else "info",
                    key_path(path, "additionalProperties"),
                    '"additionalProperties": true lets the model invent keys; use false',
                )
            )

        # MCP005: hard keywords
        for combinator in ("anyOf", "oneOf"):
            if combinator in node:
                anyof_paths.append(
                    (key_path(path, combinator), depth, "nested" if depth > 1 else "top-level")
                )
        if "patternProperties" in node:
            out.append(
                Diagnostic(
                    "MCP005",
                    "warn",
                    key_path(path, "patternProperties"),
                    "patternProperties is rarely produced correctly by models; "
                    "enumerate the properties instead",
                )
            )

        # MCP003: required names must exist in properties
        # MCP007: optional properties should be marked optional/nullable
        props = node.get("properties")
        required = node.get("required")
        required_names = set()
        if isinstance(required, list):
            for index, name in enumerate(required):
                if not isinstance(name, str):
                    continue
                required_names.add(name)
                if isinstance(props, dict) and name not in props:
                    out.append(
                        Diagnostic(
                            "MCP003",
                            "error",
                            _index_path(key_path(path, "required"), index),
                            "required name %r is not declared in properties" % name,
                        )
                    )
        if isinstance(props, dict):
            if list(props) != sorted(props):
                unordered.append(path)
            for name, prop in props.items():
                if not isinstance(prop, dict):
                    continue
                ppath = key_path(key_path(path, "properties"), str(name))
                if name not in required_names and not _optional_hint(prop):
                    out.append(
                        Diagnostic(
                            "MCP007",
                            "info",
                            ppath,
                            "property is not required but not marked optional/nullable; "
                            'say "optional" in the description or add a default',
                        )
                    )
                out.extend(_parameter_description_diagnostics(ppath, prop.get("description")))

    # ---- MCP004: tool description ------------------------------------------
    out.extend(_tool_description_diagnostics(tool.item_path + ".description", tool.description))

    # ---- MCP005: anyOf/oneOf depth + maximum depth --------------------------
    for path, depth, where in anyof_paths:
        out.append(
            Diagnostic(
                "MCP005",
                "warn",
                path,
                "%s anyOf/oneOf at depth %d; models frequently pick the wrong branch, "
                "flatten it or use a discriminator" % (where, depth),
            )
        )
    if max_depth >= MAX_SCHEMA_DEPTH:
        out.append(
            Diagnostic(
                "MCP005",
                "warn",
                spath,
                "schema nests %d levels deep (>=%d); flatten it so models stop "
                "emitting truncated objects" % (max_depth, MAX_SCHEMA_DEPTH),
            )
        )
    for path, chain in _circular_refs(schema, spath):
        out.append(
            Diagnostic(
                "MCP005",
                "warn",
                path,
                "circular $ref (%s); recursive schemas cost tokens and confuse strict "
                "JSON generation" % chain,
            )
        )

    # ---- MCP006: key order of the schema itself -----------------------------
    # MCP008 (description drift) is emitted from the description helpers above;
    if unordered:
        out.append(
            Diagnostic(
                "MCP006",
                "info",
                spath,
                "%d object%s in this schema %s not in canonical key order; "
                "`mcp-schema-lint --format canonical` rewrites them"
                % (
                    len(unordered),
                    "" if len(unordered) == 1 else "s",
                    "is" if len(unordered) == 1 else "are",
                ),
            )
        )
    return out


def lint_tools(tools: List[Tool]) -> List[Diagnostic]:
    """Run every rule against every tool and return a stable, sorted list."""
    diagnostics: List[Diagnostic] = []
    for tool in tools:
        diagnostics.extend(lint_tool(tool))
    diagnostics.sort(
        key=lambda d: (
            d.path,
            d.rule,
            -SEVERITY_ORDER.get(d.severity, 0),
            d.message,
        )
    )
    return diagnostics


def count_by_severity(diagnostics: List[Diagnostic]) -> Dict[str, int]:
    counts = {"error": 0, "warn": 0, "info": 0}
    for d in diagnostics:
        counts[d.severity] = counts.get(d.severity, 0) + 1
    return counts
