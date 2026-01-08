# Plan/Review Loop Toolkit Refactor Proposal

## Goal
Turn the current single-file plan/review loop into an evolvable, CLI-first toolkit while preserving the existing behavior and configuration style. The core loop should be reusable by new activities (plan, implement, review, test) without rewriting the CLI every time.

## Scope
- Refactor the plan/review loop into a modular package with clear boundaries.
- Keep a CLI-first experience (commands are the product; library use is optional).
- Preserve backward compatibility where practical via one-time import/export (YAML is not the system of record).
- Provide a migration path that does not block ongoing use of the current script.

## Current State Review
- `legacy/plan-review-loop.py` is a monolith: config schema + normalization + providers + orchestration + console output + CLI.
- `legacy/plan-review-loop.yaml` mixes legacy and symmetric provider configuration, prompt templates, and output settings.
- Provider abstraction exists (PlannerBase/ReviewerBase), but implementations are tightly coupled to the CLI runner and orchestration loop.
- Prompt handling is embedded in the loop, and the flow is fixed to a single activity (plan + review + refine).
- The script hard-codes the config location, which may be inconsistent with how the YAML artifact is stored/used over time.

## Design Goals
- CLI-centric: all workflows must be accessible via CLI commands with sensible defaults.
- Evolvable: add new activities, providers, or output formats without rewriting orchestration logic.
- Testable: separate IO and subprocess execution behind interfaces so they can be mocked.
- Backward-compatible: support one-time YAML import with clear warnings.
- Small, composable modules: each piece should have a single responsibility.

## Proposed Architecture

### Component Overview
```mermaid
flowchart TB
    CLI[CLI Commands] --> Router[Command Router]
    Router --> DB[(SQLite DB)]
    Router --> Engine[Activity Engine]
    DB --> Engine
    Engine --> Activity[Activity Definition]
    Activity --> Steps[Slot Steps]
    Steps --> Role[Role Preset]
    Role --> Provider[Provider Instance]
    Provider --> Driver[Provider Driver]
    Driver --> Runner[CLI Runner / HTTP Client]
    Engine --> Output[Console Output]
    Engine --> Store[Run/Interaction Store]
    Store --> DB
```

### Plan/Review Activity Loop
```mermaid
flowchart TB
    Start[Start] --> Resolve[Resolve recipe/profile from DB]
    Resolve --> Plan[planner slot: initial plan]
    Plan --> Review[Reviewer: critique]
    Review --> Refine[planner slot: refine plan]
    Refine --> Check{More loops?}
    Check -->|Yes| Review
    Check -->|No| Finish[Finish]
```

### Package Layout (Proposed)
```
aeo_crucible/
  cli/
    app.py                # Typer app + command routing
    commands/             # plan, review, implement, test, providers, roles, profiles, recipes, prompts
  db/
    connect.py            # sqlite connection + pragmas
    migrate.py            # migration runner
    migrations/           # versioned SQL migrations
    repos/                # repositories per entity type
  core/
    engine.py             # ActivityEngine, loop policy, run context
    activity.py           # Activity base class and interfaces
    steps.py              # Step/Role primitives
  activities/
    plan_review.py        # Current plan/review loop as an Activity
    plan.py               # future: planning-only workflow
    review.py             # future: standalone review workflow
  providers/
    drivers/              # provider-type implementations
      base.py             # ProviderDriver interface
      cli.py              # shared CLI runner integration
      claude_code_cli.py
      codex_cli.py
      gemini_cli.py
      openai_http.py
  prompts/
    registry.py           # Prompt lookup by activity/slot/stage + prompt_family (+ role overrides)
  runtime/
    runner.py             # subprocess execution, timeouts, env, JSON parsing
    http.py               # HTTP client wrapper (OpenAI-compatible)
    io.py                 # file IO helpers and path resolution
  output/
    console.py            # Rich UI surface
    logging.py            # structured logging
  edit/
    editor.py             # temp-file edit orchestration ($EDITOR)
    codecs.py             # serialize/deserialize (toml/json) per entity type
    validate.py           # pydantic validation hooks
  utils/
    text.py               # slugify, formatting helpers
```
Note: path names can be adjusted to match the existing `aeo_crucible/` package; the key point is separation of concerns.

## Core Concepts

### 0) Provider vs Role (Preset) Model
We want to separate **connectivity/auth** from **how we use the model**.

- **Provider**: “How do we talk to a system?” (transport, base URL, auth, secrets, CLI binary path, global env)
- **Role preset**: “How do we use that provider?” (model, parameters, timeouts, prompt style, resume policy)
- **Activity slot**: “What job is needed in the workflow?” (planner, reviewer, coder, fixer, etc.)

This extra level is worth it when multiple roles share the same connectivity/auth (especially for HTTP providers):
- OpenAI-compatible endpoints: one `provider` per endpoint + credentials, many role presets per model/use-case.
- Future Grok: if it’s OpenAI-compatible, it becomes “just another OpenAI provider instance”; if not, add a new provider type/driver but keep the role+slot mechanics unchanged.

```mermaid
erDiagram
  PROVIDERS ||--o{ ROLE_PRESETS : has
  PROFILES  ||--o{ PROFILE_SLOTS : maps
  ROLE_PRESETS ||--o{ PROFILE_SLOTS : assigned

  PROVIDERS {
    text name PK
    text type "claude_code_cli|codex_cli|gemini_cli|openai_http|local_runner"
    text config_json
    text secret_json_or_ref
  }

  ROLE_PRESETS {
    text name PK
    text provider_name FK
    text prompt_family "claude|gpt|codex|gemini|openai|local|..."
    text config_json
    int timeout_seconds
    bool supports_resume
  }

  PROFILES {
    text name PK
    text description
  }

  PROFILE_SLOTS {
    text profile_name FK
    text slot_name "planner|reviewer|coder|fixer|..."
    text role_preset_name FK
  }
```

#### Example: OpenAI-compatible provider instance + multiple roles (non-OpenAI.com)
- Provider: `ollama-local` (type `openai_http`, base URL `http://localhost:11434/v1`)
- Roles:
  - `ollama-nemotron-3-nano-planner` (model `nemotron-3-nano:30b`, text planning)
  - `ollama-qwen3-vl-vision-reviewer` (model `qwen3-vl:8b`, `requires.vision=true`)
  - `ollama-devstral-small-2-reviewer` (model `devstral-small-2:24b`, `requires.tool_calls=true`, `requires.vision=true`)

Note: we do **not** use `openai_http` to talk to `openai.com`. OpenAI models are accessed via the `codex-cli` provider + curated GPT/Codex role presets (e.g. `gpt-5-2-high`).

#### Example: Grok reviewer (two paths)
1) **OpenAI-compatible Grok**: create provider `grok` with type `openai_http` and Grok’s base URL + auth; then create `grok-reviewer` role preset referencing that provider.
2) **Non-compatible Grok**: add provider type/driver `grok_http` (or `xai_http`) and keep role presets the same shape (model + params), with auth remaining provider-level.

### 0.1) Deriving Role Presets From the Curated Set
We maintain a curated catalog of known-good configs and workflows in Appendix A of this proposal.

Interpretation for the SQLite-first world:
- Each entry in **PROVIDERS (Layer 1)** becomes a **role preset** (e.g. `claude-opus-4-5-20251101`, `gpt-5-2-codex-xHigh`, `gemini-flash`, `gpt-5-2-high`).
- Each entry in **PROFILES (Layer 2)** becomes a **profile** with slots mapping to those role presets.
- Each entry in **RECIPES (Layer 3)** becomes a **recipe** (activity + profile + loop settings + output template).

Provider instance mapping during import:
- `claude-cli` (type `claude_code_cli`) owns all imported role presets where `family: claude`
- `codex-cli` (type `codex_cli`) owns all imported role presets where `family: codex` or `family: gpt` (because they still execute via the `codex` CLI)
- `gemini-cli` (type `gemini_cli`) owns all imported role presets where `family: gemini`
- `local-runner` (type `local_runner`) owns the `local-runner` role preset used by the `runner` slot
- Optional: add OpenAI-compatible HTTP provider instances (type `openai_http`) for **non-OpenAI.com** endpoints like `ollama-local`, `litellm-gateway`, `vllm-local`, then create role presets per model/use-case

