"""CLI entry point for aeo-crucible."""

# ruff: noqa: B008

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import typer

from aeo_crucible.catalog_import import import_catalog_path
from aeo_crucible.db import default_db_path, ensure_db, json_dumps
from aeo_crucible.editing import EditError, build_audit_context, edit_entity, redact_payload, summarize_diff
from aeo_crucible.models import ProfileSlotRecord, PromptRecord
from aeo_crucible.orchestrator import Activity, ActivityEngine, PlanReviewActivity, ReviewActivity
from aeo_crucible.output import RunSummary, emit_summary, emit_validation
from aeo_crucible.schemas import ProviderConfig, ProviderType, RolePresetConfig
from aeo_crucible.unit_of_work import UnitOfWork
from aeo_crucible.validation import validate_all
from aeo_crucible.yaml_import import import_yaml

app = typer.Typer(
    name="aeo-crucible",
    help="Multi-model AI orchestration: plan, review, iterate",
    no_args_is_help=True,
)

config_app = typer.Typer(help="Configuration validation utilities.", no_args_is_help=True)
providers_app = typer.Typer(help="Provider registry management.", no_args_is_help=True)
roles_app = typer.Typer(help="Role preset registry management.", no_args_is_help=True)
profiles_app = typer.Typer(help="Profile (slot mapping) registry management.", no_args_is_help=True)
recipes_app = typer.Typer(help="Recipe registry management.", no_args_is_help=True)
prompts_app = typer.Typer(help="Prompt template registry management.", no_args_is_help=True)

app.add_typer(config_app, name="config")
app.add_typer(providers_app, name="providers")
app.add_typer(roles_app, name="roles")
app.add_typer(profiles_app, name="profiles")
app.add_typer(recipes_app, name="recipes")
app.add_typer(prompts_app, name="prompts")


@app.callback()
def _global_options(
    ctx: typer.Context,
    db: Path = typer.Option(
        None,
        "--db",
        help="Path to SQLite DB (system of record).",
    ),
    cwd: Path | None = typer.Option(
        None,
        "--cwd",
        help="Working directory used to resolve relative paths.",
    ),
    env_file: Path | None = typer.Option(
        None,
        "--env-file",
        help="Optional .env file to load for provider secrets.",
    ),
    json_mode: bool = typer.Option(
        False,
        "--json",
        help="Emit machine-readable JSON to stdout.",
    ),
    quiet: bool = typer.Option(
        False,
        "--quiet",
        help="Suppress non-essential output.",
    ),
) -> None:
    resolved_db = db or default_db_path()
    resolved_cwd = cwd or Path.cwd()
    resolved_env = env_file
    if resolved_env is None:
        candidate = resolved_cwd / ".env"
        if candidate.exists():
            resolved_env = candidate
    ctx.obj = {
        "db": resolved_db,
        "cwd": resolved_cwd,
        "env_file": resolved_env,
        "json": json_mode,
        "quiet": quiet,
    }


@app.command()
def init(ctx: typer.Context) -> None:
    """Initialize an empty SQLite DB (schema+migrations only)."""
    ensure_db(ctx.obj["db"])
    if not ctx.obj["json"] and not ctx.obj["quiet"]:
        typer.echo(f"Initialized DB at {ctx.obj['db']}. Import config or use registry commands to add entries.")


@app.command("import-yaml", no_args_is_help=True)
def import_yaml_cmd(
    ctx: typer.Context, path: Path = typer.Argument(..., exists=True, dir_okay=False, readable=True)
) -> None:
    """Import a YAML config artifact into the SQLite system of record."""
    conn = ensure_db(ctx.obj["db"])
    with UnitOfWork(conn) as uow:
        result = import_yaml(path, uow)
    if result.errors:
        emit_validation(result.errors, ctx.obj["json"], ctx.obj["quiet"])
        raise typer.Exit(code=3)
    if result.warnings and not ctx.obj["quiet"] and not ctx.obj["json"]:
        for warning in result.warnings:
            typer.secho(f"Warning: {warning}", fg=typer.colors.YELLOW)


@app.command("import", no_args_is_help=True)
def import_catalog(
    ctx: typer.Context,
    path: Path = typer.Argument(..., exists=True, readable=True, dir_okay=True, file_okay=True),
) -> None:
    """Import curated catalog YAML files from a directory or file."""
    conn = ensure_db(ctx.obj["db"])
    with UnitOfWork(conn) as uow:
        result = import_catalog_path(path, uow)
    if ctx.obj["json"]:
        payload = {
            "ok": not result.errors,
            "errors": result.errors,
            "warnings": result.warnings,
            "imported": result.imported,
            "skipped": result.skipped,
        }
        typer.echo(json.dumps(payload, ensure_ascii=True))
    else:
        if result.warnings and not ctx.obj["quiet"]:
            for warning in result.warnings:
                typer.secho(f"Warning: {warning}", fg=typer.colors.YELLOW)
        if not ctx.obj["quiet"]:
            typer.echo(f"Imported: {result.imported} | Skipped: {result.skipped}")
    if result.errors:
        raise typer.Exit(code=3)


