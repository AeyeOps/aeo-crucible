## Title
AeoCrucible PlanReview Loop Toolkit Refactor CLIFirst SQLiteFirst

## Summary
Refactor the existing single-file plan/review loop into an evolvable, CLI-first toolkit backed by a SQLite system-of-record, preserving existing loop behavior while enabling new activities (plan, implement, review, test) and new providers/outputs without rewriting orchestration or the CLI.

## Background / Problem
- `legacy/plan-review-loop.py` is a monolith that mixes schema, normalization, providers, orchestration, output, and CLI concerns, making extension risky and slow. (`docs/plans/plan-review-loop-toolkit-proposal.md` L12-L17)
- The legacy loop’s configuration and prompts are embedded in the loop and fixed to a single activity; the repo keeps the legacy YAML artifact at `legacy/plan-review-loop.yaml`. (`docs/plans/plan-review-loop-toolkit-proposal.md` L16-L17)
- The proposal introduces a SQLite-first config model and richer entities, but execution-ready requirements, success metrics, and locked v1 decisions are missing.

## Goals
- Preserve the existing plan/review/refine loop behavior with a testable parity contract.
- Deliver a CLI-first “commands are the product” toolkit with sensible defaults.
- Make workflows evolvable: add activities/providers/output backends without rewriting the engine.
- Make configuration durable and inspectable: SQLite is the system of record; files are import/export artifacts.
- Improve testability by isolating IO/subprocess/HTTP behind mockable interfaces.

## Non-goals / Out of scope
- Building a GUI or web UI (CLI is the primary interface).
- Supporting non-SQLite config backends in v1.
- Storing plaintext secrets in the DB.
- Full tooling/vision parity across all provider types in v1 (tools/vision are required for OpenAIHTTP, but may be unsupported for some CLI-backed providers).

## Assumptions & Constraints
- Default DB location is per-user: `~/.config/aeo-crucible/aeo-crucible.db`, with an explicit `--db` override for project-local or CI usage.
- SQLite remains the system of record; YAML and files are import/export artifacts only.
- Provider secrets are stored via references (v1: `env:VAR_NAME`), never as plaintext in SQLite; `.env` is supported as an environment-loading convenience.
- CLI is expected to run on developer machines and CI runners with standard filesystem + `$EDITOR` semantics.
- Primary CLI binary name is `aeo-crucible`.
- Default working directory is the current process directory; commands may accept `--cwd` to override where relative paths resolve and where files are written.

## Users / Personas
- **PowerUserDeveloper**: runs plan/review loops daily and wants predictable defaults plus quick overrides.
- **ToolMaintainer**: curates roles/profiles/recipes, adds providers, and needs safe editing + validation.
- **CIPipelineUser**: validates configuration and runs recipes in automation, requiring machine-readable output and stable exit codes.

## Use cases & User flows (textual)
1) **Bootstrap and run planning**
   - User runs `aeo-crucible init` (or provides `--db`) to create an empty DB (no seeded defaults).
   - User imports initial configuration into the DB (e.g., `aeo-crucible import-yaml ./legacy/plan-review-loop.yaml` or via registry `edit` commands).
   - User runs `aeo-crucible plan "TaskText" --recipe <recipe>` to produce a plan artifact and a run record.
   - User iterates with `--touch-up "MoreConstraints"` or reruns with a different recipe.

2) **Review an existing plan**
   - User runs `aeo-crucible review path/to/plan.md --recipe <recipe>` to produce critique output and store interactions.

3) **Edit configuration safely**
   - User runs `aeo-crucible roles edit gpt-5-2-high` (or `aeo-crucible providers edit llm-gateway`).
   - Tool opens a temp file in `$EDITOR`, validates on save, commits transactionally, and records an audit entry.

4) **Validate configuration in CI**
   - CI runs `aeo-crucible config validate --db ./aeo-crucible.db --json` and fails the pipeline on validation errors.

5) **Migrate from YAML**
   - User runs `aeo-crucible import-yaml path/to/plan-review-loop.yaml` (repo legacy example: `legacy/plan-review-loop.yaml`).
   - Tool imports to SQLite with warnings for unsupported fields and produces a usable DB state.

## Success Metrics
| Metric | Baseline | Target | Measurement method |
|---|---:|---:|---|
| TimeToFirstRunFromCleanInstall | TBD | Under5Minutes | Timed walkthrough in docs + CI smoke |
| ParityTestPassRatePlanReviewLoop | 0Percent | 100Percent | Automated parity suite with deterministic stub providers |
| ConfigValidationCoverage | TBD | 100PercentEntitiesValidated | `aeo-crucible config validate` test matrix |
| EditRollbackCorrectness | TBD | 0CorruptCommits | Tests covering invalid edits and rollback semantics |
| SecretsExposureIncidents | 0Known | 0 | Static checks + log redaction tests |
| AddNewActivityEffort | TBD | Under1Day | Maintainer timebox using documented extension points |

## Requirements

