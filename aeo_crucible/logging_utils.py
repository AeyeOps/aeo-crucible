"""Structured logging helpers."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass
class LogContext:
    command: str
    db_path: str
    run_id: int | None = None
    activity: str | None = None
    recipe: str | None = None
    slot: str | None = None
    provider: str | None = None
    role_preset: str | None = None
    status: str | None = None
    duration_ms: int | None = None
    error_category: str | None = None


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname,
            "message": record.getMessage(),
        }
        extra = getattr(record, "extra", None)
        if isinstance(extra, dict):
            payload.update(extra)
        return json.dumps(payload, ensure_ascii=True)


def get_logger(name: str = "aeo-crucible") -> logging.Logger:
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)
    return logger


def log_info(logger: logging.Logger, message: str, ctx: LogContext) -> None:
    logger.info(message, extra={"extra": ctx.__dict__})


def log_error(logger: logging.Logger, message: str, ctx: LogContext) -> None:
    logger.error(message, extra={"extra": ctx.__dict__})