@config_app.command("validate")
def config_validate(ctx: typer.Context) -> None:
    """Validate DB-backed configuration and prompts without writing."""
    conn = ensure_db(ctx.obj["db"])
    with UnitOfWork(conn) as uow:
        errors = validate_all(
            uow.providers,
            uow.roles,
            uow.profiles,
            uow.profile_slots,
            uow.recipes,
            uow.prompts,
        )
    emit_validation(errors, ctx.obj["json"], ctx.obj["quiet"])
    if errors:
        raise typer.Exit(code=3)


@app.command(no_args_is_help=True)
def plan(
    ctx: typer.Context,
    requirement: str = typer.Argument(..., help="Task/requirement text to plan."),
    recipe: str | None = typer.Option(None, "--recipe", help="Recipe name to use."),
    loops: int | None = typer.Option(None, "--loops", "--loop-override", help="Override loop count for this run."),
    out: Path | None = typer.Option(None, "--out", help="Write primary output artifact to this path."),
    touch_up: str | None = typer.Option(
        None, "--touch-up", help="Touch-up prompt text for incremental plan refinement."
    ),
    stream: bool | None = typer.Option(None, "--stream/--no-stream", help="Enable or disable streaming."),
    image: list[str] | None = typer.Option(None, "--image", help="Optional image inputs (paths or URLs)."),
) -> None:
    """Run the plan activity."""
    engine = ActivityEngine(ctx.obj["db"], env_file=ctx.obj["env_file"])
    activity = PlanReviewActivity()
    if loops is not None and (loops < 1 or loops > 10):
        raise typer.Exit(code=2)
    try:
        result = engine.run(
            activity=activity,
            recipe_name=recipe,
            input_text=requirement,
            output_override=out,
            loops_override=loops,
            cwd_override=ctx.obj["cwd"],
            touch_up_text=touch_up,
            input_path=None,
            images=image if image else None,
            stream_override=stream,
        )
    except ValueError as exc:
        summary = RunSummary(
            ok=False,
            db_path=str(ctx.obj["db"]),
            command="plan",
            run_id=None,
            status="failed",
            activity="plan",
            recipe=recipe,
            output_path=None,
            artifact_dir=None,
            errors=[str(exc)],
            warnings=[],
        )
        emit_summary(summary, ctx.obj["json"], ctx.obj["quiet"])
        raise typer.Exit(code=3) from exc
    except RuntimeError as exc:
        summary = RunSummary(
            ok=False,
            db_path=str(ctx.obj["db"]),
            command="plan",
            run_id=None,
            status="failed",
            activity="plan",
            recipe=recipe,
            output_path=None,
            artifact_dir=None,
            errors=[str(exc)],
            warnings=[],
        )
        emit_summary(summary, ctx.obj["json"], ctx.obj["quiet"])
        raise typer.Exit(code=4) from exc
    except Exception as exc:  # pragma: no cover - defensive
        summary = RunSummary(
            ok=False,
            db_path=str(ctx.obj["db"]),
            command="plan",
            run_id=None,
            status="failed",
            activity="plan",
            recipe=recipe,
            output_path=None,
            artifact_dir=None,
            errors=[str(exc)],
            warnings=[],
        )
        emit_summary(summary, ctx.obj["json"], ctx.obj["quiet"])
        raise typer.Exit(code=5) from exc

    summary = RunSummary(
        ok=True,
        db_path=str(ctx.obj["db"]),
        command="plan",
        run_id=result.run_id,
        status=result.status,
        activity="plan",
        recipe=recipe,
        output_path=result.output_path,
        artifact_dir=result.artifact_dir,
        errors=[],
        warnings=[],
        loops_configured=result.loops_configured,
        loops_completed=result.loops_completed,
    )
    emit_summary(summary, ctx.obj["json"], ctx.obj["quiet"])