| REQ-ID | Priority (Must/Should/Could/Won’t) | Requirement | Rationale | Acceptance Criteria | Dependencies/Notes |
|---|---|---|---|---|---|
| REQ-001 | Must | Provide a CLI-first experience where core workflows are accessible via CLI commands with sensible defaults. | CLI is the product; reduces friction and ensures repeatability. | All core workflows (init, run, plan, review, validate, edit registries, import) are available via CLI with `--help`; default behaviors are deterministic and documented; commands return non-zero on user-actionable errors. | Align command surface with `docs/plans/plan-review-loop-toolkit-proposal.md` L1007-L1019. |
| REQ-002 | Must | `aeo-crucible init` creates an empty SQLite DB (schema + migrations only) and does not seed defaults in code. | Keeps configuration neatly packed in DB without embedding curated presets in code. | Running `aeo-crucible init` creates the DB at the default location (or `--db`), applies migrations, and exits successfully with a clear message that configuration must be imported or created via registry commands; running it again is idempotent. | Initial configuration is expected to come from `import-yaml` and/or export/import loops. |
| REQ-003 | Must | SQLite is the system of record with default path `~/.config/aeo-crucible/aeo-crucible.db` and a `--db` override for all commands. | Standardizes state and supports CI/project-local usage. | With no `--db`, all commands read/write the default DB; with `--db path`, all commands use that DB file; the selected DB path is shown in `--help` and/or debug output. | Proposal `Configuration Strategy` L1021-L1025 (name/path adjusted for `aeo-crucible`). |
| REQ-004 | Must | Migrations are versioned and run automatically on startup. | Enables safe evolution of the schema without manual steps. | If the DB schema is behind, the CLI applies migrations before executing commands; migration failures are reported clearly and return non-zero without partial state. | Use transactional migration runner. |
| REQ-005 | Must | Persist the core entities in SQLite: providers, role_presets, profiles, profile_slots, recipes, prompts, runs, interactions, audit_log. | Supports durable config, reproducibility, and traceability. | Schema enforces unique names, slot uniqueness per profile, foreign keys, and prompt precedence uniqueness; run and interaction records are created for executions. | Proposal `SQLite Data Model (v1)` L552-L680. |
| REQ-006 | Must | Implement Provider vs RolePreset separation: provider holds connectivity/auth; role preset holds model/use-case config and requirements. | Enables sharing connectivity across roles and reduces duplication. | A provider can be referenced by multiple role presets; secrets are stored only as references at provider-level; role presets cannot require embedding plaintext secrets. | Proposal `Provider vs Role` L105-L114; `OpenAI provider responsibilities` L349-L363. |
| REQ-007 | Must | Implement Profiles (slot-to-role mapping) and Recipes (activity + profile + loops + output template). | Enables reusable workflow presets and multi-slot orchestration. | A recipe selects an activity and profile; the engine resolves all slots to role presets and runs the activity with the configured loop count and output template. | Proposal `Slots` L178-L187; `RECIPES` entity L597-L606. |
| REQ-008 | Must | Provide an ActivityEngine that runs Activities composed of ordered Steps with loop policy and a mutable RunContext. | Centralizes orchestration and enables new activities without rewriting core logic. | Engine executes steps in defined order; loop policy is respected; RunContext is passed/mutated across steps; engine returns a structured result including run id/status/output path. | Proposal `Activity Engine` L334-L337. |
| REQ-009 | Must | Port the current plan/review/refine loop as an Activity with behavior parity to `legacy/plan-review-loop.py`. | Preserves existing user value and reduces migration risk. | A parity contract is defined and automated: for deterministic provider stubs and fixtures, new Activity output and loop semantics match the baseline script (including loop count override and touch-up semantics). | Blocking until parity contract is defined. |
| REQ-010 | Must | Provide CLI commands `aeo-crucible run`, `aeo-crucible plan`, and `aeo-crucible review` that execute DB-backed activities/recipes. | Matches proposed CLI-first UX and reduces bespoke usage patterns. | `aeo-crucible plan "text"` executes the plan activity with a selected recipe; `aeo-crucible review <path>` executes review activity; `aeo-crucible run` executes arbitrary activity/recipe combinations; each writes a run record and prints a summary + output path. | Proposal `CLI Shape` L1007-L1010 (name adjusted for `aeo-crucible`). |
| REQ-011 | Must | Provide registry management commands for providers/roles/profiles/recipes/prompts with list/show/edit. | Enables curation and customization without editing SQLite directly. | For each entity type, `list` and `show` display records; `edit` launches the edit workflow and persists validated updates; invalid edits do not modify DB. | Proposal `CLI Shape` L1012-L1016; `Edit Workflow` L1027-L1046. |
| REQ-012 | Must | Implement temp-file `$EDITOR` editing with diff detection, validation, and transactional commit/rollback. | Familiar UX; reduces corruption risk. | Edit writes a temp file, opens `$EDITOR`, detects whether content changed, validates on change, commits only on valid change; on validation failure it reports errors and leaves DB unchanged; on successful commit it writes an `audit_log` entry capturing actor+host+cwd+command metadata and before/after JSON (with redactions applied). | Proposal `Edit Workflow` L1027-L1046. |
| REQ-013 | Must | Validate and normalize entity configs via pydantic per entity type; store config payloads as JSON text in SQLite. | Ensures consistent schema enforcement while keeping SQLite flexible. | All persisted entity writes pass pydantic validation; validation errors include field paths; `config_json` remains canonical JSON text (no reliance on SQLite JSON features for correctness). | Proposal `Schema notes` L678-L680 and `Edit Workflow` L1045. |
| REQ-014 | Must | Implement provider drivers for CLI-backed execution (`claude_code_cli`, `codex_cli`, `gemini_cli`) and a `local_runner`, mediated by a CommandRunner. | Matches current usage and enables isolated testing. | Given configured command templates, drivers execute with timeouts and env overrides; stdout/stderr are captured; non-zero exits are surfaced with actionable messages; resume is used only when supported by the role/provider. | Proposal `Provider Adapters` L339-L344 and curated providers in Appendix A. |
| REQ-015 | Must | Persist run lifecycle and interaction records for every activity execution. | Enables traceability, debugging, and reproducibility. | Each run creates a `runs` record with status transitions; each step invocation creates an `interactions` record capturing slot, role, provider, prompt, response, session id (if any), duration, and success flag. | Proposal `RUNS`/`INTERACTIONS` L607-L651; lifecycle L662-L671. |
| REQ-016 | Must | Provide consistent console output and structured logging; record and display an output path for run artifacts. | Improves UX and diagnosability. | CLI prints a stable summary including run id/status and output path; logs include structured fields (run_id, activity, recipe, slot, provider, role, duration, status); secrets are redacted. | Proposal `Storage and Output` L1001-L1005. |
| REQ-017 | Must | Provide one-time YAML import to bootstrap SQLite from existing configs, with clear warnings (YAML is not system of record). | Enables migration without breaking current users. | `aeo-crucible import-yaml <file>` creates/updates DB records according to a documented, field-by-field mapping; unsupported fields produce warnings; import does not require modifying YAML files; changes are auditable (audit metadata includes source file path and content hash); tool returns non-zero on fatal mapping/validation errors. | Proposal Scope L9; Config Strategy L1025; Migration Plan L1060. |
| REQ-018 | Must | Provide a migration path that does not block ongoing use of the current script during transition. | Minimizes disruption and supports phased rollout. | Existing `legacy/plan-review-loop.py` continues to work (either unchanged, or via a documented wrapper path); new CLI can be adopted incrementally; migration steps are documented. | Proposal Scope L10; Migration Plan L1058-L1060. |
| REQ-019 | Should | Provide `aeo-crucible config validate` to validate DB-backed config and prompts without modifying DB. | Enables CI gating and safer edits. | `aeo-crucible config validate` exits 0 when config is valid; exits non-zero and lists actionable validation errors when invalid; does not write to DB. | Proposal `CLI Shape` L1011 (name adjusted for `aeo-crucible`). |
| REQ-020 | Must | Implement an OpenAI-compatible HTTP provider driver supporting both ChatCompletions and Responses APIs, with streaming enabled by default and adapt fallback across flavors and streaming formats. | Expands provider support beyond CLI tools while keeping a consistent model across heterogeneous endpoints. | Driver supports both `POST /v1/chat/completions` and `POST /v1/responses`; in `api_flavor=auto`, it tries chat completions first and falls back to responses only on configured “not supported” signals; streaming is enabled by default with a user override to disable; streaming supports SSE (`text/event-stream`) and NDJSON/JSON-lines chunked responses and always persists the final aggregated text; if streaming is requested but unsupported, it adapts by downgrading to non-streaming and logs the downgrade; HTTP `429` triggers retries with backoff (honoring `Retry-After` when present) and other retryable failures are retried per policy; non-retryable failures return non-zero with clear errors. | Notes: “Not supported” status-code sets must be configurable with safe defaults; recommend using `tenacity` (or equivalent widely adopted library) for retry/backoff. |
| REQ-021 | Must | Support capability negotiation and parameter filtering for HTTP roles with `capability_policy=adapt` as the default. | Prevents unpredictable failures across heterogeneous endpoints while preferring graceful degradation when safe. | Default behavior is `adapt`: when a role requests a capability that is not supported, the driver applies a documented fallback (e.g., structured output falls back to prompt+validate; streaming falls back to non-streaming) and logs the downgrade; if no safe fallback exists (e.g., `requires.tools=true` but tools unsupported; `requires.vision=true` but vision unsupported), the run fails with a clear, user-actionable error; optional params are filtered per `param_policy` (default `warn_drop`). | Uses the provider-level configurable failure-mode signals defined in HTTP Failure Modes section. |
| REQ-022 | Should | Implement tiered structured output handling with defaults suitable for `adapt` capability policy. | Enables portability across endpoints with varying support while keeping outputs verifiable. | Default structured-output mode is tiered: `schema` (if supported) → `json_object` (if supported) → `prompt+validate` (local JSON parse + schema validation); in `prompt+validate`, retry invalid output up to 2 times with a clarifying repair prompt before failing with a structured error that includes the validation message and a response snippet (redacted). | Retry policy is separate from HTTP retry/backoff and must not loop indefinitely. |
| REQ-023 | Should | Support exporting prompts (and optionally config) to files for review and importing them back, without making files the system of record. | Enables review/PR workflows without abandoning SQLite-first state. | Export produces deterministic file artifacts from DB state; import updates DB state via validation and audit logging (including file hash provenance and redactions); conflicts are surfaced clearly. | Proposal Prompt Registry L533-L541. |
| REQ-024 | Should | Provide automation-friendly output modes (`--json`, `--quiet`) for key commands. | Supports CI usage and tool composition. | For `run/plan/review/config validate`, `--json` prints one JSON object to stdout including run id/status/output path and artifact directory; `--quiet` suppresses non-essential output but preserves errors and JSON when requested; in `--json` mode, stdout is reserved for JSON and human/progress/log output is sent to stderr. | Proposal Extensibility Points L1051. |
| REQ-025 | Must | Support tools and vision for OpenAI-compatible HTTP endpoints in v1. | Required for modern workflows that depend on tool calling and multimodal inputs. | Tools: driver accepts OpenAI tools schema (`tools[]`, `tool_choice`) and captures tool calls in the invocation result; Vision: driver supports user-provided image URLs and local image paths (load + base64) and sends them in the correct wire shape for the selected API flavor; if a role requires tools or vision and the endpoint/model does not support them, the driver fails (no silent downgrade) with a clear message describing the missing capability and the configured role requirement. | This is treated as a hard capability requirement (no `adapt` downgrade). |
| REQ-026 | Could | Support endpoint discovery for Ollama and optional role preset auto-generation. | Improves usability for local model setups. | A discovery command can list models and optionally create role presets per model with safe defaults; generated roles are validated and auditable. | Proposal provider responsibilities L355; Follow-up Q L1072; Example model list L498-L531. |
| REQ-027 | Could | Provide an entry-point based plugin mechanism for third-party providers and activities. | Supports growth without core changes. | External packages can register provider drivers and/or activities, which are discoverable at runtime and usable via CLI without modifying core code. | Proposal Extensibility Points L1048-L1050. |
| REQ-028 | Won’t | Do not store plaintext secrets in SQLite in v1. | Security baseline requirement. | DB schema and validation only permit secret references (e.g., `env:VAR`); runtime loads environment variables from the process environment and (optionally) a `.env` file; logs/audit redact secret references and never print secret values. | `.env` is an input convenience, not a persisted config source. |
| REQ-029 | Won’t | Do not support non-SQLite systems of record in v1. | Keeps scope contained and matches proposal. | No configuration option enables alternative backends; docs state SQLite-only support for v1; attempts to configure alternatives fail validation. | Proposal `SQLiteFirst` strategy L1021-L1023. |
| REQ-030 | Won’t | Do not use OpenAI-compatible HTTP to access openai.com models; OpenAI models are accessed via curated CodexCLI roles. | Avoids duplicative auth/config paths and matches the curated model strategy. | Documentation and imported role presets map OpenAI models to CodexCLI roles; YAML import does not rewrite openai.com usage into OpenAIHTTP; optional validation warns when a user tries to use OpenAIHTTP for openai.com. | Proposal note L157 and curated roles seeding L241-L262 (curation remains, but not seeded in code). |

