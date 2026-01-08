"""SQLite repositories for core entities."""

from __future__ import annotations

import sqlite3
from typing import Any

from aeo_crucible.db import json_dumps, utc_now
from aeo_crucible.models import (
    ProfileRecord,
    ProfileSlotRecord,
    PromptRecord,
    ProviderRecord,
    RecipeRecord,
    RolePresetRecord,
    RunRecord,
)


def _row_to_dataclass[T](row: sqlite3.Row | None, cls: type[T]) -> T | None:
    if row is None:
        return None
    return cls(**dict(row))


def _row_to_dataclass_required[T](row: sqlite3.Row, cls: type[T]) -> T:
    record = _row_to_dataclass(row, cls)
    if record is None:
        raise RuntimeError("Expected row to be present")
    return record


class ProviderRepo:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def list(self) -> list[ProviderRecord]:
        rows = self._conn.execute("SELECT * FROM providers ORDER BY name").fetchall()
        return [_row_to_dataclass_required(row, ProviderRecord) for row in rows]

    def get_by_name(self, name: str) -> ProviderRecord | None:
        row = self._conn.execute("SELECT * FROM providers WHERE name = ?", (name,)).fetchone()
        return _row_to_dataclass(row, ProviderRecord) if row else None

    def get_by_id(self, provider_id: int) -> ProviderRecord | None:
        row = self._conn.execute("SELECT * FROM providers WHERE id = ?", (provider_id,)).fetchone()
        return _row_to_dataclass(row, ProviderRecord) if row else None

    def upsert(self, name: str, provider_type: str, config: dict[str, Any], secret_ref: str | None) -> ProviderRecord:
        now = utc_now()
        existing = self.get_by_name(name)
        if existing:
            self._conn.execute(
                """
                UPDATE providers
                SET type = ?, config_json = ?, secret_ref = ?, updated_at = ?
                WHERE name = ?
                """,
                (provider_type, json_dumps(config), secret_ref, now, name),
            )
        else:
            self._conn.execute(
                """
                INSERT INTO providers (name, type, config_json, secret_ref, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (name, provider_type, json_dumps(config), secret_ref, now, now),
            )
        record = self.get_by_name(name)
        if record is None:
            raise RuntimeError(f"Provider upsert failed for {name}")
        return record


class RolePresetRepo:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def list(self) -> list[RolePresetRecord]:
        rows = self._conn.execute("SELECT * FROM role_presets ORDER BY name").fetchall()
        return [_row_to_dataclass_required(row, RolePresetRecord) for row in rows]

    def get_by_name(self, name: str) -> RolePresetRecord | None:
        row = self._conn.execute("SELECT * FROM role_presets WHERE name = ?", (name,)).fetchone()
        return _row_to_dataclass(row, RolePresetRecord) if row else None

    def get_by_id(self, role_id: int) -> RolePresetRecord | None:
        row = self._conn.execute("SELECT * FROM role_presets WHERE id = ?", (role_id,)).fetchone()
        return _row_to_dataclass(row, RolePresetRecord) if row else None

    def upsert(
        self,
        name: str,
        provider_id: int,
        prompt_family: str | None,
        config: dict[str, Any],
        timeout_seconds: int | None,
        supports_resume: bool,
    ) -> RolePresetRecord:
        now = utc_now()
        existing = self.get_by_name(name)
        if existing:
            self._conn.execute(
                """
                UPDATE role_presets
                SET provider_id = ?, prompt_family = ?, config_json = ?, timeout_seconds = ?, supports_resume = ?, updated_at = ?
                WHERE name = ?
                """,
                (
                    provider_id,
                    prompt_family,
                    json_dumps(config),
                    timeout_seconds,
                    int(supports_resume),
                    now,
                    name,
                ),
            )
        else:
            self._conn.execute(
                """
                INSERT INTO role_presets (name, provider_id, prompt_family, config_json, timeout_seconds, supports_resume, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    name,
                    provider_id,
                    prompt_family,
                    json_dumps(config),
                    timeout_seconds,
                    int(supports_resume),
                    now,
                    now,
                ),
            )
        record = self.get_by_name(name)
        if record is None:
            raise RuntimeError(f"Role preset upsert failed for {name}")
        return record


