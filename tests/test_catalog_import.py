"""Catalog import tests."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from aeo_crucible.cli import app
from aeo_crucible.db import ensure_db


def test_import_catalog_directory(tmp_path: Path) -> None:
    db_path = tmp_path / "aeo.db"
    catalog_dir = tmp_path / "catalog"
    catalog_dir.mkdir()
    catalog_file = catalog_dir / "catalog.yaml"
    catalog_file.write_text(
        json.dumps(
            {
                "providers": [{"name": "claude-cli", "type": "claude_cli", "config": {}, "secret_ref": None}],
                "roles": [
                    {
                        "name": "planner-claude",
                        "provider": "claude-cli",
                        "prompt_family": "claude",
                        "config": {"command_template": "echo test", "resume_template": None, "env": {}},
                        "timeout_seconds": 10,
                        "supports_resume": False,
                    }
                ],
                "profiles": [
                    {
                        "name": "plan-profile",
                        "description": "Plan only",
                        "slots": {"planner": "planner-claude"},
                    }
                ],
                "recipes": [
                    {
                        "name": "plan-recipe",
                        "activity": "plan",
                        "profile": "plan-profile",
                        "loops": 1,
                        "output_template": "plan.md",
                    }
                ],
                "prompts": [
                    {
                        "activity": "plan",
                        "slot_name": "planner",
                        "stage": "initial",
                        "template": "Plan {requirement} -> {output_path}",
                    }
                ],
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    runner = CliRunner()
    result = runner.invoke(app, ["--db", str(db_path), "import", str(catalog_dir)])
    assert result.exit_code == 0

    conn = ensure_db(db_path)
    providers = conn.execute("SELECT name FROM providers").fetchall()
    assert {row["name"] for row in providers} == {"claude-cli"}
    roles = conn.execute("SELECT name FROM role_presets").fetchall()
    assert {row["name"] for row in roles} == {"planner-claude"}
    profiles = conn.execute("SELECT name FROM profiles").fetchall()
    assert {row["name"] for row in profiles} == {"plan-profile"}
    recipes = conn.execute("SELECT name FROM recipes").fetchall()
    assert {row["name"] for row in recipes} == {"plan-recipe"}
    prompts = conn.execute("SELECT activity, slot_name, stage FROM prompts").fetchall()
    assert len(prompts) == 1

    # re-import should skip existing
    result_again = runner.invoke(app, ["--db", str(db_path), "import", str(catalog_dir)])
    assert result_again.exit_code == 0
    assert "already exists" in result_again.output
