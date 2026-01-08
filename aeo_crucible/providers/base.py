"""Abstract base for AI providers."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


@dataclass
class ProviderResult:
    """Standardized result from provider execution."""

    output: str
    raw_output: str
    duration_seconds: float
    success: bool
    error_message: str | None = None
    exit_code: int = 0
    session_id: str | None = None
    tool_calls: list[dict[str, Any]] | None = None


class ProviderBase(ABC):
    """Abstract base for plan/review providers."""

    @abstractmethod
    def run(self, prompt: str, **kwargs: Any) -> ProviderResult:
        """Execute prompt and return result."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Human-readable provider name."""

    @property
    @abstractmethod
    def icon(self) -> str:
        """Unicode icon for console output."""
