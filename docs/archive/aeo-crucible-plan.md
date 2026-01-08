# aeo-crucible: Design & Implementation Plan

## Executive Summary

aeo-crucible is a CLI tool for multi-model AI orchestration. It runs structured workflows where AI models plan, review, and refine work products through iterative loops. The tool emphasizes developer experience: simple commands, smart defaults, and minimal configuration for common cases.

**Core principle:** Activities define fixed workflows. Recipes cast providers into roles. Users pick a recipe and go.

---

## 1. CLI Design

### 1.1 Primary Commands (Do the thing)

```bash
aeo-crucible plan "Add gemini provider support"
aeo-crucible plan "Add gemini provider support" -r thorough-plan
aeo-crucible plan "Add gemini provider support" -r thorough-plan --loops 5
aeo-crucible plan "Add gemini provider support" -o docs/plans/custom.md

aeo-crucible implement docs/plans/add-gemini.md
aeo-crucible implement docs/plans/add-gemini.md -r fast-implement

aeo-crucible review src/providers/
aeo-crucible test docs/plans/add-gemini.md
```

### 1.2 Resume / Continue

```bash
aeo-crucible touch "also add retry logic"        # inject into last run, continue
aeo-crucible touch "also add retry logic" --loops 2
aeo-crucible rerun                               # repeat last task fresh
aeo-crucible rerun 47                            # rerun by id
```

### 1.3 Config Management

```bash
# Providers (L1)
aeo-crucible providers list
aeo-crucible providers show claude-opus-4-5-20251101
aeo-crucible providers edit claude-opus-4-5-20251101          # $EDITOR
aeo-crucible providers new my-provider
aeo-crucible providers delete old-provider

# Profiles (L2) - role → provider mapping
aeo-crucible profiles list
aeo-crucible profiles show thorough
aeo-crucible profiles edit thorough
aeo-crucible profiles new my-profile
aeo-crucible profiles copy thorough my-thorough
aeo-crucible profiles delete old

# Recipes (L3) - activity + profile + settings
aeo-crucible recipes list
aeo-crucible recipes show thorough-plan
aeo-crucible recipes edit my-recipe
aeo-crucible recipes new my-recipe               # interactive builder
aeo-crucible recipes new quick --activity plan --profile fast --loops 2
aeo-crucible recipes copy thorough-plan my-plan
aeo-crucible recipes delete old

# Prompts
aeo-crucible prompts list
aeo-crucible prompts show plan.claude.initial
aeo-crucible prompts edit plan.claude.initial

# Bulk export/import
aeo-crucible export providers > providers.yaml
aeo-crucible export profiles > profiles.yaml
aeo-crucible export recipes > recipes.yaml
aeo-crucible export prompts > prompts.yaml
aeo-crucible export all > aeo-crucible-backup.yaml

aeo-crucible import providers < providers.yaml
aeo-crucible import all < aeo-crucible-backup.yaml
```

### 1.4 History & Insights

```bash
aeo-crucible history
aeo-crucible history --last 20
aeo-crucible history --activity plan
aeo-crucible history --recipe thorough-plan

aeo-crucible show 47                             # full run details
aeo-crucible show 47 --interactions              # include all prompts/responses

aeo-crucible stats
aeo-crucible stats --by-provider
aeo-crucible stats --by-recipe
aeo-crucible stats --by-activity
aeo-crucible stats --cost                        # cost breakdown

aeo-crucible suggest                             # optimization recommendations
aeo-crucible analyze 47                          # deep dive single run
```

### 1.5 Utility

```bash
aeo-crucible init                                # create ~/.config/aeo-crucible/aeo-crucible.db (schema only)
aeo-crucible doctor                              # check providers available, db health
aeo-crucible version
```

---

## 2. Fixed Activities (Workflows)

Activities are **not configurable**. They define the workflow structure. Users only choose who fills each role.

### 2.1 plan

Creates a specification/design document.

