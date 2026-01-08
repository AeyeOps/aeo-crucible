# Review Findings Remediation Plan

## Context
- Source: Codex thread review findings (2026-01-08)
- Mode: MODE=both
- Scope: Close findings for recipe selection, run inputs, artifact dir location, and audit metadata schema

## Milestones

### M1 - Verification Pass
- Objective: Verify fixes in an environment where the package is importable.
- Findings covered: F-001, F-002, F-003, F-004
- Tasks (ordered):
  1. Ensure the package is importable (for example, `pip install -e .` or set `PYTHONPATH=/opt/aeo/aeo-crucible`).
  2. Run `pytest tests/test_activity.py::test_artifact_dir_uses_db_parent tests/test_activity.py::test_recipe_requires_explicit_selection_when_multiple tests/test_db.py`.
  3. Re-run the review command (`/review` or equivalent) to confirm no new P0/P1 findings.
- Repo touch points: none (verification only).
- Verification steps: targeted pytest run passes.
- Rollback/feature flag notes: not applicable.

## Definition of Done
- All findings are resolved in code and validated by the verification steps above.
