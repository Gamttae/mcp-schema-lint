"""Rough schema token accounting.

The heuristic counts CJK/full-width characters as 1.5 characters per token and
everything else as 4 characters per token, which tracks BPE tokenizers closely
enough for budgeting.  Real counts vary by tokenizer; treat results as +/-20%.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List

from .loader import Tool

CJK_RANGES = (
    (0x1100, 0x11FF),
    (0x2E80, 0x303F),
    (0x3040, 0x30FF),
    (0x3130, 0x318F),
    (0x3400, 0x4DBF),
    (0x4E00, 0x9FFF),
    (0xA000, 0xA4CF),
    (0xAC00, 0xD7AF),
    (0xF900, 0xFAFF),
    (0xFE30, 0xFE4F),
    (0xFF00, 0xFFEF),
    (0x20000, 0x2FA1F),
)


def _is_cjk(char: str) -> bool:
    code = ord(char)
    for low, high in CJK_RANGES:
        if low <= code <= high:
            return True
    return False


def split_chars(text: str) -> Dict[str, int]:
    cjk = 0
    other = 0
    for char in text:
        if _is_cjk(char):
            cjk += 1
        else:
            other += 1
    return {"cjk": cjk, "ascii": other}


def estimate_tokens(text: str) -> int:
    """Estimate BPE tokens for a string (CJK 1.5 chars/token, otherwise 4 chars/token)."""
    if not text:
        return 0
    parts = split_chars(text)
    estimate = parts["cjk"] / 1.5 + parts["ascii"] / 4.0
    return max(1, int(round(estimate)))


def schema_payload(tool: Tool) -> str:
    """The exact text a model sees for the tool: name, description and schema."""
    schema_text = json.dumps(tool.schema, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "%s\n%s\n%s" % (tool.name, tool.description or "", schema_text)


def tool_tokens(tool: Tool) -> int:
    return estimate_tokens(schema_payload(tool))


def token_report(tools: List[Tool]) -> Dict[str, Any]:
    rows = [
        {"name": tool.name, "source": tool.source, "tokens": tool_tokens(tool)} for tool in tools
    ]
    return {"tools": rows, "total": sum(row["tokens"] for row in rows), "tolerance": 0.2}
