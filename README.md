# aeo-crucible

Multi-model AI orchestration: plan, critique, refine.

## What it does

Runs an iterative loop where one AI model creates a plan and another critiques it. The planner incorporates feedback and refines. Repeat until done.

## Status

Work in progress. The source of truth for the planned CLI + SQLite-first architecture is:
- `docs/prd/plan-review-loop-toolkit-prd.md`
- `docs/prd/plan-review-loop-toolkit-prd-audit.md`

## Supported providers

| Provider | CLI | Models |
|----------|-----|--------|
| Claude | `claude` | claude-opus-4-5, claude-sonnet-4-5 |
| Codex | `codex` | gpt-5.2-codex, gpt-5.1-codex-max |
| Gemini | `gemini` | gemini-3, gemini-3-pro, gemini-3-flash |

## Install

```bash
uv sync
```

## Usage

```bash
# See available commands (DB-first CLI; no runtime config files)
aeo-crucible --help
```

## Development

```bash
make dev    # Set up environment
make test   # Run tests
make lint   # ruff + mypy + pytype
make build  # Build wheel
```

## License

MIT