## Non-functional Requirements
- **Reliability**: transactions for all writes; migrations are atomic; failures are surfaced with non-zero exits and actionable messages.
- **Performance**: CLI startup and config validation should be fast enough for interactive use; long-running work is dominated by providers, not internal overhead.
- **Security/Privacy**: no plaintext secrets in DB; redaction in logs and audit; least-privilege filesystem writes; default DB location is user-scoped.
- **Testability**: IO/subprocess/HTTP boundaries are mockable; parity suite exists for the plan/review loop.

## Data model / State
**Entities**
- Provider: name, type, config_json, secret_ref, created_at/updated_at
- RolePreset: name, provider, prompt_family, config_json, timeout_seconds, supports_resume
- Profile: name, description
- ProfileSlot: profile, slot_name, role_preset
- Recipe: name, activity, profile, loops, output_template, default_cwd nullable
- Prompt: activity, slot_name, stage, prompt_family nullable, role_preset nullable, template
- Run: recipe, activity, input_text, output_path, artifact_dir, cwd, status, loops_configured/completed, started_at/finished_at
- Interaction: run, loop_number, slot_name, role_preset, provider, prompt, response, session_id, duration_ms, success, created_at
- AuditLog: entity_type, entity_name, action, actor_user, actor_host, actor_pid, cwd, command, argv_json, before_json, after_json, diff_summary, metadata_json, created_at

