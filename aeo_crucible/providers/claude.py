"""Claude CLI provider."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from aeo_crucible.command_runner import CommandRunner
from aeo_crucible.providers.base import ProviderBase, ProviderResult


@dataclass
class ClaudeCliConfig:
    command_template: str
    resume_template: str | None
    timeout_seconds: int | None
    env: dict[str, str]


class ClaudeCliProvider(ProviderBase):
    """Claude Code CLI execution wrapper."""

    def __init__(self, config: ClaudeCliConfig, runner: CommandRunner, cwd: Path | None) -> None:
        self._config = config
        self._runner = runner
        self._cwd = cwd

    @property
    def name(self) -> str:
        return "ClaudeCLI"

    @property
    def icon(self) -> str:
        return ""

    def run(
        self, prompt: str, session_id: str | None = None, use_resume: bool = False, **kwargs: object
    ) -> ProviderResult:
        _ = kwargs
        command = self._config.command_template.strip()
        if use_resume and session_id and self._config.resume_template:
            command = self._config.resume_template.format(session_id=session_id)
        result = self._runner.run(
            command=command,
            prompt=prompt,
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
                error_message=result.stderr.strip() or "Claude CLI failed",
                exit_code=result.exit_code,
            )
        try:
            payload = json.loads(result.stdout.strip())
        except json.JSONDecodeError as exc:
            return ProviderResult(
                output="",
                raw_output=result.stdout,
                duration_seconds=duration_seconds,
                success=False,
                error_message=f"Claude JSON parse error: {exc}",
            )
        output = payload.get("result", "")
        session = payload.get("session_id")
        return ProviderResult(
            output=output,
            raw_output=result.stdout,
            duration_seconds=duration_seconds,
            success=True,
            session_id=session,
        )