@app.command(no_args_is_help=True)
def review(
    ctx: typer.Context,
    target: Path = typer.Argument(..., exists=True, help="File or directory to review."),
    recipe: str | None = typer.Option(None, "--recipe", help="Recipe name to use."),
    out: Path | None = typer.Option(None, "--out", help="Write primary output artifact to this path."),
    stream: bool | None = typer.Option(None, "--stream/--no-stream", help="Enable or disable streaming."),
    image: list[str] | None = typer.Option(None, "--image", help="Optional image inputs (paths or URLs)."),
) -> None:
    """Run the review activity."""
    engine = ActivityEngine(ctx.obj["db"], env_file=ctx.obj["env_file"])
    activity = ReviewActivity()
    try:
        result = engine.run(
            activity=activity,
            recipe_name=recipe,
            input_text=None,
            output_override=out,
            loops_override=None,
            cwd_override=ctx.obj["cwd"],
            touch_up_text=None,
            input_path=target,
            images=image if image else None,
            stream_override=stream,
        )
    except ValueError as exc:
        summary = RunSummary(
            ok=False,
            db_path=str(ctx.obj["db"]),
            command="review",
            run_id=None,
            status="failed",
            activity="review",
            recipe=recipe,
            output_path=None,
            artifact_dir=None,
            errors=[str(exc)],
            warnings=[],
        )
        emit_summary(summary, ctx.obj["json"], ctx.obj["quiet"])
        raise typer.Exit(code=3) from exc
    except RuntimeError as exc:
        summary = RunSummary(
            ok=False,
            db_path=str(ctx.obj["db"]),
            command="review",
            run_id=None,
            status="failed",
            activity="review",
            recipe=recipe,
            output_path=None,
            artifact_dir=None,
            errors=[str(exc)],
            warnings=[],
        )
        emit_summary(summary, ctx.obj["json"], ctx.obj["quiet"])
        raise typer.Exit(code=4) from exc
    except Exception as exc:  # pragma: no cover - defensive
        summary = RunSummary(
            ok=False,
            db_path=str(ctx.obj["db"]),
            command="review",
            run_id=None,
            status="failed",
            activity="review",
            recipe=recipe,
            output_path=None,
            artifact_dir=None,
            errors=[str(exc)],
            warnings=[],
        )
        emit_summary(summary, ctx.obj["json"], ctx.obj["quiet"])
        raise typer.Exit(code=5) from exc

    summary = RunSummary(
        ok=True,
        db_path=str(ctx.obj["db"]),
        command="review",
        run_id=result.run_id,
        status=result.status,
        activity="review",
        recipe=recipe,
        output_path=result.output_path,
        artifact_dir=result.artifact_dir,
        errors=[],
        warnings=[],
        loops_configured=result.loops_configured,
        loops_completed=result.loops_completed,
    )
    emit_summary(summary, ctx.obj["json"], ctx.obj["quiet"])


@app.command(no_args_is_help=True)
def run(
    ctx: typer.Context,
    activity: str = typer.Option(..., "--activity", help="Activity name."),
    recipe: str | None = typer.Option(None, "--recipe", help="Recipe name to use."),
    loops: int | None = typer.Option(None, "--loops", "--loop-override", help="Override loop count for this run."),
    out: Path | None = typer.Option(None, "--out", help="Write primary output artifact to this path."),
    input_text: str | None = typer.Option(None, "--input-text", help="Input text for plan activity."),
    input_file: Path | None = typer.Option(
        None, "--input-file", exists=True, dir_okay=False, readable=True, help="Read plan input text from file."
    ),
    target: Path | None = typer.Option(
        None, "--target", exists=True, dir_okay=True, readable=True, help="File or directory to review."
    ),
    stream: bool | None = typer.Option(None, "--stream/--no-stream", help="Enable or disable streaming."),
) -> None:
    """Run an arbitrary activity/recipe combination."""
    engine = ActivityEngine(ctx.obj["db"], env_file=ctx.obj["env_file"])
    activity_impl: Activity
    if activity == "plan":
        activity_impl = PlanReviewActivity()
        if input_text and input_file:
            raise typer.Exit(code=2)
        if input_file is not None:
            input_text = input_file.read_text(encoding="utf-8")
        if not input_text:
            raise typer.Exit(code=2)
        input_path = None
    elif activity == "review":
        activity_impl = ReviewActivity()
        if target is None or input_text or input_file:
            raise typer.Exit(code=2)
        input_path = target
    else:
        raise typer.Exit(code=2)
    if loops is not None and (loops < 1 or loops > 10):
        raise typer.Exit(code=2)
    try:
        result = engine.run(
            activity=activity_impl,
            recipe_name=recipe,
            input_text=input_text,
            output_override=out,
            loops_override=loops,
            cwd_override=ctx.obj["cwd"],
            touch_up_text=None,
            input_path=input_path,
            images=None,
            stream_override=stream,
        )
    except ValueError as exc:
        summary = RunSummary(
            ok=False,
            db_path=str(ctx.obj["db"]),
            command="run",
            run_id=None,
            status="failed",
            activity=activity,
            recipe=recipe,
            output_path=None,
            artifact_dir=None,
            errors=[str(exc)],
            warnings=[],
        )
        emit_summary(summary, ctx.obj["json"], ctx.obj["quiet"])
        raise typer.Exit(code=3) from exc
    except RuntimeError as exc:
        summary = RunSummary(
            ok=False,
            db_path=str(ctx.obj["db"]),
            command="run",
            run_id=None,
            status="failed",
            activity=activity,
            recipe=recipe,
            output_path=None,
            artifact_dir=None,
            errors=[str(exc)],
            warnings=[],
        )
        emit_summary(summary, ctx.obj["json"], ctx.obj["quiet"])
        raise typer.Exit(code=4) from exc
    except Exception as exc:  # pragma: no cover - defensive
        summary = RunSummary(
            ok=False,
            db_path=str(ctx.obj["db"]),
            command="run",
            run_id=None,
            status="failed",
            activity=activity,
            recipe=recipe,
            output_path=None,
            artifact_dir=None,
            errors=[str(exc)],
            warnings=[],
        )
        emit_summary(summary, ctx.obj["json"], ctx.obj["quiet"])
        raise typer.Exit(code=5) from exc

    summary = RunSummary(
        ok=True,
        db_path=str(ctx.obj["db"]),
        command="run",
        run_id=result.run_id,
        status=result.status,
        activity=activity,
        recipe=recipe,
        output_path=result.output_path,
        artifact_dir=result.artifact_dir,
        errors=[],
        warnings=[],
        loops_configured=result.loops_configured,
        loops_completed=result.loops_completed,
    )
    emit_summary(summary, ctx.obj["json"], ctx.obj["quiet"])