**Key invariants**
- Names are unique per entity type; `(profile, slot_name)` is unique.
- Prompt uniqueness enforces precedence tiers (role override vs family vs global).
- Foreign keys are enforced; writes are transactional.

**Audit metadata (v1)**
- Audit log entries are written for config mutations (create/update/delete via edit commands, import-yaml, and file import/export loops), not for reads.
- Each audit entry captures:
  - **Actor/host context**: `actor_user`, `actor_host`, `actor_pid`, `cwd`, `command`, `argv_json`.
  - **Change record**: `entity_type`, `entity_name`, `action`, `before_json`, `after_json`, and `diff_summary`.
  - **Provenance**: `metadata_json` includes import source path + content hash (for imports) and `$EDITOR`/temp path (for edits) when available.
- Redaction rules:
  - Never resolve `secret_ref` values (store only references like `env:VAR`).
  - In `before_json/after_json/metadata_json`, redact values for keys matching a configurable denylist (e.g., `*key*`, `*token*`, `*secret*`, `*password*`, `authorization`), and avoid logging provider request headers/bodies that may contain secrets.

## API / Integration Contracts
- **Primary interface**: CLI commands and their flags (see Requirements REQ-010/011/019/024).
- **Provider CLIs**: `claude`, `codex`, `gemini` CLIs invoked via command templates and parsed outputs (REQ-014).
- **HTTP integration**: OpenAI-compatible HTTP for non-openai.com endpoints (REQ-020/021/022/025).

### CLI Output Contract (Proposed defaults)
**Binaries**
- Primary: `aeo-crucible`

**Standard flags (proposed)**
- Common: `--db <path>`, `--cwd <path>`, `--json`, `--quiet`
- Run-like: `--recipe <name>` (optional only when selection is unambiguous), `--loops <n>` (alias `--loop-override`), `--out <path>`
- OpenAIHTTP: `--stream/--no-stream` (default stream), optional `--api-flavor auto|chat_completions|responses`
- Default recipe selection (proposed, no seeded defaults):
  - If `--recipe` is omitted and exactly one recipe exists for the activity, use it.
  - If multiple recipes exist, require `--recipe` (and list available recipes).

