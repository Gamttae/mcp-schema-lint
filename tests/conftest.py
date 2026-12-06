"""Shared helpers for the mcp-schema-lint test suite."""

from __future__ import annotations

import json

import pytest

from mcp_schema_lint.loader import parse_document


def mcp_tool(schema, name="demo", description="Does a thing."):
    return {
        "name": name,
        "description": description,
        "inputSchema": schema,
    }


def anthropic_tool(schema, name="demo", description="Does a thing."):
    return {"name": name, "description": description, "input_schema": schema}


def openai_tool(schema, name="demo", description="Does a thing."):
    return {
        "type": "function",
        "function": {"name": name, "description": description, "parameters": schema},
    }


def tool_from(obj):
    """Parse a single tool object into a Tool."""
    return parse_document(obj)[0]


@pytest.fixture
def make_tool():
    return tool_from


@pytest.fixture
def write_json(tmp_path):
    def _write(data, name="tools.json"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, str):
            path.write_text(data, encoding="utf-8")
        else:
            path.write_text(json.dumps(data), encoding="utf-8")
        return str(path)

    return _write


def rules(diagnostics):
    return [d.rule for d in diagnostics]


def only(diagnostics, rule):
    return [d for d in diagnostics if d.rule == rule]


def paths(diagnostics):
    return [d.path for d in diagnostics]


def clean_schema(**extra):
    schema = {
        "type": "object",
        "properties": {"query": {"type": "string", "description": "Search query."}},
        "required": ["query"],
        "additionalProperties": False,
    }
    schema.update(extra)
    return schema
