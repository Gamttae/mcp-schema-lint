"""Rule-by-rule tests for MCP001..MCP008."""

from __future__ import annotations

from mcp_schema_lint.rules import count_by_severity, lint_tool, lint_tools

from .conftest import anthropic_tool, clean_schema, mcp_tool, only, openai_tool, paths, tool_from

# ---------------------------------------------------------------- MCP001


def test_mcp001_missing_type(make_tool):
    diags = lint_tool(make_tool(mcp_tool({"properties": {"a": {"type": "string"}}})))
    found = only(diags, "MCP001")
    assert len(found) == 1
    assert found[0].severity == "error"
    assert found[0].path == "$.inputSchema"


def test_mcp001_wrong_type(make_tool):
    diags = lint_tool(make_tool(mcp_tool({"type": "string"})))
    found = only(diags, "MCP001")
    assert found[0].path == "$.inputSchema.type"
    assert '"string"' in found[0].message


def test_mcp001_accepts_object(make_tool):
    diags = lint_tool(make_tool(mcp_tool(clean_schema())))
    assert only(diags, "MCP001") == []


def test_mcp001_accepts_nullable_object(make_tool):
    schema = clean_schema(type=["object", "null"])
    diags = lint_tool(make_tool(mcp_tool(schema)))
    assert only(diags, "MCP001") == []


def test_mcp001_empty_schema(make_tool):
    diags = lint_tool(make_tool(mcp_tool({})))
    found = only(diags, "MCP001")
    assert len(found) == 1
    assert "empty" in found[0].message


def test_mcp001_reports_per_tool(make_tool):
    tools = [
        make_tool(mcp_tool(clean_schema(), name="ok")),
        make_tool(mcp_tool({"type": "array"}, name="bad")),
    ]
    diags = lint_tools(tools)
    assert len(only(diags, "MCP001")) == 1


# ---------------------------------------------------------------- MCP002


def test_mcp002_missing_top_level(make_tool):
    schema = clean_schema()
    del schema["additionalProperties"]
    diags = lint_tool(make_tool(mcp_tool(schema)))
    found = only(diags, "MCP002")
    assert len(found) == 1
    assert found[0].severity == "warn"
    assert found[0].path == "$.inputSchema"


def test_mcp002_nested_is_info(make_tool):
    schema = clean_schema()
    schema["properties"]["filter"] = {
        "type": "object",
        "properties": {"tag": {"type": "string", "description": "Tag."}},
    }
    diags = lint_tool(make_tool(mcp_tool(schema)))
    found = only(diags, "MCP002")
    assert len(found) == 1
    assert found[0].severity == "info"
    assert found[0].path.endswith("properties.filter")


def test_mcp002_true_warns(make_tool):
    diags = lint_tool(make_tool(mcp_tool(clean_schema(additionalProperties=True))))
    found = only(diags, "MCP002")
    assert len(found) == 1
    assert found[0].severity == "warn"
    assert found[0].path == "$.inputSchema.additionalProperties"
    assert "invent keys" in found[0].message


def test_mcp002_false_is_clean(make_tool):
    assert only(lint_tool(make_tool(mcp_tool(clean_schema()))), "MCP002") == []


def test_mcp002_schema_valued_additional_properties(make_tool):
    schema = clean_schema()
    schema["additionalProperties"] = {"type": "string"}
    assert only(lint_tool(make_tool(mcp_tool(schema))), "MCP002") == []


# ------------------------------------------------- MCP003 / MCP007


def test_mcp003_required_unknown_property(make_tool):
    schema = clean_schema()
    schema["required"] = ["query", "ghost"]
    found = only(lint_tool(make_tool(mcp_tool(schema))), "MCP003")
    errors = [d for d in found if d.severity == "error"]
    assert len(errors) == 1
    assert errors[0].path == "$.inputSchema.required[1]"
    assert "ghost" in errors[0].message


def test_mcp007_undocumented_optional(make_tool):
    schema = clean_schema()
    schema["properties"]["limit"] = {"type": "integer"}
    found = only(lint_tool(make_tool(mcp_tool(schema))), "MCP007")
    assert len(found) == 1
    assert found[0].severity == "info"
    assert found[0].path.endswith("properties.limit")
    assert only(lint_tool(make_tool(mcp_tool(schema))), "MCP003") == []


