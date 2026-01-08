"""Catalog import helpers for curated YAML bundles."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from aeo_crucible.db import json_dumps
from aeo_crucible.editing import build_audit_context
from aeo_crucible.models import ProfileSlotRecord
from aeo_crucible.schemas import (
    ProfileConfig,
    PromptConfig,
    ProviderConfig,
    RecipeConfig,
    RolePresetConfig,
)
from aeo_crucible.unit_of_work import UnitOfWork

SUPPORTED_SECTION_KEYS = ("providers", "roles", "profiles", "recipes", "prompts")


@dataclass
class CatalogImportResult:
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    imported: dict[str, int] = field(default_factory=lambda: dict.fromkeys(SUPPORTED_SECTION_KEYS, 0))
    skipped: dict[str, int] = field(default_factory=lambda: dict.fromkeys(SUPPORTED_SECTION_KEYS, 0))


def import_catalog_path(path: Path, uow: UnitOfWork) -> CatalogImportResult:
    result = CatalogImportResult()
    if path.is_dir():
        files = sorted(list(path.rglob("*.yml")) + list(path.rglob("*.yaml")))
        if not files:
            result.errors.append(f"No YAML files found in {path}")
            return result
        for file_path in files:
            _merge_results(result, import_catalog_file(file_path, uow))
        return result
    return import_catalog_file(path, uow)


def import_catalog_file(path: Path, uow: UnitOfWork) -> CatalogImportResult:
    result = CatalogImportResult()
    try:
        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        result.errors.append(f"{path}: YAML parse error: {exc}")
        return result
    if not isinstance(payload, dict):
        result.warnings.append(f"{path}: YAML root is not a mapping, skipping")
        return result

    sections = _extract_sections(payload)
    if not sections:
        result.warnings.append(f"{path}: no supported catalog sections found, skipping")
        return result

    source = _catalog_source(path)
    audit_metadata = {"source_path": str(path), "source_hash": source.split(":")[-1]}
    audit_context = build_audit_context(metadata=audit_metadata)

    providers = sections.get("providers", [])
    roles = sections.get("roles", [])
    profiles = sections.get("profiles", [])
    recipes = sections.get("recipes", [])
    prompts = sections.get("prompts", [])

    _import_providers(uow, providers, source, audit_context, result)
    _import_roles(uow, roles, source, audit_context, result)
    _import_profiles(uow, profiles, source, audit_context, result)
    _import_recipes(uow, recipes, source, audit_context, result)
    _import_prompts(uow, prompts, source, audit_context, result)

    return result


def _merge_results(base: CatalogImportResult, incoming: CatalogImportResult) -> None:
    base.warnings.extend(incoming.warnings)
    base.errors.extend(incoming.errors)
    for key in SUPPORTED_SECTION_KEYS:
        base.imported[key] += incoming.imported.get(key, 0)
        base.skipped[key] += incoming.skipped.get(key, 0)


def _catalog_source(path: Path) -> str:
    digest = path.read_bytes()
    return f"catalog_import:{path}:{_hash_bytes(digest)}"


def _hash_bytes(data: bytes) -> str:
    import hashlib

    return hashlib.sha256(data).hexdigest()


def _extract_sections(payload: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    sections: dict[str, list[dict[str, Any]]] = {}
    for key in SUPPORTED_SECTION_KEYS:
        if key in payload:
            sections[key] = _normalize_section(payload[key], key)
    if sections:
        return sections

    if _looks_like_provider(payload):
        sections["providers"] = _normalize_section(payload, "providers")
    elif _looks_like_role(payload):
        sections["roles"] = _normalize_section(payload, "roles")
    elif _looks_like_profile(payload):
        sections["profiles"] = _normalize_section(payload, "profiles")
    elif _looks_like_recipe(payload):
        sections["recipes"] = _normalize_section(payload, "recipes")
    elif _looks_like_prompt(payload):
        sections["prompts"] = _normalize_section(payload, "prompts")
    return sections


def _normalize_section(section: Any, key: str) -> list[dict[str, Any]]:
    if section is None:
        return []
    if isinstance(section, list):
        return [item for item in section if isinstance(item, dict)]
    if isinstance(section, dict):
        items: list[dict[str, Any]] = []
        for name, payload in section.items():
            if not isinstance(payload, dict):
                continue
            item = dict(payload)
            item.setdefault("name", name)
            items.append(item)
        return items
    return []


def _looks_like_provider(payload: dict[str, Any]) -> bool:
    return all(isinstance(value, dict) and "type" in value for value in payload.values())


def _looks_like_role(payload: dict[str, Any]) -> bool:
    return all(isinstance(value, dict) and "provider" in value for value in payload.values())


def _looks_like_profile(payload: dict[str, Any]) -> bool:
    return all(isinstance(value, dict) and "slots" in value for value in payload.values())


def _looks_like_recipe(payload: dict[str, Any]) -> bool:
    return all(isinstance(value, dict) and "activity" in value for value in payload.values())


def _looks_like_prompt(payload: dict[str, Any]) -> bool:
    return all(isinstance(value, dict) and "template" in value for value in payload.values())


def _import_providers(
    uow: UnitOfWork,
    items: Iterable[dict[str, Any]],
    source: str,
    audit_context: dict[str, Any],
    result: CatalogImportResult,
) -> None:
    for item in items:
        name = item.get("name")
        if not name:
            result.errors.append("Provider entry missing name")
            continue
        if uow.providers.get_by_name(name):
            result.warnings.append(f"Provider {name} already exists; skipping")
            result.skipped["providers"] += 1
            continue
        provider_type = item.get("type")
        if not isinstance(provider_type, str):
            result.errors.append(f"Provider {name} missing type")
            continue
        config = item.get("config") or {}
        secret_ref = item.get("secret_ref")
        try:
            validated = ProviderConfig.model_validate(
                {"type": provider_type, "config": config, "secret_ref": secret_ref}
            )
        except Exception as exc:  # pragma: no cover - validation branch
            result.errors.append(f"Provider {name} invalid: {exc}")
            continue
        record = uow.providers.upsert(
            name=name,
            provider_type=validated.type.value,
            config=config,
            secret_ref=secret_ref,
        )
        after_json = json_dumps(
            {
                "name": record.name,
                "type": record.type,
                "config": config,
                "secret_ref": secret_ref,
            }
        )
        _audit_create(uow, "provider", record.name, after_json, source, audit_context)
        result.imported["providers"] += 1


def _import_roles(
    uow: UnitOfWork,
    items: Iterable[dict[str, Any]],
    source: str,
    audit_context: dict[str, Any],
    result: CatalogImportResult,
) -> None:
    for item in items:
        name = item.get("name")
        if not name:
            result.errors.append("Role entry missing name")
            continue
        if uow.roles.get_by_name(name):
            result.warnings.append(f"Role {name} already exists; skipping")
            result.skipped["roles"] += 1
            continue
        provider_name = item.get("provider")
        if not provider_name:
            result.errors.append(f"Role {name} missing provider")
            continue
        provider = uow.providers.get_by_name(provider_name)
        if provider is None:
            result.errors.append(f"Role {name} references missing provider {provider_name}")
            continue
        config = item.get("config") or {}
        prompt_family = item.get("prompt_family")
        timeout_seconds = item.get("timeout_seconds")
        supports_resume = bool(item.get("supports_resume", False))
        try:
            RolePresetConfig.model_validate({"provider_type": provider.type, "config": config})
        except Exception as exc:  # pragma: no cover - validation branch
            result.errors.append(f"Role {name} invalid: {exc}")
            continue
        record = uow.roles.upsert(
            name=name,
            provider_id=provider.id,
            prompt_family=prompt_family,
            config=config,
            timeout_seconds=timeout_seconds,
            supports_resume=supports_resume,
        )
        after_json = json_dumps(
            {
                "name": record.name,
                "provider": provider.name,
                "prompt_family": prompt_family,
                "config": config,
                "timeout_seconds": timeout_seconds,
                "supports_resume": supports_resume,
            }
        )
        _audit_create(uow, "role_preset", record.name, after_json, source, audit_context)
        result.imported["roles"] += 1


def _import_profiles(
    uow: UnitOfWork,
    items: Iterable[dict[str, Any]],
    source: str,
    audit_context: dict[str, Any],
    result: CatalogImportResult,
) -> None:
    for item in items:
        name = item.get("name")
        if not name:
            result.errors.append("Profile entry missing name")
            continue
        if uow.profiles.get_by_name(name):
            result.warnings.append(f"Profile {name} already exists; skipping")
            result.skipped["profiles"] += 1
            continue
        slots = item.get("slots") or {}
        if not isinstance(slots, dict):
            result.errors.append(f"Profile {name} slots must be a mapping")
            continue
        profile_payload = {"name": name, "description": item.get("description"), "slots": []}
        for slot_name, role_name in slots.items():
            if role_name is None:
                continue
            profile_payload["slots"].append({"slot_name": slot_name, "role_preset": role_name})
        try:
            ProfileConfig.model_validate(profile_payload)
        except Exception as exc:  # pragma: no cover - validation branch
            result.errors.append(f"Profile {name} invalid: {exc}")
            continue

        role_ids: list[ProfileSlotRecord] = []
        missing_roles = []
        for slot in profile_payload["slots"]:
            role = uow.roles.get_by_name(slot["role_preset"])
            if role is None:
                missing_roles.append(slot["role_preset"])
                continue
            role_ids.append(ProfileSlotRecord(profile_id=0, slot_name=slot["slot_name"], role_preset_id=role.id))
        if missing_roles:
            result.errors.append(f"Profile {name} references missing roles: {', '.join(sorted(missing_roles))}")
            continue

        profile = uow.profiles.upsert(name, description=item.get("description"))
        slots_with_profile = [
            ProfileSlotRecord(profile_id=profile.id, slot_name=slot.slot_name, role_preset_id=slot.role_preset_id)
            for slot in role_ids
        ]
        uow.profile_slots.replace_slots(profile.id, slots_with_profile)
        _audit_create(uow, "profile", profile.name, json_dumps(profile_payload), source, audit_context)
        result.imported["profiles"] += 1


def _default_recipe_output(recipe_name: str) -> str:
    return f".aeo-crucible/{recipe_name}.md"


def _import_recipes(
    uow: UnitOfWork,
    items: Iterable[dict[str, Any]],
    source: str,
    audit_context: dict[str, Any],
    result: CatalogImportResult,
) -> None:
    for item in items:
        name = item.get("name")
        if not name:
            result.errors.append("Recipe entry missing name")
            continue
        if uow.recipes.get_by_name(name):
            result.warnings.append(f"Recipe {name} already exists; skipping")
            result.skipped["recipes"] += 1
            continue
        profile_name = item.get("profile")
        if not profile_name:
            result.errors.append(f"Recipe {name} missing profile")
            continue
        profile = uow.profiles.get_by_name(profile_name)
        if profile is None:
            result.errors.append(f"Recipe {name} references missing profile {profile_name}")
            continue
        output_template = item.get("output_template") or item.get("output")
        if not output_template:
            output_template = _default_recipe_output(name)
            result.warnings.append(f"Recipe {name} missing output_template; defaulted to {output_template}")
        recipe_payload = {
            "name": name,
            "activity": item.get("activity"),
            "profile": profile_name,
            "loops": item.get("loops"),
            "output_template": output_template,
            "default_cwd": item.get("default_cwd"),
        }
        try:
            validated = RecipeConfig.model_validate(recipe_payload)
        except Exception as exc:  # pragma: no cover - validation branch
            result.errors.append(f"Recipe {name} invalid: {exc}")
            continue
        record = uow.recipes.upsert(
            name=validated.name,
            activity=validated.activity,
            profile_id=profile.id,
            loops=validated.loops,
            output_template=validated.output_template,
            default_cwd=validated.default_cwd,
        )
        _audit_create(uow, "recipe", record.name, json_dumps(recipe_payload), source, audit_context)
        result.imported["recipes"] += 1


def _import_prompts(
    uow: UnitOfWork,
    items: Iterable[dict[str, Any]],
    source: str,
    audit_context: dict[str, Any],
    result: CatalogImportResult,
) -> None:
    for item in items:
        activity = item.get("activity")
        slot_name = item.get("slot_name")
        stage = item.get("stage")
        if not (activity and slot_name and stage):
            result.errors.append("Prompt entry missing activity/slot_name/stage")
            continue
        role_id = None
        role_name = item.get("role_preset")
        if role_name:
            role = uow.roles.get_by_name(role_name)
            if role is None:
                result.errors.append(f"Prompt {activity}/{slot_name}/{stage} missing role {role_name}")
                continue
            role_id = role.id
        prompt_family = item.get("prompt_family")
        existing = uow.prompts.find_by_key(activity, slot_name, stage, prompt_family, role_id)
        if existing:
            result.warnings.append(f"Prompt {activity}/{slot_name}/{stage} already exists; skipping")
            result.skipped["prompts"] += 1
            continue
        prompt_payload = {
            "activity": activity,
            "slot_name": slot_name,
            "stage": stage,
            "prompt_family": prompt_family,
            "role_preset": role_name,
            "template": item.get("template"),
        }
        try:
            validated = PromptConfig.model_validate(prompt_payload)
        except Exception as exc:  # pragma: no cover - validation branch
            result.errors.append(f"Prompt {activity}/{slot_name}/{stage} invalid: {exc}")
            continue
        uow.prompts.upsert(
            activity=validated.activity,
            slot_name=validated.slot_name,
            stage=validated.stage,
            template=validated.template,
            prompt_family=validated.prompt_family,
            role_preset_id=role_id,
        )
        _audit_create(
            uow,
            "prompt",
            f"{validated.activity}/{validated.slot_name}/{validated.stage}",
            json_dumps(prompt_payload),
            source,
            audit_context,
        )
        result.imported["prompts"] += 1


def _audit_create(
    uow: UnitOfWork,
    entity_type: str,
    entity_name: str,
    after_json: str,
    source: str,
    audit_context: dict[str, Any],
) -> None:
    uow.audit_log.add(
        entity_type=entity_type,
        entity_name=entity_name,
        action="create",
        before_json=None,
        after_json=after_json,
        diff_summary="created",
        source=source,
        **audit_context,
    )