Slots (derived from the curated profiles):
- `refiner`: rewrite/clarify the requirement (optional)
- `planner`: create/update the plan document
- `reviewer`: critique plan (or code, depending on activity)
- `coder`: implement changes
- `fixer`: apply fixes based on review/test feedback
- `analyzer`: deep analysis of target
- `reporter`: format findings and summaries
- `writer`: author tests/spec-derived artifacts
- `runner`: run local tools/tests (non-AI)

Example (from the curated `thorough` profile):
```mermaid
flowchart TB
  subgraph thorough[Profile: thorough]
    direction TB
    refiner[refiner] --> gpt52[gpt-5-2]
    planner[planner] --> opusUT[claude-opus-4-5-20251101-ultrathink]
    reviewer[reviewer] --> gpt52h[gpt-5-2-high]
    coder[coder] --> codexX[gpt-5-2-codex-xHigh]
    fixer[fixer] --> codexH[gpt-5-2-codex-High]
    analyzer[analyzer] --> gpt52h2[gpt-5-2-high]
    reporter[reporter] --> sonnet[claude-sonnet-4-5-20250929]
    writer[writer] --> opus[claude-opus-4-5-20251101]
    runner[runner] --> local[local-runner]
  end
```

```mermaid
flowchart TB
    Curated[Curated YAML blocks] --> Import[Import into SQLite]
    Import --> ProviderInst[Provider Instances]
    Import --> Roles[Role Presets]
    Import --> Profiles[Profiles]
    Import --> Recipes[Recipes]
    ProviderInst --> Roles
    Roles --> Profiles
    Profiles --> Recipes
```

### 0.2) Prompt Family vs Provider Driver Type
Some roles execute through the same driver but need different prompt “dialects”.

- **Driver type** controls execution plumbing (CLI vs HTTP), parsing, and session semantics.
- **prompt_family** controls prompt templates and formatting conventions.
- Example: curated `gpt-5-2` runs via the `codex` CLI (driver `codex_cli`) but uses `prompt_family=gpt` for prompt selection.

```mermaid
flowchart TB
  Role[Role Preset] --> PF[prompt_family]
  Role --> Provider[Provider Instance]
  Provider --> Driver[Provider Driver]
  PF --> Prompts[Prompt templates]
  Driver --> Runner[CLI Runner / HTTP Client]
```

Default mapping for curated roles:
- `family: claude` → provider `claude-cli` + driver `claude_code_cli` + `prompt_family=claude`
- `family: gemini` → provider `gemini-cli` + driver `gemini_cli` + `prompt_family=gemini`
- `family: codex` → provider `codex-cli` + driver `codex_cli` + `prompt_family=codex`
- `family: gpt` → provider `codex-cli` + driver `codex_cli` + `prompt_family=gpt`
- `family: local` → provider `local-runner` + driver `local_runner` + `prompt_family=local`

### 0.3) Seed Role Presets (v1) From the Curated Catalog
These role presets should be seeded into the SQLite DB by `crucible init` (derived from Appendix A of this proposal).

| Role preset | prompt_family | Provider instance | Driver | Resume | Timeout |
|---|---|---|---|---:|---:|
| `claude-opus-4-5-20251101` | `claude` | `claude-cli` | `claude_code_cli` | yes | 1800 |
| `claude-opus-4-5-20251101-ultrathink` | `claude` | `claude-cli` | `claude_code_cli` | yes | 3600 |
| `claude-sonnet-4-5-20250929` | `claude` | `claude-cli` | `claude_code_cli` | yes | 1800 |
| `claude-sonnet-4-5-20250929-review` | `claude` | `claude-cli` | `claude_code_cli` | no | 1200 |
| `claude-haiku` | `claude` | `claude-cli` | `claude_code_cli` | yes | 600 |
| `gpt-5-2` | `gpt` | `codex-cli` | `codex_cli` | no | 1800 |
| `gpt-5-2-high` | `gpt` | `codex-cli` | `codex_cli` | no | 1800 |
| `gpt-5-2-codex-xHigh` | `codex` | `codex-cli` | `codex_cli` | no | 3600 |
| `gpt-5-2-codex-High` | `codex` | `codex-cli` | `codex_cli` | no | 1800 |
| `codex-medium` | `codex` | `codex-cli` | `codex_cli` | no | 1200 |
| `codex-review` | `codex` | `codex-cli` | `codex_cli` | no | 1200 |
| `codex-max` | `codex` | `codex-cli` | `codex_cli` | no | 7200 |
| `gemini-pro` | `gemini` | `gemini-cli` | `gemini_cli` | yes | 1800 |
| `gemini-flash` | `gemini` | `gemini-cli` | `gemini_cli` | yes | 1200 |
| `gemini-ui` | `gemini` | `gemini-cli` | `gemini_cli` | yes | 2400 |
| `local-runner` | `local` | `local-runner` | `local_runner` | no | 300 |

OpenAI-compatible HTTP roles (seed examples, non-OpenAI.com):
- Provider instance: `ollama-local` (type `openai_http`, base URL `http://localhost:11434/v1`, `api_flavor=ollama_openai`)
- Roles: `ollama-nemotron-3-nano-planner`, `ollama-devstral-small-2-reviewer` (once installed), plus one role per discovered Ollama model if desired
- Provider instance: `llm-gateway` (type `openai_http`, base URL `https://llm-gateway.local/v1`, `api_flavor=openai_chat_completions`)
- Roles: `llm-qwen3-coder-reviewer`, `llm-qwen3-vl-vision-reviewer`, etc.

Note: OpenAI models are handled by `codex-cli` role presets (GPT/Codex) and are not configured through `openai_http`.

Role preset file shape (TOML) for the editor workflow:
```toml
# /tmp/crucible-edit/role.claude-opus-4-5-20251101.toml
name = "claude-opus-4-5-20251101"
provider_name = "claude-cli"
prompt_family = "claude"
timeout_seconds = 1800
supports_resume = true

[config]
command_template = "claude --print --output-format json --dangerously-skip-permissions --model claude-opus-4-5-20251101"
resume_template = "claude --resume {session_id} --print --output-format json --dangerously-skip-permissions --model claude-opus-4-5-20251101"
env_overrides = {}
```

```toml
# /tmp/crucible-edit/role.gpt-5-2-high.toml
name = "gpt-5-2-high"
provider_name = "codex-cli"
prompt_family = "gpt"
timeout_seconds = 1800
supports_resume = false

[config]
command_template = "codex exec --json --sandbox danger-full-access --config 'reasoning_effort=high' --model gpt-5.2-codex -"
env_overrides = { RUST_LOG = "warn,codex_core::codex=off" }
```

```toml
# /tmp/crucible-edit/provider.llm-gateway.toml
name = "llm-gateway"
type = "openai_http"
secret_ref = "env:LLM_GATEWAY_API_KEY"

[config]
base_url = "https://llm-gateway.local/v1"
auth_type = "bearer"
api_flavor = "openai_chat_completions"
verify_tls = true
```

### 0.4) Seed Profiles and Recipes (v1)
Seed the curated profiles/recipes into SQLite so `crucible init` yields a usable system out of the box.

Seed profiles (from Appendix A of this proposal):
- `thorough`
- `thorough-claude`
- `balanced`
- `fast`
- `budget`
- `visual`
- `massive`
- `algorithm`
- `autonomous`
- `codex-sonnet`
- `opus-codex`

Seed recipes:
- Planning: `thorough-plan`, `fast-plan`, `opus-plan`
- Implementation: `thorough-implement`, `fast-implement`, `autonomous-implement`, `visual-implement`, `algorithm-implement`, `massive-implement`
- Review: `quick-review`, `thorough-review`
- Test: `thorough-test`, `fast-test`

### 1) Activity Engine
- `ActivityEngine` owns the run loop and delegates to an `Activity` implementation.
- An `Activity` defines ordered `Steps` (planner, reviewer, fixer, etc.) and a loop policy.
- A `RunContext` carries mutable state (plan path, session ids, loop count, findings, timestamps).