**Outputs**
- Each `plan/review/run` execution must produce:
  - `output_path`: the primary output artifact path recorded on the run (plan markdown, review report, etc.).
  - `artifact_dir`: a run artifact directory for machine-readable traces and logs.
- Proposed `artifact_dir` default: `<dirname(db_path)>/runs/<run_id>/` (example: `~/.config/aeo-crucible/runs/123/`).
- Proposed `output_path` resolution:
  - Prefer explicit CLI `--out <path>` when provided.
  - Else, derive from `recipes.output_template` evaluated relative to `--cwd` (or the current directory when `--cwd` is not set).
  - Proposed `output_template` variables: `{run_id}`, `{activity}`, `{recipe}`, `{date}`, `{timestamp}`, `{slug}` (slugified input), `{ext}`.
  - If an activity does not naturally produce a file, default `output_path` to a conventional file in `artifact_dir` (e.g., `review.md`).

**Artifacts (minimum set)**
- `run.json`: JSON summary of the run (same fields as `--json` output).
- `interactions.jsonl`: one JSON object per interaction (ordered), including slot/role/provider/session_id/duration/success.
- `stdout.log` / `stderr.log`: captured logs when applicable (recommended).

**Stdout/stderr rules**
- Default (human) mode: human-readable summaries go to stdout.
- `--json`: stdout prints exactly one JSON object; all human/progress/log output goes to stderr.
- `--quiet`: suppress non-essential human output; still prints JSON if `--json` is set; errors always go to stderr.

**Exit codes (proposed)**
- `0`: success
- `2`: CLI usage error (invalid args)
- `3`: validation error (DB/config/pydantic); `config validate` returns 3 when invalid
- `4`: execution failure (provider invocation failed after retries/adaptation)
- `5`: internal error (unexpected exception, migration failure)

**JSON schema (run-like commands)**
- Required fields (proposed): `ok`, `db_path`, `command`, `run_id`, `status`, `activity`, `recipe`, `output_path`, `artifact_dir`.
- Optional fields (proposed): `errors[]`, `warnings[]`, `timing_ms`, `loops_configured`, `loops_completed`.

### HTTP Failure Modes and Streaming Defaults (Proposed)
**Libraries**
- Recommend `httpx` (or equivalent) for HTTP + streaming.
- Recommend `tenacity` (or equivalent widely adopted library) for retry/backoff policy with jittered exponential waits.

**Flavor selection**
- When `api_flavor=auto`: try `chat/completions` first; fall back to `responses` only on explicit “not supported” signals.
- Provider config should allow overriding the preference order.

**Streaming**
- Default: streaming enabled (`--stream` default), with CLI override `--no-stream`.
- Supported formats:
  - SSE: `Content-Type: text/event-stream`
  - NDJSON/JSON-lines chunked: `application/x-ndjson`, `application/jsonl`, or line-delimited JSON over chunked transfer
- If streaming is requested but the endpoint returns a non-streaming `200` JSON response, treat as a successful adapt downgrade and log it.

**Error classification (defaults; configurable per provider)**
- Retryable status codes (proposed default): `408, 429, 500, 502, 503, 504`
  - Honor `Retry-After` when present (especially on 429/503).
  - Retryable exceptions include connect/read timeouts and transient connection failures.
- “Flavor not supported” status codes (proposed default): `404, 405, 501`
- “Streaming not supported” status codes (proposed default): `400, 404, 405, 422, 501`
  - For 400/422, only downgrade when an error message/payload matches configurable patterns (to avoid masking genuine request validation errors).
- Pattern matching (proposed): provider can define regex patterns for “not supported” and “streaming not supported” to support endpoints that return 400 with textual error descriptions.
  - Proposed provider config keys: `retry_statuses`, `flavor_not_supported_statuses`, `stream_unsupported_statuses`, `fallback_error_patterns`, `stream_unsupported_error_patterns`.
  - Retry policy knobs (proposed): `max_retries`, `retry_backoff_min_s`, `retry_backoff_max_s`.

## Rollout / Migration / Backwards compatibility
- Phase 0: define parity contract and build deterministic test harness.
- Phase 1: ship `aeo-crucible init` (empty DB), DB schema/migrations, and registry editing + validation.
- Phase 2: ship plan/review activity parity and `aeo-crucible plan/review/run` commands.
- Phase 3: ship `aeo-crucible import-yaml` + export/import loops and document migration; keep `legacy/plan-review-loop.py` usable until parity is proven.
- Backwards compatibility is achieved via one-time import; YAML/files are not the system of record after import.

### YAML Import Mapping (legacy/plan-review-loop.yaml)
**Principles**
- YAML is an import artifact only; after import, SQLite remains the system of record (REQ-003/017).
- Import is deterministic and idempotent: re-importing the same file results in the same DB state (upsert by name).
- Import creates or updates *config entities* (providers/roles/profiles/recipes/prompts). It does not create runs.
- Non-config request fields are not imported; importer must warn and explain the equivalent CLI usage.

**Derived entities (defaults)**
- Providers created/updated (if referenced by YAML blocks):
  - `claude-cli` (type `claude_cli`)
  - `codex-cli` (type `codex_cli`)
  - `gemini-cli` (type `gemini_cli`)
- Profile created/updated:
  - `plan-review-loop` with slots `planner` and `reviewer`
- Recipe created/updated:
  - `plan-review-loop` with `activity=plan`, `profile=plan-review-loop`, `loops=loop_count`, `default_cwd=working_directory`, and `output_template=request.output_path`
