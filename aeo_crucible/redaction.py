"""Redaction helpers for secrets."""

from __future__ import annotations


def redact_env_refs(value: str | None) -> str | None:
    if value is None:
        return None
    if value.startswith("env:"):
        return "env:REDACTED"
    return value
