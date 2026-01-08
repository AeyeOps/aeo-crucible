"""Legacy YAML import tests."""

from __future__ import annotations

from pathlib import Path

from aeo_crucible.db import ensure_db
from aeo_crucible.unit_of_work import UnitOfWork
from aeo_crucible.yaml_import import import_yaml


def test_import_legacy_yaml(tmp_path: Path) -> None:
    db_path = tmp_path / "aeo.db"
    conn = ensure_db(db_path)
    yaml_path = Path("legacy") / "plan-review-loop.yaml"
    with UnitOfWork(conn) as uow:
        result = import_yaml(yaml_path, uow)
    assert result.errors == []
    assert any("request.description" in warning for warning in result.warnings)
    with UnitOfWork(conn) as uow:
        providers = uow.providers.list()
        assert {p.name for p in providers} >= {"claude-cli", "codex-cli", "gemini-cli"}
        recipe = uow.recipes.get_by_name("plan-review-loop")
        assert recipe is not None
        profile = uow.profiles.get_by_name("plan-review-loop")
        assert profile is not None
        prompts = uow.prompts.list()
        assert any(p.stage == "initial" for p in prompts)
