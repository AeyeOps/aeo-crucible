# Plan/Review Loop Toolkit Refactor Proposal — PRD Audit

## Source
- Primary doc (readiness): `docs/prd/plan-review-loop-toolkit-prd.md` (rewritten PRD; last modified 2026-01-07)
- Reference docs: `docs/plans/plan-review-loop-toolkit-proposal.md` (original proposal), `legacy/plan-review-loop.yaml` (migration input)
- Selection rationale: no `DOC_FILE=...` provided; user asked to review the PRD for implementation readiness; the rewritten PRD is the most recently edited doc-like artifact.
- Mode: `MODE=both` (audit + rewrite + retrofit updates)

## PRD readiness verdict (2026-01-07)
- Status: **Ready for implementation planning**, with a small set of explicit open questions kept at the end of the PRD.
- Remaining clarifications to resolve early:
  1) YAML import conflict behavior (`upsert` vs `--force/--rename`) (PRD “Open Questions” #1)
  2) Whether to persist YAML `output.*` in DB or ignore with warnings (PRD “Open Questions” #2)
  3) Whether to add “validate-only” edit mode (PRD “Open Questions” #3)

## Decision updates from review (2026-01-07)
- CLI executable name is `aeo-crucible` (remove legacy command-name references in new docs/UX).
- SQLite-only system of record; `aeo-crucible init` creates an **empty** DB (schema+migrations only) and does not seed defaults in code.
- No runtime config files; configuration lives in SQLite; `.env` is allowed as environment input convenience.
- OpenAIHTTP v1 supports both `chat/completions` and `responses` with `api_flavor=auto` trying chat completions first.
- Streaming is enabled by default with `--no-stream` override; supports SSE (`text/event-stream`) and NDJSON/JSON-lines chunked streaming.
- Fallback policy when flavor/streaming isn’t supported is `adapt` (downgrade/fallback with explicit logging).
- “Not supported” detection is configurable via status-code sets and/or error patterns; HTTP 429 triggers retry/backoff (recommend `tenacity` and `httpx` or equivalents).
- Capability defaults: `adapt`, with hard requirements for tools and vision (no silent downgrade) and secrets via env refs only.
- Structured output: tiered handling (`schema` → `json_object` → `prompt+validate`) with bounded repair attempts.
- Audit metadata: capture actor/host/cwd/command provenance and redact secret-like fields.
- YAML import mapping expanded to a field-by-field mapping, with explicit “not imported” warnings.

---

## Pass A: Map + Extract

### TOC outline (headings + line)
- Plan/Review Loop Toolkit Refactor Proposal (L1)
  - Goal (L3)
  - Scope (L6)
  - Current State Review (L12)
  - Design Goals (L19)
  - Proposed Architecture (L26)
    - Component Overview (L28)
    - Plan/Review Activity Loop (L46)
    - Package Layout (Proposed) (L58)
  - Core Concepts (L103)
    - 0) Provider vs Role (Preset) Model (L105)
      - Example OpenAICompatibleProviderInstanceMultipleRolesNonOpenAICom (L150)
      - Example GrokReviewerTwoPaths (L159)
    - 0.1) Deriving Role Presets From the Curated Set (L163)
    - 0.2) Prompt Family vs Provider Driver Type (L218)
    - 0.3) Seed Role Presets (v1) From the Curated Catalog (L241)
    - 0.4) Seed Profiles and Recipes (v1) (L312)
    - 1) Activity Engine (L334)
    - 2) Provider Adapters (L339)
    - 2.1) OpenAI-Compatible HTTP Provider (Ollama/OpenAI/etc): Implementation + Variability (L346)
      - Why role-level is the right place for most variability (L365)
      - Capability negotiation (required vs optional) (L374)
      - OpenAI HTTP driver surface (normalized invocation) (L398)
      - OpenAI-Compatible request shape (v1) (L409)
      - Structured output strategy (portable) (L433)
      - Thinking / reasoning variability (L450)
      - Example Ollama via OpenAI-compatible wrapper (L457)
    - 3) Prompt Registry (L533)
  - SQLite Data Model (v1) (L552)
    - Core Entities (ERD) (L554)
    - Run Lifecycle (L662)
  - Detailed Class Hierarchy (L682)
    - Runtime Class Model (Engine + Providers) (L684)
    - Provider/Role Config Model (Type-Safe) (L799)
    - Prompt System (Classes) (L891)
    - Editor Workflow (Providers/Roles/Prompts) (L927)
    - Plan/Review Run (DB + Slots) (L957)
    - Storage and Output (L1001)
  - CLI Shape (CLI-First) (L1007)
  - Configuration Strategy (SQLite-First) (L1021)
  - Edit Workflow (Temp File + Validation) (L1027)
  - Extensibility Points (L1048)
  - Migration Plan (L1053)
  - Risks / Open Questions (L1062)
  - Follow-up Questions (Dependencies) (L1067)
  - Expected Outcomes (L1098)
  - Appendix A: Curated Providers Profiles Recipes (Source of Truth) (L1103)
    - PROVIDERS (Layer 1) (L1108)
    - PROFILES (Layer 2) (L1446)
    - RECIPES (Layer 3) (L1655)
    - QUICK REFERENCE (L1762)