def test_mcp007_optional_word_documents_it(make_tool):
    schema = clean_schema()
    schema["properties"]["limit"] = {
        "type": "integer",
        "description": "Optional max results.",
    }
    assert only(lint_tool(make_tool(mcp_tool(schema))), "MCP007") == []


def test_mcp007_nullable_type_documents_it(make_tool):
    schema = clean_schema()
    schema["properties"]["cursor"] = {"type": ["string", "null"], "description": "Cursor."}
    assert only(lint_tool(make_tool(mcp_tool(schema))), "MCP007") == []


def test_mcp007_default_documents_it(make_tool):
    schema = clean_schema()
    schema["properties"]["limit"] = {"type": "integer", "description": "Max.", "default": 10}
    assert only(lint_tool(make_tool(mcp_tool(schema))), "MCP007") == []


def test_mcp007_nullable_anyof_documents_it(make_tool):
    schema = clean_schema()
    schema["properties"]["note"] = {
        "description": "Note.",
        "anyOf": [{"type": "string"}, {"type": "null"}],
    }
    assert only(lint_tool(make_tool(mcp_tool(schema))), "MCP007") == []


# ---------------------------------------------------------------- MCP004 / MCP009


def test_mcp004_missing_tool_description(make_tool):
    tool = make_tool({"name": "nodesc", "inputSchema": clean_schema()})
    found = only(lint_tool(tool), "MCP004")
    assert len(found) == 1
    assert found[0].severity == "warn"
    assert found[0].path == "$.description"


def test_mcp004_blank_description(make_tool):
    tool = make_tool({"name": "blank", "description": "   ", "inputSchema": clean_schema()})
    assert len(only(lint_tool(tool), "MCP004")) == 1


def test_mcp004_long_description(make_tool):
    tool = make_tool(mcp_tool(clean_schema(), description="x" * 301))
    found = only(lint_tool(tool), "MCP004")
    assert len(found) == 1
    assert "301 chars" in found[0].message


def test_mcp004_boundary_300_chars(make_tool):
    tool = make_tool(mcp_tool(clean_schema(), description="x" * 300))
    assert only(lint_tool(tool), "MCP004") == []


def test_mcp004_ignores_parameter_descriptions(make_tool):
    """MCP004 is tool-level only; a parameter places its finding under MCP009."""
    schema = clean_schema()
    del schema["properties"]["query"]["description"]
    tool = make_tool(mcp_tool(schema, description="Search the docs."))
    assert only(lint_tool(tool), "MCP004") == []


def test_mcp009_missing_parameter_description(make_tool):
    schema = clean_schema()
    del schema["properties"]["query"]["description"]
    found = only(lint_tool(make_tool(mcp_tool(schema))), "MCP009")
    assert len(found) == 1
    assert found[0].severity == "info"
    assert found[0].path.endswith("properties.query")
    assert "parameter description is missing" in found[0].message


def test_mcp009_blank_parameter_description(make_tool):
    schema = clean_schema()
    schema["properties"]["query"]["description"] = "  "
    found = only(lint_tool(make_tool(mcp_tool(schema))), "MCP009")
    assert len(found) == 1
    assert found[0].severity == "info"


def test_mcp009_long_parameter_description(make_tool):
    schema = clean_schema()
    schema["properties"]["query"]["description"] = "x" * 301
    found = only(lint_tool(make_tool(mcp_tool(schema))), "MCP009")
    assert len(found) == 1
    assert found[0].severity == "info"
    assert "301 chars" in found[0].message


def test_mcp009_boundary_300_chars(make_tool):
    schema = clean_schema()
    schema["properties"]["query"]["description"] = "x" * 300
    assert only(lint_tool(make_tool(mcp_tool(schema))), "MCP009") == []


def test_mcp009_clean_schema_has_none(make_tool):
    assert only(lint_tool(make_tool(mcp_tool(clean_schema()))), "MCP009") == []