- RolePreset names created/updated (one per block):
  - `planner-claude`, `planner-codex`, `planner-gemini`
  - `reviewer-claude`, `reviewer-codex`, `reviewer-gemini`

**Field-by-field mapping**
| YAML path | DB target | Import behavior | Notes / warnings |
|---|---|---|---|
| `loop_count` | `Recipe.loops` (recipe `plan-review-loop`) | Required; set integer (1-10). | Also stored on `Run.loops_configured` when executed. |
| `working_directory` | `Recipe.default_cwd` (recipe `plan-review-loop`) | Required; store as string and normalize to absolute on execute. | CLI `--cwd` overrides at runtime; store the resolved `Run.cwd`. |
| `request.description` | (not imported) | Warn; not configuration. | Equivalent: `aeo-crucible plan "..."` or `aeo-crucible run --activity plan --input-file ...`. |
| `request.output_path` | `Recipe.output_template` | Required; store as provided (may be static). | Resolved relative to `--cwd`/`Run.cwd`. |
| `claude.command_template` | `RolePreset.config_json.command_template` (role `planner-claude`) | Imported only if `planner.claude.command_template` is missing. | Top-level `claude` is treated as legacy fallback (matches `legacy/plan-review-loop.py` normalization). |
| `claude.resume_template` | `RolePreset.config_json.resume_template` (role `planner-claude`) | Imported only if `planner.claude.resume_template` is missing. | Presence implies `RolePreset.supports_resume=true`. |
| `claude.timeout_seconds` | `RolePreset.timeout_seconds` (role `planner-claude`) | Imported only if `planner.claude.timeout_seconds` is missing. | Must be within validation bounds. |
| `codex.command_template` | `RolePreset.config_json.command_template` (role `reviewer-codex`) | Imported only if `reviewer.codex.command_template` is missing. | Top-level `codex` is treated as legacy fallback. |
| `codex.timeout_seconds` | `RolePreset.timeout_seconds` (role `reviewer-codex`) | Imported only if `reviewer.codex.timeout_seconds` is missing. | Must be within validation bounds. |
| `codex.findings_marker` | `RolePreset.config_json.findings_marker` (role `reviewer-codex`) | Imported only if `reviewer.codex.findings_marker` is missing. | Only used for non-`--json` extraction modes. |
| `codex.env.*` | `RolePreset.config_json.env` (role `reviewer-codex`) | Imported only if `reviewer.codex.env` is missing. | Role-level env overrides; secrets must not be included. |
| `planner.type` | `ProfileSlot.role_preset` (slot `planner`) | Required; selects role preset by name (`planner-<type>`). | Import must fail if the referenced block is missing. |
| `planner.claude.command_template` | `RolePreset.config_json.command_template` (role `planner-claude`) | Required if `planner.type=claude`; otherwise optional. | Stored verbatim; parsing/splitting flags is out of scope. |
| `planner.claude.resume_template` | `RolePreset.config_json.resume_template` (role `planner-claude`) | Required if `planner.type=claude`. | Enables resume. |
| `planner.claude.timeout_seconds` | `RolePreset.timeout_seconds` (role `planner-claude`) | Required if `planner.type=claude`. |  |
| `planner.codex.command_template` | `RolePreset.config_json.command_template` (role `planner-codex`) | Required if `planner.type=codex`. |  |
| `planner.codex.resume_template` | `RolePreset.config_json.resume_template` (role `planner-codex`) | Required if `planner.type=codex`. |  |
| `planner.codex.timeout_seconds` | `RolePreset.timeout_seconds` (role `planner-codex`) | Required if `planner.type=codex`. |  |
| `planner.codex.env.*` | `RolePreset.config_json.env` (role `planner-codex`) | Optional; store dict. | Secrets must not be included. |
| `planner.gemini.command_template` | `RolePreset.config_json.command_template` (role `planner-gemini`) | Required if `planner.type=gemini`. |  |
| `planner.gemini.resume_template` | `RolePreset.config_json.resume_template` (role `planner-gemini`) | Required if `planner.type=gemini`. |  |
| `planner.gemini.timeout_seconds` | `RolePreset.timeout_seconds` (role `planner-gemini`) | Required if `planner.type=gemini`. |  |
| `planner.gemini.env.*` | `RolePreset.config_json.env` (role `planner-gemini`) | Optional; store dict. |  |
| `reviewer.type` | `ProfileSlot.role_preset` (slot `reviewer`) | Required; selects role preset by name (`reviewer-<type>`). | Import must fail if the referenced block is missing. |
| `reviewer.claude.command_template` | `RolePreset.config_json.command_template` (role `reviewer-claude`) | Required if `reviewer.type=claude`. | `supports_resume=false` (no resume template). |
| `reviewer.claude.timeout_seconds` | `RolePreset.timeout_seconds` (role `reviewer-claude`) | Required if `reviewer.type=claude`. |  |
| `reviewer.codex.command_template` | `RolePreset.config_json.command_template` (role `reviewer-codex`) | Required if `reviewer.type=codex`. |  |
| `reviewer.codex.resume_template` | `RolePreset.config_json.resume_template` (role `reviewer-codex`) | Optional; store when present. | Enables resume when used in multi-loop activities. |
| `reviewer.codex.timeout_seconds` | `RolePreset.timeout_seconds` (role `reviewer-codex`) | Required if `reviewer.type=codex`. |  |
| `reviewer.codex.env.*` | `RolePreset.config_json.env` (role `reviewer-codex`) | Optional; store dict. |  |
| `reviewer.gemini.command_template` | `RolePreset.config_json.command_template` (role `reviewer-gemini`) | Required if `reviewer.type=gemini`. |  |
| `reviewer.gemini.timeout_seconds` | `RolePreset.timeout_seconds` (role `reviewer-gemini`) | Required if `reviewer.type=gemini`. |  |
| `reviewer.gemini.env.*` | `RolePreset.config_json.env` (role `reviewer-gemini`) | Optional; store dict. |  |
| `prompts.claude_initial` | `Prompt.template` (activity `plan`, slot `planner`, stage `initial`) | Required; store template text. | Template variables must be documented and validated at `config validate` time. |
| `prompts.claude_continue` | `Prompt.template` (activity `plan`, slot `planner`, stage `continue`) | Required; store template text. |  |
| `prompts.codex_review` | `Prompt.template` (activity `plan`, slot `reviewer`, stage `review`) | Required; store template text. |  |
| `output.temp_directory` | (not imported) | Warn; out of v1 scope (UI/console implementation detail). | Use OS temp dir (`TMPDIR`) or per-run `artifact_dir`. |
| `output.colors.*` | (not imported) | Warn; out of v1 scope. | Keep console styling as code defaults. |