# Registry helpers


def _emit(data: Any, json_mode: bool, quiet: bool) -> None:
    if json_mode:
        typer.echo(json.dumps(data, ensure_ascii=True))
        return
    if quiet:
        return
    if isinstance(data, list):
        for item in data:
            typer.echo(json.dumps(item, ensure_ascii=True))
    else:
        typer.echo(json.dumps(data, ensure_ascii=True))


def _audit_entry(
    uow: UnitOfWork,
    entity_type: str,
    entity_name: str,
    before: str | None,
    after: str | None,
    diff_summary: str | None,
    metadata: dict[str, Any] | None,
    action: str,
    source: str | None = None,
) -> None:
    context = build_audit_context(metadata=metadata)
    uow.audit_log.add(
        entity_type=entity_type,
        entity_name=entity_name,
        action=action,
        before_json=before,
        after_json=after,
        diff_summary=diff_summary,
        source=source,
        **context,
    )


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


@providers_app.command("list")
def providers_list(ctx: typer.Context) -> None:
    conn = ensure_db(ctx.obj["db"])
    with UnitOfWork(conn) as uow:
        providers = [
            {
                "name": provider.name,
                "type": provider.type,
                "config": json.loads(provider.config_json),
                "secret_ref": provider.secret_ref,
            }
            for provider in uow.providers.list()
        ]
    _emit(providers, ctx.obj["json"], ctx.obj["quiet"])


@providers_app.command("show", no_args_is_help=True)
def providers_show(ctx: typer.Context, name: str = typer.Argument(...)) -> None:
    conn = ensure_db(ctx.obj["db"])
    with UnitOfWork(conn) as uow:
        provider = uow.providers.get_by_name(name)
        if provider is None:
            raise typer.Exit(code=3)
        data = {
            "name": provider.name,
            "type": provider.type,
            "config": json.loads(provider.config_json),
            "secret_ref": provider.secret_ref,
        }
    _emit(data, ctx.obj["json"], ctx.obj["quiet"])


@providers_app.command("edit", no_args_is_help=True)
def providers_edit(ctx: typer.Context, name: str = typer.Argument(...)) -> None:
    conn = ensure_db(ctx.obj["db"])
    with UnitOfWork(conn) as uow:
        existing = uow.providers.get_by_name(name)
        initial = {
            "name": name,
            "type": existing.type if existing else ProviderType.CLAUDE_CLI.value,
            "config": json.loads(existing.config_json) if existing else {},
            "secret_ref": existing.secret_ref if existing else None,
        }

        def validate(payload: dict[str, Any]) -> None:
            if payload.get("name") != name:
                raise ValueError("Name cannot be changed")
            ProviderConfig.model_validate(
                {
                    "type": payload.get("type"),
                    "config": payload.get("config", {}),
                    "secret_ref": payload.get("secret_ref"),
                }
            )

        def commit(payload: dict[str, Any]) -> None:
            uow.providers.upsert(
                name=payload["name"],
                provider_type=payload["type"],
                config=payload.get("config", {}),
                secret_ref=payload.get("secret_ref"),
            )

        try:
            changed = edit_entity(
                name=name,
                initial=initial,
                before_payload=initial if existing else None,
                validate=validate,
                commit=commit,
                audit=lambda before, after, diff, metadata, action: _audit_entry(
                    uow, "provider", name, before, after, diff, metadata, action
                ),
            )
        except EditError as exc:
            typer.secho(str(exc), fg=typer.colors.RED)
            raise typer.Exit(code=3) from exc
        if not changed:
            raise typer.Exit(code=0)


