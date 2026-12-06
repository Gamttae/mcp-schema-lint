"""TOML input tests (standard-library ``tomllib``, Python 3.11+)."""

from __future__ import annotations

import pytest

from mcp_schema_lint import loader
from mcp_schema_lint.cli import EXIT_OK, main
from mcp_schema_lint.loader import (
    CONTAINER_TOOLS,
    FORMAT_MCP,
    FORMAT_OPENAI,
    LintError,
    load_tools,
)

TOML_MCP = """\
[[tools]]
name = "search_docs"
description = "Search the docs."

[tools.inputSchema]
type = "object"
required = ["query"]

[tools.inputSchema.properties.query]
type = "string"
description = "Query."
"""

TOML_OPENAI = """\
[[tools]]
type = "function"

[tools.function]
name = "demo"
description = "Does a thing."

[tools.function.parameters]
type = "object"
"""


def _write(tmp_path, text, name="tools.toml"):
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return str(path)


@pytest.mark.skipif(not loader.TOML_SUPPORTED, reason="tomllib needs Python 3.11+")
def test_toml_mcp_tool(tmp_path):
    tools = load_tools([_write(tmp_path, TOML_MCP)])
    assert len(tools) == 1
    assert tools[0].name == "search_docs"
    assert tools[0].format == FORMAT_MCP
    assert tools[0].container == CONTAINER_TOOLS
    assert tools[0].schema["properties"]["query"]["description"] == "Query."


@pytest.mark.skipif(not loader.TOML_SUPPORTED, reason="tomllib needs Python 3.11+")
def test_toml_openai_tool(tmp_path):
    tools = load_tools([_write(tmp_path, TOML_OPENAI)])
    assert tools[0].format == FORMAT_OPENAI
    assert tools[0].schema_path == "$.tools[0].function.parameters"


@pytest.mark.skipif(not loader.TOML_SUPPORTED, reason="tomllib needs Python 3.11+")
def test_toml_single_tool_table(tmp_path):
    text = 'name = "single"\ndescription = "One tool."\n[inputSchema]\ntype = "object"\n'
    tools = load_tools([_write(tmp_path, text)])
    assert tools[0].name == "single"


@pytest.mark.skipif(not loader.TOML_SUPPORTED, reason="tomllib needs Python 3.11+")
def test_directory_scan_includes_toml(tmp_path):
    _write(tmp_path, TOML_MCP)
    (tmp_path / "extra.json").write_text(
        '{"tools": [{"name": "json_tool", "description": "d", "inputSchema": {"type": "object"}}]}',
        encoding="utf-8",
    )
    tools = load_tools([str(tmp_path)])
    assert [tool.name for tool in tools] == ["json_tool", "search_docs"]


@pytest.mark.skipif(not loader.TOML_SUPPORTED, reason="tomllib needs Python 3.11+")
def test_invalid_toml_raises(tmp_path):
    path = _write(tmp_path, "[[tools]\nname = ")
    with pytest.raises(LintError, match="invalid TOML"):
        load_tools([path])


def test_missing_tomllib_gives_clear_error(tmp_path, monkeypatch):
    path = _write(tmp_path, TOML_MCP)
    monkeypatch.setattr(loader, "tomllib", None)
    with pytest.raises(LintError, match="Python 3.11"):
        load_tools([path])


@pytest.mark.skipif(not loader.TOML_SUPPORTED, reason="tomllib needs Python 3.11+")
def test_cli_lints_toml(tmp_path, capsys):
    path = _write(tmp_path, TOML_MCP)
    assert main([path]) == EXIT_OK
    out = capsys.readouterr().out
    assert "1 tool from 1 source" in out
    assert "search_docs" in out
