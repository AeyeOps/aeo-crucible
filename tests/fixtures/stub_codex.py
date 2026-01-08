#!/usr/bin/env python3
"""Deterministic Codex CLI stub for parity tests."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path


def _extract_path(prompt: str) -> Path | None:
    patterns = [
        r"Save the plan document to:\s*(.+)",
        r"Update the plan at\s*(.+)",
    ]
    for pattern in patterns:
        match = re.search(pattern, prompt)
        if match:
            return Path(match.group(1).strip())
    return None


def main() -> int:
    _ = sys.argv
    prompt = sys.stdin.read()
    if "Review" in prompt or "review" in prompt:
        content = "REVIEW_NOTES"
    elif "Update the plan" in prompt or "Refine" in prompt:
        content = "PLAN_V2"
    else:
        content = "PLAN_V1"
    plan_path = _extract_path(prompt)
    if plan_path:
        plan_path.parent.mkdir(parents=True, exist_ok=True)
        plan_path.write_text(content, encoding="utf-8")

    print(json.dumps({"type": "thread.started", "thread_id": "thread_stub"}))
    print(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": content}}))
    print(json.dumps({"type": "turn.completed"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