### 2) Provider Adapters
- A **provider driver** executes a **role preset** for a given **slot** and prompt.
- Drivers can be CLI-backed (`claude_code_cli`, `codex_cli`, `gemini_cli`) or HTTP-backed (`openai_http`).
- `CommandRunner` handles subprocess execution, timeouts, env layering, stdout/stderr capture.
- `HttpClient` handles OpenAI-compatible requests, retries, timeouts, and auth headers.
- Parsing is delegated to the role/driver (JSON vs raw output; optional “thinking vs findings” extraction).

### 2.1) OpenAI-Compatible HTTP Provider (Ollama/OpenAI/etc): Implementation + Variability
Goal: support any **OpenAI API-compatible** endpoint (cloud or local) while keeping **connectivity/auth at provider** and **model/use-case tuning at role preset**.

Provider instance responsibilities (plumbing):
- `base_url` (HTTP/HTTPS endpoint)
- `api_flavor` (compat mode: `openai_chat_completions`, `openai_responses`, `ollama_openai`, etc.)
- auth + secret reference (`none`, `bearer`, custom header)
- TLS settings for HTTPS: `verify_tls`, optional `ca_bundle_path`, optional `client_cert_path`/`client_key_path`
- global headers, TLS/verify, proxies, retry policy, connection pooling
- optional: discovery configuration (how to list models)

Role preset responsibilities (behavior):
- `model` selection
- decoding parameters (temperature/top_p/max tokens/seed/etc) as **optional** fields
- feature requirements + fallbacks (structured output, tool calls, vision, streaming, “thinking”/reasoning fields)
- prompt family selection (`prompt_family=openai`) unless overridden
- `param_policy` (how to handle unsupported params: `drop`, `warn_drop`, `error`)
- `extra_body` (opaque per-model/per-endpoint fields when needed)

#### Why role-level is the right place for most variability
Most variability is **model-specific** (and sometimes **endpoint-flavor-specific**), not “provider instance” specific:
- Some models/endpoints support structured output (JSON schema / strict JSON); others don’t.
- Some support tool calling; others don’t.
- Some accept temperature; others error/ignore it.
- Some expose “reasoning/thinking” controls; others don’t.

So we treat these as role preset knobs + requirements, and the driver performs capability negotiation.

#### Capability negotiation (required vs optional)
```mermaid
flowchart TB
  Role[Role preset config] --> Req[Requires: features]
  Role --> Opt[Optional params]
  Provider[Provider instance config] --> Cap[Capabilities: discovered/declared]

  Req --> Check{All required\nfeatures supported?}
  Cap --> Check

  Check -->|No + policy=error| Fail[Fail fast with\nclear message]
  Check -->|No + policy=adapt| Adapt[Adapt request:\n- drop unsupported\n- prompt fallback\n- validate output]
  Check -->|Yes| Build[Build request\n(filter params)]

  Opt --> Build
  Adapt --> Build
  Build --> Invoke[Invoke HTTP endpoint]
```

Capability sources:
- **Declared**: stored in DB on the provider or role preset (best for deterministic behavior).
- **Discovered**: best-effort probes (model list endpoint; known “feature test” requests) cached with TTL.
- Default to declared if present; discovery is additive.

#### OpenAI HTTP driver surface (normalized invocation)
Inputs:
- `provider`: connectivity/auth (`base_url`, `auth`, `headers`, secrets)
- `role`: model + params + requirements + policy
- `prompt`: rendered prompt text (plus optional tool definitions / schema)
- `session`: optional (OpenAI-compatible endpoints are often stateless; keep for symmetry)

Outputs:
- `InvocationResult.text`: primary text output (or extracted structured payload if strict)
- `InvocationResult.meta`: parsed tool calls, JSON payloads, token counts if available

#### OpenAI-Compatible request shape (v1)
We should support at least one common denominator request format internally, then map to the endpoint flavor:
- Preferred internal representation: **Chat-style messages** (`system`/`user`/`assistant`) because it maps cleanly to most compatibles.
- For **vision**, represent user content as multi-part items (text + image URL/base64) and let `api_flavor` decide the wire format.
- For **tool calls**, represent tools in the OpenAI tools shape (`tools[]`, `tool_choice`) and adapt per endpoint.
- Endpoint mapping:
  - If endpoint supports Chat Completions: send `POST /v1/chat/completions`
  - If endpoint supports Responses API: optionally send `POST /v1/responses` (future)

```mermaid
sequenceDiagram
  autonumber
  participant Engine
  participant Driver as OpenAIHttpDriver
  participant HTTP as HttpClient

  Engine->>Driver: invoke(provider, role, prompt, session)
  Driver->>Driver: negotiate capabilities + filter params
  Driver->>HTTP: POST chat/responses (base_url)
  HTTP-->>Driver: JSON response (or error)
  Driver->>Driver: parse text / tool calls / json payload
  Driver-->>Engine: InvocationResult
```

#### Structured output strategy (portable)
We need 3 levels because compatibles vary widely:
1) **JSON schema strict** (best): endpoint natively enforces schema.
2) **JSON object mode** (good): endpoint enforces JSON parsing but not schema.
3) **Prompt-enforced JSON** (fallback): request plain text but instruct strict JSON, then validate locally.

Decision: keep “structured output strictness” in the **role preset**, not provider:
- same endpoint can host models with different support levels.

```mermaid
flowchart TB
  Need[Need structured output] --> Tier{Strictness tier}
  Tier -->|schema| Schema[Use schema feature\nif supported]
  Tier -->|json_object| JsonObj[Use JSON mode\nif supported]
  Tier -->|prompt| Prompt[Prompt for JSON\nthen validate locally]
```

#### “Thinking / reasoning” variability
Treat “thinking” as **vendor/model-specific fields**:
- Keep these in role preset as `extra_body` (opaque dict) plus `requires_reasoning` flag if you truly need it.
- Driver policy:
  - If `extra_body` fields are unknown to endpoint: drop + warn (or error if required).
  - Never let “thinking” leak into provider plumbing.

#### Example: Ollama via OpenAI-compatible wrapper
Provider instance:
```toml
name = "ollama-local"
type = "openai_http"
secret_ref = "" # none

[config]
base_url = "http://localhost:11434/v1"
auth_type = "none"
api_flavor = "ollama_openai"
verify_tls = false
```

Role preset (example):
```toml
name = "ollama-nemotron-3-nano-planner"
provider_name = "ollama-local"
prompt_family = "openai"
timeout_seconds = 1800
supports_resume = false

[config]
model = "nemotron-3-nano:30b"
temperature = 0.2
max_output_tokens = 4096

[config.requires]
structured_output = "prompt" # validate locally; no native assumption
tool_calls = false
```

Discovered Ollama models (queried via `ollama list` / `GET http://localhost:11434/api/tags` in this environment):

| model | family | params | quant |
|---|---|---:|---|
| `exaone-deep:2.4b` | `exaone` | `2.7B` | `Q4_K_M` |
| `functiongemma:latest` | `gemma3` | `268.10M` | `Q8_0` |
| `gemma3:12b` | `gemma3` | `12.2B` | `Q4_K_M` |
| `gpt-oss:120b` | `gptoss` | `116.8B` | `MXFP4` |
| `gpt-oss:20b` | `gptoss` | `20.9B` | `MXFP4` |
| `llava-phi3:3.8b` | `llama` | `4B` | `Q4_K_M` |
| `moondream:1.8b` | `phi2` | `1B` | `Q4_0` |
| `nemotron-3-nano:30b` | `nemotron_h_moe` | `31.6B` | `Q4_K_M` |
| `nidumai/nidum-gemma-3-4b-it-uncensored:q8_0` | `gemma3` | `3.9B` | `Q8_0` |
| `qwen2.5vl:3b` | `qwen25vl` | `3.8B` | `Q4_K_M` |
| `qwen3-vl:8b` | `qwen3vl` | `8.8B` | `Q4_K_M` |
| `renchris/qwen3-coder:30b-gguf-unsloth` | `qwen3moe` | `30.5B` | `unknown` |
| `ZimaBlueAI/MiniCPM-o-2_6:latest` | `qwen2` | `7.6B` | `Q4_K_M` |