class ProfileRepo:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def list(self) -> list[ProfileRecord]:
        rows = self._conn.execute("SELECT * FROM profiles ORDER BY name").fetchall()
        return [_row_to_dataclass_required(row, ProfileRecord) for row in rows]

    def get_by_name(self, name: str) -> ProfileRecord | None:
        row = self._conn.execute("SELECT * FROM profiles WHERE name = ?", (name,)).fetchone()
        return _row_to_dataclass(row, ProfileRecord) if row else None

    def get_by_id(self, profile_id: int) -> ProfileRecord | None:
        row = self._conn.execute("SELECT * FROM profiles WHERE id = ?", (profile_id,)).fetchone()
        return _row_to_dataclass(row, ProfileRecord) if row else None

    def upsert(self, name: str, description: str | None) -> ProfileRecord:
        now = utc_now()
        existing = self.get_by_name(name)
        if existing:
            self._conn.execute(
                "UPDATE profiles SET description = ?, updated_at = ? WHERE name = ?",
                (description, now, name),
            )
        else:
            self._conn.execute(
                "INSERT INTO profiles (name, description, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (name, description, now, now),
            )
        record = self.get_by_name(name)
        if record is None:
            raise RuntimeError(f"Profile upsert failed for {name}")
        return record


class ProfileSlotRepo:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def list_for_profile(self, profile_id: int) -> list[ProfileSlotRecord]:
        rows = self._conn.execute(
            "SELECT * FROM profile_slots WHERE profile_id = ? ORDER BY slot_name",
            (profile_id,),
        ).fetchall()
        return [_row_to_dataclass_required(row, ProfileSlotRecord) for row in rows]

    def replace_slots(self, profile_id: int, slots: list[ProfileSlotRecord]) -> None:
        self._conn.execute("DELETE FROM profile_slots WHERE profile_id = ?", (profile_id,))
        for slot in slots:
            self._conn.execute(
                "INSERT INTO profile_slots (profile_id, slot_name, role_preset_id) VALUES (?, ?, ?)",
                (profile_id, slot.slot_name, slot.role_preset_id),
            )