@roles_app.command("list")
def roles_list(ctx: typer.Context) -> None:
    conn = ensure_db(ctx.obj["db"])
    with UnitOfWork(conn) as uow:
        providers = {p.id: p.name for p in uow.providers.list()}
        roles = [
            {
                "name": role.name,
                "provider": providers.get(role.provider_id),
                "prompt_family": role.prompt_family,
                "config": json.loads(role.config_json),
                "timeout_seconds": role.timeout_seconds,
                "supports_resume": bool(role.supports_resume),
            }
            for role in uow.roles.list()
        ]
    _emit(roles, ctx.obj["json"], ctx.obj["quiet"])


@roles_app.command("show", no_args_is_help=True)
def roles_show(ctx: typer.Context, name: str = typer.Argument(...)) -> None:
    conn = ensure_db(ctx.obj["db"])
    with UnitOfWork(conn) as uow:
        role = uow.roles.get_by_name(name)
        if role is None:
            raise typer.Exit(code=3)
        provider = uow.providers.get_by_id(role.provider_id)
        data = {
            "name": role.name,
            "provider": provider.name if provider else None,
            "prompt_family": role.prompt_family,
            "config": json.loads(role.config_json),
            "timeout_seconds": role.timeout_seconds,
            "supports_resume": bool(role.supports_resume),
        }
    _emit(data, ctx.obj["json"], ctx.obj["quiet"])


@roles_app.command("edit", no_args_is_help=True)
def roles_edit(ctx: typer.Context, name: str = typer.Argument(...)) -> None:
    conn = ensure_db(ctx.obj["db"])
    with UnitOfWork(conn) as uow:
        existing = uow.roles.get_by_name(name)
        provider_name = None
        if existing:
            provider = uow.providers.get_by_id(existing.provider_id)
            provider_name = provider.name if provider else None
        initial = {
            "name": name,
            "provider": provider_name or "",
            "prompt_family": existing.prompt_family if existing else None,
            "config": json.loads(existing.config_json) if existing else {},
            "timeout_seconds": existing.timeout_seconds if existing else None,
            "supports_resume": bool(existing.supports_resume) if existing else False,
        }

        def validate(payload: dict[str, Any]) -> None:
            if payload.get("name") != name:
                raise ValueError("Name cannot be changed")
            provider = uow.providers.get_by_name(payload.get("provider", ""))
            if provider is None:
                raise ValueError("Provider not found")
            RolePresetConfig.model_validate({"provider_type": provider.type, "config": payload.get("config", {})})

        def commit(payload: dict[str, Any]) -> None:
            provider = uow.providers.get_by_name(payload.get("provider", ""))
            if provider is None:
                raise ValueError("Provider not found")
            uow.roles.upsert(
                name=payload["name"],
                provider_id=provider.id,
                prompt_family=payload.get("prompt_family"),
                config=payload.get("config", {}),
                timeout_seconds=payload.get("timeout_seconds"),
                supports_resume=bool(payload.get("supports_resume")),
            )

        try:
            changed = edit_entity(
                name=name,
                initial=initial,
                before_payload=initial if existing else None,
                validate=validate,
                commit=commit,
                audit=lambda before, after, diff, metadata, action: _audit_entry(
                    uow, "role_preset", name, before, after, diff, metadata, action
                ),
            )
        except EditError as exc:
            typer.secho(str(exc), fg=typer.colors.RED)
            raise typer.Exit(code=3) from exc
        if not changed:
            raise typer.Exit(code=0)


@profiles_app.command("list")
def profiles_list(ctx: typer.Context) -> None:
    conn = ensure_db(ctx.obj["db"])
    with UnitOfWork(conn) as uow:
        roles = {r.id: r.name for r in uow.roles.list()}
        profiles = []
        for profile in uow.profiles.list():
            slots = uow.profile_slots.list_for_profile(profile.id)
            profiles.append(
                {
                    "name": profile.name,
                    "description": profile.description,
                    "slots": [
                        {"slot_name": slot.slot_name, "role_preset": roles.get(slot.role_preset_id)} for slot in slots
                    ],
                }
            )
    _emit(profiles, ctx.obj["json"], ctx.obj["quiet"])


@profiles_app.command("show", no_args_is_help=True)
def profiles_show(ctx: typer.Context, name: str = typer.Argument(...)) -> None:
    conn = ensure_db(ctx.obj["db"])
    with UnitOfWork(conn) as uow:
        profile = uow.profiles.get_by_name(name)
        if profile is None:
            raise typer.Exit(code=3)
        roles = {r.id: r.name for r in uow.roles.list()}
        slots = uow.profile_slots.list_for_profile(profile.id)
        data = {
            "name": profile.name,
            "description": profile.description,
            "slots": [{"slot_name": slot.slot_name, "role_preset": roles.get(slot.role_preset_id)} for slot in slots],
        }
    _emit(data, ctx.obj["json"], ctx.obj["quiet"])