Note: `devstral-small-2:24b` is not in this discovery output yet; we model it as a role preset with `requires.tool_calls=true` and `requires.vision=true` once installed.

Role generation policy (recommended):
- Keep a single provider instance `ollama-local` for connectivity.
- Generate one role preset per model (or per model+use-case) pointing at `ollama-local`.
- Default `structured_output="prompt"` and `tool_calls=false` for Ollama roles unless explicitly tested/enabled.

Role preset (tools + vision example):
```toml
name = "ollama-devstral-small-2-reviewer"
provider_name = "ollama-local"
prompt_family = "openai"
timeout_seconds = 2400
supports_resume = false

[config]
model = "devstral-small-2:24b"
temperature = 0.2
max_output_tokens = 4096

[config.requires]
tool_calls = true
vision = true
structured_output = "prompt" # validate locally unless native support is proven
```

### 3) Prompt Registry
- Prompts are looked up by `(activity, slot_name, stage, prompt_family)` with a role override layer.
- Prompts are stored in SQLite and edited via the same temp-file workflow as providers/roles.
- Export/import commands can materialize prompts into files for review, but files are not the system of record.

Prompt precedence:
1) Role-specific prompt override: `(activity, slot, stage, role_preset_name)`
2) Family prompt: `(activity, slot, stage, prompt_family)`
3) Global fallback: `(activity, slot, stage, null)`

```mermaid
flowchart TB
  Need[Need prompt for activity/slot/stage] --> RoleOverride{Role override exists?}
  RoleOverride -->|Yes| UseRole[Use role-specific template]
  RoleOverride -->|No| Fam{Family prompt exists?}
  Fam -->|Yes| UseFam[Use prompt_family template]
  Fam -->|No| UseGlobal[Use global fallback]
```

## SQLite Data Model (v1)

### Core Entities (ERD)
```mermaid
erDiagram
  PROVIDERS ||--o{ ROLE_PRESETS : has
  PROFILES ||--o{ PROFILE_SLOTS : maps
  ROLE_PRESETS ||--o{ PROFILE_SLOTS : assigns
  PROFILES ||--o{ RECIPES : uses
  RECIPES ||--o{ RUNS : instantiates
  RUNS ||--o{ INTERACTIONS : records
  ROLE_PRESETS ||--o{ PROMPTS : overrides

  PROVIDERS {
    int id PK
    text name UK
    text type "claude_code_cli|codex_cli|gemini_cli|openai_http|local_runner"
    text config_json
    text secret_ref
    text created_at
    text updated_at
  }

  ROLE_PRESETS {
    int id PK
    text name UK
    int provider_id FK
    text prompt_family "claude|gpt|codex|gemini|openai|local|..."
    text config_json
    int timeout_seconds
    bool supports_resume
    text created_at
    text updated_at
  }

  PROFILES {
    int id PK
    text name UK
    text description
    text created_at
    text updated_at
  }

  PROFILE_SLOTS {
    int profile_id FK
    text slot_name "planner|reviewer|coder|fixer|..."
    int role_preset_id FK
  }

  RECIPES {
    int id PK
    text name UK
    text activity "plan|implement|review|test"
    int profile_id FK
    int loops
    text output_template
    text created_at
    text updated_at
  }

  PROMPTS {
    int id PK
    text activity
    text slot_name
    text stage
    text prompt_family "nullable"
    int role_preset_id "nullable"
    text template
    text created_at
    text updated_at
  }

  RUNS {
    int id PK
    int recipe_id FK
    text activity
    text input_text
    text output_path
    text status "created|running|completed|failed|cancelled"
    int loops_configured
    int loops_completed
    text started_at
    text finished_at
  }

  INTERACTIONS {
    int id PK
    int run_id FK
    int loop_number
    text slot_name
    int role_preset_id FK
    int provider_id FK
    text prompt
    text response
    text session_id
    int duration_ms
    bool success
    text created_at
  }

  AUDIT_LOG {
    int id PK
    text entity_type "provider|role_preset|profile|recipe|prompt"
    text entity_name
    text before_json
    text after_json
    text created_at
  }
```

### Run Lifecycle
```mermaid
stateDiagram-v2
  [*] --> created
  created --> running
  running --> completed
  running --> failed
  running --> cancelled
  completed --> [*]
  failed --> [*]
  cancelled --> [*]
```

Schema notes (practical constraints):
- Unique names: `providers.name`, `role_presets.name`, `profiles.name`, `recipes.name`.
- Slot mapping is unique per profile: `(profile_id, slot_name)` unique.
- Prompt uniqueness should enforce the precedence tiers (role override vs family vs global) via partial unique indexes (e.g., one global per `(activity,slot,stage)`, one family per `(activity,slot,stage,prompt_family)`, one role override per `(activity,slot,stage,role_preset_id)`).
- Keep `config_json` as JSON text (validate with pydantic on write); use SQLite `json_extract()` only for diagnostics/queries, not correctness.
- Use `WAL` mode + foreign keys (`PRAGMA foreign_keys=ON`) and wrap writes in transactions (`UnitOfWork`).

## Detailed Class Hierarchy

### Runtime Class Model (Engine + Providers)
```mermaid
classDiagram
direction TB

class ActivityEngine {
  +run(activity_name, recipe_name, input) RunResult
}

class Activity {
  <<interface>>
  +name: str
  +build_steps(ctx) Step[]
}

class Step {
  <<interface>>
  +name: str
  +run(ctx) StepResult
}

class SlotStep {
  +slot_name: str
  +prompt_stage: str
  +run(ctx) StepResult
}

class UnitOfWork {
  +begin()
  +commit()
  +rollback()
  +providers: ProviderRepo
  +roles: RoleRepo
  +profiles: ProfileRepo
  +recipes: RecipeRepo
  +prompts: PromptRepo
  +runs: RunRepo
}

class ProviderRepo
class RoleRepo
class ProfileRepo
class RecipeRepo
class PromptRepo
class RunRepo

class Provider {
  +name: str
  +type: ProviderType
  +config_json: dict
  +secret_ref: str
}

class RolePreset {
  +name: str
  +provider_name: str
  +prompt_family: str
  +config_json: dict
  +timeout_seconds: int
  +supports_resume: bool
}

class Profile {
  +name: str
  +description: str
}

class ProfileSlot {
  +profile_name: str
  +slot_name: str
  +role_preset_name: str
}

class ProviderDriver {
  <<interface>>
  +invoke(provider, role, prompt, session) InvocationResult
}

class InvocationResult {
  +text: str
  +raw_stdout: str
  +raw_stderr: str
  +session_id: str
  +ok: bool
  +duration_seconds: float
  +meta: dict
}

class ClaudeCodeCliDriver
class CodexCliDriver
class GeminiCliDriver
class OpenAIHttpDriver
class LocalRunnerDriver

ProviderDriver <|.. ClaudeCodeCliDriver
ProviderDriver <|.. CodexCliDriver
ProviderDriver <|.. GeminiCliDriver
ProviderDriver <|.. OpenAIHttpDriver
ProviderDriver <|.. LocalRunnerDriver

ActivityEngine --> Activity
Activity --> Step
Step <|.. SlotStep
ActivityEngine --> UnitOfWork
ProviderRepo --> Provider
RoleRepo --> RolePreset
ProfileRepo --> Profile
ProfileRepo --> ProfileSlot
ActivityEngine --> ProviderDriver
ProviderDriver --> InvocationResult
SlotStep --> ProviderDriver
SlotStep --> RolePreset
RolePreset --> Provider
```

