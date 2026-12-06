# mcp-schema-lint

Static linter for **MCP tool schemas** and LLM tool definitions. It reads the JSON your
server (or prompt) already ships and tells you which schema mistakes make models call the
tool wrongly, which descriptions burn context tokens, and which content quietly breaks
prompt caching — before a user ever sees a failed tool call.

No API key, no network, no dependencies. Python 3.9+.

```console
$ mcp-schema-lint examples/tools.json
3 tools from 1 source

  WARN   MCP002  $.tools[0].inputSchema
                     missing "additionalProperties": false; strict/structured-output mode rejects undeclared keys
  INFO   MCP006  $.tools[0].inputSchema
                     3 objects in this schema are not in canonical key order; `mcp-schema-lint --format canonical` rewrites them
  INFO   MCP007  $.tools[0].inputSchema.properties.limit
                     property is not required but not marked optional/nullable; say "optional" in the description or add a default
  INFO   MCP009  $.tools[0].inputSchema.properties.limit
                     parameter description is missing; models guess the intent and call it wrongly
  INFO   MCP008  $.tools[1].description
                     tool description contains a clock time ('09:00'); changing text breaks prompt-cache prefixes
  INFO   MCP008  $.tools[1].description
                     tool description contains an ISO date ('2024-11-01'); changing text breaks prompt-cache prefixes
  INFO   MCP006  $.tools[1].inputSchema
                     2 objects in this schema are not in canonical key order; `mcp-schema-lint --format canonical` rewrites them
  ERROR  MCP003  $.tools[1].inputSchema.required[1]
                     required name 'units' is not declared in properties
  WARN   MCP005  $.tools[2].inputSchema
                     schema nests 4 levels deep (>=4); flatten it so models stop emitting truncated objects
  INFO   MCP006  $.tools[2].inputSchema
                     4 objects in this schema are not in canonical key order; `mcp-schema-lint --format canonical` rewrites them
  WARN   MCP005  $.tools[2].inputSchema.properties.target.anyOf
                     nested anyOf/oneOf at depth 2; models frequently pick the wrong branch, flatten it or use a discriminator
  INFO   MCP007  $.tools[2].inputSchema.properties.target.anyOf[1].properties.queue
                     property is not required but not marked optional/nullable; say "optional" in the description or add a default

Token estimate (ASCII 4 chars/token, CJK 1.5 chars/token, ±20%)
  tool              tokens
  search_docs       59
  set_threshold     58
  route_ticket      77
  TOTAL (3 tools)   194

1 error, 3 warnings, 8 info
$ echo $?
1
```

## Install

```bash
pip install git+https://github.com/Gamttae/mcp-schema-lint.git
```

Or run it from a checkout without installing: `python -m mcp_schema_lint tools.json`.

## What it accepts

| Input | Shape |
| --- | --- |
| MCP `tools/list` entry | `{"name": ..., "description": ..., "inputSchema": {...}}` |
| Anthropic tool | `{"name": ..., "description": ..., "input_schema": {...}}` |
| OpenAI function tool | `{"type": "function", "function": {"name": ..., "parameters": {...}}}` |

The enclosing document can be a bare list, `{"tools": [...]}`, `{"functions": [...]}`, a
full MCP response `{"result": {"tools": [...]}}`, or a single tool object. File, directory
(recurses into `*.json` and `*.toml`) and stdin (`-`) inputs all work:

```bash
mcp-schema-lint tools.json
mcp-schema-lint schemas/                 # every *.json / *.toml under the directory
curl -s localhost:3000/mcp -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | mcp-schema-lint -
```

`.toml` files use the same shapes as TOML tables:

```toml
[[tools]]
name = "search_docs"
description = "Search the docs."

[tools.inputSchema]
type = "object"
required = ["query"]

[tools.inputSchema.properties.query]
type = "string"
description = "Query."
```

TOML parsing uses the standard-library `tomllib`, so it needs Python 3.11+. On 3.9/3.10 a
`.toml` argument fails with an explicit message (exit 3) instead of being misread; JSON input
works on every supported version.

Format detection is automatic and per tool; a directory may mix formats.

## Rules