### Doc digest

**Problem statement (as written / implied)**
- The current `legacy/plan-review-loop.py` is a monolithic, single-activity script that mixes config, provider plumbing, orchestration, and output, making it hard to evolve to new workflows and providers. (Current State Review L12-L17)

**Goals**
- Refactor into an evolvable, CLI-first toolkit that preserves existing behavior and supports reuse across activities (plan/implement/review/test) without rewriting the CLI. (Goal L3-L4; Design Goals L19-L24)
- Make it modular with clear boundaries, testable (mockable IO/subprocess), and backward-compatible via one-time YAML import/export. (Scope L6-L10; Design Goals L19-L24)

**Non-goals / out of scope (inferred; not explicitly stated)**
- No GUI; CLI is the product. (Scope L8; Design Goals L20)
- YAML is not the long-term system of record (SQLite is), so “preserve configuration style” cannot mean “keep YAML as primary storage”. (Scope L9; Configuration Strategy L1021-L1025)
- No commitment to streaming/tools/vision in v1 (explicitly open questions). (Follow-up Questions L1070-L1089)

**Target users (implied)**
- Developers/maintainers who run “plan/review/implement/test” loops from a terminal and want reproducible, customizable model/provider setups.
- Power users who curate roles/profiles/recipes and want to edit them with `$EDITOR`.
- CI/automation users who need validation and machine-readable outputs (implied by `config validate` and `quiet/JSON output` goals). (CLI Shape L1007-L1017; Extensibility Points L1048-L1051)

**Key decisions already made (explicit or strongly implied)**
- CLI-first; orchestration is a reusable engine; commands are the primary interface. (Design Goals L19-L24; CLI Shape L1007-L1019)
- SQLite DB is the system of record for config and run history; files are export/import artifacts only. (Storage and Output L1001-L1005; Configuration Strategy L1021-L1025; Prompt Registry L533-L541)
- Separate provider connectivity/auth from role-specific model tuning via Provider vs Role Preset. (Core Concepts L105-L114; OpenAI provider responsibilities L349-L363)
- Prompt resolution precedence: role override > family > global fallback. (Prompt Registry L540-L551)
- Structured output “strictness” belongs on the role preset, not the provider. (Structured output strategy L439-L445)

**Unknowns / open questions (explicit)**
- OpenAI-compatible API flavor selection, discovery strategy, and streaming in v1. (Follow-up Questions L1070-L1075)
- Capability model placement and default failure policy (error vs warn/drop vs adapt). (Follow-up Questions L1076-L1079)
- Structured output contract vs tiered support and invalid-JSON retry policy. (Follow-up Questions L1081-L1083)
- Tools/vision normalization and failure policy. (Follow-up Questions L1085-L1088)
- Secrets mechanism (env refs only vs more) and whether DB can ever store plaintext secrets (recommended “no”). (Follow-up Questions L1090-L1092)
- Edit auditing details (“who/when”) and validate-only edit mode. (Follow-up Questions L1094-L1096)

**Risks mentioned or implied**
- DB location and portability (per-user default vs project-local; multi-repo usage). (Risks L1062-L1063; Configuration Strategy L1021-L1022)
- YAML migration correctness and non-disruptive adoption. (Scope L9-L10; Risks L1063-L1064; Migration Plan L1053-L1060)
- Prompt-format standardization (XML vs plain text) could cause churn and break compatibility across provider families. (Risks L1065)
- Complexity risk: the proposal introduces many entities (providers/roles/profiles/recipes/prompts/runs/interactions) without stating what the minimum viable v1 is. (SQLite Data Model L552-L680; CLI Shape L1007-L1017)

---