### Provider/Role Config Model (Type-Safe)
```mermaid
classDiagram
direction TB

class Provider {
  +name: str
  +type: ProviderType
  +config: ProviderConfig
  +secret_ref: str
}

class RolePreset {
  +name: str
  +provider_name: str
  +prompt_family: str
  +config: RoleConfig
  +timeout_seconds: int
  +supports_resume: bool
}

class ProviderConfig {
  <<interface>>
}

class RoleConfig {
  <<interface>>
}

class ClaudeCodeCliProviderConfig
class CodexCliProviderConfig
class GeminiCliProviderConfig
class OpenAIHttpProviderConfig {
  +base_url: str
  +auth_type: str
  +api_flavor: str
  +verify_tls: bool
  +ca_bundle_path: str
  +client_cert_path: str
  +client_key_path: str
}
class LocalRunnerProviderConfig

class ClaudeCodeCliRoleConfig {
  +command_template: str
  +resume_template: str
  +env_overrides: dict
}

class CodexCliRoleConfig {
  +command_template: str
  +resume_template: str
  +env_overrides: dict
  +findings_marker: str
}

class GeminiCliRoleConfig {
  +command_template: str
  +resume_template: str
  +env_overrides: dict
}

class OpenAIRoleConfig {
  +model: str
  +temperature: float
  +max_output_tokens: int
  +param_policy: str
  +requires: dict
  +extra_body: dict
  +extra_headers: dict
}
class LocalRunnerRoleConfig {
  +command: str
}

ProviderConfig <|.. ClaudeCodeCliProviderConfig
ProviderConfig <|.. CodexCliProviderConfig
ProviderConfig <|.. GeminiCliProviderConfig
ProviderConfig <|.. OpenAIHttpProviderConfig
ProviderConfig <|.. LocalRunnerProviderConfig

RoleConfig <|.. ClaudeCodeCliRoleConfig
RoleConfig <|.. CodexCliRoleConfig
RoleConfig <|.. GeminiCliRoleConfig
RoleConfig <|.. OpenAIRoleConfig
RoleConfig <|.. LocalRunnerRoleConfig

Provider --> ProviderConfig
RolePreset --> RoleConfig
RolePreset --> Provider
```

### Prompt System (Classes)
```mermaid
classDiagram
direction TB

class PromptRegistry {
  +resolve(activity, slot, stage, role) PromptTemplate
  +render(template, vars) str
}

class PromptRepo {
  +get_role_override(activity, slot, stage, role_name) PromptTemplate?
  +get_family(activity, slot, stage, prompt_family) PromptTemplate?
  +get_global(activity, slot, stage) PromptTemplate?
}

class PromptTemplate {
  +activity: str
  +slot_name: str
  +stage: str
  +prompt_family: str?
  +role_preset_name: str?
  +template: str
}

class RolePreset {
  +name: str
  +prompt_family: str
}

PromptRegistry --> PromptRepo
PromptRepo --> PromptTemplate
PromptRegistry --> PromptTemplate
PromptRegistry --> RolePreset
```

### Editor Workflow (Providers/Roles/Prompts)
```mermaid
sequenceDiagram
    autonumber
    actor User
    participant CLI
    participant UOW as UnitOfWork
    participant Repo
    participant FS as TempFile
    participant Editor as $EDITOR
    participant Val as Validator

    User->>CLI: crucible roles edit claude-opus-4-5-20251101
    CLI->>UOW: begin()
    CLI->>Repo: get(role_name)
    Repo-->>CLI: record
    CLI->>FS: write /tmp/crucible-edit/role.claude-opus-4-5-20251101.toml
    CLI->>Editor: open temp file
    Editor-->>CLI: exit
    CLI->>FS: read temp file
    CLI->>Val: validate + normalize
    alt changed and valid
        CLI->>Repo: update(record)
        CLI->>UOW: commit()
    else unchanged or invalid
        CLI->>UOW: rollback()
    end
    CLI-->>User: summary
```

### Plan/Review Run (DB + Slots)
```mermaid
sequenceDiagram
    autonumber
    actor User
    participant CLI
    participant Engine as ActivityEngine
    participant UOW as UnitOfWork
    participant Prompts as PromptRegistry
    participant Drivers as ProviderDriver
    participant Runner as CommandRunner/HttpClient

    User->>CLI: crucible plan "task" --recipe thorough-plan
    CLI->>Engine: run(activity=plan, recipe=thorough-plan, input=task)
    Engine->>UOW: begin()
    Engine->>UOW: load recipe + profile + slots
    Engine->>UOW: resolve role presets + providers

    Engine->>Prompts: render(planner initial)
    Engine->>Drivers: invoke(planner slot)
    Drivers->>Runner: execute
    Runner-->>Drivers: InvocationResult(session_id)
    Drivers-->>Engine: InvocationResult

    loop loop_count
        Engine->>Prompts: render(reviewer prompt)
        Engine->>Drivers: invoke(reviewer slot)
        Drivers->>Runner: execute
        Runner-->>Drivers: InvocationResult
        Drivers-->>Engine: InvocationResult(findings)

        Engine->>Prompts: render(planner continue)
        Engine->>Drivers: invoke(planner slot, resume)
        Drivers->>Runner: execute
        Runner-->>Drivers: InvocationResult(session_id)
        Drivers-->>Engine: InvocationResult
    end

    Engine->>UOW: write run + interactions
    Engine->>UOW: commit()
    Engine-->>CLI: RunResult
    CLI-->>User: summary + output path
```

### 4) Storage and Output
- SQLite is the system of record for providers, role presets, profiles, recipes, prompts, runs/interactions, and edit audit logs.
- A thin storage layer abstracts CRUD + migrations so the rest of the app is storage-agnostic.
- Rich console output lives in `output/console.py` so it can be swapped or disabled.
- Logging uses structured events to keep console and file logs consistent.

## CLI Shape (CLI-First)
- `crucible plan "task"` -> uses plan activity + selected recipe/profile
- `crucible review <path>` -> review activity
- `crucible run` -> run using DB-backed recipes/profiles/providers
- `crucible config validate` -> validates DB-backed config + prompts
- `crucible providers list/show/edit` -> provider registry management
- `crucible roles list/show/edit` -> role preset management (model/params/command templates)
- `crucible profiles list/show/edit` -> slot mapping management
- `crucible recipes list/show/edit` -> activity presets (profile + loops + templates)
- `crucible prompts list/show/edit` -> prompt templates per (activity/slot/stage/prompt_family)
- `crucible init` -> create DB + seed curated defaults

The CLI should be thin: parse args, load DB state, call engine.

## Configuration Strategy (SQLite-First)
- Single source of truth: SQLite DB (default `~/.config/crucible/crucible.db` with `--db` override).
- Migrations are versioned and run automatically on startup.
- CLI overrides still apply but do not persist unless explicitly saved.
- Optional one-time import command (`crucible import-yaml <file>`) to migrate existing configs.

## Edit Workflow (Temp File + Validation)
Use familiar Linux editing semantics: dump DB row to temp file, open in `$EDITOR`, validate, then commit.

```mermaid
flowchart TB
    Start[Edit request] --> Export[Export DB row to temp file]
    Export --> Edit[Open in $EDITOR]
    Edit --> Close[Editor exits]
    Close --> Diff{File changed?}
    Diff -->|No| Abort[No changes, exit]
    Diff -->|Yes| Validate[Validate content]
    Validate -->|Fail| Report[Show errors]
    Validate -->|Pass| Commit[Write back to DB]
    Commit --> Done[Done]
```

Implementation notes:
- Temp path example: `/tmp/crucible-edit/provider.<name>.toml` (or `.json`).
- Validation is pydantic-driven per entity type (provider/profile/recipe/prompt).
- Commit step includes a transactional write + audit entry in `runs` or a new `audit_log` table.

## Extensibility Points
- Provider registry (Python mapping or entry points) so new providers can be added without touching the engine.
- Activity registry so new workflows can be plugged in with a single class.
- Output backends (rich console, JSON output, quiet mode) controlled by config/flags.

## Migration Plan
1) **Extract core modules**: move provider adapters + runner + console output into modules.
2) **Introduce ActivityEngine**: reimplement the plan/review loop as `activities/plan_review.py`.
3) **Add SQLite storage layer**: schema + migrations + CRUD for providers/profiles/recipes/prompts/runs.
4) **Add editor workflow**: temp-file edit + validate + transactional commit to DB.
5) **Wire CLI**: `crucible run` uses DB-backed config; keep old script as a thin wrapper that reads DB.
6) **Expand CLI**: add `plan` and `review` commands that call the same engine with different activities.
7) **Add import tool**: one-time YAML import to bootstrap DB from existing configs.

## Risks / Open Questions
- DB location + portability (per-user default vs project-local DB) and how multi-repo workflows should behave.
- Migration path for existing YAML without breaking current runs.
- Standardized prompt format across providers (XML vs plain text) and how strongly to enforce it.

