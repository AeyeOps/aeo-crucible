"""Local deterministic provider for testing."""

from __future__ import annotations

from dataclasses import dataclass, field

from aeo_crucible.providers.base import ProviderBase, ProviderResult


@dataclass
class LocalRunnerConfig:
    responses: list[str] = field(default_factory=list)
    echo: bool = False


class LocalRunnerProvider(ProviderBase):
    """Local provider that returns deterministic responses."""

    def __init__(self, config: LocalRunnerConfig) -> None:
        self._config = config
        self._index = 0

    @property
    def name(self) -> str:
        return "LocalRunner"

    @property
    def icon(self) -> str:
        return ""

    def run(
        self, prompt: str, session_id: str | None = None, use_resume: bool = False, **kwargs: object
    ) -> ProviderResult:
        _ = session_id, use_resume, kwargs
        output = ""
        if self._config.responses:
            if self._index < len(self._config.responses):
                output = self._config.responses[self._index]
                self._index += 1
            else:
                output = self._config.responses[-1]
        elif self._config.echo:
            output = prompt
        return ProviderResult(
            output=output,
            raw_output=output,
            duration_seconds=0.0,
            success=True,
        )