### Normalized requirements (deduped, grouped, assigned stable IDs)
These REQs are the normalized “requirement candidates” distilled from the proposal (functional + non-functional) and aligned to the rewritten PRD’s locked v1 decisions (so wording may differ from the proposal). The rewritten PRD uses this exact REQ-ID set (REQ-001..REQ-030) for downstream traceability.

**CLI & user experience**
- REQ-001: Provide a CLI-first experience where core workflows are accessible via CLI commands with sensible defaults. (Design Goals L19-L24; CLI Shape L1007-L1019)
- REQ-002: `aeo-crucible init` creates an empty SQLite DB (schema+migrations only) and does not seed defaults in code. (Seed Role Presets L241-L269; Seed Profiles/Recipes L312-L332; CLI Shape L1017; PRD override)
- REQ-003: SQLite is the system of record with default DB path plus `--db` override for all commands. (Configuration Strategy L1021-L1022)
- REQ-004: Versioned migrations run automatically on startup. (Configuration Strategy L1023)
- REQ-005: Persist core entities in SQLite (providers/roles/profiles/recipes/prompts/runs/interactions/audit_log) with key constraints. (SQLite Data Model L552-L680)
- REQ-006: Implement Provider vs RolePreset separation (connectivity/auth vs model/use-case config). (Provider vs Role Model L105-L114; OpenAI provider responsibilities L349-L363)
- REQ-007: Implement Profiles (slot mapping) and Recipes (activity + profile + loops + output template). (Slots L178-L187; RECIPES entity L597-L606)
- REQ-008: Provide an ActivityEngine running Activities composed of ordered Steps with loop policy and RunContext. (Activity Engine L334-L337)
- REQ-009: Port the existing plan/review/refine loop as an Activity with behavior parity to `legacy/plan-review-loop.py`. (Goal L3-L4; Plan/Review Activity Loop L46-L56; Migration Plan L1055-L1056)
- REQ-010: Provide CLI commands `aeo-crucible run`, `aeo-crucible plan`, and `aeo-crucible review` that execute DB-backed activities/recipes. (CLI Shape L1007-L1010; name adjusted for `aeo-crucible`)
- REQ-011: Provide registry management commands for providers/roles/profiles/recipes/prompts with list/show/edit. (CLI Shape L1012-L1016)

**Editing, validation, and execution runtime**
- REQ-012: Temp-file `$EDITOR` editing workflow with diff detection, validation, and transactional commit/rollback. (Edit Workflow L1027-L1046)
- REQ-013: Pydantic validation/normalization per entity; store config payloads as JSON text (don’t rely on SQLite JSON for correctness). (Schema notes L678-L680; Edit Workflow notes L1044-L1046)
- REQ-014: Provider drivers for CLI-backed execution (Claude/Codex/Gemini) plus `local_runner`, mediated by a CommandRunner. (Provider Adapters L339-L344)
- REQ-015: Persist run lifecycle and interaction records for every execution. (RUNS/INTERACTIONS schema L607-L651; Run Lifecycle L662-L671)
- REQ-016: Consistent console output and structured logging; record and display an output path for run artifacts. (Storage and Output L1001-L1005)
- REQ-017: One-time YAML import to bootstrap DB from existing configs, with clear warnings (YAML is not the system of record). (Scope L9; Config Strategy L1025; Migration Plan L1060)
- REQ-018: Migration path does not block ongoing use of the current script during transition. (Scope L10; Migration Plan L1058-L1059)

**Should/Could expansions and explicit non-support**
- REQ-019: `aeo-crucible config validate` validates DB-backed config and prompts without writing. (CLI Shape L1011; name adjusted for `aeo-crucible`)
- REQ-020: OpenAI-compatible HTTP provider driver for non-openai.com endpoints supporting ChatCompletions + Responses, streaming by default (SSE + NDJSON), and adapt fallback across flavors/streaming. (OpenAI HTTP provider section L346-L429; PRD expands v1 scope)
- REQ-021: Capability negotiation + parameter filtering with explicit default policies (`param_policy`). (Capability negotiation L374-L397; Follow-up Qs L1076-L1079)
- REQ-022: Tiered structured output handling (schema -> json_object -> prompt+validate) with defined retry policy. (Structured output strategy L433-L445; Follow-up Qs L1081-L1083)
- REQ-023: Export/import prompts/config to files for review without making files the system of record. (Prompt Registry L533-L541)
- REQ-024: Automation-friendly output modes (`--json`, `--quiet`). (Extensibility Points L1051)
- REQ-025: Tools and vision normalization for OpenAI-compatible HTTP endpoints. (OpenAI request shape L412-L416; Follow-up Qs L1085-L1088)
- REQ-026: Ollama discovery and optional role auto-generation. (OpenAI provider responsibilities L355; Follow-up Q L1072)
- REQ-027: Plugin/entry-point mechanism for third-party providers and activities. (Extensibility Points L1048-L1050)
- REQ-028: Do not store plaintext secrets in SQLite (use secret references). (Follow-up Qs L1090-L1092; OpenAI provider responsibilities L349-L353)
- REQ-029: Do not support non-SQLite systems of record in v1. (Configuration Strategy L1021-L1023)
- REQ-030: Do not use OpenAI-compatible HTTP to access openai.com models; OpenAI models are accessed via curated CodexCLI roles. (Note L157)