| Rule | Severity | What it catches |
| --- | --- | --- |
| `MCP001` | error | Top-level `type` missing or not `"object"` — the arguments object models must emit |
| `MCP002` | warn (top level), info (nested) | `additionalProperties: false` missing, or explicitly `true` |
| `MCP003` | error | `required` names that are not declared in `properties` |
| `MCP004` | warn | Tool description missing, or longer than 300 chars |
| `MCP005` | warn | `anyOf`/`oneOf` (nested or top level), `patternProperties`, circular `$ref`, schema depth ≥ 4 |
| `MCP006` | info | Objects not in canonical key order (key order in the cached prompt prefix) |
| `MCP007` | info | Optional properties with no "optional"/"nullable" note and no default |
| `MCP008` | info | Descriptions carrying dates, clock times, "last updated" wording or epoch numbers — changing text invalidates the prompt cache |
| `MCP009` | info | Parameter (property) description missing, or longer than 300 chars |

Every finding carries a JSON path into your own file (`$.tools[1].inputSchema.required[1]`),
so you can jump straight to the line that is wrong. Each id answers one question: `MCP004` is
the tool description, `MCP009` is a single parameter's description, so a report line's rule
says whether to rewrite the tool or one of its arguments.

## Token budget

Each tool's `name + description + schema` is measured with a cheap heuristic: 4 ASCII
characters per token, 1.5 CJK/full-width characters per token. That is close enough to plan
a tool-catalog budget, but real tokenizers differ — treat the numbers as ±20%, not exact.
A budget guard for CI:

```bash
mcp-schema-lint tools.json --budget 4000   # exit 2 when the catalog exceeds 4000 tokens
```

## Canonical output

`--format canonical` prints the same document with keys sorted and every object schema
given `"additionalProperties": false`; `--fix-out FILE` writes it to disk while still
showing the report. Key order and byte-stable formatting matter because tool definitions
usually sit in the cached prompt prefix — reordering keys between builds invalidates cache
entries for every request that follows.

```bash
mcp-schema-lint tools.json --fix-out tools.canonical.json   # review, then replace the source
mcp-schema-lint tools.json --fix-out tools.canonical.json --keep-open-objects
```

Not every object schema is meant to be closed. Pass `--keep-open-objects` to leave schemas
that are open by design untouched: objects that declare no `properties`/`patternProperties`
(free-form maps such as `{"type": "object", "description": "arbitrary metadata"}`) and
objects whose `additionalProperties` is `true` or a schema. Without the flag the rewrite is
mechanical and closes them too, which turns them into "no keys allowed".

## JSON output and CI

`--json` (or `--format json`) emits diagnostics, per-tool token counts and a summary:

```json
{
  "diagnostics": [{"rule": "MCP003", "severity": "error", "path": "$.tools[1].inputSchema.required[1]", "message": "..."}],
  "summary": {"tool_count": 3, "errors": 1, "warnings": 3, "infos": 8, "total_tokens": 194,
              "budget": null, "budget_exceeded": false, "strict": false, "exit_code": 1}
}
```

Exit codes: `0` clean, `1` error findings (or warnings under `--strict`), `2` token budget
exceeded, `3` unreadable or invalid input. `--min-severity warn` hides info findings from
both the report and the exit-code decision.

## Caveats and limits

- **Opinionated rules, not JSON Schema validation.** Nothing here checks that instances
  validate; use `jsonschema` for that. MCP005–MCP008 encode practical failure modes seen
  with function-calling models, and reasonable schemas can trip them.
- **Token counts are estimates** (±20%) from a character heuristic, not a tokenizer. They
  are for relative budgets and regressions.
- **`$ref` handling is local only.** `#/$defs/...` and `#/definitions/...` cycles are
  detected; remote refs and `$id`-scoped resolution are ignored.
- **Key-order findings are aggregated per schema** rather than listed per object, to keep
  the report readable; use `--format canonical` to act on them.
- **`--fix-out` is a mechanical rewrite.** By default it adds `additionalProperties: false`
  to every object schema, including ones where open-ended input was intended; pass
  `--keep-open-objects` to skip free-form maps and explicitly open objects, and review the
  diff either way. It does not invent descriptions or fix `required`.
- **The 300-char description limit** is a project convention, not a hard model limit.
- Only JSON and TOML input (no YAML), and only the three definition shapes above; TOML
  needs Python 3.11+.

## Development

```bash
python -m pytest        # 142 tests
ruff check .            # clean
```

MIT licensed.
