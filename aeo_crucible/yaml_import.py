"""Import legacy YAML configuration into SQLite."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import yaml

from aeo_crucible.db import json_dumps
from aeo_crucible.editing import build_audit_context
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
        reviewer_block = {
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
    for key in ("claude", "codex", "gemini"):
        reviewer_block.setdefault(key, {})

    return raw_config


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def import_yaml(path: Path, uow: UnitOfWork) -> ImportResult:
    result = ImportResult()
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        result.errors.append("YAML root must be a mapping")
        return result

    raw = normalize_legacy_config(raw)
    file_hash = _hash_file(path)
    audit_context = build_audit_context()
    source = f"import:{path}:{file_hash}"

    loop_count = raw.get("loop_count")
    working_directory = raw.get("working_directory")
    request = raw.get("request", {})
    output_path = request.get("output_path")

    if loop_count is None or working_directory is None or output_path is None:
        result.errors.append("Missing required loop_count/working_directory/request.output_path")
        return result

    if request.get("description"):
        result.warnings.append("request.description is not imported; use aeo-crucible plan instead")

    if raw.get("output", {}).get("temp_directory"):
        result.warnings.append("output.temp_directory is not imported")
    if raw.get("output", {}).get("colors"):
        result.warnings.append("output.colors is not imported")

    # Providers
    provider_records: dict[str, int] = {}
    for name, provider_type in (
        ("claude-cli", ProviderType.CLAUDE_CLI.value),
        ("codex-cli", ProviderType.CODEX_CLI.value),
        ("gemini-cli", ProviderType.GEMINI_CLI.value),
    ):
        record = uow.providers.upsert(name=name, provider_type=provider_type, config={}, secret_ref=None)
        provider_records[name] = record.id
        uow.audit_log.add(
            entity_type="provider",
            entity_name=name,
            before_json=None,
            after_json=json_dumps({"name": name, "type": provider_type, "config": {}}),
            source=source,
            **audit_context,
        )

    def _role_payload(block: dict[str, Any], include_findings_marker: bool = False) -> tuple[dict[str, Any], int | None]:
        config: dict[str, Any] = {
            "command_template": block.get("command_template"),
            "resume_template": block.get("resume_template"),
            "env": block.get("env", {}),
        }
        if include_findings_marker:
            config["findings_marker"] = block.get("findings_marker")
        timeout = block.get("timeout_seconds")
        return config, timeout

    planner = raw.get("planner", {})
    reviewer = raw.get("reviewer", {})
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
        record = uow.roles.upsert(
            name=role_name,
            provider_id=provider_records[provider_name],
            prompt_family=None,
            config=config,
            timeout_seconds=timeout,
            supports_resume=supports_resume,
        )
        role_ids[role_name] = record.id
        uow.audit_log.add(
            entity_type="role_preset",
            entity_name=role_name,
            before_json=None,
            after_json=json_dumps({"name": role_name, "provider": provider_name, "config": config}),
            source=source,
            **audit_context,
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
        record = uow.roles.upsert(
            name=role_name,
            provider_id=provider_records[provider_name],
            prompt_family=None,
            config=config,
            timeout_seconds=timeout,
            supports_resume=supports_resume,
        )
        role_ids[role_name] = record.id
        uow.audit_log.add(
            entity_type="role_preset",
            entity_name=role_name,
            before_json=None,
            after_json=json_dumps({"name": role_name, "provider": provider_name, "config": config}),
            source=source,
            **audit_context,
        )

    if result.errors:
        return result

    profile = uow.profiles.upsert(name="plan-review-loop", description="Imported from YAML")
    uow.audit_log.add(
        entity_type="profile",
        entity_name=profile.name,
        before_json=None,
        after_json=json_dumps({"name": profile.name, "description": profile.description}),
        source=source,
        **audit_context,
    )
    planner_role = role_ids.get(f"planner-{planner_type}")
    reviewer_role = role_ids.get(f"reviewer-{reviewer_type}")
    if planner_role is None or reviewer_role is None:
        result.errors.append("Planner/reviewer roles not found for selected types")
        return result

    uow.profile_slots.replace_slots(
        profile.id,
        [
            ProfileSlotRecord(profile_id=profile.id, slot_name="planner", role_preset_id=planner_role),
            ProfileSlotRecord(profile_id=profile.id, slot_name="reviewer", role_preset_id=reviewer_role),
        ],
    )

    recipe = uow.recipes.upsert(
        name="plan-review-loop",
        activity="plan",
        profile_id=profile.id,
        loops=int(loop_count),
        output_template=str(output_path),
        default_cwd=str(working_directory),
    )
    uow.audit_log.add(
        entity_type="recipe",
        entity_name=recipe.name,
        before_json=None,
        after_json=json_dumps(
            {
                "name": recipe.name,
                "activity": recipe.activity,
                "profile": profile.name,
                "loops": recipe.loops,
                "output_template": recipe.output_template,
                "default_cwd": recipe.default_cwd,
            }
        ),
        source=source,
        **audit_context,
    )

    prompts = raw.get("prompts", {})
    if prompts.get("claude_initial"):
        record = uow.prompts.upsert(
            activity="plan",
            slot_name="planner",
            stage="initial",
            template=prompts.get("claude_initial"),
        )
        uow.audit_log.add(
            entity_type="prompt",
            entity_name="plan/planner/initial",
            before_json=None,
            after_json=json_dumps({"activity": record.activity, "slot_name": record.slot_name, "stage": record.stage}),
            source=source,
            **audit_context,
        )
    if prompts.get("claude_continue"):
        record = uow.prompts.upsert(
            activity="plan",
            slot_name="planner",
            stage="continue",
            template=prompts.get("claude_continue"),
        )
        uow.audit_log.add(
            entity_type="prompt",
            entity_name="plan/planner/continue",
            before_json=None,
            after_json=json_dumps({"activity": record.activity, "slot_name": record.slot_name, "stage": record.stage}),
            source=source,
            **audit_context,
        )
    if prompts.get("codex_review"):
        record = uow.prompts.upsert(
            activity="plan",
            slot_name="reviewer",
            stage="review",
            template=prompts.get("codex_review"),
        )
        uow.audit_log.add(
            entity_type="prompt",
            entity_name="plan/reviewer/review",
            before_json=None,
            after_json=json_dumps({"activity": record.activity, "slot_name": record.slot_name, "stage": record.stage}),
            source=source,
            **audit_context,
        )

    return result
