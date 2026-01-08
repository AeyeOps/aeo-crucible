"""SQLite migration tests."""

from __future__ import annotations

from pathlib import Path

from aeo_crucible.db import ensure_db


def test_db_migrations_apply(tmp_path: Path) -> None:
    db_path = tmp_path / "aeo.db"
    conn = ensure_db(db_path)
    rows = conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()
    versions = [row["version"] for row in rows]
    assert versions == [1, 2]
