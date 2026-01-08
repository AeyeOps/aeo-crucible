"""Prompt import audit logging tests."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from typer.testing import CliRunner

from aeo_crucible.cli import app
from aeo_crucible.db import ensure_db


def test_prompts_import_audits(tmp_path: Path) -> None:
    db_path = tmp_path / "aeo.db"
    payload = [
        {
            "activity": "plan",
            "slot_name": "planner",
            "stage": "initial",
            "prompt_family": None,
            "role_preset": None,
            "template": "Plan {requirement}",
        }
    ]
    prompts_path = tmp_path / "prompts.json"
    prompts_path.write_text(json.dumps(payload), encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(app, ["--db", str(db_path), "prompts", "import", str(prompts_path)])
    assert result.exit_code == 0

    conn = ensure_db(db_path)
    rows = conn.execute("SELECT entity_type, source FROM audit_log").fetchall()
    assert rows
    expected_hash = hashlib.sha256(prompts_path.read_bytes()).hexdigest()
    expected_source = f"prompts_import:{prompts_path}:{expected_hash}"
    assert any(row["entity_type"] == "prompt" and row["source"] == expected_source for row in rows)
