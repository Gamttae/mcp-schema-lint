"""Canonical fixer tests."""

from __future__ import annotations

import json

from mcp_schema_lint.fixer import canonical_document, canonicalize_schema, dumps
from mcp_schema_lint.loader import parse_document

from .conftest import anthropic_tool, mcp_tool, openai_tool

SCHEMA = {"type": "object", "properties": {"q": {"type": "string", "description": "Q."}}}


def test_adds_additional_properties_false():
    fixed = canonicalize_schema({"type": "object", "properties": {"a": {"type": "string"}}})
    assert fixed["additionalProperties"] is False


def test_keeps_existing_additional_properties():
    fixed = canonicalize_schema({"type": "object", "additionalProperties": {"type": "string"}})
    assert fixed["additionalProperties"] == {"type": "string"}


def test_sorts_keys():
    fixed = canonicalize_schema({"type": "string", "description": "D", "format": "date"})
    assert list(fixed) == ["description", "format", "type"]


def test_fixes_nested_objects():
    fixed = canonicalize_schema(
        {
            "type": "object",
            "properties": {"filter": {"type": "object", "properties": {"q": {"type": "string"}}}},
        }
    )
    assert fixed["properties"]["filter"]["additionalProperties"] is False


def test_fixes_items():
    fixed = canonicalize_schema(
        {"type": "array", "items": {"type": "object", "properties": {"q": {"type": "string"}}}}
    )
    assert fixed["items"]["additionalProperties"] is False


def test_fixes_combinator_branches():
    fixed = canonicalize_schema({"anyOf": [{"type": "object", "properties": {}}]})
    assert fixed["anyOf"][0]["additionalProperties"] is False


def test_non_object_untouched():
    fixed = canonicalize_schema({"type": "string"})
    assert "additionalProperties" not in fixed


def test_enum_payload_not_mangled():
    fixed = canonicalize_schema({"type": "string", "enum": ["b", "a"]})
    assert fixed["enum"] == ["b", "a"]


def test_idempotent():
    once = canonicalize_schema({"type": "object", "properties": {"a": {"type": "string"}}})
    twice = canonicalize_schema(once)
    assert once == twice


def test_openai_shape_preserved():
    tool = parse_document({"tools": [openai_tool(SCHEMA)]})[0]
    doc = canonical_document([tool])
    assert doc["tools"][0]["type"] == "function"
    assert doc["tools"][0]["function"]["name"] == "demo"
    assert doc["tools"][0]["function"]["parameters"]["additionalProperties"] is False


def test_anthropic_shape_preserved():
    tool = parse_document(anthropic_tool(SCHEMA))[0]
    doc = canonical_document([tool])
    assert "input_schema" in doc
    assert doc["input_schema"]["additionalProperties"] is False


def test_mcp_shape_preserved():
    tool = parse_document(mcp_tool(SCHEMA))[0]
    doc = canonical_document([tool])
    assert "inputSchema" in doc
    assert doc["inputSchema"]["additionalProperties"] is False
    assert doc["name"] == "demo"


def test_tools_container_preserved():
    tool = parse_document({"tools": [mcp_tool(SCHEMA)]})[0]
    doc = canonical_document([tool])
    assert list(doc) == ["tools"]
    assert isinstance(doc["tools"], list)


def test_list_container_preserved():
    tool = parse_document([mcp_tool(SCHEMA)])[0]
    doc = canonical_document([tool])
    assert isinstance(doc, list)
    assert doc[0]["name"] == "demo"


def test_result_container_preserved():
    tool = parse_document({"result": {"tools": [mcp_tool(SCHEMA)]}})[0]
    doc = canonical_document([tool])
    assert doc["result"]["tools"][0]["name"] == "demo"


def test_mixed_containers_become_a_list():
    first = parse_document(mcp_tool(SCHEMA))[0]
    second = parse_document([mcp_tool(SCHEMA, name="other")])[0]
    doc = canonical_document([first, second])
    assert isinstance(doc, list)
    assert [item["name"] for item in doc] == ["demo", "other"]


def test_extra_keys_survive():
    tool = parse_document({"tools": [{"name": "x", "title": "X", "inputSchema": SCHEMA}]})[0]
    doc = canonical_document([tool])
    assert doc["tools"][0]["title"] == "X"


def test_dumps_is_valid_sorted_json():
    tool = parse_document(mcp_tool(SCHEMA))[0]
    text = dumps(canonical_document([tool]))
    parsed = json.loads(text)
    assert text.endswith("\n")
    assert list(parsed) == sorted(parsed)


def test_dumps_keeps_unicode_readable():
    tool = parse_document(mcp_tool(SCHEMA, description="한국어 도구"))[0]
    text = dumps(canonical_document([tool]))
    assert "한국어 도구" in text


def test_keep_open_objects_leaves_free_form_map():
    schema = {
        "type": "object",
        "properties": {"tags": {"type": "object", "description": "Arbitrary metadata."}},
    }
    fixed = canonicalize_schema(schema, keep_open_objects=True)
    assert "additionalProperties" not in fixed["properties"]["tags"]
    assert fixed["additionalProperties"] is False


def test_keep_open_objects_leaves_explicit_open_object():
    schema = {"type": "object", "additionalProperties": True}
    fixed = canonicalize_schema(schema, keep_open_objects=True)
    assert fixed["additionalProperties"] is True


def test_keep_open_objects_does_not_skip_closed_parent():
    schema = {"type": "object", "properties": {"q": {"type": "string"}}}
    fixed = canonicalize_schema(schema, keep_open_objects=True)
    assert fixed["additionalProperties"] is False


def test_default_closes_free_form_map():
    fixed = canonicalize_schema({"type": "object", "properties": {"tags": {"type": "object"}}})
    assert fixed["properties"]["tags"]["additionalProperties"] is False
