"""Activity engine tests."""

from __future__ import annotations

from pathlib import Path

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
