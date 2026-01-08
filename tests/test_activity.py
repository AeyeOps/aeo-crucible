"""Activity engine tests."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from aeo_crucible.db import ensure_db
from aeo_crucible.models import ProfileSlotRecord
from aeo_crucible.orchestrator import ActivityEngine, PlanReviewActivity
from aeo_crucible.unit_of_work import UnitOfWork


def test_plan_review_activity_local_runner(tmp_path: Path) -> None:
    db_path = tmp_path / "aeo.db"
    conn = ensure_db(db_path)
    with UnitOfWork(conn) as uow:
        provider = uow.providers.upsert("local", "local_runner", {}, None)
        planner_config = {"responses": ["plan-v1", "plan-v2"], "echo": False}
        reviewer_config = {"responses": ["review-notes"], "echo": False}
        planner_role = uow.roles.upsert(
            name="planner-local",
            provider_id=provider.id,
            prompt_family=None,
            config=planner_config,
            timeout_seconds=None,
            supports_resume=False,
        )
        reviewer_role = uow.roles.upsert(
            name="reviewer-local",
            provider_id=provider.id,
            prompt_family=None,
            config=reviewer_config,
            timeout_seconds=None,
            supports_resume=False,
        )
        profile = uow.profiles.upsert("local-profile", description=None)
        uow.profile_slots.replace_slots(
            profile.id,
            [
                ProfileSlotRecord(profile_id=profile.id, slot_name="planner", role_preset_id=planner_role.id),
                ProfileSlotRecord(profile_id=profile.id, slot_name="reviewer", role_preset_id=reviewer_role.id),
            ],
        )
        uow.recipes.upsert(
            name="local-recipe",
            activity="plan",
            profile_id=profile.id,
            loops=1,
            output_template="plan.md",
            default_cwd=str(tmp_path),
        )
        uow.prompts.upsert(
            activity="plan",
            slot_name="planner",
            stage="initial",
            template="Plan {requirement} -> {output_path}",
        )
        uow.prompts.upsert(
            activity="plan",
            slot_name="planner",
            stage="continue",
            template="Refine {reviewer_findings} -> {output_path} {current_plan}",
        )
        uow.prompts.upsert(
            activity="plan",
            slot_name="reviewer",
            stage="review",
            template="Review {plan_path}",
        )

    engine = ActivityEngine(db_path)
    result = engine.run(
        activity=PlanReviewActivity(),
        recipe_name="local-recipe",
        input_text="Build something",
        output_override=None,
        loops_override=None,
        cwd_override=tmp_path,
        touch_up_text=None,
        input_path=None,
        images=None,
        stream_override=None,
    )

    assert result.loops_completed == 1
    plan_path = tmp_path / "plan.md"
    assert plan_path.exists()
    assert plan_path.read_text(encoding="utf-8") == "plan-v2"


def test_artifact_dir_uses_db_parent(tmp_path: Path) -> None:
    db_root = tmp_path / "dbstore"
    db_root.mkdir()
    work_dir = tmp_path / "workdir"
    work_dir.mkdir()
    db_path = db_root / "aeo.db"
    conn = ensure_db(db_path)
    with UnitOfWork(conn) as uow:
        provider = uow.providers.upsert("local", "local_runner", {}, None)
        planner_role = uow.roles.upsert(
            name="planner-local",
            provider_id=provider.id,
            prompt_family=None,
            config={"responses": ["plan-v1"], "echo": False},
            timeout_seconds=None,
            supports_resume=False,
        )
        reviewer_role = uow.roles.upsert(
            name="reviewer-local",
            provider_id=provider.id,
            prompt_family=None,
            config={"responses": ["review"], "echo": False},
            timeout_seconds=None,
            supports_resume=False,
        )
        profile = uow.profiles.upsert("local-profile", description=None)
        uow.profile_slots.replace_slots(
            profile.id,
            [
                ProfileSlotRecord(profile_id=profile.id, slot_name="planner", role_preset_id=planner_role.id),
                ProfileSlotRecord(profile_id=profile.id, slot_name="reviewer", role_preset_id=reviewer_role.id),
            ],
        )
        uow.recipes.upsert(
            name="local-recipe",
            activity="plan",
            profile_id=profile.id,
            loops=1,
            output_template="plan.md",
            default_cwd=str(work_dir),
        )
        uow.prompts.upsert(
            activity="plan",
            slot_name="planner",
            stage="initial",
            template="Plan {requirement} -> {output_path}",
        )
        uow.prompts.upsert(
            activity="plan",
            slot_name="planner",
            stage="continue",
            template="Refine {reviewer_findings} -> {output_path} {current_plan}",
        )
        uow.prompts.upsert(
            activity="plan",
            slot_name="reviewer",
            stage="review",
            template="Review {plan_path}",
        )

    engine = ActivityEngine(db_path)
    result = engine.run(
        activity=PlanReviewActivity(),
        recipe_name="local-recipe",
        input_text="Build something",
        output_override=None,
        loops_override=None,
        cwd_override=work_dir,
        touch_up_text=None,
        input_path=None,
        images=None,
        stream_override=None,
    )
    artifact_dir = Path(result.artifact_dir)
    assert artifact_dir.parent == db_root / "runs"


def test_recipe_requires_explicit_selection_when_multiple(tmp_path: Path) -> None:
    db_path = tmp_path / "aeo.db"
    conn = ensure_db(db_path)
    with UnitOfWork(conn) as uow:
        profile = uow.profiles.upsert("multi-profile", description=None)
        uow.recipes.upsert(
            name="recipe-one",
            activity="plan",
            profile_id=profile.id,
            loops=1,
            output_template="plan.md",
            default_cwd=str(tmp_path),
        )
        uow.recipes.upsert(
            name="recipe-two",
            activity="plan",
            profile_id=profile.id,
            loops=1,
            output_template="plan.md",
            default_cwd=str(tmp_path),
        )
    engine = ActivityEngine(db_path)
    with pytest.raises(ValueError, match="Multiple recipes"):
        engine.run(
            activity=PlanReviewActivity(),
            recipe_name=None,
            input_text="Need a plan",
            output_override=None,
            loops_override=None,
            cwd_override=tmp_path,
            touch_up_text=None,
            input_path=None,
            images=None,
            stream_override=None,
        )


def test_plan_run_persists_failed_status(tmp_path: Path) -> None:
    db_path = tmp_path / "aeo.db"
    conn = ensure_db(db_path)
    stub_path = (Path("tests") / "fixtures" / "stub_fail.py").resolve()
    with UnitOfWork(conn) as uow:
        cli_provider = uow.providers.upsert("cli-provider", "claude_cli", {}, None)
        local_provider = uow.providers.upsert("local-provider", "local_runner", {}, None)
        planner_role = uow.roles.upsert(
            name="planner-cli",
            provider_id=cli_provider.id,
            prompt_family=None,
            config={"command_template": f"{sys.executable} {stub_path}", "resume_template": None, "env": {}},
            timeout_seconds=5,
            supports_resume=False,
        )
        reviewer_role = uow.roles.upsert(
            name="reviewer-local",
            provider_id=local_provider.id,
            prompt_family=None,
            config={"responses": ["review"], "echo": False},
            timeout_seconds=None,
            supports_resume=False,
        )
        profile = uow.profiles.upsert("failure-profile", description=None)
        uow.profile_slots.replace_slots(
            profile.id,
            [
                ProfileSlotRecord(profile_id=profile.id, slot_name="planner", role_preset_id=planner_role.id),
                ProfileSlotRecord(profile_id=profile.id, slot_name="reviewer", role_preset_id=reviewer_role.id),
            ],
        )
        uow.recipes.upsert(
            name="failure-recipe",
            activity="plan",
            profile_id=profile.id,
            loops=1,
            output_template="plan.md",
            default_cwd=str(tmp_path),
        )
        uow.prompts.upsert(
            activity="plan",
            slot_name="planner",
            stage="initial",
            template="Plan {requirement} -> {output_path}",
        )
        uow.prompts.upsert(
            activity="plan",
            slot_name="planner",
            stage="continue",
            template="Refine {reviewer_findings} -> {output_path} {current_plan}",
        )
        uow.prompts.upsert(
            activity="plan",
            slot_name="reviewer",
            stage="review",
            template="Review {plan_path}",
        )

    engine = ActivityEngine(db_path)
    with pytest.raises(RuntimeError):
        engine.run(
            activity=PlanReviewActivity(),
            recipe_name="failure-recipe",
            input_text="Break",
            output_override=None,
            loops_override=None,
            cwd_override=tmp_path,
            touch_up_text=None,
            input_path=None,
            images=None,
            stream_override=None,
        )

    conn_check = ensure_db(db_path)
    run_row = conn_check.execute("SELECT id, status FROM runs ORDER BY id DESC LIMIT 1").fetchone()
    assert run_row is not None
    assert run_row["status"] == "failed"
    interactions = conn_check.execute(
        "SELECT success FROM interactions WHERE run_id = ? ORDER BY id", (run_row["id"],)
    ).fetchall()
    assert len(interactions) == 1
    assert interactions[0]["success"] == 0


def test_cli_provider_does_not_overwrite_plan(tmp_path: Path) -> None:
    db_path = tmp_path / "aeo.db"
    conn = ensure_db(db_path)
    stub_path = (Path("tests") / "fixtures" / "stub_cli_summary.py").resolve()
    with UnitOfWork(conn) as uow:
        cli_provider = uow.providers.upsert("cli-provider", "codex_cli", {}, None)
        local_provider = uow.providers.upsert("local-provider", "local_runner", {}, None)
        planner_role = uow.roles.upsert(
            name="planner-cli",
            provider_id=cli_provider.id,
            prompt_family=None,
            config={
                "command_template": f"{sys.executable} {stub_path} --json",
                "resume_template": f"{sys.executable} {stub_path} --json",
                "env": {},
            },
            timeout_seconds=10,
            supports_resume=True,
        )
        reviewer_role = uow.roles.upsert(
            name="reviewer-local",
            provider_id=local_provider.id,
            prompt_family=None,
            config={"responses": ["review"], "echo": False},
            timeout_seconds=None,
            supports_resume=False,
        )
        profile = uow.profiles.upsert("summary-profile", description=None)
        uow.profile_slots.replace_slots(
            profile.id,
            [
                ProfileSlotRecord(profile_id=profile.id, slot_name="planner", role_preset_id=planner_role.id),
                ProfileSlotRecord(profile_id=profile.id, slot_name="reviewer", role_preset_id=reviewer_role.id),
            ],
        )
        uow.recipes.upsert(
            name="summary-recipe",
            activity="plan",
            profile_id=profile.id,
            loops=1,
            output_template="plan.md",
            default_cwd=str(tmp_path),
        )
        uow.prompts.upsert(
            activity="plan",
            slot_name="planner",
            stage="initial",
            template="Plan {requirement} -> {output_path}\nSave the plan document to: {output_path}",
        )
        uow.prompts.upsert(
            activity="plan",
            slot_name="planner",
            stage="continue",
            template="Refine {reviewer_findings} -> {output_path} {current_plan}\nUpdate the plan at {output_path}",
        )
        uow.prompts.upsert(
            activity="plan",
            slot_name="reviewer",
            stage="review",
            template="Review {plan_path}",
        )

    engine = ActivityEngine(db_path)
    result = engine.run(
        activity=PlanReviewActivity(),
        recipe_name="summary-recipe",
        input_text="Summarize",
        output_override=None,
        loops_override=None,
        cwd_override=tmp_path,
        touch_up_text=None,
        input_path=None,
        images=None,
        stream_override=None,
    )
    assert result.status == "completed"
    plan_path = tmp_path / "plan.md"
    assert plan_path.exists()
    assert plan_path.read_text(encoding="utf-8") == "PLAN_FILE"
