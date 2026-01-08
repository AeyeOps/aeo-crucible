"""SQLite connection and migration helpers."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from importlib import resources
from pathlib import Path

DEFAULT_DB_RELATIVE = Path(".config") / "aeo-crucible" / "aeo-crucible.db"


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    sql: str


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()  # noqa: UP017


def default_db_path() -> Path:
    return Path.home() / DEFAULT_DB_RELATIVE


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def _load_migrations() -> list[Migration]:
    migrations: list[Migration] = []
    migrations_dir = resources.files("aeo_crucible.migrations")
    for entry in sorted(migrations_dir.iterdir(), key=lambda item: item.name):
        if Path(entry.name).suffix != ".sql":
            continue
        name = entry.name
        version_str = name.split("_")[0]
        try:
            version = int(version_str)
        except ValueError as exc:
            raise ValueError(f"Invalid migration filename: {name}") from exc
        sql = entry.read_text(encoding="utf-8")
        migrations.append(Migration(version=version, name=name, sql=sql))
    return migrations


def _ensure_migrations_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            applied_at TEXT NOT NULL
        )
        """
    )


def applied_migrations(conn: sqlite3.Connection) -> set[int]:
    _ensure_migrations_table(conn)
    rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
    return {row["version"] for row in rows}


def apply_migrations(conn: sqlite3.Connection) -> None:
    _ensure_migrations_table(conn)
    existing = applied_migrations(conn)
    for migration in _load_migrations():
        if migration.version in existing:
            continue
        with conn:
            conn.executescript(migration.sql)
            conn.execute(
                "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                (migration.version, utc_now()),
            )


def ensure_db(db_path: Path) -> sqlite3.Connection:
    conn = connect(db_path)
    apply_migrations(conn)
    return conn


def json_dumps(value: object) -> str:
    return json.dumps(value, sort_keys=True, indent=2, ensure_ascii=True)
