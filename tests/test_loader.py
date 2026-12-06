"""Loader and format-detection tests."""

from __future__ import annotations

import json

import pytest

from mcp_schema_lint.loader import (
    CONTAINER_FUNCTIONS,
    CONTAINER_LIST,
    CONTAINER_MCP_RESULT,
    CONTAINER_SINGLE,
    CONTAINER_TOOLS,
    FORMAT_ANTHROPIC,
    FORMAT_MCP,
    FORMAT_OPENAI,
    LintError,
    load_tools,
    parse_document,
)

from .conftest import anthropic_tool, mcp_tool, openai_tool

SCHEMA = {"type": "object", "properties": {"q": {"type": "string"}}, "required": ["q"]}


def test_detect_openai_wrapper():
    tool = parse_document([openai_tool(SCHEMA)])[0]
    assert tool.format == FORMAT_OPENAI
    assert tool.schema_path == "$[0].function.parameters"
    assert tool.schema == SCHEMA


def test_detect_anthropic():
    tool = parse_document([anthropic_tool(SCHEMA)])[0]
    assert tool.format == FORMAT_ANTHROPIC
    assert tool.schema_path == "$[0].input_schema"


def test_detect_mcp():
    tool = parse_document([mcp_tool(SCHEMA)])[0]
    assert tool.format == FORMAT_MCP
    assert tool.schema_path == "$[0].inputSchema"


def test_detect_flat_parameters():
    tool = parse_document([{"name": "flat", "description": "d", "parameters": SCHEMA}])[0]
    assert tool.format == FORMAT_OPENAI
    assert tool.schema == SCHEMA


def test_detect_unknown_raises():
    with pytest.raises(LintError, match="cannot detect tool format"):
        parse_document([{"name": "weird", "arguments": {}}])


def test_parse_bare_list():
    tools = parse_document([mcp_tool(SCHEMA, name="a"), mcp_tool(SCHEMA, name="b")])
    assert [t.name for t in tools] == ["a", "b"]
    assert all(t.container == CONTAINER_LIST for t in tools)


def test_parse_tools_container():
    tools = parse_document({"tools": [mcp_tool(SCHEMA)]})
    assert tools[0].container == CONTAINER_TOOLS
    assert tools[0].item_path == "$.tools[0]"


def test_parse_functions_container():
    tools = parse_document({"functions": [openai_tool(SCHEMA)]})
    assert tools[0].container == CONTAINER_FUNCTIONS
    assert tools[0].item_path == "$.functions[0]"


def test_parse_mcp_result_container():
    tools = parse_document({"jsonrpc": "2.0", "result": {"tools": [mcp_tool(SCHEMA)]}})
    assert tools[0].container == CONTAINER_MCP_RESULT
    assert tools[0].item_path == "$.result.tools[0]"


def test_parse_single_object():
    tools = parse_document(mcp_tool(SCHEMA))
    assert len(tools) == 1
    assert tools[0].container == CONTAINER_SINGLE
    assert tools[0].item_path == "$"


def test_parse_indices_in_item_paths():
    tools = parse_document({"tools": [mcp_tool(SCHEMA, name="a"), mcp_tool(SCHEMA, name="b")]})
    assert [t.item_path for t in tools] == ["$.tools[0]", "$.tools[1]"]


def test_empty_tool_list():
    assert parse_document({"tools": []}) == []


def test_non_object_schema_raises():
    with pytest.raises(LintError, match="expected a JSON object"):
        parse_document([{"name": "bad", "inputSchema": "nope"}])


def test_non_object_tool_raises():
    with pytest.raises(LintError, match="must be a JSON object"):
        parse_document(["nope"])


def test_mcp_error_response_raises():
    with pytest.raises(LintError, match="MCP error response"):
        parse_document({"error": {"code": -32601, "message": "method not found"}})


def test_unnamed_tool_placeholder():
    tool = parse_document([{"inputSchema": SCHEMA}])[0]
    assert tool.name == "<unnamed>"


def test_load_single_file(write_json):
    path = write_json({"tools": [mcp_tool(SCHEMA)]})
    tools = load_tools([path])
    assert len(tools) == 1
    assert tools[0].source.endswith("tools.json")


def test_load_directory_recurses(write_json, tmp_path):
    write_json({"tools": [mcp_tool(SCHEMA, name="one")]}, name="a/one.json")
    write_json({"tools": [mcp_tool(SCHEMA, name="two")]}, name="b/deep/two.json")
    tools = load_tools([str(tmp_path)])
    assert [t.name for t in tools] == ["one", "two"]


def test_load_invalid_json_raises(write_json):
    path = write_json("{not json")
    with pytest.raises(LintError, match="invalid JSON"):
        load_tools([path])


def test_load_empty_file_raises(write_json):
    path = write_json("   ")
    with pytest.raises(LintError, match="file is empty"):
        load_tools([path])


def test_load_missing_path_raises():
    with pytest.raises(LintError, match="no such file"):
        load_tools(["/definitely/not/here.json"])


def test_load_no_input_raises():
    with pytest.raises(LintError, match="no input"):
        load_tools([])


def test_load_stdin_text():
    tools = load_tools([], json.dumps({"tools": [mcp_tool(SCHEMA)]}))
    assert len(tools) == 1
    assert tools[0].source == "<stdin>"


def test_load_dash_reads_stdin():
    tools = load_tools(["-"], json.dumps([mcp_tool(SCHEMA)]))
    assert tools[0].source == "<stdin>"


def test_directory_without_json_raises(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(LintError, match="no .json or .toml files"):
        load_tools([str(empty)])
