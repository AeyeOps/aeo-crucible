"""CLI entry point for aeo-crucible.

This module intentionally implements a PRD-aligned command surface first.
Behavior is implemented incrementally as the SQLite-first engine lands.
"""

from __future__ import annotations

from pathlib import Path

import typer

app = typer.Typer(name="aeo-crucible", help="Multi-model AI orchestration: plan, review, iterate")

config_app = typer.Typer(help="Configuration validation utilities.")
providers_app = typer.Typer(help="Provider registry management.")
roles_app = typer.Typer(help="Role preset registry management.")
profiles_app = typer.Typer(help="Profile (slot mapping) registry management.")
recipes_app = typer.Typer(help="Recipe registry management.")
prompts_app = typer.Typer(help="Prompt template registry management.")

app.add_typer(config_app, name="config")
app.add_typer(providers_app, name="providers")
app.add_typer(roles_app, name="roles")
app.add_typer(profiles_app, name="profiles")
app.add_typer(recipes_app, name="recipes")
app.add_typer(prompts_app, name="prompts")


def _default_db_path() -> Path:
    return Path.home() / ".config" / "aeo-crucible" / "aeo-crucible.db"


def _not_implemented(feature: str) -> None:
    typer.secho(f"Not implemented yet: {feature}", fg=typer.colors.YELLOW, err=True)
    raise typer.Exit(code=5)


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
    json: bool = typer.Option(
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
    ctx.obj = {
        "db": db or _default_db_path(),
        "cwd": cwd,
        "json": json,
        "quiet": quiet,
    }


@app.command()
def init(ctx: typer.Context) -> None:
    """Initialize an empty SQLite DB (schema+migrations only)."""
    _not_implemented(f"init (db={ctx.obj['db']})")


@app.command("import-yaml")
def import_yaml(path: Path = typer.Argument(..., exists=True, dir_okay=False, readable=True)) -> None:
    """Import a YAML config artifact into the SQLite system of record."""
    _not_implemented(f"import-yaml ({path})")


@config_app.command("validate")
def config_validate() -> None:
    """Validate DB-backed configuration and prompts without writing."""
    _not_implemented("config validate")


@app.command()
def plan(
    requirement: str = typer.Argument(..., help="Task/requirement text to plan."),
    recipe: str | None = typer.Option(None, "--recipe", help="Recipe name to use."),
    loops: int | None = typer.Option(None, "--loops", help="Override loop count for this run."),
    out: Path | None = typer.Option(None, "--out", help="Write primary output artifact to this path."),
) -> None:
    """Run the plan activity."""
    _not_implemented("plan")


@app.command()
def review(
    target: Path = typer.Argument(..., exists=True, help="File or directory to review."),
    recipe: str | None = typer.Option(None, "--recipe", help="Recipe name to use."),
    out: Path | None = typer.Option(None, "--out", help="Write primary output artifact to this path."),
) -> None:
    """Run the review activity."""
    _not_implemented("review")


@app.command()
def run(
    activity: str = typer.Option(..., "--activity", help="Activity name."),
    recipe: str | None = typer.Option(None, "--recipe", help="Recipe name to use."),
    loops: int | None = typer.Option(None, "--loops", help="Override loop count for this run."),
    out: Path | None = typer.Option(None, "--out", help="Write primary output artifact to this path."),
) -> None:
    """Run an arbitrary activity/recipe combination."""
    _not_implemented("run")


def _registry_stub(entity: str) -> None:
    _not_implemented(f"{entity} registry commands")


@providers_app.command("list")
def providers_list() -> None:
    _registry_stub("providers list")


@providers_app.command("show")
def providers_show(name: str = typer.Argument(...)) -> None:
    _registry_stub(f"providers show {name}")


@providers_app.command("edit")
def providers_edit(name: str = typer.Argument(...)) -> None:
    _registry_stub(f"providers edit {name}")


@roles_app.command("list")
def roles_list() -> None:
    _registry_stub("roles list")


@roles_app.command("show")
def roles_show(name: str = typer.Argument(...)) -> None:
    _registry_stub(f"roles show {name}")


@roles_app.command("edit")
def roles_edit(name: str = typer.Argument(...)) -> None:
    _registry_stub(f"roles edit {name}")


@profiles_app.command("list")
def profiles_list() -> None:
    _registry_stub("profiles list")


@profiles_app.command("show")
def profiles_show(name: str = typer.Argument(...)) -> None:
    _registry_stub(f"profiles show {name}")


@profiles_app.command("edit")
def profiles_edit(name: str = typer.Argument(...)) -> None:
    _registry_stub(f"profiles edit {name}")


@recipes_app.command("list")
def recipes_list() -> None:
    _registry_stub("recipes list")


@recipes_app.command("show")
def recipes_show(name: str = typer.Argument(...)) -> None:
    _registry_stub(f"recipes show {name}")


@recipes_app.command("edit")
def recipes_edit(name: str = typer.Argument(...)) -> None:
    _registry_stub(f"recipes edit {name}")


@prompts_app.command("list")
def prompts_list() -> None:
    _registry_stub("prompts list")


@prompts_app.command("show")
def prompts_show(key: str = typer.Argument(...)) -> None:
    _registry_stub(f"prompts show {key}")


@prompts_app.command("edit")
def prompts_edit(key: str = typer.Argument(...)) -> None:
    _registry_stub(f"prompts edit {key}")


if __name__ == "__main__":
    app()
