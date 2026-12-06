"""Token estimator tests."""

from __future__ import annotations

import pytest

from mcp_schema_lint.loader import parse_document
from mcp_schema_lint.tokens import (
    estimate_tokens,
    schema_payload,
    split_chars,
    token_report,
    tool_tokens,
)

from .conftest import mcp_tool

SCHEMA = {
    "type": "object",
    "properties": {"q": {"type": "string", "description": "Query."}},
    "required": ["q"],
    "additionalProperties": False,
}


def test_empty_string_is_zero():
    assert estimate_tokens("") == 0


def test_ascii_four_chars_per_token():
    assert estimate_tokens("abcdefgh") == 2


def test_ascii_rounding():
    assert estimate_tokens("abc") == 1


def test_nonempty_never_zero():
    assert estimate_tokens("a") == 1


def test_cjk_one_and_a_half_chars_per_token():
    assert estimate_tokens("한국어검색") == 3  # 5 chars / 1.5 = 3.33 -> 3


def test_split_chars_counts():
    parts = split_chars("ab한")
    assert parts == {"cjk": 1, "ascii": 2}


def test_mixed_text():
    # 4 ascii = 1 token, 3 CJK = 2 tokens
    assert estimate_tokens("abcd한글자") == 3


def test_hangul_block_is_cjk():
    assert split_chars("가나다")["cjk"] == 3


def test_hiragana_is_cjk():
    assert split_chars("あいう")["cjk"] == 3


def test_fullwidth_is_cjk():
    assert split_chars("ＡＢ")["cjk"] == 2


def test_tool_tokens_positive():
    tool = parse_document([mcp_tool(SCHEMA)])[0]
    assert tool_tokens(tool) > 10


def test_payload_contains_name_and_schema():
    tool = parse_document([mcp_tool(SCHEMA, name="search")])[0]
    payload = schema_payload(tool)
    assert payload.startswith("search")
    assert '"type":"object"' in payload


def test_payload_is_canonical_regardless_of_input_order():
    a = parse_document([mcp_tool({"type": "object", "properties": {}})])[0]
    b = parse_document([mcp_tool({"properties": {}, "type": "object"})])[0]
    assert schema_payload(a) == schema_payload(b)


def test_token_report_totals():
    tools = [parse_document([mcp_tool(SCHEMA, name=n)])[0] for n in ("a", "b")]
    report = token_report(tools)
    assert report["total"] == sum(row["tokens"] for row in report["tools"])
    assert [row["name"] for row in report["tools"]] == ["a", "b"]


def test_token_report_tolerance_documented():
    assert token_report([])["tolerance"] == pytest.approx(0.2)


def test_bigger_schema_costs_more():
    small = parse_document([mcp_tool(SCHEMA)])[0]
    big = parse_document(
        [
            mcp_tool(
                {
                    "type": "object",
                    "properties": {
                        "a": {"type": "string", "description": "A" * 200},
                        "b": {"type": "string", "description": "B" * 200},
                    },
                    "additionalProperties": False,
                }
            )
        ]
    )[0]
    assert tool_tokens(big) > tool_tokens(small)