@profiles_app.command("edit", no_args_is_help=True)
def profiles_edit(ctx: typer.Context, name: str = typer.Argument(...)) -> None:
    conn = ensure_db(ctx.obj["db"])
    with UnitOfWork(conn) as uow:
        existing = uow.profiles.get_by_name(name)
        roles = {r.name: r.id for r in uow.roles.list()}
        slots = uow.profile_slots.list_for_profile(existing.id) if existing else []
        initial = {
            "name": name,
            "description": existing.description if existing else None,
            "slots": [
                {
                    "slot_name": slot.slot_name,
                    "role_preset": next((n for n, i in roles.items() if i == slot.role_preset_id), None),
                }
                for slot in slots
            ],
        }

        def validate(payload: dict[str, Any]) -> None:
            if payload.get("name") != name:
                raise ValueError("Name cannot be changed")
            for slot in payload.get("slots", []):
                if slot.get("role_preset") not in roles:
                    raise ValueError(f"Role preset not found: {slot.get('role_preset')}")

        def commit(payload: dict[str, Any]) -> None:
            profile = uow.profiles.upsert(name=name, description=payload.get("description"))
            slot_records = []
            for slot in payload.get("slots", []):
                role_id = roles[slot["role_preset"]]
                slot_records.append(
                    ProfileSlotRecord(profile_id=profile.id, slot_name=slot["slot_name"], role_preset_id=role_id)
                )
            uow.profile_slots.replace_slots(profile.id, slot_records)

        try:
            changed = edit_entity(
                name=name,
                initial=initial,
                before_payload=initial if existing else None,
                validate=validate,
                commit=commit,
                audit=lambda before, after, diff, metadata, action: _audit_entry(
                    uow, "profile", name, before, after, diff, metadata, action
                ),
            )
        except EditError as exc:
            typer.secho(str(exc), fg=typer.colors.RED)
            raise typer.Exit(code=3) from exc
        if not changed:
            raise typer.Exit(code=0)


@recipes_app.command("list")
def recipes_list(ctx: typer.Context) -> None:
    conn = ensure_db(ctx.obj["db"])
    with UnitOfWork(conn) as uow:
        profiles = {p.id: p.name for p in uow.profiles.list()}
        recipes = [
            {
                "name": recipe.name,
                "activity": recipe.activity,
                "profile": profiles.get(recipe.profile_id),
                "loops": recipe.loops,
                "output_template": recipe.output_template,
                "default_cwd": recipe.default_cwd,
            }
            for recipe in uow.recipes.list()
        ]
    _emit(recipes, ctx.obj["json"], ctx.obj["quiet"])


@recipes_app.command("show", no_args_is_help=True)
def recipes_show(ctx: typer.Context, name: str = typer.Argument(...)) -> None:
    conn = ensure_db(ctx.obj["db"])
    with UnitOfWork(conn) as uow:
        recipe = uow.recipes.get_by_name(name)
        if recipe is None:
            raise typer.Exit(code=3)
        profile = uow.profiles.get_by_id(recipe.profile_id)
        data = {
            "name": recipe.name,
            "activity": recipe.activity,
            "profile": profile.name if profile else None,
            "loops": recipe.loops,
            "output_template": recipe.output_template,
            "default_cwd": recipe.default_cwd,
        }
    _emit(data, ctx.obj["json"], ctx.obj["quiet"])


@recipes_app.command("edit", no_args_is_help=True)
def recipes_edit(ctx: typer.Context, name: str = typer.Argument(...)) -> None:
    conn = ensure_db(ctx.obj["db"])
    with UnitOfWork(conn) as uow:
        existing = uow.recipes.get_by_name(name)
        profiles = {p.name: p.id for p in uow.profiles.list()}
        initial = {
            "name": name,
            "activity": existing.activity if existing else "plan",
            "profile": next((n for n, i in profiles.items() if existing and i == existing.profile_id), None),
            "loops": existing.loops if existing else 1,
            "output_template": existing.output_template if existing else "",
            "default_cwd": existing.default_cwd if existing else None,
        }

        def validate(payload: dict[str, Any]) -> None:
            if payload.get("name") != name:
                raise ValueError("Name cannot be changed")
            if payload.get("profile") not in profiles:
                raise ValueError("Profile not found")
            loops = int(payload.get("loops", 1))
            if loops < 1 or loops > 10:
                raise ValueError("loops must be 1-10")

        def commit(payload: dict[str, Any]) -> None:
            profile_id = profiles[payload["profile"]]
            uow.recipes.upsert(
                name=name,
                activity=payload.get("activity", "plan"),
                profile_id=profile_id,
                loops=int(payload.get("loops", 1)),
                output_template=payload.get("output_template", ""),
                default_cwd=payload.get("default_cwd"),
            )

        try:
            changed = edit_entity(
                name=name,
                initial=initial,
                before_payload=initial if existing else None,
                validate=validate,
                commit=commit,
                audit=lambda before, after, diff, metadata, action: _audit_entry(
                    uow, "recipe", name, before, after, diff, metadata, action
                ),
            )
        except EditError as exc:
            typer.secho(str(exc), fg=typer.colors.RED)
            raise typer.Exit(code=3) from exc
        if not changed:
            raise typer.Exit(code=0)