### Traceability index (REQ-ID → doc anchor)
All anchors refer to `docs/plans/plan-review-loop-toolkit-proposal.md`.

| REQ-ID | Doc anchor(s) (heading + line) |
|---|---|
| REQ-001 | Design Goals (L19-L24); CLI Shape (L1007-L1019) |
| REQ-002 | Seed Role Presets (L241-L269); Seed Profiles/Recipes (L312-L332); CLI Shape (L1017); Appendix A (L1103) |
| REQ-003 | Configuration Strategy (L1021-L1022) |
| REQ-004 | Configuration Strategy (L1023) |
| REQ-005 | SQLite Data Model (L552-L680); Storage and Output (L1001-L1005) |
| REQ-006 | Provider vs Role Model (L105-L114); OpenAI provider responsibilities (L349-L363) |
| REQ-007 | Slots list (L178-L187); RECIPES entity (L597-L606); Seed Profiles/Recipes (L312-L332) |
| REQ-008 | Activity Engine (L334-L337) |
| REQ-009 | Goal (L3-L4); Plan/Review Activity Loop (L46-L56); Migration Plan (L1055-L1056) |
| REQ-010 | CLI Shape (L1007-L1010) |
| REQ-011 | CLI Shape (L1012-L1016) |
| REQ-012 | Edit Workflow (L1027-L1046) |
| REQ-013 | Schema notes (L678-L680); Edit Workflow notes (L1044-L1046) |
| REQ-014 | Provider Adapters (L339-L344); Seeded providers catalog (Appendix A L1103) |
| REQ-015 | RUNS/INTERACTIONS schema (L607-L651); Run Lifecycle (L662-L671); Plan/Review Run diagram (L957-L999) |
| REQ-016 | Storage and Output (L1001-L1005) |
| REQ-017 | Scope (L9); Config Strategy (L1025); Migration Plan (L1060) |
| REQ-018 | Scope (L10); Migration Plan (L1058-L1059) |
| REQ-019 | CLI Shape (L1011) |
| REQ-020 | OpenAI-compatible HTTP provider section (L346-L455); request shape (L409-L429) |
| REQ-021 | Capability negotiation (L374-L397); Follow-up Qs (L1076-L1079) |
| REQ-022 | Structured output strategy (L433-L445); Follow-up Qs (L1081-L1083) |
| REQ-023 | Prompt Registry (L533-L541) |
| REQ-024 | Extensibility Points (L1051) |
| REQ-025 | OpenAI request shape (vision/tools) (L412-L416); Follow-up Qs (L1085-L1088) |
| REQ-026 | Provider responsibilities include discovery config (L355); Follow-up Q (L1072) |
| REQ-027 | Extensibility Points (L1048-L1050) |
| REQ-028 | Follow-up Qs (L1090-L1092) |
| REQ-029 | Configuration Strategy (L1021-L1023) |
| REQ-030 | Note (L157) |

### Requirement quality flags (ambiguity/conflict/not testable)
- “Preserve existing behavior and configuration style” is not operationalized (no definition of parity, no test vectors, no success criteria). (Goal L4)
- “Evolvable” / “Small, composable modules” are aspirations and not directly verifiable without concrete constraints (e.g., plugin contracts, layering rules). (Design Goals L21, L24)
- Several implementation-critical policies are intentionally left open (capabilities, structured output, streaming, secrets), which blocks downstream design choices unless v1 defaults are selected. (Follow-up Questions L1070-L1096)

---

## Pass B: PRD Audit (P0/P1/P2 findings)

### P0 (blocks execution)

1) **Behavior parity is undefined**
- Evidence: Goal (L3-L4); Scope (L9-L10); Migration Plan (L1053-L1060)
- Why it’s a problem: “Preserve behavior” cannot be validated; refactor risk is unbounded.
- Concrete fix: Add a “Behavior Parity Contract” section (inputs, outputs, loop semantics, exit codes) plus a parity test plan and sample fixtures.

