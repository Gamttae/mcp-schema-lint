"""End-to-end CLI tests."""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from mcp_schema_lint.cli import EXIT_BUDGET, EXIT_FINDINGS, EXIT_INPUT, EXIT_OK, main

from .conftest import clean_schema, mcp_tool, openai_tool

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _clean_doc():
    return {"tools": [mcp_tool(clean_schema(), name="search", description="Search the web.")]}


def _bad_doc():
    return {"tools": [mcp_tool({"type": "string"}, name="sloppy", description="x")]}


def test_clean_file_exits_zero(write_json, capsys):
    path = write_json(_clean_doc())
    assert main([path]) == EXIT_OK
    out = capsys.readouterr().out
    assert "1 tool from 1 source" in out
    assert "0 errors" in out


def test_error_exits_one(write_json, capsys):
    path = write_json(_bad_doc())
    assert main([path]) == EXIT_FINDINGS
    assert "MCP001" in capsys.readouterr().out


def test_warning_only_exits_zero(write_json, capsys):
    doc = {"tools": [mcp_tool(clean_schema(), description="d")]}
    doc["tools"][0]["inputSchema"].pop("additionalProperties")
    path = write_json(doc)
    assert main([path]) == EXIT_OK


def test_strict_warning_exits_one(write_json, capsys):
    doc = {"tools": [mcp_tool(clean_schema(), description="d")]}
    doc["tools"][0]["inputSchema"].pop("additionalProperties")
    path = write_json(doc)
    assert main([path, "--strict"]) == EXIT_FINDINGS
    assert "--strict" in capsys.readouterr().out


def test_budget_exceeded_exits_two(write_json, capsys):
    path = write_json(_clean_doc())
    assert main([path, "--budget", "1"]) == EXIT_BUDGET
    assert "OVER by" in capsys.readouterr().out


def test_budget_met_exits_zero(write_json, capsys):
    path = write_json(_clean_doc())
    assert main([path, "--budget", "100000"]) == EXIT_OK
    assert "/ budget 100000  OK" in capsys.readouterr().out


