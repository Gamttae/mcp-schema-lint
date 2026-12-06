"""Human-readable report rendering."""

from __future__ import annotations

from typing import List, Optional

from .loader import Tool
from .rules import Diagnostic, count_by_severity
from .tokens import token_report


def _severity_label(severity: str) -> str:
    return {"error": "ERROR", "warn": "WARN", "info": "INFO"}.get(severity, severity.upper())


def format_diagnostics(diagnostics: List[Diagnostic], max_message: int = 0) -> str:
    if not diagnostics:
        return "  no findings\n"
    rule_width = max(len(d.rule) for d in diagnostics)
    sev_width = max(len(_severity_label(d.severity)) for d in diagnostics)
    lines = []
    for d in diagnostics:
        message = d.message
        if max_message and len(message) > max_message:
            message = message[: max_message - 1] + "\u2026"
        lines.append(
            "  %-*s  %-*s  %s\n    %s%s"
            % (
                sev_width,
                _severity_label(d.severity),
                rule_width,
                d.rule,
                d.path,
                " " * (sev_width + rule_width + 6),
                message,
            )
        )
    return "\n".join(lines) + "\n"


def format_token_table(tools: List[Tool], budget: Optional[int] = None) -> str:
    report = token_report(tools)
    rows = [(row["name"], row["tokens"]) for row in report["tools"]]
    total_label = "TOTAL (%d tools)" % len(rows)
    width = max([len(name) for name, _ in rows] + [len(total_label)]) + 2
    lines = [
        "Token estimate (ASCII 4 chars/token, CJK 1.5 chars/token, \u00b120%)",
        "  %-*s %s" % (width, "tool", "tokens"),
    ]
    for name, tokens in rows:
        lines.append("  %-*s %d" % (width, name, tokens))
    total = report["total"]
    if budget is None:
        lines.append("  %-*s %d" % (width, total_label, total))
    else:
        state = "OK" if total <= budget else "OVER by %d" % (total - budget)
        lines.append("  %-*s %d / budget %d  %s" % (width, total_label, total, budget, state))
    return "\n".join(lines) + "\n"


def format_report(
    tools: List[Tool],
    diagnostics: List[Diagnostic],
    sources: List[str],
    budget: Optional[int] = None,
    strict: bool = False,
) -> str:
    counts = count_by_severity(diagnostics)
    header = "%d tool%s from %d source%s" % (
        len(tools),
        "" if len(tools) == 1 else "s",
        len(sources),
        "" if len(sources) == 1 else "s",
    )
    parts = [header, ""]
    if diagnostics:
        parts.append(format_diagnostics(diagnostics).rstrip("\n"))
    else:
        parts.append("  no findings")
    parts.append("")
    parts.append(format_token_table(tools, budget).rstrip("\n"))
    parts.append("")
    summary = "%d error%s, %d warning%s, %d info" % (
        counts["error"],
        "" if counts["error"] == 1 else "s",
        counts["warn"],
        "" if counts["warn"] == 1 else "s",
        counts["info"],
    )
    if strict:
        summary += "  (--strict: warnings fail)"
    parts.append(summary)
    return "\n".join(parts) + "\n"