## Observability
- **Logs**: structured fields at minimum: timestamp, level, command, db_path, run_id (when applicable), activity, recipe, slot, provider, role_preset, duration, status, error_category.
- **Run health**: a “healthy” run transitions `created -> running -> completed` with `interactions.success=true` for required slots; failures include a clear error summary and leave an auditable run record.
- **Diagnostics**: `config validate` is the primary preflight; errors include entity name + field path.

## Risks & Mitigations
- **Parity risk**: refactor changes behavior silently. Mitigation: parity contract + deterministic stubs + automated suite (REQ-009).
- **Scope creep**: plugin mechanisms and over-generalization expand complexity. Mitigation: ship the Must set first; keep plugins as Could; defer non-essential provider features.
- **Secrets mishandling**: leaking tokens in logs/DB. Mitigation: secret_ref-only, redaction tests, audit redaction (REQ-028).
- **DB portability confusion**: multi-repo users unclear where state lives. Mitigation: default per-user DB + explicit `--db` override, documented patterns.

## Open Questions
1) YAML import conflicts: when an imported entity name already exists, do we always upsert in-place, or require an explicit `--force`/`--rename` mode?
2) YAML `output.*`: do we want a DB-backed UI/settings registry in v1, or keep these fields ignored with warnings?
3) Edit workflow: do we want an explicit “validate-only” mode for `providers/roles/profiles/recipes/prompts edit` (open editor, validate, do not commit)?

## Traceability Appendix
| REQ-ID | Proposal anchor(s) | PRD section(s) |
|---|---|---|
| REQ-001 | Goal L3-L4; Design Goals L19-L24; CLI Shape L1007-L1019 | Goals; Requirements |
| REQ-002 | Seed Role Presets L241-L269; Seed ProfilesRecipes L312-L332; CLI Shape L1017 | Requirements; Rollout |
| REQ-003 | Configuration Strategy L1021-L1022 | Assumptions & Constraints; Requirements |
| REQ-004 | Configuration Strategy L1023; Migration Plan L1053-L1060 | Requirements; Rollout |
| REQ-005 | SQLite Data Model L552-L680; Storage and Output L1001-L1005 | Data model / State; Requirements |
| REQ-006 | Provider vs Role L105-L114; OpenAI provider responsibilities L349-L363 | Data model / State; Requirements |
| REQ-007 | Slots L178-L187; Recipes entity L597-L606; Seed ProfilesRecipes L312-L332 | Requirements; Data model / State |
| REQ-008 | Activity Engine L334-L337 | Requirements |
| REQ-009 | Goal L3-L4; PlanReview Activity Loop L46-L56; Migration Plan L1055-L1056 | Requirements; Rollout |
| REQ-010 | CLI Shape L1007-L1010 | Use cases & User flows; Requirements |
| REQ-011 | CLI Shape L1012-L1016; Edit Workflow L1027-L1046 | Requirements |
| REQ-012 | Edit Workflow L1027-L1046 | Requirements |
| REQ-013 | Schema notes L678-L680; Edit Workflow notes L1044-L1046 | Requirements; Observability |
| REQ-014 | Provider Adapters L339-L344 | Requirements; API / Integration Contracts |
| REQ-015 | RUNS/INTERACTIONS schema L607-L651; Run Lifecycle L662-L671 | Data model / State; Observability; Requirements |
| REQ-016 | Storage and Output L1001-L1005 | Observability; Requirements |
| REQ-017 | Scope L9; Config Strategy L1025; Migration Plan L1060 | Rollout; Requirements |
| REQ-018 | Scope L10; Migration Plan L1058-L1059 | Rollout; Requirements |
| REQ-019 | CLI Shape L1011 | Requirements; Observability |
| REQ-020 | OpenAICompatible HTTP Provider L346-L355; request shape L409-L429 | Requirements; API / Integration Contracts |
| REQ-021 | Capability negotiation L374-L397; Follow-up Qs L1076-L1079 | Requirements; API / Integration Contracts |
| REQ-022 | Structured output strategy L433-L445; Follow-up Qs L1081-L1083 | Requirements; API / Integration Contracts |
| REQ-023 | Prompt Registry L533-L541 | Requirements |
| REQ-024 | Extensibility Points L1051 | Requirements; Observability |
| REQ-025 | request shape L412-L416; Follow-up Qs L1085-L1088 | Requirements; API / Integration Contracts |
| REQ-026 | provider discovery note L355; Follow-up Q L1072 | Requirements |
| REQ-027 | Extensibility Points L1048-L1050 | Requirements |
| REQ-028 | Follow-up Qs L1090-L1092 | Requirements; Non-functional Requirements |
| REQ-029 | Configuration Strategy L1021-L1023 | Non-goals / Out of scope; Requirements |
| REQ-030 | Note L157; Seed Role Presets L241-L262 | Non-goals / Out of scope; Requirements |

