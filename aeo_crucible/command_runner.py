"""Command execution helpers for CLI-backed providers."""

from __future__ import annotations

import os
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from aeo_crucible.env import load_env_file


@dataclass
class CommandResult:
    stdout: str
    stderr: str
    exit_code: int
    duration_ms: int


class CommandRunner:
    def __init__(self, env_file: Path | None = None) -> None:
        self.env_file = env_file

    def run(
        self,
        command: str,
        prompt: str,
        cwd: Path | None,
        timeout_seconds: int | None,
        env: dict[str, str] | None = None,
    ) -> CommandResult:
        start = time.perf_counter()
        merged_env = os.environ.copy()
        if self.env_file:
            merged_env.update(load_env_file(self.env_file))
        if env:
            merged_env.update(env)
        result = subprocess.run(
            command,
            shell=True,
            cwd=str(cwd) if cwd else None,
            input=prompt,
            text=True,
            capture_output=True,
            timeout=timeout_seconds,
            env=merged_env,
            check=False,
        )
        duration_ms = int((time.perf_counter() - start) * 1000)
        return CommandResult(
            stdout=result.stdout,
            stderr=result.stderr,
            exit_code=result.returncode,
            duration_ms=duration_ms,
        )
