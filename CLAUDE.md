# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

aeo-crucible is a multi-model AI orchestration tool that runs iterative plan-review loops. One AI model creates a plan, another critiques it, and the planner incorporates feedback in a refinement cycle.

## Commands

```bash
# Development setup
make dev           # Set up environment (uv sync + pre-commit)
make validate      # Run all checks: lint + test

# Individual checks
make lint          # ruff + mypy
make test          # pytest with coverage

# Build
make build         # Build wheel and sdist
make standalone    # Build PyInstaller binary to /opt/bin

# Run the CLI
uv run aeo-crucible --help
```

### Running a single test
```bash
uv run pytest tests/test_activity.py::test_name -v
```

## Architecture

### Core Data Flow

The system uses **SQLite as the system of record**. All configuration (providers, roles, profiles, recipes, prompts) lives in the database and is accessed via repositories.

```
CLI Commands (cli.py)
        ↓
    UnitOfWork (unit_of_work.py)
        ↓
    Repositories (repositories.py) ←→ SQLite DB
        ↓
    ActivityEngine (orchestrator.py)
        ↓
    Providers (providers/)
```

### Key Abstractions

- **Provider**: Connection to an AI backend (Claude CLI, Codex CLI, Gemini CLI, OpenAI HTTP, or local runner for testing)
- **Role Preset**: Provider + model configuration + timeout settings
- **Profile**: Named collection of slot→role mappings (e.g., which role handles "planner" vs "reviewer")
- **Recipe**: Activity + profile + loop count + output template
- **Prompt**: Template text keyed by (activity, slot_name, stage) with optional prompt_family/role-specific overrides

### Activity Loop

The `ActivityEngine` runs activities that consist of:
1. **Initial steps** - e.g., planner creates first draft
2. **Loop steps** - reviewer critiques, planner refines (repeated N times)
3. **Finalize** - optional cleanup/output generation

Current activities: `plan` (PlanReviewActivity), `review` (ReviewActivity)

### Provider Types

| Type | Implementation | Usage |
|------|---------------|-------|
| `claude_cli` | ClaudeCliProvider | Claude Code CLI subprocess |
| `codex_cli` | CodexCliProvider | OpenAI Codex CLI subprocess |
| `gemini_cli` | GeminiCliProvider | Gemini CLI subprocess |
| `openai_http` | OpenAIHttpProvider | Direct HTTP API calls |
| `local_runner` | LocalRunnerProvider | Deterministic responses for tests |

### Database Schema

Migrations in `aeo_crucible/migrations/`. Key tables:
- `providers`, `role_presets`, `profiles`, `profile_slots`, `recipes`, `prompts` - configuration
- `runs`, `interactions` - execution history
- `audit_log` - change tracking with before/after JSON

## Configuration Import

```bash
# Import curated YAML catalog
aeo-crucible import docs/catalog/

# Import legacy single-file YAML
aeo-crucible import-yaml legacy/plan-review-loop.yaml
```

Catalog YAML files in `docs/catalog/` follow schema defined in `catalog_import.py`.

## Multi-Agent Guidelines

From AGENTS.md:
- Use ELK renderer + neutral theme for Mermaid diagrams
- ASCII-only text in diagram labels
- Do not run destructive git commands (`git restore`, `git reset --hard`, etc.) unless explicitly asked
- Treat uncommitted changes outside your task as out of scope
