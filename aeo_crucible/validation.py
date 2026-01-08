"""Configuration validation helpers."""

from __future__ import annotations

import json
import re
from typing import Any

from pydantic import ValidationError

from aeo_crucible.models import (
    ProfileRecord,
    PromptRecord,
    ProviderRecord,
    RecipeRecord,
    RolePresetRecord,
)
from aeo_crucible.repositories import (
    ProfileRepo,
    ProfileSlotRepo,
    PromptRepo,
    ProviderRepo,
    RecipeRepo,
    RolePresetRepo,
)
from aeo_crucible.schemas import ProviderConfig, RolePresetConfig


PROMPT_VARIABLES: dict[tuple[str, str, str], set[str]] = {
    ("plan", "planner", "initial"): {"requirement", "output_path"},
    ("plan", "planner", "continue"): {"reviewer_findings", "codex_findings", "output_path", "current_plan"},
    ("plan", "reviewer", "review"): {"plan_path"},
    ("review", "reviewer", "review"): {"plan_path"},
}


def _extract_placeholders(template: str) -> set[str]:
    return set(re.findall(r"{([a-zA-Z0-9_]+)}", template))


class ValidationErrorList(Exception):
    def __init__(self, errors: list[str]) -> None:
        super().__init__("Validation failed")
        self.errors = errors


def validate_all(
    providers: ProviderRepo,
    roles: RolePresetRepo,
    profiles: ProfileRepo,
    profile_slots: ProfileSlotRepo,
    recipes: RecipeRepo,
    prompts: PromptRepo,
) -> list[str]:
    errors: list[str] = []

    provider_by_id: dict[int, ProviderRecord] = {}
    for provider in providers.list():
        provider_by_id[provider.id] = provider
        try:
            ProviderConfig.model_validate(
                {
                    "type": provider.type,
                    "config": json.loads(provider.config_json or "{}"),
                    "secret_ref": provider.secret_ref,
                }
            )
        except (ValidationError, ValueError) as exc:
            errors.append(f"provider:{provider.name} {exc}")

    role_by_id: dict[int, RolePresetRecord] = {}
    for role in roles.list():
        role_by_id[role.id] = role
        provider = provider_by_id.get(role.provider_id)
        if provider is None:
            errors.append(f"role_preset:{role.name} provider_id={role.provider_id} missing")
            continue
        try:
            RolePresetConfig.model_validate(
                {
                    "provider_type": provider.type,
                    "config": json.loads(role.config_json or "{}"),
                }
            )
        except (ValidationError, ValueError) as exc:
            errors.append(f"role_preset:{role.name} {exc}")

    for profile in profiles.list():
        slots = profile_slots.list_for_profile(profile.id)
        if not slots:
            errors.append(f"profile:{profile.name} has no slots")
        for slot in slots:
            if slot.role_preset_id not in role_by_id:
                errors.append(f"profile:{profile.name} slot:{slot.slot_name} role_preset_id missing")

    for recipe in recipes.list():
        if recipe.profile_id not in {p.id for p in profiles.list()}:
            errors.append(f"recipe:{recipe.name} profile_id missing")
        if recipe.loops < 1 or recipe.loops > 10:
            errors.append(f"recipe:{recipe.name} loops out of bounds")

    for prompt in prompts.list():
        allowed = PROMPT_VARIABLES.get((prompt.activity, prompt.slot_name, prompt.stage))
        if allowed is None:
            continue
        vars_found = _extract_placeholders(prompt.template)
        missing = allowed - vars_found
        if missing:
            errors.append(
                f"prompt:{prompt.activity}/{prompt.slot_name}/{prompt.stage} missing vars {sorted(missing)}"
            )

    return errors