```
┌─────────────────────────────────────────────────────┐
│                     plan                            │
├─────────────────────────────────────────────────────┤
│                                                     │
│  ┌──────────┐                                       │
│  │ refiner  │ (optional) clarify requirements      │
│  └────┬─────┘                                       │
│       ▼                                             │
│  ┌──────────┐                                       │
│  │ planner  │ create/update plan document          │
│  └────┬─────┘                                       │
│       ▼                                             │
│  ┌──────────┐                                       │
│  │ reviewer │ critique against codebase            │
│  └────┬─────┘                                       │
│       │                                             │
│       ▼                                             │
│    loop?────yes──► back to planner                 │
│       │                                             │
│       no                                            │
│       ▼                                             │
│     done                                            │
│                                                     │
└─────────────────────────────────────────────────────┘

Inputs:
  - requirement: string (from CLI argument)
  
Outputs:
  - plan document: markdown file
  
Roles:
  - refiner (optional): rewrites requirement for clarity
  - planner: creates and updates the plan document
  - reviewer: critiques the plan against actual codebase
```

### 2.2 implement

Generates code from a spec/plan.

```
┌─────────────────────────────────────────────────────┐
│                   implement                         │
├─────────────────────────────────────────────────────┤
│                                                     │
│  ┌──────────┐                                       │
│  │  coder   │ write/modify code per spec           │
│  └────┬─────┘                                       │
│       ▼                                             │
│  ┌──────────┐                                       │
│  │ reviewer │ check code against spec + codebase   │
│  └────┬─────┘                                       │
│       ▼                                             │
│  ┌──────────┐                                       │
│  │  fixer   │ address review findings              │
│  └────┬─────┘                                       │
│       │                                             │
│       ▼                                             │
│    loop?────yes──► back to reviewer                │
│       │                                             │
│       no                                            │
│       ▼                                             │
│     done                                            │
│                                                     │
└─────────────────────────────────────────────────────┘

Inputs:
  - spec: path to plan/spec document
  - target: directory to modify (default: ./)
  
Outputs:
  - modified source files
  
Roles:
  - coder: generates/modifies code
  - reviewer: checks implementation quality
  - fixer: addresses review findings
```

### 2.3 review

Standalone review of files/directories.

```
┌─────────────────────────────────────────────────────┐
│                    review                           │
├─────────────────────────────────────────────────────┤
│                                                     │
│  ┌──────────┐                                       │
│  │ analyzer │ deep analysis of target              │
│  └────┬─────┘                                       │
│       ▼                                             │
│  ┌──────────┐                                       │
│  │ reporter │ format findings                      │
│  └────┬─────┘                                       │
│       ▼                                             │
│     done                                            │
│                                                     │
└─────────────────────────────────────────────────────┘

Inputs:
  - target: file or directory path
  
Outputs:
  - review report (stdout or file)
  
Roles:
  - analyzer: examines code/docs
  - reporter: structures findings
```

### 2.4 test

Write and validate tests for a spec.

```
┌─────────────────────────────────────────────────────┐
│                     test                            │
├─────────────────────────────────────────────────────┤
│                                                     │
│  ┌──────────┐                                       │
│  │  writer  │ create test cases from spec          │
│  └────┬─────┘                                       │
│       ▼                                             │
│  ┌──────────┐                                       │
│  │  runner  │ execute tests                        │
│  └────┬─────┘                                       │
│       ▼                                             │
│  ┌──────────┐                                       │
│  │  fixer   │ fix failing tests                    │
│  └────┬─────┘                                       │
│       │                                             │
│       ▼                                             │
│    loop?────yes──► back to runner                  │
│       │                                             │
│       no                                            │
│       ▼                                             │
│     done                                            │
│                                                     │
└─────────────────────────────────────────────────────┘

Inputs:
  - spec: path to plan/spec document
  
Outputs:
  - test files
  - test results
  
Roles:
  - writer: creates test code
  - runner: executes tests (may be local, not AI)
  - fixer: addresses failures
```

---

