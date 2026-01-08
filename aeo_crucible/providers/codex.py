"""OpenAI Codex CLI provider."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from aeo_crucible.command_runner import CommandRunner
from aeo_crucible.providers.base import ProviderBase, ProviderResult


@dataclass
class CodexCliConfig:
    command_template: str
    resume_template: str | None
    timeout_seconds: int | None
    env: dict[str, str]
    findings_marker: str | None


@dataclass
class CodexExecutionResult:
    content: str
    session_id: str | None


def _parse_codex_jsonl(raw_output: str) -> CodexExecutionResult:
    agent_messages: list[str] = []
    reasoning_messages: list[str] = []
    session_id: str | None = None

    for line in raw_output.strip().split("\n"):
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        event_type = event.get("type", "")
        if event_type == "thread.started":
            thread_id = event.get("thread_id")
            if thread_id:
                session_id = thread_id
        elif event_type == "item.completed":
            item = event.get("item", {})
            if isinstance(item, dict):
                item_type = item.get("type")
                text = item.get("text", "")
                if item_type == "agent_message" and text:
                    agent_messages.append(text)
                elif item_type == "reasoning" and text:
                    reasoning_messages.append(text)
    content = "\n\n".join(agent_messages) if agent_messages else "\n\n".join(reasoning_messages)
    return CodexExecutionResult(content=content, session_id=session_id)


class CodexCliProvider(ProviderBase):
    """Codex CLI execution wrapper."""

    def __init__(self, config: CodexCliConfig, runner: CommandRunner, cwd: Path | None) -> None:
        self._config = config
        self._runner = runner
        self._cwd = cwd

    @property
    def name(self) -> str:
        return "CodexCLI"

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
        uses_json = "--json" in command
        if uses_json:
            raw_output = result.stdout.strip() or result.stderr.strip()
        else:
            raw_output = result.stderr.strip() or result.stdout.strip()
        if result.exit_code != 0:
            return ProviderResult(
                output="",
                raw_output=f"{result.stdout}{result.stderr}",
                duration_seconds=duration_seconds,
                success=False,
                error_message=raw_output or "Codex CLI failed",
                exit_code=result.exit_code,
            )

        if uses_json:
            parsed = _parse_codex_jsonl(raw_output)
            output = parsed.content or raw_output
            return ProviderResult(
                output=output,
                raw_output=raw_output,
                duration_seconds=duration_seconds,
                success=True,
                session_id=parsed.session_id,
            )

        findings = raw_output
        if self._config.findings_marker and raw_output:
            marker = self._config.findings_marker
            if marker in raw_output:
                findings = raw_output[raw_output.index(marker) :].strip()
        return ProviderResult(
            output=findings,
            raw_output=raw_output,
            duration_seconds=duration_seconds,
            success=True,
        )