## Follow-up Questions (Dependencies)
These are the questions we should answer once (and then “lock” as decisions) so implementation doesn’t stall. Each item is a dependency for the corresponding subsystem.

**OpenAI-compatible provider**
- Which OpenAI-compatible flavor(s) must we support first: `chat/completions`, `responses`, or “auto with fallback”?
- For Ollama specifically: do you want discovery via HTTP (`/v1/models` or Ollama-native endpoints), or should we treat your existing model list as the source of truth and seed roles from it?
- Do we require streaming support in v1? If yes, which format (SSE vs chunked JSON), and do we need a unified streaming interface across CLI + HTTP drivers?
- For HTTPS endpoints: do we need custom CA bundles and/or mutual TLS (client certs), or is system trust store + bearer auth enough for v1?

**Capability model**
- Where do “capabilities” live: provider-level declared only, role-level declared only, or both with negotiation (recommended)?
- What is the default policy when a role requests a feature the endpoint/model doesn’t support: `error`, `warn+drop`, or `adapt` (prompt fallback)?
- Which features are *hard requirements* for any activity in v1 (e.g., tool calls, strict JSON schema), vs nice-to-have?

**Structured output**
- Do we want a single toolkit-wide structured output contract (e.g., JSON schema always), or tiered support (schema → json_object → prompt+validate)?
- If prompt+validate is used, what is the retry policy on invalid JSON (0/1/N retries)?

**Tools + vision**
- Do we standardize a single “tool schema” across providers (OpenAI tools), or allow provider-specific tool definitions with adapters?
- For vision: do we support local image paths (load + base64), URLs only, or both? Which message format should we normalize to for OpenAI-compatible endpoints?
- When a role requires vision/tools but the endpoint/model can’t do it, is the default policy `error` or `adapt` (e.g., ask for a non-vision alternative)?

**Secrets**
- What is the minimum viable secret mechanism: env var refs only (e.g., `env:LLM_API_KEY`), or also file refs / keychain integration?
- Should the DB ever contain secrets in plaintext (I recommend “no”)?

**DB + editing UX**
- Should edits always be recorded into `audit_log` (recommended), and should we also capture “who/when” (username, hostname)?
- Should `crucible edit` support “validate only” mode (open editor, then run validation but don’t commit)?

## Expected Outcomes
- A clean separation between CLI, orchestration, providers, and prompts.
- A stable base for new activities without duplicating loop logic.
- Backward compatibility with existing YAML and near-term migration without disruption.

## Appendix A: Curated Providers Profiles Recipes (Source of Truth)
Based on community research (January 2026).

---

### PROVIDERS (Layer 1)

Research-backed CLI configurations for each model variant.

```yaml
# ~/.config/crucible/providers.yaml

# ============================================================================
# CLAUDE PROVIDERS
# Best for: Planning, complex reasoning, verification, structured workflows
# Context: 200K tokens, supports --resume for session continuity
# ============================================================================

claude-opus-4-5-20251101:
  family: claude
  description: "Claude Opus 4.5 - Best reasoning, planning, verification"
  command: >-
    claude --print --output-format json --dangerously-skip-permissions
    --model claude-opus-4-5-20251101
  resume: >-
    claude --resume {session_id} --print --output-format json
    --dangerously-skip-permissions --model claude-opus-4-5-20251101
  timeout: 1800
  supports_resume: true
  best_for:
    - planning
    - verification
    - complex reasoning
    - architectural decisions
  notes: |
    Use for planning phases and verification. 80.9% SWE-Bench.
    TDD-first approach: 87% first-attempt success rate.

claude-opus-4-5-20251101-ultrathink:
  family: claude
  description: "Claude Opus 4.5 with extended thinking prompts"
  command: >-
    claude --print --output-format json --dangerously-skip-permissions
    --model claude-opus-4-5-20251101
  resume: >-
    claude --resume {session_id} --print --output-format json
    --dangerously-skip-permissions --model claude-opus-4-5-20251101
  timeout: 3600
  supports_resume: true
  best_for:
    - deep architectural planning
    - complex multi-phase specs
    - thorough analysis
  notes: |
    Same model as opus, but prompts encourage extended thinking.
    Use for 1000+ line specs where upfront planning is critical.
    "Ask Claude to research and plan first significantly improves performance"

claude-sonnet-4-5-20250929:
  family: claude
  description: "Claude Sonnet 4.5 - Fast, cost-effective implementation"
  command: >-
    claude --print --output-format json --dangerously-skip-permissions
    --model claude-sonnet-4-5-20250929
  resume: >-
    claude --resume {session_id} --print --output-format json
    --dangerously-skip-permissions --model claude-sonnet-4-5-20250929
  timeout: 1800
  supports_resume: true
  best_for:
    - straightforward implementation phases
    - cost-effective coding
    - Phase 2+ of staged implementations
  notes: |
    28% cost savings vs Opus with same quality for straightforward work.
    Use for implementation phases after Opus does planning.

claude-sonnet-4-5-20250929-review:
  family: claude
  description: "Claude Sonnet 4.5 configured for code review"
  command: >-
    claude --print --output-format json --permission-mode plan
    --dangerously-skip-permissions --model claude-sonnet-4-5-20250929
  timeout: 1200
  supports_resume: false
  best_for:
    - code review
    - plan critique
    - quick verification
  notes: |
    Read-only mode for review. Fresh context each time.
    Good balance of quality and cost for review loops.

claude-haiku:
  family: claude
  description: "Claude Haiku 4.5 - Fastest, cheapest"
  command: >-
    claude --print --output-format json --dangerously-skip-permissions
    --model claude-haiku-4-5-20251001
  resume: >-
    claude --resume {session_id} --print --output-format json
    --dangerously-skip-permissions --model claude-haiku-4-5-20251001
  timeout: 600
  supports_resume: true
  best_for:
    - simple tasks
    - quick iterations
    - budget-constrained work
  notes: |
    Use for simple, well-defined tasks only.
    Not recommended for complex specs.

# ============================================================================
# GPT-5 / CODEX PROVIDERS  
# Best for: Algorithm implementation, execution, autonomous iteration
# Context: 400K tokens, stateless (no resume)
# Key insight: "Plan with GPT-5, implement with Codex, verify with GPT-5"
# ============================================================================

gpt-5-2:
  family: gpt
  description: "GPT-5.2 - Strategic planning & requirement refinement"
  command: >-
    codex exec --json --sandbox danger-full-access
    --config 'reasoning_effort=medium' --model gpt-5.2-codex -
  timeout: 1800
  supports_resume: false
  env:
    RUST_LOG: "warn,codex_core::codex=off"
  best_for:
    - requirement refinement
    - strategic planning
    - pre-implementation analysis
  notes: |
    Use for refining requirements BEFORE feeding to planner.
    "Use it to plan, and then make Codex implement the plan."
    93.7% fewer tokens than xHigh on simple tasks.

gpt-5-2-high:
  family: gpt
  description: "GPT-5.2 High - Verification & quality assurance"
  command: >-
    codex exec --json --sandbox danger-full-access
    --config 'reasoning_effort=high' --model gpt-5.2-codex -
  timeout: 1800
  supports_resume: false
  env:
    RUST_LOG: "warn,codex_core::codex=off"
  best_for:
    - verification
    - quality assurance
    - catching edge cases
    - review (levelheaded, thorough)
  notes: |
    "Thinks well, levelheaded, quicker than xHigh."
    Ideal for verification phase after implementation.
    Better than Codex for reviewing - catches 35% more issues.

gpt-5-2-codex-xHigh:
  family: codex
  description: "gpt-5-2-codex-xHigh - Complex implementation, autonomous iteration"
  command: >-
    codex exec --json --sandbox danger-full-access
    --config 'reasoning_effort=xhigh' --model gpt-5.2-codex -
  timeout: 3600
  supports_resume: false
  env:
    RUST_LOG: "warn,codex_core::codex=off"
  best_for:
    - complex implementations
    - large refactors
    - autonomous multi-hour work
  notes: |
    "Set to xHigh, walk away for 20 minutes, come back to fully refactored code."
    Ran autonomously for 7+ hours successfully on large refactors.
    Dynamically adjusts thinking time based on task complexity.
    Let it run uninterrupted - it self-iterates on failures.

gpt-5-2-codex-High:
  family: codex
  description: "gpt-5-2-codex-High - Balanced implementation"
  command: >-
    codex exec --json --sandbox danger-full-access
    --config 'reasoning_effort=high' --model gpt-5.2-codex -
  timeout: 1800
  supports_resume: false
  env:
    RUST_LOG: "warn,codex_core::codex=off"
  best_for:
    - standard implementation
    - moderate complexity tasks
    - faster iteration than xHigh
  notes: |
    Good balance of thoroughness and speed.
    Use when xHigh feels like overkill.

codex-medium:
  family: codex
  description: "Codex Medium - Quick implementation"
  command: >-
    codex exec --json --sandbox danger-full-access
    --config 'reasoning_effort=medium' --model gpt-5.2-codex -
  timeout: 1200
  supports_resume: false
  env:
    RUST_LOG: "warn,codex_core::codex=off"
  best_for:
    - simple implementations
    - well-defined tasks
    - quick iterations
  notes: |
    NOT recommended for complex work - use High or xHigh.
    Fine for small, well-scoped changes.

codex-review:
  family: codex
  description: "Codex review mode - Code analysis"
  command: >-
    codex review --config 'sandbox_permissions=danger-full-access'
    --config 'reasoning_effort=low' --model gpt-5.2-codex -
  timeout: 1200
  supports_resume: false
  env:
    RUST_LOG: "warn,codex_core::codex=off"
  findings_marker: "Full review comments:"
  best_for:
    - quick code scanning
    - finding obvious issues
  notes: |
    WARNING: "Codex for verification has high error rate."
    Use gpt-5-2-high for serious verification instead.
    This is for quick scans only.

codex-max:
  family: codex
  description: "Codex Max - Long-horizon agentic tasks"
  command: >-
    codex exec --json --sandbox danger-full-access
    --config 'reasoning_effort=xhigh' --model gpt-5.1-codex-max -
  timeout: 7200
  supports_resume: false
  env:
    RUST_LOG: "warn,codex_core::codex=off"
  best_for:
    - very long implementations
    - multi-hour autonomous work
    - maximum context tasks
  notes: |
    Optimized for long-horizon agentic tasks.
    Use when gpt-5-2-codex-xHigh times out or needs more context.

# ============================================================================
# GEMINI PROVIDERS
# Best for: Massive context (1M tokens), visual/UI code, Figma-to-code
# Context: 1M input / 64K output, supports --resume
# Key insight: NOT for algorithms, IS for visual work and huge codebases
# ============================================================================

gemini-pro:
  family: gemini
  description: "Gemini 3 Pro - Massive context, visual excellence"
  command: >-
    gemini --output-format json --approval-mode yolo
    --model gemini-3-pro-preview
  resume: >-
    gemini --output-format json --approval-mode yolo
    --resume {session_id} --model gemini-3-pro-preview
  timeout: 1800
  supports_resume: true
  best_for:
    - massive codebases (500K+ lines)
    - visual/UI code generation
    - Figma-to-code
    - full-system refactors
    - multimodal (PDFs, images, diagrams)
  notes: |
    1M token context - load entire codebase in one session.
    "Gemini 3 Pro emerged as surprise leader for frontend work."
    NOT for algorithms (76.2% SWE-Bench vs 80.9% Claude).
    30-60 second latency on large contexts.

gemini-flash:
  family: gemini
  description: "Gemini 3 Flash - Fast, cost-effective"
  command: >-
    gemini --output-format json --approval-mode yolo
    --model gemini-3-flash-preview
  resume: >-
    gemini --output-format json --approval-mode yolo
    --resume {session_id} --model gemini-3-flash-preview
  timeout: 1200
  supports_resume: true
  best_for:
    - quick iterations
    - budget-conscious work
    - simple visual tasks
    - rapid prototyping
  notes: |
    Faster than Pro, lower cost, still good for visual work.
    Use when Pro's latency is too slow for iteration.

gemini-ui:
  family: gemini
  description: "Gemini 3 Pro optimized for UI/visual code"
  command: >-
    gemini --output-format json --approval-mode yolo
    --model gemini-3-pro-preview
  resume: >-
    gemini --output-format json --approval-mode yolo
    --resume {session_id} --model gemini-3-pro-preview
  timeout: 2400
  supports_resume: true
  best_for:
    - frontend components
    - design system implementation
    - CSS/styling work
    - Figma mockups -> code
  notes: |
    Same as gemini-pro but prompt-tuned for visual work.
    "Gemini 3 Pro genuinely excels at UI/visual code."
    For 60%+ UI specs, this is the right choice.

# ============================================================================
# LOCAL / UTILITY PROVIDERS
# ============================================================================

local-runner:
  family: local
  description: "Local test runner (not AI)"
  command: "pytest"
  timeout: 300
  supports_resume: false
  best_for:
    - test execution
    - lint/format
    - local validation
  notes: |
    Placeholder for local commands in workflows.
    Customize command per project.
```

