"""Parity tests comparing legacy loop with new engine using stubs."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from aeo_crucible.db import ensure_db
from aeo_crucible.orchestrator import ActivityEngine, PlanReviewActivity
from aeo_crucible.unit_of_work import UnitOfWork
from aeo_crucible.yaml_import import import_yaml


def _write_stub_yaml(path: Path, working_dir: Path, stub_path: Path) -> None:
    content = f"""
loop_count: 1
working_directory: "{working_dir}"
request:
  description: "Test request"
  output_path: "plan.md"
planner:
  type: "codex"
  claude:
    command_template: "python {stub_path} --json"
    resume_template: "python {stub_path} --json"
    timeout_seconds: 60
  codex:
    command_template: "python {stub_path} --json"
    resume_template: "python {stub_path} --json"
    timeout_seconds: 60
  gemini:
    command_template: "python {stub_path} --json"
    resume_template: "python {stub_path} --json"
    timeout_seconds: 60
reviewer:
  type: "codex"
  claude:
    command_template: "python {stub_path} --json"
    timeout_seconds: 60
  codex:
    command_template: "python {stub_path} --json"
    resume_template: "python {stub_path} --json"
    timeout_seconds: 60
  gemini:
    command_template: "python {stub_path} --json"
    timeout_seconds: 60
prompts:
  claude_initial: |
    Create plan for {{requirement}}
    Save the plan document to: {{output_path}}
  claude_continue: |
    Update the plan at {{output_path}}
    {{reviewer_findings}}
    {{current_plan}}
  codex_review: |
    Review the uncommitted plan document at: {{plan_path}}
"""
    path.write_text(content.strip() + "\n", encoding="utf-8")


def test_parity_with_stub(tmp_path: Path) -> None:
    legacy_dir = tmp_path / "legacy"
    legacy_dir.mkdir()

    # Copy legacy script into temp dir
    shutil.copy(Path("legacy") / "plan-review-loop.py", legacy_dir / "plan-review-loop.py")

    # Write stub config and stub CLI
    stub_path = (Path("tests") / "fixtures" / "stub_codex.py").resolve()
    yaml_path = legacy_dir / "plan-review-loop.yaml"
    _write_stub_yaml(yaml_path, legacy_dir, stub_path)

    # Run legacy loop
    result = subprocess.run(
        ["python", str(legacy_dir / "plan-review-loop.py")],
        cwd=str(legacy_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    legacy_plan = (legacy_dir / "plan.md").read_text(encoding="utf-8")

    # Run new engine with imported config
    db_path = tmp_path / "aeo.db"
    conn = ensure_db(db_path)
    with UnitOfWork(conn) as uow:
        import_yaml(yaml_path, uow)
    engine = ActivityEngine(db_path)
    new_result = engine.run(
        activity=PlanReviewActivity(),
        recipe_name="plan-review-loop",
        input_text="Test request",
        output_override=None,
        loops_override=None,
        cwd_override=legacy_dir,
        touch_up_text=None,
        input_path=None,
        images=None,
        stream_override=None,
    )
    assert new_result.status == "completed"
    new_plan = (legacy_dir / "plan.md").read_text(encoding="utf-8")

    assert legacy_plan == new_plan
