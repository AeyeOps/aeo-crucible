"""CLI output helpers."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import typer


@dataclass
class RunSummary:
    ok: bool
    db_path: str
    command: str
    run_id: int | None
    status: str
    activity: str | None
    recipe: str | None
    output_path: str | None
    artifact_dir: str | None
    errors: list[str]
    warnings: list[str]
    timing_ms: int | None = None
    loops_configured: int | None = None
    loops_completed: int | None = None

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=True)


def emit_summary(summary: RunSummary, json_mode: bool, quiet: bool) -> None:
    if json_mode:
        typer.echo(summary.to_json())
        return
    if quiet:
        return
    if summary.ok:
        typer.secho(f"Run {summary.run_id} {summary.status}", fg=typer.colors.GREEN)
        if summary.output_path:
            typer.echo(f"Output: {summary.output_path}")
        if summary.artifact_dir:
            typer.echo(f"Artifacts: {summary.artifact_dir}")
    else:
        typer.secho(f"Run failed ({summary.status})", fg=typer.colors.RED)
        for error in summary.errors:
            typer.secho(error, fg=typer.colors.RED)


def emit_validation(errors: list[str], json_mode: bool, quiet: bool) -> None:
    if json_mode:
        payload = {"ok": not errors, "errors": errors}
        typer.echo(json.dumps(payload, ensure_ascii=True))
        return
    if quiet:
        return
    if errors:
        typer.secho("Configuration invalid", fg=typer.colors.RED)
        for err in errors:
            typer.echo(f"- {err}")
    else:
        typer.secho("Configuration valid", fg=typer.colors.GREEN)