## 3. Configuration Layers

### 3.1 Layer 1: Providers

Raw CLI configurations. These map to actual AI CLI tools.

```yaml
# Example providers
claude-opus-4-5-20251101:
  command: "claude --print --output-format json --dangerously-skip-permissions --model claude-opus-4-5-20251101"
  resume: "claude --resume {session_id} --print --output-format json --dangerously-skip-permissions --model claude-opus-4-5-20251101"
  timeout: 1800
  supports_resume: true

claude-opus-4-5-20251101-ultrathink:
  command: "claude --print --output-format json --dangerously-skip-permissions --model claude-opus-4-5-20251101"
  resume: "claude --resume {session_id} --print --output-format json --dangerously-skip-permissions --model claude-opus-4-5-20251101"
  timeout: 3600
  supports_resume: true
  # Note: ultrathink is prompt-based, not a flag

claude-sonnet-4-5-20250929:
  command: "claude --print --output-format json --dangerously-skip-permissions --model claude-sonnet-4-5-20250929"
  resume: "claude --resume {session_id} --print --output-format json --dangerously-skip-permissions --model claude-sonnet-4-5-20250929"
  timeout: 1800
  supports_resume: true

gpt-5-2-codex-High:
  command: "codex exec --json --sandbox danger-full-access --config 'reasoning_effort=high' --model gpt-5.2-codex -"
  timeout: 1800
  supports_resume: false
  env:
    RUST_LOG: "warn,codex_core::codex=off"

codex-low:
  command: "codex review --config 'sandbox_permissions=danger-full-access' --config 'reasoning_effort=low' --model gpt-5.2-codex -"
  timeout: 1800
  supports_resume: false
  env:
    RUST_LOG: "warn,codex_core::codex=off"

gpt-5-2:
  command: "codex exec --json --sandbox danger-full-access --config 'reasoning_effort=medium' --model gpt-5.2-codex -"
  timeout: 1800
  supports_resume: false

gpt-5-2-high:
  command: "codex exec --json --sandbox danger-full-access --config 'reasoning_effort=high' --model gpt-5.2-codex -"
  timeout: 1800
  supports_resume: false

gemini-flash:
  command: "gemini --output-format json --approval-mode yolo --model gemini-3-flash-preview"
  resume: "gemini --output-format json --approval-mode yolo --resume {session_id} --model gemini-3-flash-preview"
  timeout: 1800
  supports_resume: true

gemini-pro:
  command: "gemini --output-format json --approval-mode yolo --model gemini-3-pro-preview"
  resume: "gemini --output-format json --approval-mode yolo --resume {session_id} --model gemini-3-pro-preview"
  timeout: 1800
  supports_resume: true
```

### 3.2 Layer 2: Profiles

Role → Provider mappings. Reusable across activities.

```yaml
thorough:
  refiner: gpt-5-2
  planner: claude-opus-4-5-20251101-ultrathink
  reviewer: gpt-5-2-high
  coder: claude-opus-4-5-20251101
  fixer: claude-opus-4-5-20251101
  analyzer: gpt-5-2-codex-High
  reporter: claude-sonnet-4-5-20250929
  writer: claude-opus-4-5-20251101
  runner: local  # special: runs locally, not AI

fast:
  refiner: null  # skip
  planner: gemini-flash
  reviewer: gemini-flash
  coder: gemini-flash
  fixer: gemini-flash
  analyzer: gemini-flash
  reporter: gemini-flash
  writer: gemini-flash
  runner: local

balanced:
  refiner: null
  planner: claude-sonnet-4-5-20250929
  reviewer: codex-low
  coder: claude-sonnet-4-5-20250929
  fixer: claude-sonnet-4-5-20250929
  analyzer: codex-low
  reporter: claude-sonnet-4-5-20250929
  writer: claude-sonnet-4-5-20250929
  runner: local

budget:
  refiner: null
  planner: gemini-flash
  reviewer: gemini-flash
  coder: gemini-flash
  fixer: gemini-flash
  analyzer: gemini-flash
  reporter: gemini-flash
  writer: gemini-flash
  runner: local
```

