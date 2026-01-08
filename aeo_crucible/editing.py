"""Temp-file edit workflow with validation and auditing."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import tempfile
from pathlib import Path
from typing import Callable

from aeo_crucible.db import json_dumps


class EditError(Exception):
    pass


def _redact(value: str) -> str:
    return value.replace("env:", "env:REDACTED_")


def _apply_redaction(payload: dict) -> dict:
    redacted = json.loads(json.dumps(payload))
    for key, val in list(redacted.items()):
        if isinstance(val, str) and val.startswith("env:"):
            redacted[key] = _redact(val)
        if isinstance(val, dict):
            redacted[key] = _apply_redaction(val)
        if isinstance(val, list):
            new_list = []
            for item in val:
                if isinstance(item, dict):
                    new_list.append(_apply_redaction(item))
                elif isinstance(item, str) and item.startswith("env:"):
                    new_list.append(_redact(item))
                else:
                    new_list.append(item)
            redacted[key] = new_list
    return redacted


def edit_entity(
    *,
    name: str,
    initial: dict,
    validate: Callable[[dict], None],
    commit: Callable[[dict], None],
    audit: Callable[[str | None, str | None], None],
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

    before = json_dumps(_apply_redaction(initial))
    after = json_dumps(_apply_redaction(payload))
    audit(before, after)
    return True


def build_audit_context() -> dict:
    return {
        "actor": os.environ.get("USER"),
        "host": socket.gethostname(),
        "cwd": str(Path.cwd()),
        "command": " ".join(os.sys.argv),
    }
