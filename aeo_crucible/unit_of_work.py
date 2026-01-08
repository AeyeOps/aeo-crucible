"""Unit of work for transactional repository access."""

from __future__ import annotations

import sqlite3
from contextlib import AbstractContextManager
from types import TracebackType
from typing import Literal

from aeo_crucible.repositories import (
    AuditLogRepo,
    InteractionRepo,
    ProfileRepo,
    ProfileSlotRepo,
    PromptRepo,
    ProviderRepo,
    RecipeRepo,
    RolePresetRepo,
    RunRepo,
)


class UnitOfWork(AbstractContextManager["UnitOfWork"]):
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.providers = ProviderRepo(conn)
        self.roles = RolePresetRepo(conn)
        self.profiles = ProfileRepo(conn)
        self.profile_slots = ProfileSlotRepo(conn)
        self.recipes = RecipeRepo(conn)
        self.prompts = PromptRepo(conn)
        self.runs = RunRepo(conn)
        self.interactions = InteractionRepo(conn)
        self.audit_log = AuditLogRepo(conn)

    def __enter__(self) -> UnitOfWork:
        self.conn.execute("BEGIN")
        return self

    def commit(self) -> None:
        self.conn.commit()

    def rollback(self) -> None:
        self.conn.rollback()

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> Literal[False]:
        if exc_type is None:
            self.commit()
        else:
            self.rollback()
        return False