### 3.3 Layer 3: Recipes

Activity + Profile + Settings. The full package.

```yaml
thorough-plan:
  description: "High-quality planning with requirement refinement"
  activity: plan
  profile: thorough
  loops: 3
  output: "docs/plans/{slug}.md"

fast-plan:
  description: "Quick iteration planning"
  activity: plan
  profile: fast
  loops: 2
  output: "docs/plans/{slug}.md"

thorough-implement:
  description: "Careful implementation with thorough review"
  activity: implement
  profile: thorough
  loops: 5

fast-implement:
  description: "Rapid implementation"
  activity: implement
  profile: fast
  loops: 3

quick-review:
  description: "Fast code review"
  activity: review
  profile: fast
  loops: 1
```

---

## 4. Prompt System

### 4.1 Matrix Structure

Prompts are keyed by: `{activity}.{provider_family}.{stage}`

Provider families: `claude`, `codex`, `gemini`, `gpt` (non-codex OpenAI)

```
plan.claude.refine
plan.claude.initial
plan.claude.continue
plan.claude.review

plan.codex.refine
plan.codex.initial
plan.codex.continue
plan.codex.review

plan.gemini.refine
plan.gemini.initial
plan.gemini.continue
plan.gemini.review

plan.gpt.refine
plan.gpt.initial
plan.gpt.continue
plan.gpt.review

implement.claude.initial
implement.claude.code
implement.claude.review
implement.claude.fix
...
```

### 4.2 Variables

Standard variables available in all prompts:

```
{requirement}      - original task description
{output_path}      - where to save output
{plan_path}        - path to plan document
{spec_path}        - path to spec document (alias for plan_path)
{target_path}      - directory being modified
{findings}         - reviewer findings from previous step
{current_plan}     - contents of current plan (for stateless providers)
{current_code}     - contents of current code (for stateless providers)
{document}         - generic document contents
{session_id}       - for resume-capable providers
{loop_number}      - current iteration (1, 2, 3...)
{max_loops}        - total iterations configured
{slug}             - slugified version of requirement (for filenames)
```

### 4.3 Example Prompts

**Claude (XML-structured, not aggressive):**

```xml
<!-- plan.claude.initial -->
<context>
You are creating an architectural and implementation plan.
Take your time. Be thorough. Think deeply before writing.
</context>

<requirement>
{requirement}
</requirement>

<instructions>
1. Analyze the codebase to understand current structure
2. Design a comprehensive plan addressing the requirement
3. Include implementation steps, dependencies, risks
4. Save the plan to: {output_path}
</instructions>

<output_format>
After saving, respond with ONLY:
- The file path where saved
- 2-3 sentence summary
Do NOT output the full plan to console.
</output_format>
```

```xml
<!-- plan.claude.continue -->
<context>
A reviewer analyzed your plan and found issues.
Address their feedback thoughtfully.
</context>

<feedback>
{findings}
</feedback>

<current_plan>
{current_plan}
</current_plan>

<instructions>
Update the plan at {output_path} to address:
- Errors identified
- Omissions noted
- Clarifications needed

Respond with:
- Issues addressed
- Brief summary of changes
- Any items not addressed (with rationale)
</instructions>
```

**Codex/GPT (structured, direct):**

```
# plan.codex.initial

TASK: Create implementation plan
REQUIREMENT: {requirement}
OUTPUT: {output_path}

Steps:
1. Analyze codebase structure
2. Draft comprehensive plan
3. Save to output path

Be thorough. Check dependencies. Identify risks.

After saving, output only:
- File path
- 2-3 sentence summary
```