---

### PROFILES (Layer 2)

Role -> Provider mappings based on research-proven combinations.

```yaml
# ~/.config/crucible/profiles.yaml

# ============================================================================
# RESEARCH-PROVEN PROFILES
# Based on community consensus from January 2026 research
# ============================================================================

# ----------------------------------------------------------------------------
# THOROUGH: Best quality, proven workflow
# "Plan -> Implement -> Verify" multi-model strategy (overwhelming consensus)
# ----------------------------------------------------------------------------
thorough:
  description: |
    Highest quality. GPT-5.2 refines requirements, Opus plans with ultrathink,
    GPT-5.2-High reviews (levelheaded), gpt-5-2-codex-xHigh implements.
    "Slow, but worth it."
  refiner: gpt-5-2              # Clarify requirements first
  planner: claude-opus-4-5-20251101-ultrathink  # Deep planning with extended thinking
  reviewer: gpt-5-2-high        # "Levelheaded, thorough, quicker than xHigh"
  coder: gpt-5-2-codex-xHigh            # Let it run autonomously
  fixer: gpt-5-2-codex-High             # Fix issues found in review
  analyzer: gpt-5-2-high        # Deep analysis
  reporter: claude-sonnet-4-5-20250929       # Format findings nicely
  writer: claude-opus-4-5-20251101           # Test writing
  runner: local-runner

# ----------------------------------------------------------------------------
# THOROUGH-CLAUDE: All Claude for teams preferring single vendor
# ----------------------------------------------------------------------------
thorough-claude:
  description: |
    All Claude workflow. Opus for planning/verification, Sonnet for implementation.
    28% cost savings vs all-Opus with same quality.
  refiner: claude-opus-4-5-20251101
  planner: claude-opus-4-5-20251101-ultrathink
  reviewer: claude-sonnet-4-5-20250929-review
  coder: claude-sonnet-4-5-20250929
  fixer: claude-sonnet-4-5-20250929
  analyzer: claude-opus-4-5-20251101
  reporter: claude-sonnet-4-5-20250929
  writer: claude-opus-4-5-20251101
  runner: local-runner

# ----------------------------------------------------------------------------
# BALANCED: Good quality, reasonable cost/speed
# ----------------------------------------------------------------------------
balanced:
  description: |
    Balanced quality and cost. Opus plans, Sonnet reviews, Codex implements.
  refiner: null                 # Skip refinement for simpler tasks
  planner: claude-opus-4-5-20251101
  reviewer: claude-sonnet-4-5-20250929-review
  coder: gpt-5-2-codex-High
  fixer: gpt-5-2-codex-High
  analyzer: claude-sonnet-4-5-20250929-review
  reporter: claude-sonnet-4-5-20250929
  writer: claude-sonnet-4-5-20250929
  runner: local-runner

# ----------------------------------------------------------------------------
# FAST: Quick iterations, still good quality
# ----------------------------------------------------------------------------
fast:
  description: |
    Fast iteration cycle. Gemini Flash everywhere.
    Good for rapid prototyping and simple changes.
  refiner: null
  planner: gemini-flash
  reviewer: gemini-flash
  coder: gemini-flash
  fixer: gemini-flash
  analyzer: gemini-flash
  reporter: gemini-flash
  writer: gemini-flash
  runner: local-runner

# ----------------------------------------------------------------------------
# BUDGET: Minimum cost, acceptable quality
# ----------------------------------------------------------------------------
budget:
  description: |
    Lowest cost. Gemini Flash + Claude Haiku.
    Use for simple, well-defined tasks only.
  refiner: null
  planner: gemini-flash
  reviewer: gemini-flash
  coder: gemini-flash
  fixer: gemini-flash
  analyzer: gemini-flash
  reporter: claude-haiku
  writer: gemini-flash
  runner: local-runner

# ----------------------------------------------------------------------------
# VISUAL: Frontend/UI heavy specs
# "Gemini 3 Pro emerged as surprise leader for frontend work"
# ----------------------------------------------------------------------------
visual:
  description: |
    Optimized for visual/UI work. Gemini Pro for frontend,
    GPT for verification (catches 35% more issues).
  refiner: null
  planner: claude-opus-4-5-20251101          # Still best for planning
  reviewer: gpt-5-2-high        # Cross-model verification
  coder: gemini-ui              # Gemini excels at visual code
  fixer: gemini-pro
  analyzer: gpt-5-2-high
  reporter: claude-sonnet-4-5-20250929
  writer: claude-sonnet-4-5-20250929
  runner: local-runner

# ----------------------------------------------------------------------------
# MASSIVE: 500K+ line codebases
# "Gemini 3 Pro cuts implementation time 40% vs phase-splitting"
# ----------------------------------------------------------------------------
massive:
  description: |
    For huge monolithic codebases. Gemini Pro loads entire codebase
    in one 1M token session. Single-session implementation.
  refiner: gpt-5-2
  planner: gemini-pro           # 1M context sees everything
  reviewer: gpt-5-2-high        # Different model catches different bugs
  coder: gemini-pro             # Same session, full context
  fixer: gemini-pro
  analyzer: gpt-5-2-high
  reporter: claude-sonnet-4-5-20250929
  writer: gemini-pro
  runner: local-runner

# ----------------------------------------------------------------------------
# ALGORITHM: Complex algorithmic work
# "GPT-5.2 Codex wins decisively on algorithmic problems"
# ----------------------------------------------------------------------------
algorithm:
  description: |
    For algorithm-heavy specs. Codex xHigh for implementation,
    Claude Opus for planning (better reasoning). Skip Gemini.
  refiner: gpt-5-2
  planner: claude-opus-4-5-20251101-ultrathink
  reviewer: gpt-5-2-high
  coder: gpt-5-2-codex-xHigh            # Best for algorithms
  fixer: gpt-5-2-codex-xHigh
  analyzer: claude-opus-4-5-20251101         # Best reasoning for complex logic
  reporter: claude-opus-4-5-20251101
  writer: claude-opus-4-5-20251101
  runner: local-runner

# ----------------------------------------------------------------------------
# AUTONOMOUS: Set and forget for hours
# "Codex ran autonomously for 7+ hours successfully"
# ----------------------------------------------------------------------------
autonomous:
  description: |
    Maximum autonomy. Codex-max for long-horizon work.
    Let it run uninterrupted, don't babysit.
  refiner: gpt-5-2
  planner: claude-opus-4-5-20251101-ultrathink
  reviewer: gpt-5-2-high
  coder: codex-max              # Optimized for long-horizon
  fixer: codex-max
  analyzer: gpt-5-2-high
  reporter: claude-sonnet-4-5-20250929
  writer: claude-opus-4-5-20251101
  runner: local-runner

# ----------------------------------------------------------------------------
# CODEX-SONNET: Popular community combo
# Codex implements, Sonnet reviews (cost-effective)
# ----------------------------------------------------------------------------
codex-sonnet:
  description: |
    Popular combo: Codex implements, Sonnet reviews.
    Good balance of Codex execution speed and Claude critique quality.
  refiner: null
  planner: claude-opus-4-5-20251101
  reviewer: claude-sonnet-4-5-20250929-review
  coder: gpt-5-2-codex-High
  fixer: gpt-5-2-codex-High
  analyzer: claude-sonnet-4-5-20250929-review
  reporter: claude-sonnet-4-5-20250929
  writer: claude-sonnet-4-5-20250929
  runner: local-runner

# ----------------------------------------------------------------------------
# OPUS-CODEX: Opus plans, Codex executes
# The "research recommended" pairing
# ----------------------------------------------------------------------------
opus-codex:
  description: |
    Research-proven: Opus planning + Codex execution.
    "Different tools, different workflows, both work at scale."
  refiner: gpt-5-2
  planner: claude-opus-4-5-20251101-ultrathink
  reviewer: gpt-5-2-high
  coder: gpt-5-2-codex-xHigh
  fixer: gpt-5-2-codex-High
  analyzer: claude-opus-4-5-20251101
  reporter: claude-sonnet-4-5-20250929
  writer: claude-opus-4-5-20251101
  runner: local-runner
```