2) **V1 scope for OpenAI-compatible HTTP support is not locked**
- Evidence: OpenAI HTTP provider section (L346-L455); Follow-up Questions (L1070-L1075)
- Why it’s a problem: Endpoint flavor choice, streaming, and discovery decisions change driver architecture and request/response normalization.
- Concrete fix: In PRD “API / Integration Contracts”, declare v1 support as non-streaming `chat/completions` only (or explicitly choose otherwise) and defer the rest as “Could”.

3) **Capability negotiation default policies are undecided**
- Evidence: Capability negotiation (L374-L397); Follow-up Questions (L1076-L1079)
- Why it’s a problem: Without a default policy, implementations diverge and failures become unpredictable.
- Concrete fix: Choose defaults in PRD (e.g., required feature missing -> error; optional param unsupported -> warn+drop; structured output fallback -> prompt+validate) and define user override flags/config.

4) **Secrets model is underspecified for production use**
- Evidence: Provider responsibilities include auth/secret references (L349-L353); Follow-up Questions (L1090-L1092)
- Why it’s a problem: Storing secrets incorrectly creates security risk; not supporting a reference mechanism blocks real endpoints.
- Concrete fix: Specify v1 as `secret_ref=env:VAR` only, explicitly forbid plaintext secrets in DB, and define redaction rules in logs/audit.

5) **DB portability decision is open but affects everyday UX**
- Evidence: Risks (L1062-L1063); DB default location (L1022)
- Why it’s a problem: Multi-repo workflows, CI usage, and collaboration depend on whether DB is per-user, per-project, or both.
- Concrete fix: In PRD “Assumptions & Constraints”, declare default per-user DB + explicit `--db` override for project-local; document expected patterns.

### P1 (major execution gaps)

1) **No personas or user flows**
- Evidence: Entire doc (focuses on architecture, not users)
- Why it’s a problem: Command design, defaults, and edit UX cannot be evaluated for real user goals.
- Concrete fix: Add “Users / Personas” and “Use cases & User flows” sections and map them to CLI commands.

2) **No success metrics**
- Evidence: Goal/Design Goals (L3-L4; L19-L24); Expected Outcomes (L1098-L1101)
- Why it’s a problem: No measurable definition of “done”; tradeoffs cannot be optimized.
- Concrete fix: Add “Success Metrics” table with baseline/target/measurement method.

3) **CLI contract is only sketched**
- Evidence: CLI Shape bullets (L1007-L1017)
- Why it’s a problem: Missing flags, default recipe selection rules, output path conventions, and exit code semantics.
- Concrete fix: Add explicit command/flag matrix (per command), and define stable output paths and non-zero exit conditions.

4) **Migration mapping from YAML -> DB not defined**
- Evidence: Scope (L9); Config Strategy (L1025); Migration Plan step 7 (L1060)
- Why it’s a problem: Import behavior determines backward compatibility; without a mapping table, “import” becomes ad-hoc.
- Concrete fix: Add “YAML Import Mapping” appendix: field-by-field mapping + unsupported fields behavior + warning taxonomy.

5) **Observability is asserted but not specified**
- Evidence: Storage and Output (L1001-L1005)
- Why it’s a problem: Without explicit logs/metrics and “healthy” definition, debugging and reliability are weak.
- Concrete fix: Add “Observability” section: required log fields, run/interaction metrics, and error categories.

### P2 (clarity / structure improvements)

1) **PRD vs design doc content is mixed**
- Evidence: Detailed Class Hierarchy section (L682-L999)
- Why it’s a problem: Over-specifying class diagrams in a PRD increases churn and obscures outcomes.
- Concrete fix: Move class diagrams/package layout to an engineering design doc; keep PRD focused on requirements + contracts.

2) **Terminology needs a tight glossary**
- Evidence: Provider/role/profile/recipe/prompt/run/interaction used throughout (L103-L680)
- Why it’s a problem: Implementers and users can misinterpret “role” vs “slot” vs “profile”.
- Concrete fix: Add a “Glossary” (or ensure definitions exist in “Data model / State” and “Users / Personas”).

3) **Appendix A is huge and not clearly bound to v1**
- Evidence: Appendix A (L1103+)
- Why it’s a problem: “Seed curated defaults” is under-specified (which subset? how versioned?).
- Concrete fix: Define the exact seed set for v1 (names + counts) and treat the rest as optional catalog entries.