```
# plan.codex.review

REVIEW: {plan_path}

Analyze against codebase for:

1. ERRORS
   - Factual mistakes
   - Wrong assumptions about code
   - Internal contradictions

2. OMISSIONS
   - Missing steps
   - Overlooked dependencies
   - Gaps in test coverage

3. UNCLEAR
   - Ambiguous language
   - Undefined terms

4. OPTIMIZATIONS
   - Better approaches
   - Existing patterns to reuse

Format each finding:
- Category
- Location
- Issue
- Suggested fix
```

**Gemini (conversational, clear):**

```
# plan.gemini.initial

I need you to create an implementation plan.

Here's what I want to build:
{requirement}

Please:
1. Look through the codebase first
2. Create a thorough plan with steps, dependencies, and risks
3. Save it to {output_path}

When done, just tell me where you saved it and give me a quick summary.
```

---

## 5. Data Model (SQLite)

### 5.1 Schema

```sql
-- Provider configurations (L1)
CREATE TABLE providers (
    name TEXT PRIMARY KEY,
    family TEXT NOT NULL,              -- claude, codex, gemini, gpt
    command TEXT NOT NULL,
    resume_command TEXT,               -- null if doesn't support resume
    timeout_seconds INTEGER DEFAULT 1800,
    supports_resume BOOLEAN DEFAULT FALSE,
    env_json TEXT,                     -- JSON object of env vars
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Role → Provider mappings (L2)
CREATE TABLE profiles (
    name TEXT PRIMARY KEY,
    description TEXT,
    refiner TEXT REFERENCES providers(name),
    planner TEXT REFERENCES providers(name),
    reviewer TEXT REFERENCES providers(name),
    coder TEXT REFERENCES providers(name),
    fixer TEXT REFERENCES providers(name),
    analyzer TEXT REFERENCES providers(name),
    reporter TEXT REFERENCES providers(name),
    writer TEXT REFERENCES providers(name),
    runner TEXT,                        -- 'local' or provider name
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Recipes (L3)
CREATE TABLE recipes (
    name TEXT PRIMARY KEY,
    description TEXT,
    activity TEXT NOT NULL,            -- plan, implement, review, test
    profile TEXT NOT NULL REFERENCES profiles(name),
    loops INTEGER DEFAULT 3,
    output_template TEXT,              -- e.g., "docs/plans/{slug}.md"
    input_template TEXT,               -- for activities that take input
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Prompt templates
CREATE TABLE prompts (
    id INTEGER PRIMARY KEY,
    activity TEXT NOT NULL,            -- plan, implement, review, test
    family TEXT NOT NULL,              -- claude, codex, gemini, gpt
    stage TEXT NOT NULL,               -- initial, continue, review, refine, etc.
    template TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(activity, family, stage)
);

-- Run history
CREATE TABLE runs (
    id INTEGER PRIMARY KEY,
    activity TEXT NOT NULL,
    recipe TEXT REFERENCES recipes(name),
    profile TEXT REFERENCES profiles(name),
    task TEXT NOT NULL,                -- the requirement/input
    input_path TEXT,                   -- for implement, test
    output_path TEXT,
    loops_configured INTEGER,
    loops_completed INTEGER,
    status TEXT,                       -- running, completed, failed, cancelled
    started_at TIMESTAMP,
    finished_at TIMESTAMP,
    total_tokens_in INTEGER,
    total_tokens_out INTEGER,
    total_cost_cents INTEGER,
    error_message TEXT
);

-- Individual interactions within a run
CREATE TABLE interactions (
    id INTEGER PRIMARY KEY,
    run_id INTEGER REFERENCES runs(id),
    loop_number INTEGER,
    step_name TEXT,                    -- REFINE, PLAN, REVIEW, CODE, FIX, etc.
    role TEXT,                         -- refiner, planner, reviewer, etc.
    provider TEXT REFERENCES providers(name),
    prompt TEXT,
    response TEXT,
    tokens_in INTEGER,
    tokens_out INTEGER,
    cost_cents INTEGER,
    duration_ms INTEGER,
    session_id TEXT,                   -- for resume-capable providers
    success BOOLEAN,
    error_message TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Draft edits (for editor flow)
CREATE TABLE drafts (
    entity_type TEXT NOT NULL,         -- provider, profile, recipe, prompt
    entity_key TEXT NOT NULL,          -- name or activity.family.stage
    content TEXT NOT NULL,
    original_content TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (entity_type, entity_key)
);

-- Indexes
CREATE INDEX idx_runs_activity ON runs(activity);
CREATE INDEX idx_runs_recipe ON runs(recipe);
CREATE INDEX idx_runs_status ON runs(status);
CREATE INDEX idx_runs_started ON runs(started_at);
CREATE INDEX idx_interactions_run ON interactions(run_id);
CREATE INDEX idx_prompts_lookup ON prompts(activity, family, stage);
```

