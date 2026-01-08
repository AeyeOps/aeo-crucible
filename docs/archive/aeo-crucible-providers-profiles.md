# aeo-crucible: Providers & Profiles Configuration
# Based on community research (January 2026)

---

## PROVIDERS (Layer 1)

Research-backed CLI configurations for each model variant.

```yaml
# ~/.config/aeo-crucible/providers.yaml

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
    - Figma mockups → code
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

## PROFILES (Layer 2)

Role → Provider mappings based on research-proven combinations.

```yaml
# ~/.config/aeo-crucible/profiles.yaml

# ============================================================================
# RESEARCH-PROVEN PROFILES
# Based on community consensus from January 2026 research
# ============================================================================

# ----------------------------------------------------------------------------
# THOROUGH: Best quality, proven workflow
# "Plan → Implement → Verify" multi-model strategy (overwhelming consensus)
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

## RECIPES (Layer 3)

Pre-built activity configurations.

```yaml
# ~/.config/aeo-crucible/recipes.yaml

# ============================================================================
# PLANNING RECIPES
# ============================================================================

thorough-plan:
  description: "Highest quality planning. Refine → Plan → Review loop."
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

## QUICK REFERENCE

### When to use what:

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

### Model strengths:

| Model | Best For | Avoid For |
|-------|----------|-----------|
| Claude Opus | Planning, reasoning, verification | - |
| Claude Sonnet | Cost-effective implementation | Complex planning |
| Codex xHigh | Algorithm implementation, autonomous | Planning, verification |
| GPT-5.2 High | Verification, refinement | Implementation |
| Gemini Pro | Massive context, visual/UI | Algorithms |
| Gemini Flash | Quick iteration, budget | Complex reasoning |