## Implementation Plan Seed

- Milestones (ordered; milestone IDs M1, M2, ...)

### M1 ParityContractAndHarness
- Objective: Define and automate the plan/review loop parity contract against `legacy/plan-review-loop.py`.
- REQ coverage: REQ-009 REQ-018
- Tasks:
  - Write parity spec: loop semantics, file outputs, exit codes, touch-up behavior.
  - Create deterministic stub providers/drivers to avoid real LLM calls.
  - Add fixtures and golden outputs; automate comparisons.
- Repo touch points: `legacy/plan-review-loop.py` `tests/` `docs/`
- Verification steps: `pytest` on parity suite; ensure no network calls.
- Rollback / feature flag notes: keep baseline script as fallback until parity is green.

### M2 SQLiteAndMigrations
- Objective: Implement SQLite schema, migrations, and repositories for core entities.
- REQ coverage: REQ-002 REQ-003 REQ-004 REQ-005 REQ-015
- Tasks:
  - Create DB connection + pragmas; migrations runner; initial migration for all entities.
  - Implement CRUD repos + UnitOfWork transaction boundaries.
  - Implement run + interaction persistence helpers.
- Repo touch points: `aeo_crucible/` `scripts/` `tests/`
- Verification steps: migration apply on empty DB and upgrade path; repo unit tests.
- Rollback / feature flag notes: migrations are transactional; keep backups on failure.

### M3 CLICommandSurface
- Objective: Implement CLI commands and stable exit/output semantics.
- REQ coverage: REQ-001 REQ-005 REQ-010 REQ-011 REQ-012 REQ-019 REQ-024
- Tasks:
  - Implement `init`, `run`, `plan`, `review`, `config validate`.
  - Implement registry subcommands for each entity type.
  - Implement standard flags and defaults: `--db`, `--cwd`, `--recipe`, `--loops/--loop-override`, `--out`, `--stream/--no-stream`, `--json`, `--quiet`.
  - Implement the CLI output contract: artifact dir creation, stdout/stderr rules for `--json`, stable JSON schema, and exit code semantics.
- Repo touch points: `aeo_crucible/cli.py` `aeo_crucible/`
- Verification steps: CLI smoke tests; golden `--help` snapshots; exit code tests.
- Rollback / feature flag notes: keep old command entrypoint if needed.

### M4 EngineAndPlanReviewActivity
- Objective: Implement ActivityEngine and port plan/review/refine loop as Activity.
- REQ coverage: REQ-008 REQ-009 REQ-007 REQ-016
- Tasks:
  - Define Activity and Step interfaces; RunContext; loop policy.
  - Implement plan_review activity using slot steps and prompts.
  - Ensure run + interaction records are written consistently.
- Repo touch points: `aeo_crucible/orchestrator.py` `aeo_crucible/`
- Verification steps: parity suite from M1; unit tests for loop policy and context propagation.
- Rollback / feature flag notes: run engine behind new CLI only until stable.

### M5 DriversPromptsAndEditing
- Objective: Implement drivers, prompt registry, edit workflow, and auditing.
- REQ coverage: REQ-006 REQ-012 REQ-013 REQ-014 REQ-016 REQ-020 REQ-023 REQ-028
- Tasks:
  - Implement CommandRunner and CLI drivers (claude/codex/gemini/local-runner).
  - Implement OpenAIHTTP driver (chat completions + responses; streaming default on; SSE + NDJSON/JSON-lines; adapt fallback; retry/backoff for 429 and other retryable failures).
  - Implement prompt registry precedence + prompt storage + editing.
  - Implement prompt export/import (DB is system of record; files are review artifacts).
  - Implement edit auditing and redaction rules.
- Repo touch points: `aeo_crucible/providers/` `aeo_crucible/prompts/` `tests/`
- Verification steps: unit tests with subprocess mocks; prompt precedence tests; redaction tests.
- Rollback / feature flag notes: disable edit commands if audit/redaction incomplete.

### M6 YamlImportAndDocs
- Objective: Implement YAML import mapping and migration documentation.
- REQ coverage: REQ-017 REQ-018
- Tasks:
  - Implement the field-by-field mapping defined in `YAML Import Mapping (legacy/plan-review-loop.yaml)` and keep docs in sync.
  - Define a warning taxonomy for not-imported fields and mismatched/unknown keys.
  - Implement `import-yaml` with explicit conflict behavior (upsert-by-name by default; document `--force/--rename` if added).
  - Write migration guide: when to use old vs new CLI, how to override DB path.
- Repo touch points: `legacy/plan-review-loop.yaml` `docs/` `aeo_crucible/`
- Verification steps: import tests against sample YAML; docs walkthrough.
- Rollback / feature flag notes: keep import as optional until stable.

- Definition of Done (checklist)
  - Every Must REQ has: implementation + verification + docs/config notes if needed.
  - Parity suite is green and runs without network access.
  - `aeo-crucible init` creates an empty DB and `import-yaml` (or equivalent) results in a runnable configuration.
  - CI can gate on `aeo-crucible config validate` and/or `--json` outputs.