# ---------------------------------------------------------------- MCP005


def test_mcp005_nested_anyof(make_tool):
    schema = clean_schema()
    schema["properties"]["mode"] = {
        "description": "Mode.",
        "anyOf": [{"type": "string"}, {"type": "integer"}],
    }
    found = only(lint_tool(make_tool(mcp_tool(schema))), "MCP005")
    anyof = [d for d in found if d.path.endswith("anyOf")]
    assert len(anyof) == 1
    assert "nested" in anyof[0].message


def test_mcp005_toplevel_oneof(make_tool):
    schema = {
        "type": "object",
        "oneOf": [
            {"properties": {"a": {"type": "string"}}},
            {"properties": {"b": {"type": "string"}}},
        ],
    }
    found = [
        d
        for d in only(lint_tool(make_tool(mcp_tool(schema))), "MCP005")
        if d.path.endswith("oneOf")
    ]
    assert len(found) == 1
    assert "top-level" in found[0].message


def test_mcp005_pattern_properties(make_tool):
    schema = clean_schema()
    schema["patternProperties"] = {"^x-": {"type": "string"}}
    found = [
        d
        for d in only(lint_tool(make_tool(mcp_tool(schema))), "MCP005")
        if "patternProperties" in d.path
    ]
    assert len(found) == 1


def test_mcp005_circular_ref(make_tool):
    schema = clean_schema()
    schema["$defs"] = {
        "node": {
            "type": "object",
            "properties": {"child": {"$ref": "#/$defs/node"}},
        }
    }
    found = [
        d for d in only(lint_tool(make_tool(mcp_tool(schema))), "MCP005") if "circular" in d.message
    ]
    assert len(found) == 1
    assert "node -> node" in found[0].message


def test_mcp005_indirect_cycle(make_tool):
    schema = clean_schema()
    schema["$defs"] = {
        "a": {"type": "object", "properties": {"b": {"$ref": "#/$defs/b"}}},
        "b": {"type": "object", "properties": {"a": {"$ref": "#/$defs/a"}}},
    }
    found = [
        d for d in only(lint_tool(make_tool(mcp_tool(schema))), "MCP005") if "circular" in d.message
    ]
    assert len(found) == 1
    assert "a -> b -> a" in found[0].message


def test_mcp005_acyclic_refs_are_fine(make_tool):
    schema = clean_schema()
    schema["$defs"] = {"leaf": {"type": "string", "description": "Leaf."}}
    schema["properties"]["leaf"] = {"$ref": "#/$defs/leaf", "description": "Leaf."}
    found = [
        d for d in only(lint_tool(make_tool(mcp_tool(schema))), "MCP005") if "circular" in d.message
    ]
    assert found == []


def test_mcp005_deep_nesting(make_tool):
    schema = {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "a": {
                "type": "object",
                "description": "A.",
                "additionalProperties": False,
                "required": [],
                "properties": {
                    "b": {
                        "type": "object",
                        "description": "B.",
                        "additionalProperties": False,
                        "required": [],
                        "properties": {
                            "c": {
                                "type": "object",
                                "properties": {"d": {"type": "string", "description": "D."}},
                            }
                        },
                    }
                },
            }
        },
    }
    found = [
        d for d in only(lint_tool(make_tool(mcp_tool(schema))), "MCP005") if "nests" in d.message
    ]
    assert len(found) == 1
    assert found[0].path == "$.inputSchema"
    assert found[0].severity == "warn"


def test_mcp005_shallow_schema_clean(make_tool):
    schema = clean_schema()
    schema["properties"]["filter"] = {
        "type": "object",
        "description": "Filter.",
        "properties": {"tag": {"type": "string", "description": "Tag."}},
        "additionalProperties": False,
        "required": [],
    }
    found = [
        d for d in only(lint_tool(make_tool(mcp_tool(schema))), "MCP005") if "nests" in d.message
    ]
    assert found == []


# ------------------------------------------- MCP006 / MCP008