@prompts_app.command("list")
def prompts_list(ctx: typer.Context) -> None:
    conn = ensure_db(ctx.obj["db"])
    with UnitOfWork(conn) as uow:
        roles = {r.id: r.name for r in uow.roles.list()}
        prompts = [
            {
                "id": prompt.id,
                "activity": prompt.activity,
                "slot_name": prompt.slot_name,
                "stage": prompt.stage,
                "prompt_family": prompt.prompt_family,
                "role_preset": roles.get(prompt.role_preset_id) if prompt.role_preset_id else None,
                "template": prompt.template,
            }
            for prompt in uow.prompts.list()
        ]
    _emit(prompts, ctx.obj["json"], ctx.obj["quiet"])


@prompts_app.command("export", no_args_is_help=True)
def prompts_export(ctx: typer.Context, path: Path = typer.Argument(...)) -> None:
    """Export prompt templates to a JSON file."""
    conn = ensure_db(ctx.obj["db"])
    with UnitOfWork(conn) as uow:
        roles = {r.id: r.name for r in uow.roles.list()}
        prompts = [
            {
                "activity": prompt.activity,
                "slot_name": prompt.slot_name,
                "stage": prompt.stage,
                "prompt_family": prompt.prompt_family,
                "role_preset": roles.get(prompt.role_preset_id) if prompt.role_preset_id else None,
                "template": prompt.template,
            }
            for prompt in uow.prompts.list()
        ]
    path.write_text(json.dumps(prompts, ensure_ascii=True, indent=2), encoding="utf-8")
    if not ctx.obj["json"] and not ctx.obj["quiet"]:
        typer.echo(f"Exported {len(prompts)} prompts to {path}")