---

### RECIPES (Layer 3)

Pre-built activity configurations.

```yaml
# ~/.config/crucible/recipes.yaml

# ============================================================================
# PLANNING RECIPES
# ============================================================================

thorough-plan:
  description: "Highest quality planning. Refine -> Plan -> Review loop."
  activity: plan
  profile: thorough
  loops: 3
  output: "docs/plans/{slug}.md"

fast-plan:
  description: "Quick planning iteration."
  activity: plan
  profile: fast
  loops: 2
  output: "docs/plans/{slug}.md"

opus-plan:
  description: "All-Claude planning."
  activity: plan
  profile: thorough-claude
  loops: 3
  output: "docs/plans/{slug}.md"

# ============================================================================
# IMPLEMENTATION RECIPES
# ============================================================================

thorough-implement:
  description: "Careful implementation with thorough review."
  activity: implement
  profile: thorough
  loops: 5

fast-implement:
  description: "Quick implementation."
  activity: implement
  profile: fast
  loops: 3

autonomous-implement:
  description: "Set and forget. Let Codex run for hours."
  activity: implement
  profile: autonomous
  loops: 3

visual-implement:
  description: "Frontend/UI heavy implementation."
  activity: implement
  profile: visual
  loops: 4

algorithm-implement:
  description: "Algorithm-heavy implementation."
  activity: implement
  profile: algorithm
  loops: 5

massive-implement:
  description: "500K+ codebase implementation."
  activity: implement
  profile: massive
  loops: 3

# ============================================================================
# REVIEW RECIPES
# ============================================================================

quick-review:
  description: "Fast code review."
  activity: review
  profile: fast
  loops: 1

thorough-review:
  description: "Deep code analysis."
  activity: review
  profile: thorough
  loops: 1

# ============================================================================
# TEST RECIPES
# ============================================================================

thorough-test:
  description: "Comprehensive test writing."
  activity: test
  profile: thorough
  loops: 3

fast-test:
  description: "Quick test generation."
  activity: test
  profile: fast
  loops: 2
```

---

### QUICK REFERENCE

#### When to use what:

| Scenario | Profile | Why |
|----------|---------|-----|
| Complex 1000+ line spec | `thorough` | Research-proven multi-model strategy |
| Quick prototype | `fast` | Gemini Flash, fast iteration |
| Budget constrained | `budget` | Lowest cost, acceptable quality |
| Frontend/UI heavy | `visual` | Gemini excels at visual code |
| 500K+ line codebase | `massive` | Gemini 1M context in one session |
| Algorithm heavy | `algorithm` | Codex wins on algorithms |
| Set and forget | `autonomous` | Codex-max, hours of autonomous work |
| Single vendor (Claude) | `thorough-claude` | All Claude, no vendor mixing |

#### Model strengths:

| Model | Best For | Avoid For |
|-------|----------|-----------|
| Claude Opus | Planning, reasoning, verification | - |
| Claude Sonnet | Cost-effective implementation | Complex planning |
| Codex xHigh | Algorithm implementation, autonomous | Planning, verification |
| GPT-5.2 High | Verification, refinement | Implementation |
| Gemini Pro | Massive context, visual/UI | Algorithms |
| Gemini Flash | Quick iteration, budget | Complex reasoning |
