"""Import legacy YAML configuration into SQLite."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import yaml

from aeo_crucible.db import json_dumps
from aeo_crucible.editing import build_audit_context, redact_payload, summarize_diff
from aeo_crucible.models import ProfileSlotRecord
from aeo_crucible.schemas import ProviderType
from aeo_crucible.unit_of_work import UnitOfWork


class ImportResult:
    def __init__(self) -> None:
        self.warnings: list[str] = []
        self.errors: list[str] = []


def normalize_legacy_config(raw_config: dict[str, Any]) -> dict[str, Any]:
    if "reviewer" not in raw_config:
        codex_block = raw_config.get("codex", {})
        reviewer_block: dict[str, Any] = {
            "type": "codex" if codex_block else "claude",
            "claude": {},
            "codex": {},
            "gemini": {},
        }
        if codex_block and isinstance(codex_block, dict):
            reviewer_codex: dict[str, Any] = {}
            if "command_template" in codex_block:
                reviewer_codex["command_template"] = codex_block["command_template"]
            if "timeout_seconds" in codex_block:
                reviewer_codex["timeout_seconds"] = codex_block["timeout_seconds"]
            if "findings_marker" in codex_block:
                reviewer_codex["findings_marker"] = codex_block["findings_marker"]
            if "env" in codex_block:
                reviewer_codex["env"] = codex_block["env"]
            if reviewer_codex:
                reviewer_block["codex"] = reviewer_codex
        raw_config["reviewer"] = reviewer_block

    if "planner" not in raw_config:
        raw_config["planner"] = {"type": "claude", "claude": {}, "codex": {}, "gemini": {}}

    planner_block = raw_config["planner"]
    if not isinstance(planner_block, dict):
        planner_block = {"type": "claude", "claude": {}, "codex": {}, "gemini": {}}
        raw_config["planner"] = planner_block

    if "claude" not in planner_block or not planner_block["claude"]:
        top_level_claude = raw_config.get("claude", {})
        if top_level_claude:
            planner_claude: dict[str, Any] = {}
            if "command_template" in top_level_claude:
                planner_claude["command_template"] = top_level_claude["command_template"]
            if "resume_template" in top_level_claude:
                planner_claude["resume_template"] = top_level_claude["resume_template"]
            if "timeout_seconds" in top_level_claude:
                planner_claude["timeout_seconds"] = top_level_claude["timeout_seconds"]
            if planner_claude:
                planner_block["claude"] = planner_claude

    for key in ("codex", "gemini"):
        planner_block.setdefault(key, {})

    reviewer_block = raw_config.get("reviewer", {})
    if not isinstance(reviewer_block, dict):
        reviewer_block = {}
        raw_config["reviewer"] = reviewer_block
    for key in ("claude", "codex", "gemini"):
        reviewer_block.setdefault(key, {})

    return raw_config


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def _audit_change(
    uow: UnitOfWork,
    entity_type: str,
    entity_name: str,
    before_payload: dict[str, Any] | None,
    after_payload: dict[str, Any] | None,
    audit_context: dict[str, Any],
    source: str | None,
) -> None:
    before_json = json_dumps(redact_payload(before_payload)) if before_payload is not None else None
    after_json = json_dumps(redact_payload(after_payload)) if after_payload is not None else None
    diff_summary = summarize_diff(before_payload, after_payload)
    action = "create" if before_payload is None else "update"
    uow.audit_log.add(
        entity_type=entity_type,
        entity_name=entity_name,
        action=action,
        before_json=before_json,
        after_json=after_json,
        diff_summary=diff_summary,
        source=source,
        **audit_context,
    )


def import_yaml(path: Path, uow: UnitOfWork) -> ImportResult:
    result = ImportResult()
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        result.errors.append("YAML root must be a mapping")
        return result

    raw_config: dict[str, Any] = normalize_legacy_config(raw)
    file_hash = _hash_file(path)
    audit_metadata = {"source_path": str(path), "source_hash": file_hash}
    audit_context = build_audit_context(metadata=audit_metadata)
    source = f"import:{path}:{file_hash}"

    loop_count = raw_config.get("loop_count")
    working_directory = raw_config.get("working_directory")
    request = raw_config.get("request", {})
    if not isinstance(request, dict):
        request = {}
    output_path = request.get("output_path")

    if loop_count is None or working_directory is None or output_path is None:
        result.errors.append("Missing required loop_count/working_directory/request.output_path")
        return result

    if request.get("description"):
        result.warnings.append("request.description is not imported; use aeo-crucible plan instead")

    if isinstance(raw_config.get("output"), dict) and raw_config.get("output", {}).get("temp_directory"):
        result.warnings.append("output.temp_directory is not imported")
    if isinstance(raw_config.get("output"), dict) and raw_config.get("output", {}).get("colors"):
        result.warnings.append("output.colors is not imported")

    # Providers
    provider_records: dict[str, int] = {}
    for name, provider_type in (
        ("claude-cli", ProviderType.CLAUDE_CLI.value),
        ("codex-cli", ProviderType.CODEX_CLI.value),
        ("gemini-cli", ProviderType.GEMINI_CLI.value),
    ):
        existing_provider = uow.providers.get_by_name(name)
        provider_before_payload: dict[str, Any] | None = None
        if existing_provider:
            provider_before_payload = {
                "name": existing_provider.name,
                "type": existing_provider.type,
                "config": json.loads(existing_provider.config_json),
                "secret_ref": existing_provider.secret_ref,
            }
        provider_record = uow.providers.upsert(name=name, provider_type=provider_type, config={}, secret_ref=None)
        provider_records[name] = provider_record.id
        provider_after_payload: dict[str, Any] = {
            "name": name,
            "type": provider_type,
            "config": {},
            "secret_ref": None,
        }
        _audit_change(uow, "provider", name, provider_before_payload, provider_after_payload, audit_context, source)

    def _role_payload(
        block: dict[str, Any], include_findings_marker: bool = False
    ) -> tuple[dict[str, Any], int | None]:
        config: dict[str, Any] = {
            "command_template": block.get("command_template"),
            "resume_template": block.get("resume_template"),
            "env": block.get("env", {}),
        }
        if include_findings_marker:
            config["findings_marker"] = block.get("findings_marker")
        timeout = block.get("timeout_seconds")
        return config, timeout

    planner = raw_config.get("planner", {})
    if not isinstance(planner, dict):
        planner = {}
    reviewer = raw_config.get("reviewer", {})
    if not isinstance(reviewer, dict):
        reviewer = {}
    planner_type = planner.get("type")
    reviewer_type = reviewer.get("type")

    role_ids: dict[str, int] = {}

    def _ensure_block(name: str, block: dict[str, Any], required_fields: list[str]) -> None:
        missing = [field for field in required_fields if not block.get(field)]
        if missing:
            result.errors.append(f"Missing fields for {name}: {missing}")

    # Planner roles
    for provider_key, provider_name in (
        ("claude", "claude-cli"),
        ("codex", "codex-cli"),
        ("gemini", "gemini-cli"),
    ):
        block = planner.get(provider_key, {})
        if planner_type == provider_key:
            required_fields = ["command_template", "timeout_seconds"]
            if provider_key in {"claude", "codex", "gemini"}:
                required_fields.append("resume_template")
            _ensure_block(f"planner.{provider_key}", block, required_fields)
        if not block:
            continue
        config, timeout = _role_payload(block)
        supports_resume = bool(config.get("resume_template"))
        role_name = f"planner-{provider_key}"
        existing_role = uow.roles.get_by_name(role_name)
        planner_role_before_payload: dict[str, Any] | None = None
        if existing_role:
            provider = uow.providers.get_by_id(existing_role.provider_id)
            planner_role_before_payload = {
                "name": existing_role.name,
                "provider": provider.name if provider else None,
                "prompt_family": existing_role.prompt_family,
                "config": json.loads(existing_role.config_json),
                "timeout_seconds": existing_role.timeout_seconds,
                "supports_resume": bool(existing_role.supports_resume),
            }
        role_record = uow.roles.upsert(
            name=role_name,
            provider_id=provider_records[provider_name],
            prompt_family=None,
            config=config,
            timeout_seconds=timeout,
            supports_resume=supports_resume,
        )
        role_ids[role_name] = role_record.id
        role_after_payload = {
            "name": role_name,
            "provider": provider_name,
            "prompt_family": None,
            "config": config,
            "timeout_seconds": timeout,
            "supports_resume": supports_resume,
        }
        _audit_change(
            uow, "role_preset", role_name, planner_role_before_payload, role_after_payload, audit_context, source
        )

    # Reviewer roles
    for provider_key, provider_name, include_marker in (
        ("claude", "claude-cli", False),
        ("codex", "codex-cli", True),
        ("gemini", "gemini-cli", False),
    ):
        block = reviewer.get(provider_key, {})
        if reviewer_type == provider_key:
            required_fields = ["command_template", "timeout_seconds"]
            _ensure_block(f"reviewer.{provider_key}", block, required_fields)
        if not block:
            continue
        config, timeout = _role_payload(block, include_findings_marker=include_marker)
        supports_resume = bool(config.get("resume_template"))
        role_name = f"reviewer-{provider_key}"
        existing_role = uow.roles.get_by_name(role_name)
        reviewer_role_before_payload: dict[str, Any] | None = None
        if existing_role:
            provider = uow.providers.get_by_id(existing_role.provider_id)
            reviewer_role_before_payload = {
                "name": existing_role.name,
                "provider": provider.name if provider else None,
                "prompt_family": existing_role.prompt_family,
                "config": json.loads(existing_role.config_json),
                "timeout_seconds": existing_role.timeout_seconds,
                "supports_resume": bool(existing_role.supports_resume),
            }
        role_record = uow.roles.upsert(
            name=role_name,
            provider_id=provider_records[provider_name],
            prompt_family=None,
            config=config,
            timeout_seconds=timeout,
            supports_resume=supports_resume,
        )
        role_ids[role_name] = role_record.id
        role_after_payload = {
            "name": role_name,
            "provider": provider_name,
            "prompt_family": None,
            "config": config,
            "timeout_seconds": timeout,
            "supports_resume": supports_resume,
        }
        _audit_change(
            uow, "role_preset", role_name, reviewer_role_before_payload, role_after_payload, audit_context, source
        )

    if result.errors:
        return result

    role_lookup = {role.id: role.name for role in uow.roles.list()}
    existing_profile = uow.profiles.get_by_name("plan-review-loop")
    profile_before_payload: dict[str, Any] | None = None
    if existing_profile:
        existing_slots = uow.profile_slots.list_for_profile(existing_profile.id)
        profile_before_payload = {
            "name": existing_profile.name,
            "description": existing_profile.description,
            "slots": [
                {"slot_name": slot.slot_name, "role_preset": role_lookup.get(slot.role_preset_id)}
                for slot in existing_slots
            ],
        }
    profile = uow.profiles.upsert(name="plan-review-loop", description="Imported from YAML")
    planner_role = role_ids.get(f"planner-{planner_type}")
    reviewer_role = role_ids.get(f"reviewer-{reviewer_type}")
    if planner_role is None or reviewer_role is None:
        result.errors.append("Planner/reviewer roles not found for selected types")
        return result

    profile_after_payload = {
        "name": profile.name,
        "description": profile.description,
        "slots": [
            {"slot_name": "planner", "role_preset": role_lookup.get(planner_role)},
            {"slot_name": "reviewer", "role_preset": role_lookup.get(reviewer_role)},
        ],
    }
    _audit_change(uow, "profile", profile.name, profile_before_payload, profile_after_payload, audit_context, source)

    uow.profile_slots.replace_slots(
        profile.id,
        [
            ProfileSlotRecord(profile_id=profile.id, slot_name="planner", role_preset_id=planner_role),
            ProfileSlotRecord(profile_id=profile.id, slot_name="reviewer", role_preset_id=reviewer_role),
        ],
    )

    existing_recipe = uow.recipes.get_by_name("plan-review-loop")
    recipe_before_payload: dict[str, Any] | None = None
    if existing_recipe:
        profile_before = uow.profiles.get_by_id(existing_recipe.profile_id)
        recipe_before_payload = {
            "name": existing_recipe.name,
            "activity": existing_recipe.activity,
            "profile": profile_before.name if profile_before else None,
            "loops": existing_recipe.loops,
            "output_template": existing_recipe.output_template,
            "default_cwd": existing_recipe.default_cwd,
        }
    recipe = uow.recipes.upsert(
        name="plan-review-loop",
        activity="plan",
        profile_id=profile.id,
        loops=int(loop_count),
        output_template=str(output_path),
        default_cwd=str(working_directory),
    )
    recipe_after_payload = {
        "name": recipe.name,
        "activity": recipe.activity,
        "profile": profile.name,
        "loops": recipe.loops,
        "output_template": recipe.output_template,
        "default_cwd": recipe.default_cwd,
    }
    _audit_change(uow, "recipe", recipe.name, recipe_before_payload, recipe_after_payload, audit_context, source)

    prompts = raw_config.get("prompts", {})
    if not isinstance(prompts, dict):
        prompts = {}

    claude_initial = prompts.get("claude_initial")
    if isinstance(claude_initial, str) and claude_initial:
        existing_prompt = uow.prompts.find_by_key("plan", "planner", "initial")
        planner_initial_before_payload: dict[str, Any] | None = None
        if existing_prompt:
            planner_initial_before_payload = {
                "activity": existing_prompt.activity,
                "slot_name": existing_prompt.slot_name,
                "stage": existing_prompt.stage,
                "prompt_family": existing_prompt.prompt_family,
                "role_preset": None,
                "template": existing_prompt.template,
            }
        prompt_record = uow.prompts.upsert(
            activity="plan",
            slot_name="planner",
            stage="initial",
            template=claude_initial,
        )
        prompt_after_payload = {
            "activity": prompt_record.activity,
            "slot_name": prompt_record.slot_name,
            "stage": prompt_record.stage,
            "prompt_family": prompt_record.prompt_family,
            "role_preset": None,
            "template": prompt_record.template,
        }
        _audit_change(
            uow,
            "prompt",
            "plan/planner/initial",
            planner_initial_before_payload,
            prompt_after_payload,
            audit_context,
            source,
        )

    claude_continue = prompts.get("claude_continue")
    if isinstance(claude_continue, str) and claude_continue:
        existing_prompt = uow.prompts.find_by_key("plan", "planner", "continue")
        planner_continue_before_payload: dict[str, Any] | None = None
        if existing_prompt:
            planner_continue_before_payload = {
                "activity": existing_prompt.activity,
                "slot_name": existing_prompt.slot_name,
                "stage": existing_prompt.stage,
                "prompt_family": existing_prompt.prompt_family,
                "role_preset": None,
                "template": existing_prompt.template,
            }
        prompt_record = uow.prompts.upsert(
            activity="plan",
            slot_name="planner",
            stage="continue",
            template=claude_continue,
        )
        prompt_after_payload = {
            "activity": prompt_record.activity,
            "slot_name": prompt_record.slot_name,
            "stage": prompt_record.stage,
            "prompt_family": prompt_record.prompt_family,
            "role_preset": None,
            "template": prompt_record.template,
        }
        _audit_change(
            uow,
            "prompt",
            "plan/planner/continue",
            planner_continue_before_payload,
            prompt_after_payload,
            audit_context,
            source,
        )

    codex_review = prompts.get("codex_review")
    if isinstance(codex_review, str) and codex_review:
        existing_prompt = uow.prompts.find_by_key("plan", "reviewer", "review")
        reviewer_prompt_before_payload: dict[str, Any] | None = None
        if existing_prompt:
            reviewer_prompt_before_payload = {
                "activity": existing_prompt.activity,
                "slot_name": existing_prompt.slot_name,
                "stage": existing_prompt.stage,
                "prompt_family": existing_prompt.prompt_family,
                "role_preset": None,
                "template": existing_prompt.template,
            }
        prompt_record = uow.prompts.upsert(
            activity="plan",
            slot_name="reviewer",
            stage="review",
            template=codex_review,
        )
        prompt_after_payload = {
            "activity": prompt_record.activity,
            "slot_name": prompt_record.slot_name,
            "stage": prompt_record.stage,
            "prompt_family": prompt_record.prompt_family,
            "role_preset": None,
            "template": prompt_record.template,
        }
        _audit_change(
            uow,
            "prompt",
            "plan/reviewer/review",
            reviewer_prompt_before_payload,
            prompt_after_payload,
            audit_context,
            source,
        )

    return result
