"""Parity harness comparing legacy loop output to new engine."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Callable


def run_legacy(config_path: Path, cwd: Path) -> int:
    result = subprocess.run(
        ["python", str(Path("legacy") / "plan-review-loop.py")],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=False,
        env={"PYTHONPATH": str(cwd)},
    )
    return result.returncode


class DeterministicProvider:
    def __init__(self, responses: list[str]) -> None:
        self._responses = responses
        self._index = 0

    def next(self) -> str:
        if self._index < len(self._responses):
            value = self._responses[self._index]
            self._index += 1
            return value
        return self._responses[-1] if self._responses else ""
