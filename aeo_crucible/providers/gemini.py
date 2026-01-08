"""Gemini CLI provider."""

from __future__ import annotations

import json
import shlex
from dataclasses import dataclass
from pathlib import Path

from aeo_crucible.command_runner import CommandRunner
from aeo_crucible.providers.base import ProviderBase, ProviderResult


@dataclass
class GeminiCliConfig:
    command_template: str
    resume_template: str | None
    timeout_seconds: int | None
    env: dict[str, str]


class GeminiCliProvider(ProviderBase):
    """Gemini CLI execution wrapper."""

    def __init__(self, config: GeminiCliConfig, runner: CommandRunner, cwd: Path | None) -> None:
        self._config = config
        self._runner = runner
        self._cwd = cwd

    @property
    def name(self) -> str:
        return "GeminiCLI"

    @property
    def icon(self) -> str:
        return ""

    def run(
        self, prompt: str, session_id: str | None = None, use_resume: bool = False, **kwargs: object
    ) -> ProviderResult:
        _ = kwargs
        template = self._config.command_template
        if use_resume and session_id and self._config.resume_template:
            template = self._config.resume_template.format(session_id=session_id)
        command = f"{template} {shlex.quote(prompt)}"
        result = self._runner.run(
            command=command,
            prompt="",
            cwd=self._cwd,
            timeout_seconds=self._config.timeout_seconds,
            env=self._config.env,
        )
        duration_seconds = result.duration_ms / 1000.0
        raw_output = f"{result.stdout}{result.stderr}"
        if result.exit_code != 0:
            return ProviderResult(
                output="",
                raw_output=raw_output,
                duration_seconds=duration_seconds,
                success=False,
                error_message=result.stderr.strip() or "Gemini CLI failed",
                exit_code=result.exit_code,
            )
        try:
            payload = json.loads(result.stdout.strip())
            output = payload.get("response", payload.get("result", result.stdout.strip()))
            session = payload.get("session_id")
        except json.JSONDecodeError:
            output = result.stdout.strip()
            session = None
        return ProviderResult(
            output=output,
            raw_output=result.stdout,
            duration_seconds=duration_seconds,
            success=True,
            session_id=session,
        )
