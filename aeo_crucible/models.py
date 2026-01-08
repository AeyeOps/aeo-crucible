"""Database record models."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderRecord:
    id: int
    name: str
    type: str
    config_json: str
    secret_ref: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class RolePresetRecord:
    id: int
    name: str
    provider_id: int
    prompt_family: str | None
    config_json: str
    timeout_seconds: int | None
    supports_resume: int
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class ProfileRecord:
    id: int
    name: str
    description: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class ProfileSlotRecord:
    profile_id: int
    slot_name: str
    role_preset_id: int


@dataclass(frozen=True)
class RecipeRecord:
    id: int
    name: str
    activity: str
    profile_id: int
    loops: int
    output_template: str
    default_cwd: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class PromptRecord:
    id: int
    activity: str
    slot_name: str
    stage: str
    prompt_family: str | None
    role_preset_id: int | None
    template: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class RunRecord:
    id: int
    recipe_id: int | None
    activity: str
    input_text: str | None
    output_path: str | None
    artifact_dir: str | None
    cwd: str | None
    status: str
    loops_configured: int
    loops_completed: int
    started_at: str | None
    finished_at: str | None


@dataclass(frozen=True)
class InteractionRecord:
    id: int
    run_id: int
    loop_number: int
    slot_name: str
    role_preset_id: int
    provider_id: int
    prompt: str
    response: str | None
    session_id: str | None
    duration_ms: int | None
    success: int
    created_at: str


@dataclass(frozen=True)
class AuditLogRecord:
    id: int
    entity_type: str
    entity_name: str
    action: str | None
    before_json: str | None
    after_json: str | None
    diff_summary: str | None
    metadata_json: str | None
    actor_user: str | None
    actor_host: str | None
    actor_pid: int | None
    cwd: str | None
    command: str | None
    argv_json: str | None
    actor: str | None
    host: str | None
    source: str | None
    created_at: str