def test_json_output_shape(write_json, capsys):
    path = write_json(_bad_doc())
    code = main([path, "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert code == payload["summary"]["exit_code"] == EXIT_FINDINGS
    assert payload["summary"]["tool_count"] == 1
    assert payload["summary"]["errors"] >= 1
    assert payload["tools"][0]["name"] == "sloppy"
    assert {"rule", "severity", "path", "message"} <= set(payload["diagnostics"][0])


def test_format_json_alias(write_json, capsys):
    path = write_json(_clean_doc())
    assert main([path, "--format", "json"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out)["version"]


def test_min_severity_filters(write_json, capsys):
    path = write_json(_bad_doc())
    assert main([path, "--json", "--min-severity", "error"]) == EXIT_FINDINGS
    payload = json.loads(capsys.readouterr().out)
    assert all(d["severity"] == "error" for d in payload["diagnostics"])


def test_min_severity_error_hides_warnings_and_passes(write_json, capsys):
    doc = {"tools": [mcp_tool(clean_schema(), description="d")]}
    doc["tools"][0]["inputSchema"].pop("additionalProperties")
    path = write_json(doc)
    assert main([path, "--min-severity", "error"]) == EXIT_OK
    assert "no findings" in capsys.readouterr().out


def test_fix_out_writes_canonical_file(write_json, tmp_path, capsys):
    doc = {"tools": [mcp_tool(clean_schema(), name="sloppy", description="d")]}
    doc["tools"][0]["inputSchema"].pop("additionalProperties")
    path = write_json(doc)
    out = tmp_path / "fixed.json"
    main([path, "--fix-out", str(out)])
    fixed = json.loads(out.read_text(encoding="utf-8"))
    assert fixed["tools"][0]["inputSchema"]["additionalProperties"] is False


def test_format_canonical_prints(write_json, capsys):
    path = write_json(_clean_doc())
    assert main([path, "--format", "canonical"]) == EXIT_OK
    doc = json.loads(capsys.readouterr().out)
    assert doc["tools"][0]["inputSchema"]["additionalProperties"] is False
    assert "tools" in doc


def test_missing_input_exits_three(capsys):
    assert main(["/nope/missing.json"]) == EXIT_INPUT
    assert "cannot read" in capsys.readouterr().err


def test_invalid_json_exits_three(write_json, capsys):
    path = write_json("{oops")
    assert main([path]) == EXIT_INPUT
    assert "invalid JSON" in capsys.readouterr().err


def test_directory_input(write_json, tmp_path, capsys):
    write_json({"tools": [mcp_tool(clean_schema(), name="a", description="A.")]}, name="one/a.json")
    write_json({"tools": [mcp_tool(clean_schema(), name="b", description="B.")]}, name="two/b.json")
    assert main([str(tmp_path)]) == EXIT_OK
    assert "2 tools from 2 sources" in capsys.readouterr().out


def test_token_table_lists_every_tool(write_json, capsys):
    doc = {
        "tools": [
            mcp_tool(clean_schema(), name="alpha", description="A."),
            mcp_tool(clean_schema(), name="beta", description="B."),
        ]
    }
    path = write_json(doc)
    main([path])
    out = capsys.readouterr().out
    assert "alpha" in out and "beta" in out
    assert "TOTAL (2 tools)" in out


def test_openai_input_end_to_end(write_json, capsys):
    doc = {
        "functions": [
            openai_tool({"type": "object", "properties": {}}, name="fn", description="F.")
        ]
    }
    path = write_json(doc)
    assert main([path, "--json"]) == EXIT_OK
    payload = json.loads(capsys.readouterr().out)
    assert payload["tools"][0]["format"] == "openai"


def test_module_entrypoint_runs():
    from mcp_schema_lint import __version__

    proc = subprocess.run(
        [sys.executable, "-m", "mcp_schema_lint", "--version"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "mcp-schema-lint %s" % __version__ in proc.stdout


def test_module_entrypoint_exit_codes(write_json):
    path = write_json(_bad_doc())
    proc = subprocess.run(
        [sys.executable, "-m", "mcp_schema_lint", path],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 1
    assert "MCP001" in proc.stdout


def test_stdin_pipe(write_json):
    doc = json.dumps({"tools": [mcp_tool({"type": "string"}, description="d")]})
    proc = subprocess.run(
        [sys.executable, "-m", "mcp_schema_lint", "-"],
        cwd=ROOT,
        input=doc,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 1
    assert "$.tools[0].inputSchema.type" in proc.stdout


def test_help_exits_zero():
    with pytest.raises(SystemExit) as excinfo:
        main(["--help"])
    assert excinfo.value.code == 0


def test_fix_out_keep_open_objects(write_json, tmp_path):
    doc = {
        "tools": [
            mcp_tool(
                {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Q."},
                        "meta": {"type": "object", "description": "Arbitrary metadata."},
                    },
                    "required": ["query"],
                },
                description="Search.",
            )
        ]
    }
    path = write_json(doc)
    out = tmp_path / "fixed.json"
    assert main([path, "--fix-out", str(out), "--keep-open-objects"]) == EXIT_OK
    fixed = json.loads(out.read_text(encoding="utf-8"))
    schema = fixed["tools"][0]["inputSchema"]
    assert schema["additionalProperties"] is False
    assert "additionalProperties" not in schema["properties"]["meta"]


def test_fix_out_defaults_to_closing_every_object(write_json, tmp_path):
    doc = {
        "tools": [
            mcp_tool(
                {"type": "object", "properties": {"meta": {"type": "object"}}},
                description="Search.",
            )
        ]
    }
    path = write_json(doc)
    out = tmp_path / "fixed.json"
    assert main([path, "--fix-out", str(out)]) == EXIT_OK
    fixed = json.loads(out.read_text(encoding="utf-8"))
    assert fixed["tools"][0]["inputSchema"]["properties"]["meta"]["additionalProperties"] is False
