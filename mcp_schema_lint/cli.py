"""Command line interface for mcp-schema-lint."""

from __future__ import annotations

import argparse
import json
import sys
from typing import List, Optional, Sequence

from . import __version__
from .fixer import canonical_document, dumps
from .loader import LintError, Tool, load_tools
from .report import format_report
from .rules import SEVERITY_ORDER, Diagnostic, count_by_severity
from .tokens import token_report

EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_BUDGET = 2
EXIT_INPUT = 3


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mcp-schema-lint",
        description="Static linter for MCP tool schemas and LLM tool definitions "
        "(OpenAI, Anthropic, MCP tools/list).",
    )
    parser.add_argument(
        "paths",
        nargs="*",
        metavar="PATH",
        help="JSON file or directory (recurses for *.json). Use '-' to read stdin.",
    )
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    parser.add_argument(
        "--format",
        choices=("text", "json", "canonical"),
        default="text",
        help="output format; 'canonical' prints the fixed document instead of a report",
    )
    parser.add_argument(
        "--strict", action="store_true", help="exit 1 on warnings as well as errors"
    )
    parser.add_argument(
        "--budget", type=int, metavar="N", default=None, help="fail with exit 2 above N tokens"
    )
    parser.add_argument(
        "--fix-out", metavar="PATH", default=None, help="write the canonical fixed JSON to PATH"
    )
    parser.add_argument(
        "--keep-open-objects",
        action="store_true",
        help="with --fix-out/--format canonical, leave object schemas that are open by "
        "design untouched (no properties declared, or additionalProperties true/schema)",
    )
    parser.add_argument(
        "--min-severity",
        choices=("info", "warn", "error"),
        default="info",
        help="only report findings at or above this severity (default: info)",
    )
    parser.add_argument("--version", action="version", version="%(prog)s " + __version__)
    return parser


def _read_stdin() -> Optional[str]:
    try:
        if sys.stdin is None or sys.stdin.isatty():
            return None
        return sys.stdin.read()
    except (AttributeError, ValueError, OSError):  # pragma: no cover - captured stdin
        return None


def _needs_stdin(paths: List[str]) -> bool:
    return not paths or "-" in paths


def _sources(tools: List[Tool]) -> List[str]:
    seen: List[str] = []
    for tool in tools:
        if tool.source not in seen:
            seen.append(tool.source)
    return seen


def _build_json(
    tools: List[Tool],
    diagnostics: List[Diagnostic],
    budget: Optional[int],
    strict: bool,
) -> dict:
    report = token_report(tools)
    counts = count_by_severity(diagnostics)
    total = report["total"]
    payload = {
        "version": __version__,
        "tools": [
            {
                "name": tool.name,
                "source": tool.source,
                "format": tool.format,
                "tokens": row["tokens"],
            }
            for tool, row in zip(tools, report["tools"])
        ],
        "diagnostics": [d.as_dict() for d in diagnostics],
        "summary": {
            "tool_count": len(tools),
            "errors": counts["error"],
            "warnings": counts["warn"],
            "infos": counts["info"],
            "total_tokens": total,
            "budget": budget,
            "budget_exceeded": budget is not None and total > budget,
            "strict": strict,
        },
    }
    return payload


def _exit_code(diagnostics: List[Diagnostic], total_tokens: int, budget, strict: bool) -> int:
    counts = count_by_severity(diagnostics)
    if budget is not None and total_tokens > budget:
        return EXIT_BUDGET
    if counts["error"] or (strict and counts["warn"]):
        return EXIT_FINDINGS
    return EXIT_OK


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    stdin_text = _read_stdin() if _needs_stdin(args.paths) else None
    try:
        tools = load_tools(args.paths, stdin_text)
    except LintError as exc:
        sys.stderr.write("mcp-schema-lint: %s\n" % exc)
        return EXIT_INPUT
    except json.JSONDecodeError as exc:
        sys.stderr.write("mcp-schema-lint: invalid JSON on stdin: %s\n" % exc)
        return EXIT_INPUT

    if args.format == "canonical":
        fixed = dumps(canonical_document(tools, args.keep_open_objects))
        sys.stdout.write(fixed)
        if args.fix_out:
            with open(args.fix_out, "w", encoding="utf-8") as fh:
                fh.write(fixed)
        return EXIT_OK

    all_diagnostics = _lint(tools)
    threshold = SEVERITY_ORDER[args.min_severity]
    diagnostics = [d for d in all_diagnostics if SEVERITY_ORDER.get(d.severity, 0) >= threshold]

    if args.fix_out:
        with open(args.fix_out, "w", encoding="utf-8") as fh:
            fh.write(dumps(canonical_document(tools, args.keep_open_objects)))

    total_tokens = token_report(tools)["total"]
    code = _exit_code(diagnostics, total_tokens, args.budget, args.strict)

    if args.format == "json" or args.json:
        payload = _build_json(tools, diagnostics, args.budget, args.strict)
        payload["summary"]["exit_code"] = code
        sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    else:
        sys.stdout.write(
            format_report(
                tools,
                diagnostics,
                _sources(tools),
                budget=args.budget,
                strict=args.strict,
            )
        )
    return code


def _lint(tools: List[Tool]) -> List[Diagnostic]:
    from .rules import lint_tools

    return lint_tools(tools)


def cli() -> None:
    """Console-script entry point that propagates the exit code."""
    try:
        raise SystemExit(main())
    except BrokenPipeError:  # pragma: no cover - piping into head
        raise SystemExit(EXIT_OK) from None


if __name__ == "__main__":  # pragma: no cover
    cli()