### 5.2 Default Data

On `aeo-crucible init`, create an empty DB (schema+migrations only); users populate configuration via import/export and registry edit commands.

---

## 6. Runtime Output Format

### 6.1 Standard Output

```
┌ Jan 5 2:32pm - [1/3] REFINE  gpt-5-2
│ 
│ Clarifying requirements...
│ 
│ ✓ Refined: "Add Gemini CLI provider with symmetric config support,
│   resume capability, and provider-specific prompt templates"

┌ Jan 5 2:33pm - [1/3] PLAN  claude-opus-4-5-20251101-ultrathink
│ 
│ Creating architectural plan...
│ 
│ > Analyzing codebase structure
│ > Identifying provider patterns
│ > Drafting implementation steps
│ 
│ ✓ Saved docs/plans/add-gemini.md
│ 
│ Summary: Comprehensive plan for Gemini integration including
│ provider abstraction, config schema, and prompt templates.

┌ Jan 5 2:38pm - [1/3] REVIEW  gpt-5-2-high
│ 
│ ERRORS
│   P1: Missing session_id handling for resume flow
│   
│ OMISSIONS
│   P2: No error handling for Gemini CLI failures
│   P2: Missing timeout configuration
│ 
│ OPTIMIZATIONS
│   Consider reusing existing provider base class

┌ Jan 5 2:41pm - [1/3] PLAN  claude-opus-4-5-20251101-ultrathink
│ 
│ Addressing feedback...
│ 
│ ✓ Updated docs/plans/add-gemini.md
│ 
│ Addressed:
│   ✓ P1: Added session_id handling
│   ✓ P2: Added error handling section
│   ✓ P2: Added timeout config

┌ Jan 5 2:45pm - [2/3] REVIEW  gpt-5-2-high
│ 
│ OPTIMIZATIONS
│   Minor: Consider adding retry logic
│ 
│ No blocking issues found.

┌ Jan 5 2:47pm - ✓ Complete
│ 
│ Loops: 2/3 (converged early)
│ Output: docs/plans/add-gemini.md
│ Time: 15m 12s
```

### 6.2 Status Line (bottom)

During run:
```
                                                                   auto-scroll
```

After completion:
```
✓ docs/plans/add-gemini.md                                    2/3 loops  15m12s
```

---

## 7. Editor Workflow

### 7.1 Flow

```
aeo-crucible profiles edit thorough
         │
         ▼
    Check drafts table
         │
    ┌────┴────┐
    │         │
  exists    none
    │         │
    ▼         ▼
  Prompt:   Export from db
  [R]esume  Write to temp
  [D]iscard Open $EDITOR
  [V]diff       │
    │           │
    ▼           ▼
  choice    Wait for exit
    │           │
    └─────┬─────┘
          ▼
    Read temp file
    Diff against original
          │
    ┌─────┴─────┐
    │           │
 changed    unchanged
    │           │
    ▼           ▼
 Validate    "No changes"
    │         Done
 ┌──┴──┐
 │     │
valid invalid
 │     │
 ▼     ▼
Save   Show error
Done   [R]e-edit?
       [D]iscard?
```

### 7.2 Validation Rules

**Providers:**
- `name`: required, unique
- `command`: required, non-empty
- `family`: required, one of [claude, codex, gemini, gpt]
- `timeout`: positive integer