class RecipeRepo:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def list(self) -> list[RecipeRecord]:
        rows = self._conn.execute("SELECT * FROM recipes ORDER BY name").fetchall()
        return [_row_to_dataclass_required(row, RecipeRecord) for row in rows]

    def get_by_name(self, name: str) -> RecipeRecord | None:
        row = self._conn.execute("SELECT * FROM recipes WHERE name = ?", (name,)).fetchone()
        return _row_to_dataclass(row, RecipeRecord) if row else None

    def get_by_id(self, recipe_id: int) -> RecipeRecord | None:
        row = self._conn.execute("SELECT * FROM recipes WHERE id = ?", (recipe_id,)).fetchone()
        return _row_to_dataclass(row, RecipeRecord) if row else None

    def upsert(
        self,
        name: str,
        activity: str,
        profile_id: int,
        loops: int,
        output_template: str,
        default_cwd: str | None,
    ) -> RecipeRecord:
        now = utc_now()
        existing = self.get_by_name(name)
        if existing:
            self._conn.execute(
                """
                UPDATE recipes
                SET activity = ?, profile_id = ?, loops = ?, output_template = ?, default_cwd = ?, updated_at = ?
                WHERE name = ?
                """,
                (activity, profile_id, loops, output_template, default_cwd, now, name),
            )
        else:
            self._conn.execute(
                """
                INSERT INTO recipes (name, activity, profile_id, loops, output_template, default_cwd, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (name, activity, profile_id, loops, output_template, default_cwd, now, now),
            )
        record = self.get_by_name(name)
        if record is None:
            raise RuntimeError(f"Recipe upsert failed for {name}")
        return record


class PromptRepo:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def list(self) -> list[PromptRecord]:
        rows = self._conn.execute("SELECT * FROM prompts ORDER BY activity, slot_name, stage, id").fetchall()
        return [_row_to_dataclass_required(row, PromptRecord) for row in rows]

    def get_by_id(self, prompt_id: int) -> PromptRecord | None:
        row = self._conn.execute("SELECT * FROM prompts WHERE id = ?", (prompt_id,)).fetchone()
        return _row_to_dataclass(row, PromptRecord)

    def find_by_key(
        self,
        activity: str,
        slot_name: str,
        stage: str,
        prompt_family: str | None = None,
        role_preset_id: int | None = None,
    ) -> PromptRecord | None:
        row = self._conn.execute(
            """
            SELECT * FROM prompts
            WHERE activity = ? AND slot_name = ? AND stage = ?
              AND COALESCE(prompt_family, '') = COALESCE(?, '')
              AND COALESCE(role_preset_id, 0) = COALESCE(?, 0)
            """,
            (activity, slot_name, stage, prompt_family, role_preset_id),
        ).fetchone()
        return _row_to_dataclass(row, PromptRecord) if row else None

    def upsert(
        self,
        activity: str,
        slot_name: str,
        stage: str,
        template: str,
        prompt_family: str | None = None,
        role_preset_id: int | None = None,
    ) -> PromptRecord:
        now = utc_now()
        row = self._conn.execute(
            """
            SELECT * FROM prompts
            WHERE activity = ? AND slot_name = ? AND stage = ?
              AND COALESCE(prompt_family, '') = COALESCE(?, '')
              AND COALESCE(role_preset_id, 0) = COALESCE(?, 0)
            """,
            (activity, slot_name, stage, prompt_family, role_preset_id),
        ).fetchone()
        if row:
            self._conn.execute(
                """
                UPDATE prompts
                SET template = ?, updated_at = ?
                WHERE id = ?
                """,
                (template, now, row["id"]),
            )
            row = self._conn.execute("SELECT * FROM prompts WHERE id = ?", (row["id"],)).fetchone()
        else:
            self._conn.execute(
                """
                INSERT INTO prompts (activity, slot_name, stage, prompt_family, role_preset_id, template, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (activity, slot_name, stage, prompt_family, role_preset_id, template, now, now),
            )
            row = self._conn.execute(
                """
                SELECT * FROM prompts
                WHERE activity = ? AND slot_name = ? AND stage = ?
                  AND COALESCE(prompt_family, '') = COALESCE(?, '')
                  AND COALESCE(role_preset_id, 0) = COALESCE(?, 0)
                """,
                (activity, slot_name, stage, prompt_family, role_preset_id),
            ).fetchone()
        record = _row_to_dataclass(row, PromptRecord)
        if record is None:
            raise RuntimeError("Prompt upsert failed")
        return record

    def resolve(
        self, activity: str, slot_name: str, stage: str, prompt_family: str | None, role_preset_id: int | None
    ) -> PromptRecord | None:
        # Role-specific override
        if role_preset_id is not None:
            row = self._conn.execute(
                """
                SELECT * FROM prompts
                WHERE activity = ? AND slot_name = ? AND stage = ? AND role_preset_id = ?
                """,
                (activity, slot_name, stage, role_preset_id),
            ).fetchone()
            if row:
                return _row_to_dataclass(row, PromptRecord)
        # Family-level override
        if prompt_family:
            row = self._conn.execute(
                """
                SELECT * FROM prompts
                WHERE activity = ? AND slot_name = ? AND stage = ? AND prompt_family = ? AND role_preset_id IS NULL
                """,
                (activity, slot_name, stage, prompt_family),
            ).fetchone()
            if row:
                return _row_to_dataclass(row, PromptRecord)
        # Global
        row = self._conn.execute(
            """
            SELECT * FROM prompts
            WHERE activity = ? AND slot_name = ? AND stage = ?
              AND prompt_family IS NULL AND role_preset_id IS NULL
            """,
            (activity, slot_name, stage),
        ).fetchone()
        return _row_to_dataclass(row, PromptRecord)


class RunRepo:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def create(
        self,
        recipe_id: int | None,
        activity: str,
        input_text: str | None,
        output_path: str | None,
        artifact_dir: str | None,
        cwd: str | None,
        loops_configured: int,
    ) -> int:
        now = utc_now()
        cursor = self._conn.execute(
            """
            INSERT INTO runs (recipe_id, activity, input_text, output_path, artifact_dir, cwd, status,
                loops_configured, loops_completed, started_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                recipe_id,
                activity,
                input_text,
                output_path,
                artifact_dir,
                cwd,
                "created",
                loops_configured,
                0,
                now,
            ),
        )
        if cursor.lastrowid is None:
            raise RuntimeError("Run insert failed")
        return int(cursor.lastrowid)

    def update_artifact_dir(self, run_id: int, artifact_dir: str) -> None:
        self._conn.execute("UPDATE runs SET artifact_dir = ? WHERE id = ?", (artifact_dir, run_id))

    def update_status(self, run_id: int, status: str, loops_completed: int | None = None) -> None:
        now = utc_now()
        if loops_completed is None:
            self._conn.execute(
                "UPDATE runs SET status = ?, finished_at = ? WHERE id = ?",
                (status, now, run_id),
            )
        else:
            self._conn.execute(
                "UPDATE runs SET status = ?, loops_completed = ?, finished_at = ? WHERE id = ?",
                (status, loops_completed, now, run_id),
            )

    def set_running(self, run_id: int) -> None:
        self._conn.execute("UPDATE runs SET status = ? WHERE id = ?", ("running", run_id))

    def get(self, run_id: int) -> RunRecord | None:
        row = self._conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        return _row_to_dataclass(row, RunRecord) if row else None


class InteractionRepo:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def create(
        self,
        run_id: int,
        loop_number: int,
        slot_name: str,
        role_preset_id: int,
        provider_id: int,
        prompt: str,
        response: str | None,
        session_id: str | None,
        duration_ms: int | None,
        success: bool,
    ) -> int:
        now = utc_now()
        cursor = self._conn.execute(
            """
            INSERT INTO interactions (run_id, loop_number, slot_name, role_preset_id, provider_id, prompt,
                response, session_id, duration_ms, success, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                loop_number,
                slot_name,
                role_preset_id,
                provider_id,
                prompt,
                response,
                session_id,
                duration_ms,
                int(success),
                now,
            ),
        )
        if cursor.lastrowid is None:
            raise RuntimeError("Interaction insert failed")
        return int(cursor.lastrowid)


class AuditLogRepo:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def add(
        self,
        entity_type: str,
        entity_name: str,
        action: str | None,
        before_json: str | None,
        after_json: str | None,
        diff_summary: str | None,
        metadata_json: str | None,
        actor_user: str | None,
        actor_host: str | None,
        actor_pid: int | None,
        cwd: str | None,
        command: str | None,
        argv_json: str | None,
        source: str | None,
    ) -> int:
        now = utc_now()
        cursor = self._conn.execute(
            """
            INSERT INTO audit_log (
                entity_type,
                entity_name,
                action,
                before_json,
                after_json,
                actor_user,
                actor_host,
                actor_pid,
                cwd,
                command,
                argv_json,
                diff_summary,
                metadata_json,
                source,
                created_at,
                actor,
                host
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entity_type,
                entity_name,
                action,
                before_json,
                after_json,
                actor_user,
                actor_host,
                actor_pid,
                cwd,
                command,
                argv_json,
                diff_summary,
                metadata_json,
                source,
                now,
                actor_user,
                actor_host,
            ),
        )
        if cursor.lastrowid is None:
            raise RuntimeError("Audit log insert failed")
        return int(cursor.lastrowid)