def test_mcp006_unsorted_keys(make_tool):
    schema = {
        "type": "object",
        "additionalProperties": False,
        "properties": {"q": {"type": "string", "description": "Q."}},
    }
    found = only(lint_tool(make_tool(mcp_tool(schema))), "MCP006")
    assert any(d.path == "$.inputSchema" for d in found)
    assert all(d.severity == "info" for d in found)


def test_mcp006_sorted_keys_clean(make_tool):
    schema = {
        "additionalProperties": False,
        "description": "Root.",
        "properties": {"q": {"description": "Q.", "type": "string"}},
        "required": ["q"],
        "type": "object",
    }
    assert only(lint_tool(make_tool(mcp_tool(schema))), "MCP006") == []


def test_mcp006_property_order(make_tool):
    schema = clean_schema()
    schema["properties"] = {
        "zeta": {"type": "string", "description": "Z."},
        "alpha": {"type": "string", "description": "A."},
    }
    schema["required"] = []
    found = [
        d
        for d in only(lint_tool(make_tool(mcp_tool(schema))), "MCP006")
        if d.path == "$.inputSchema"
    ]
    assert len(found) == 1
    assert "not in canonical key order" in found[0].message


def test_mcp008_iso_date(make_tool):
    tool = make_tool(mcp_tool(clean_schema(), description="Scores as of 2024-05-01."))
    found = [d for d in only(lint_tool(tool), "MCP008") if "ISO date" in d.message]
    assert len(found) == 1
    assert found[0].path == "$.description"


def test_mcp008_clock_time(make_tool):
    tool = make_tool(
        mcp_tool(clean_schema(), description="Returns the value at 09:30 on trading days.")
    )
    found = [d for d in only(lint_tool(tool), "MCP008") if "clock time" in d.message]
    assert len(found) == 1


def test_mcp008_epoch_number(make_tool):
    tool = make_tool(mcp_tool(clean_schema(), description="Cache key 1714501800 is baked in."))
    found = [d for d in only(lint_tool(tool), "MCP008") if "epoch" in d.message]
    assert len(found) == 1


def test_mcp008_dynamic_wording(make_tool):
    tool = make_tool(mcp_tool(clean_schema(), description="Weather, last updated every minute."))
    found = [d for d in only(lint_tool(tool), "MCP008") if "dynamic wording" in d.message]
    assert len(found) == 1


def test_mcp008_param_description_checked(make_tool):
    schema = clean_schema()
    schema["properties"]["query"]["description"] = "Search as of 2024-01-01."
    found = [
        d for d in only(lint_tool(make_tool(mcp_tool(schema))), "MCP008") if "ISO date" in d.message
    ]
    assert len(found) == 1
    assert found[0].path.endswith("properties.query")


def test_mcp008_stable_description_clean(make_tool):
    tool = make_tool(
        mcp_tool(clean_schema(), description="Search the public web and return titles.")
    )
    assert [d for d in only(lint_tool(tool), "MCP008") if d.path == "$.description"] == []


# ---------------------------------------------------------------- aggregate


def test_clean_tool_has_no_warnings_or_errors(make_tool):
    diags = lint_tool(make_tool(mcp_tool(clean_schema(), description="Search the public web.")))
    counts = count_by_severity(diags)
    assert counts["error"] == 0
    assert counts["warn"] == 0


def test_every_format_is_linted(make_tool):
    for builder in (mcp_tool, anthropic_tool, openai_tool):
        schema = clean_schema()
        del schema["additionalProperties"]
        diags = lint_tool(make_tool(builder(schema)))
        assert only(diags, "MCP002"), builder.__name__


def test_diagnostics_sorted_by_path():
    tools = [
        tool_from(mcp_tool({"type": "object"}, name="a")),
        tool_from(mcp_tool({"type": "array"}, name="b")),
    ]
    diags = lint_tools(tools)
    assert paths(diags) == sorted(paths(diags))


def test_rule_ids_are_stable():
    tool = tool_from(mcp_tool({"properties": {"a": {"type": "string"}}}))
    assert {d.rule for d in lint_tool(tool)} <= {
        "MCP001",
        "MCP002",
        "MCP003",
        "MCP004",
        "MCP005",
        "MCP006",
        "MCP007",
        "MCP008",
        "MCP009",
    }