**Profiles:**
- `name`: required, unique
- At least one role must be assigned
- All assigned roles must reference valid providers

**Recipes:**
- `name`: required, unique
- `activity`: required, one of [plan, implement, review, test]
- `profile`: required, must exist
- `loops`: positive integer

**Prompts:**
- `template`: required, non-empty
- Must contain appropriate variables for the stage

---

## 8. Migration from Current State

### 8.1 Current State

- Single Python file: `legacy/plan-review-loop.py` (1162 lines)
- Single YAML config: `legacy/plan-review-loop.yaml` (180+ lines)
- Supports: Claude, Codex, Gemini as planner/reviewer
- Has: Provider abstraction, session handling, Rich output

### 8.2 Migration Steps

**Phase 1: Restructure**
1. Create package structure per scaffold
2. Extract providers to `aeo_crucible/providers/`
3. Extract config models to `aeo_crucible/config/`
4. Extract CLI to `aeo_crucible/cli.py`
5. Extract orchestrator to `aeo_crucible/orchestrator.py`
6. Keep functionality identical

**Phase 2: SQLite Backend**
1. Create `aeo_crucible/db/` module
2. Implement schema
3. Create migration tool: `aeo-crucible import-yaml old.yaml`
4. Add CRUD operations for all entities

**Phase 3: New CLI**
1. Implement all commands per spec
2. Add editor workflow with draft handling
3. Add export/import

**Phase 4: Recipes & Activities**
1. Implement fixed activity workflows
2. Add recipe layer
3. Create default recipes
4. Interactive recipe builder

**Phase 5: History & Stats**
1. Implement run/interaction logging
2. Add history commands
3. Add stats aggregation
4. Add suggest/analyze commands

**Phase 6: Prompt Matrix**
1. Implement prompt lookup by activity.family.stage
2. Create optimized prompts for each combination
3. Add prompt editing workflow

**Phase 7: Output Polish**
1. Implement new output format (brackets, timestamps)
2. Add auto-scroll indicator
3. Clean up Rich formatting

---

## 9. File Structure

```
aeo-crucible/
├── pyproject.toml
├── Makefile
├── README.md
├── LICENSE
│
├── aeo_crucible/
│   ├── __init__.py
│   ├── cli.py                    # Typer app, all commands
│   ├── orchestrator.py           # Activity execution engine
│   │
│   ├── activities/
│   │   ├── __init__.py
│   │   ├── base.py               # Activity base class
│   │   ├── plan.py
│   │   ├── implement.py
│   │   ├── review.py
│   │   └── test.py
│   │
│   ├── providers/
│   │   ├── __init__.py
│   │   ├── base.py               # Provider base class
│   │   ├── claude.py
│   │   ├── codex.py
│   │   ├── gemini.py
│   │   └── gpt.py
│   │
│   ├── db/
│   │   ├── __init__.py
│   │   ├── schema.py             # Table definitions
│   │   ├── migrations.py         # Schema migrations
│   │   ├── providers.py          # Provider CRUD
│   │   ├── profiles.py           # Profile CRUD
│   │   ├── recipes.py            # Recipe CRUD
│   │   ├── prompts.py            # Prompt CRUD
│   │   ├── runs.py               # Run/interaction logging
│   │   └── drafts.py             # Editor draft handling
│   │
│   ├── config/
│   │   ├── __init__.py
│   │   ├── defaults.py           # Default providers, profiles, etc.
│   │   └── migrate.py            # YAML → SQLite migration
│   │
│   ├── editor/
│   │   ├── __init__.py
│   │   └── workflow.py           # $EDITOR integration
│   │
│   ├── output/
│   │   ├── __init__.py
│   │   └── console.py            # Rich output formatting
│   │
│   └── stats/
│       ├── __init__.py
│       ├── aggregator.py         # Stats computation
│       └── analyzer.py           # Run analysis
│
├── scripts/
│   ├── make_dev.py
│   ├── make_build.py
│   ├── make_test.py
│   ├── make_lint.py
│   └── make_release.py
│
├── tests/
│   ├── conftest.py
│   ├── test_cli.py
│   ├── test_providers.py
│   ├── test_activities.py
│   └── test_db.py
│
└── docs/
    └── plans/
```

