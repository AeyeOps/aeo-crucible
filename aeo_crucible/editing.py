"""Temp-file edit workflow with validation and auditing."""

from __future__ import annotations

import getpass
import json
import os
import socket
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from aeo_crucible.db import json_dumps


class EditError(Exception):
    pass


REDACTION_KEYS = ("key", "token", "secret", "password", "authorization")


def _redact_env(value: str) -> str:
    return value.replace("env:", "env:REDACTED_")


def _should_redact_key(key: str) -> bool:
    lowered = key.lower()
    return any(fragment in lowered for fragment in REDACTION_KEYS)


def redact_payload(payload: Any, key: str | None = None) -> Any:
    if payload is None:
        return None
    if key and _should_redact_key(key):
        return "REDACTED"
    if isinstance(payload, str):
        return _redact_env(payload) if payload.startswith("env:") else payload
    if isinstance(payload, dict):
        return {item_key: redact_payload(item_value, item_key) for item_key, item_value in payload.items()}
    if isinstance(payload, list):
        return [redact_payload(item) for item in payload]
    return payload


def summarize_diff(before: dict[str, Any] | None, after: dict[str, Any] | None) -> str | None:
    if before is None and after is None:
        return None
    if before is None:
        return "created"
    if after is None:
        return "deleted"
    if before == after:
        return "no_change"
    before_keys = set(before.keys())
    after_keys = set(after.keys())
    added = sorted(after_keys - before_keys)
    removed = sorted(before_keys - after_keys)
    changed = sorted(key for key in before_keys & after_keys if before.get(key) != after.get(key))
    parts: list[str] = []
    if added:
        parts.append(f"added={','.join(added)}")
    if removed:
        parts.append(f"removed={','.join(removed)}")
    if changed:
        parts.append(f"updated={','.join(changed)}")
    return "; ".join(parts) if parts else "updated"


def edit_entity(
    *,
    name: str,
    initial: dict[str, Any],
    before_payload: dict[str, Any] | None = None,
    validate: Callable[[dict[str, Any]], None],
    commit: Callable[[dict[str, Any]], None],
    audit: Callable[[str | None, str | None, str | None, dict[str, Any] | None, str], None],
) -> bool:
    editor = os.environ.get("EDITOR")
    if not editor:
        raise EditError("$EDITOR is not set")

    initial_payload = json_dumps(initial)
    with tempfile.NamedTemporaryFile("w+", suffix=".json", delete=False, encoding="utf-8") as handle:
        handle.write(initial_payload)
        handle.flush()
        temp_path = Path(handle.name)

    try:
        subprocess.run(f"{editor} {temp_path}", shell=True, check=False)
        edited = temp_path.read_text(encoding="utf-8")
    finally:
        temp_path.unlink(missing_ok=True)

    if edited.strip() == initial_payload.strip():
        return False

    try:
        payload = json.loads(edited)
    except json.JSONDecodeError as exc:
        raise EditError(f"Edited content is not valid JSON: {exc}") from exc

    validate(payload)
    commit(payload)

    metadata = {"editor": editor, "temp_path": str(temp_path)}
    before_state = before_payload if before_payload is not None else None
    before_json = json_dumps(redact_payload(before_state)) if before_state is not None else None
    after_json = json_dumps(redact_payload(payload))
    diff_summary = summarize_diff(before_state, payload)
    action = "create" if before_state is None else "update"
    audit(before_json, after_json, diff_summary, metadata, action)
    return True


def build_audit_context(metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    argv = list(sys.argv)
    return {
        "actor_user": getpass.getuser() or os.environ.get("USER"),
        "actor_host": socket.gethostname(),
        "actor_pid": os.getpid(),
        "cwd": str(Path.cwd()),
        "command": " ".join(argv),
        "argv_json": json_dumps(argv),
        "metadata_json": json_dumps(redact_payload(metadata)) if metadata else None,
    }