@prompts_app.command("import", no_args_is_help=True)
def prompts_import(ctx: typer.Context, path: Path = typer.Argument(..., exists=True, readable=True)) -> None:
    """Import prompt templates from a JSON file."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise typer.Exit(code=3)
    conn = ensure_db(ctx.obj["db"])
    file_hash = _hash_file(path)
    source = f"prompts_import:{path}:{file_hash}"
    audit_metadata = {"source_path": str(path), "source_hash": file_hash}
    audit_context = build_audit_context(metadata=audit_metadata)

    def _prompt_entity_name(
        activity: str, slot_name: str, stage: str, prompt_family: str | None, role_name: str | None
    ) -> str:
        suffix: list[str] = []
        if role_name:
            suffix.append(f"role={role_name}")
        if prompt_family:
            suffix.append(f"family={prompt_family}")
        if suffix:
            return f"{activity}/{slot_name}/{stage}:" + ",".join(suffix)
        return f"{activity}/{slot_name}/{stage}"

    with UnitOfWork(conn) as uow:
        for item in payload:
            role_id = None
            role_name = None
            if item.get("role_preset"):
                role_rec = uow.roles.get_by_name(item["role_preset"])
                if role_rec is None:
                    raise typer.Exit(code=3)
                role_id = role_rec.id
                role_name = role_rec.name
            prompt_family = item.get("prompt_family")
            existing = uow.prompts.find_by_key(
                item["activity"], item["slot_name"], item["stage"], prompt_family, role_id
            )
            before_role = None
            if existing and existing.role_preset_id:
                before_role_rec = uow.roles.get_by_id(existing.role_preset_id)
                before_role = before_role_rec.name if before_role_rec else None
            before_payload = (
                {
                    "activity": existing.activity,
                    "slot_name": existing.slot_name,
                    "stage": existing.stage,
                    "prompt_family": existing.prompt_family,
                    "role_preset": before_role,
                    "template": existing.template,
                }
                if existing
                else None
            )
            uow.prompts.upsert(
                activity=item["activity"],
                slot_name=item["slot_name"],
                stage=item["stage"],
                template=item["template"],
                prompt_family=prompt_family,
                role_preset_id=role_id,
            )
            after_payload = {
                "activity": item["activity"],
                "slot_name": item["slot_name"],
                "stage": item["stage"],
                "prompt_family": prompt_family,
                "role_preset": role_name,
                "template": item["template"],
            }
            before_json = json_dumps(redact_payload(before_payload)) if before_payload is not None else None
            after_json = json_dumps(redact_payload(after_payload))
            diff_summary = summarize_diff(before_payload, after_payload)
            action = "create" if existing is None else "update"
            uow.audit_log.add(
                entity_type="prompt",
                entity_name=_prompt_entity_name(
                    item["activity"], item["slot_name"], item["stage"], prompt_family, role_name
                ),
                action=action,
                before_json=before_json,
                after_json=after_json,
                diff_summary=diff_summary,
                source=source,
                **audit_context,
            )
    if not ctx.obj["json"] and not ctx.obj["quiet"]:
        typer.echo(f"Imported prompts from {path}")


def _find_prompt(uow: UnitOfWork, key: str, role: str | None, family: str | None) -> PromptRecord | None:
    if key.isdigit():
        return uow.prompts.get_by_id(int(key))
    if "/" in key:
        parts = key.split("/")
    elif ":" in key:
        parts = key.split(":")
    else:
        return None
    if len(parts) != 3:
        return None
    role_id = None
    if role:
        role_rec = uow.roles.get_by_name(role)
        role_id = role_rec.id if role_rec else None
    return uow.prompts.find_by_key(parts[0], parts[1], parts[2], prompt_family=family, role_preset_id=role_id)


@prompts_app.command("show", no_args_is_help=True)
def prompts_show(
    ctx: typer.Context,
    key: str = typer.Argument(...),
    role: str | None = typer.Option(None, "--role", help="Optional role preset name"),
    family: str | None = typer.Option(None, "--family", help="Optional prompt family"),
) -> None:
    conn = ensure_db(ctx.obj["db"])
    with UnitOfWork(conn) as uow:
        prompt = _find_prompt(uow, key, role, family)
        if prompt is None:
            raise typer.Exit(code=3)
        role_name = None
        if prompt.role_preset_id:
            role_rec = uow.roles.get_by_id(prompt.role_preset_id)
            role_name = role_rec.name if role_rec else None
        data = {
            "id": prompt.id,
            "activity": prompt.activity,
            "slot_name": prompt.slot_name,
            "stage": prompt.stage,
            "prompt_family": prompt.prompt_family,
            "role_preset": role_name,
            "template": prompt.template,
        }
    _emit(data, ctx.obj["json"], ctx.obj["quiet"])


@prompts_app.command("edit", no_args_is_help=True)
def prompts_edit(
    ctx: typer.Context,
    key: str = typer.Argument(...),
    role: str | None = typer.Option(None, "--role", help="Optional role preset name"),
    family: str | None = typer.Option(None, "--family", help="Optional prompt family"),
) -> None:
    conn = ensure_db(ctx.obj["db"])
    with UnitOfWork(conn) as uow:
        prompt = _find_prompt(uow, key, role, family)
        if prompt is None:
            raise typer.Exit(code=3)
        role_name = None
        if prompt.role_preset_id:
            role_rec = uow.roles.get_by_id(prompt.role_preset_id)
            role_name = role_rec.name if role_rec else None
        initial = {
            "activity": prompt.activity,
            "slot_name": prompt.slot_name,
            "stage": prompt.stage,
            "prompt_family": prompt.prompt_family,
            "role_preset": role_name,
            "template": prompt.template,
        }

        def validate(payload: dict[str, Any]) -> None:
            if payload.get("activity") != prompt.activity:
                raise ValueError("activity cannot be changed")
            if payload.get("slot_name") != prompt.slot_name:
                raise ValueError("slot_name cannot be changed")
            if payload.get("stage") != prompt.stage:
                raise ValueError("stage cannot be changed")

        def commit(payload: dict[str, Any]) -> None:
            role_id = None
            if payload.get("role_preset"):
                role_rec = uow.roles.get_by_name(payload["role_preset"])
                if role_rec is None:
                    raise ValueError("role preset not found")
                role_id = role_rec.id
            uow.prompts.upsert(
                activity=payload["activity"],
                slot_name=payload["slot_name"],
                stage=payload["stage"],
                template=payload["template"],
                prompt_family=payload.get("prompt_family"),
                role_preset_id=role_id,
            )

        try:
            changed = edit_entity(
                name=key,
                initial=initial,
                before_payload=initial,
                validate=validate,
                commit=commit,
                audit=lambda before, after, diff, metadata, action: _audit_entry(
                    uow, "prompt", key, before, after, diff, metadata, action
                ),
            )
        except EditError as exc:
            typer.secho(str(exc), fg=typer.colors.RED)
            raise typer.Exit(code=3) from exc
        if not changed:
            raise typer.Exit(code=0)


if __name__ == "__main__":
    app()