---

## 10. Implementation Priority

### Must Have (Phase 1-3)
- [ ] Package restructure
- [ ] SQLite backend
- [ ] Core CLI commands: plan, implement
- [ ] Provider, profile, recipe CRUD
- [ ] Editor workflow
- [ ] Basic history

### Should Have (Phase 4-5)
- [ ] All activities (review, test)
- [ ] Recipe builder
- [ ] Stats commands
- [ ] Export/import

### Nice to Have (Phase 6-7)
- [ ] Full prompt matrix optimization
- [ ] suggest/analyze commands
- [ ] Output polish
- [ ] Community recipe sharing

---

## Appendix A: CLI Help Text

```
$ aeo-crucible --help

Usage: aeo-crucible <command> [options]

Commands:
  plan        Create a plan/spec document
  implement   Generate code from a spec
  review      Review files/directories
  test        Write and run tests

  providers   Manage provider configurations
  profiles    Manage role→provider mappings
  recipes     Manage activity+profile bundles
  prompts     Manage prompt templates

  history     View run history
  stats       View statistics
  suggest     Get optimization recommendations
  show        View run details
  rerun       Re-execute a previous run
  touch       Inject prompt into last run

  init        Initialize aeo-crucible DB
  doctor      Check system health
  export      Export config to YAML
  import      Import config from YAML

Options:
  -h, --help     Show this help
  -v, --version  Show version

Run 'aeo-crucible <command> --help' for command-specific help.
```

---

## Appendix B: Example Session

```bash
# First time setup
$ aeo-crucible init
✓ Created ~/.config/aeo-crucible/aeo-crucible.db (empty)

Ready to go! Import config, then run:
$ aeo-crucible import-yaml ./legacy/plan-review-loop.yaml
$ aeo-crucible plan "your task here" --recipe plan-review-loop

# Check what's available
$ aeo-crucible recipes list
  plan-review-loop  activity: plan  profile: plan-review-loop  loops: 10

# Run a planning session
$ aeo-crucible plan "Add retry logic to all provider calls" --recipe plan-review-loop

┌ Jan 5 2:32pm - [1/3] REFINE  gpt-5-2
│ 
│ ✓ Refined requirements...

┌ Jan 5 2:33pm - [1/3] PLAN  claude-opus-4-5-20251101-ultrathink
│ 
│ > Analyzing provider implementations
│ > Designing retry strategy
│ 
│ ✓ Saved docs/plans/add-retry-logic.md

┌ Jan 5 2:38pm - [1/3] REVIEW  gpt-5-2-high
│ 
│ OMISSIONS
│   P2: No backoff strategy specified
│   
│ Otherwise looks good.

┌ Jan 5 2:41pm - [1/3] PLAN  claude-opus-4-5-20251101-ultrathink
│ 
│ ✓ Updated with exponential backoff

┌ Jan 5 2:44pm - ✓ Complete
│ 
│ Output: docs/plans/add-retry-logic.md
│ Loops: 1/3 (converged)
│ Time: 12m 8s

# Check history
$ aeo-crucible history --last 3
  #47  plan   thorough-plan  "Add retry logic..."  ✓  12m   Jan 5 2:44pm
  #46  impl   fast-impl      "Fix provider bug"    ✓   8m   Jan 5 1:22pm
  #45  plan   fast-plan      "Quick prototype"     ✓   4m   Jan 5 11:30am

# View stats
$ aeo-crucible stats --by-recipe
  thorough-plan   12 runs   94% success   $0.85 avg   11m avg
  fast-plan       28 runs   82% success   $0.08 avg    3m avg
  thorough-impl    8 runs   88% success   $1.20 avg   18m avg
```
