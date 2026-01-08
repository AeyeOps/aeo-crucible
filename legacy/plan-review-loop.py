#!/usr/bin/env python3
"""Claude-Codex plan-review loop orchestrator.

Run: uv run python legacy/plan-review-loop.py
"""

from __future__ import annotations

import json
import logging
import os
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from types import FrameType

import typer
import yaml
from pydantic import BaseModel, Field, field_validator, model_validator
from rich.console import Console
from rich.markdown import Markdown
from rich.markup import escape as rich_escape
from rich.panel import Panel
from rich.rule import Rule
from rich.syntax import Syntax

ROOT = Path(__file__).resolve().parents[1]
CONFIG_FILE = Path(__file__).with_suffix(".yaml")

# === Touch-Up Mode Prefix ===
TOUCH_UP_PREFIX = """\
=== TOUCH-UP ADDENDUM ===
The user has requested the following additions/changes to a plan already in progress:

{touch_up_text}

Incorporate these requirements into the existing plan document at the most appropriate locations.
Preserve existing content where it doesn't conflict with these new requirements.
=== END ADDENDUM ===

Original planning request:
"""


# === Logging ===


class TightFormatter(logging.Formatter):
    """Compact log format: yyMMdd HHMMSS proc thrd L Module Msg"""

    LEVEL_MAP = {"DEBUG": "D", "INFO": "I", "WARNING": "W", "ERROR": "E", "CRITICAL": "E"}

    def __init__(self) -> None:
        super().__init__()
        self._proc_id = f"{os.getpid() & 0xFFFF:04x}"

    def format(self, record: logging.LogRecord) -> str:
        dt = datetime.fromtimestamp(record.created)
        date_str = dt.strftime("%y%m%d %H%M%S")
        thread_id = f"{(threading.current_thread().ident or 0) & 0xFFFF:04x}"
        level = self.LEVEL_MAP.get(record.levelname, "I")
        module = record.name.split(".")[-1][:12]
        msg = record.getMessage()
        return f"{date_str} {self._proc_id} {thread_id} {level} {module:<12} {msg}"


def setup_logging() -> logging.Logger:
    """Configure file logging with custom format."""
    log_file = Path(__file__).with_suffix(".log")
    log = logging.getLogger("plan-review")
    log.setLevel(logging.DEBUG)
    if not log.handlers:
        handler = logging.FileHandler(log_file, mode="a", encoding="utf-8")
        handler.setLevel(logging.DEBUG)
        handler.setFormatter(TightFormatter())
        log.addHandler(handler)
    return log


# Module-level logger (initialized in main)
logger: logging.Logger | None = None


# === Pydantic Config Models (validation) ===


class RequestConfig(BaseModel):
    """Input request configuration."""

    description: str
    output_path: str


# === Provider Type Enum ===


class ProviderType(str, Enum):
    """Unified provider types for planner and reviewer roles."""

    CLAUDE = "claude"
    CODEX = "codex"
    GEMINI = "gemini"

    def __str__(self) -> str:
        return self.value


# === Model Extraction Helper ===


def _extract_model_from_command(command: str) -> str | None:
    """Extract model name from command template.

    Supports:
    - --model <model> or -m <model> (Claude, Gemini)
    - --config 'model=<model>' (Codex)
    """
    import re

    # Pattern 1: --model <model> or -m <model>
    match = re.search(r"(?:--model|-m)\s+([^\s]+)", command)
    if match:
        return match.group(1)

    # Pattern 2: --config 'model=<model>'
    match = re.search(r"--config\s+['\"]model=([^'\"]+)['\"]", command)
    if match:
        return match.group(1)

    return None


# === Reviewer Configuration Models ===


class ClaudeReviewerConfig(BaseModel):
    """Configuration for Claude Code as reviewer."""

    command_template: str
    timeout_seconds: int = Field(ge=60, le=7200)


class CodexReviewerConfig(BaseModel):
    """Configuration for Codex as reviewer (supports session resume via --json mode)."""

    command_template: str
    resume_template: str  # Required: e.g., "codex exec --json resume {session_id} -"
    timeout_seconds: int = Field(ge=60, le=3600)
    findings_marker: str | None = None  # Required if not using --json mode
    env: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_extraction_method(self) -> CodexReviewerConfig:
        """Ensure either --json mode or findings_marker is configured."""
        has_json_flag = "--json" in self.command_template
        has_marker = self.findings_marker is not None
        if not has_json_flag and not has_marker:
            raise ValueError(
                "CodexReviewerConfig requires either '--json' in command_template "
                "or 'findings_marker' to be set for output extraction"
            )
        return self


class GeminiReviewerConfig(BaseModel):
    """Configuration for Gemini as reviewer."""

    command_template: str
    timeout_seconds: int = Field(ge=60, le=7200)
    env: dict[str, str] = Field(default_factory=dict)


class ReviewerConfig(BaseModel):
    """Reviewer selection with symmetric provider configs."""

    type: ProviderType
    claude: ClaudeReviewerConfig
    codex: CodexReviewerConfig
    gemini: GeminiReviewerConfig


# === Planner Configuration Models ===


class ClaudePlannerConfig(BaseModel):
    """Claude Code as planner."""

    command_template: str
    resume_template: str
    timeout_seconds: int = Field(ge=60, le=7200)


class CodexPlannerConfig(BaseModel):
    """Codex as planner (supports session resume via --json mode)."""

    command_template: str
    resume_template: str  # Required: e.g., "codex exec --json resume {session_id} -"
    timeout_seconds: int = Field(ge=60, le=3600)
    env: dict[str, str] = Field(default_factory=dict)


class GeminiPlannerConfig(BaseModel):
    """Gemini as planner."""

    command_template: str
    resume_template: str
    timeout_seconds: int = Field(ge=60, le=7200)
    env: dict[str, str] = Field(default_factory=dict)


class PlannerConfig(BaseModel):
    """Planner selection with symmetric provider configs."""

    type: ProviderType
    claude: ClaudePlannerConfig
    codex: CodexPlannerConfig
    gemini: GeminiPlannerConfig


# === Legacy Configuration Models (for backward compatibility) ===


class ClaudeConfig(BaseModel):
    """Legacy Claude CLI configuration (for backward compatibility)."""

    command_template: str = Field(
        default="claude --print --output-format json --permission-mode plan --dangerously-skip-permissions"
    )
    resume_template: str = Field(
        default="claude --resume {session_id} --print --output-format json --dangerously-skip-permissions"
    )
    timeout_seconds: int = Field(default=1800, ge=60, le=7200)


class CodexConfig(BaseModel):
    """Legacy Codex CLI configuration (for backward compatibility)."""

    command_template: str = Field(
        default="codex review --config 'sandbox_permissions=danger-full-access' --config 'reasoning_effort=low' -"
    )
    timeout_seconds: int = Field(default=1800, ge=60, le=3600)
    findings_marker: str = Field(default="Full review comments:")
    env: dict[str, str] = Field(default_factory=lambda: {"RUST_LOG": "warn,codex_core::codex=off"})


class PromptsConfig(BaseModel):
    """Prompt templates with provider-agnostic names and backward-compatible aliases."""

    # New provider-agnostic keys
    planner_initial: str | None = None
    planner_continue: str | None = None
    reviewer_prompt: str | None = None
    # Legacy aliases (backward compatibility)
    claude_initial: str | None = None
    claude_continue: str | None = None
    codex_review: str | None = None

    @model_validator(mode="after")
    def resolve_aliases(self) -> PromptsConfig:
        """Resolve legacy keys to new keys, preferring new if both present."""
        if self.planner_initial is None and self.claude_initial is not None:
            self.planner_initial = self.claude_initial
        if self.planner_continue is None and self.claude_continue is not None:
            self.planner_continue = self.claude_continue
        if self.reviewer_prompt is None and self.codex_review is not None:
            self.reviewer_prompt = self.codex_review
        # Ensure all required prompts are present
        if not self.planner_initial:
            raise ValueError("prompts.planner_initial (or claude_initial) is required")
        if not self.planner_continue:
            raise ValueError("prompts.planner_continue (or claude_continue) is required")
        if not self.reviewer_prompt:
            raise ValueError("prompts.reviewer_prompt (or codex_review) is required")
        return self


class ColorsConfig(BaseModel):
    """Rich console color configuration."""

    stage: str = "bold cyan"
    claude_response: str = "green"
    codex_prompt: str = "yellow"
    codex_command: str = "blue"
    error: str = "bold red"
    success: str = "bold green"


class OutputConfig(BaseModel):
    """Output configuration."""

    temp_directory: str = "/tmp/plan-review-loop"
    colors: ColorsConfig = Field(default_factory=ColorsConfig)


class Config(BaseModel):
    """Main configuration model."""

    loop_count: int = Field(ge=1, le=10)
    working_directory: str
    request: RequestConfig
    # Legacy blocks - now optional with defaults
    claude: ClaudeConfig = Field(default_factory=ClaudeConfig)
    codex: CodexConfig = Field(default_factory=CodexConfig)
    prompts: PromptsConfig
    output: OutputConfig = Field(default_factory=OutputConfig)
    # Symmetric planner/reviewer blocks
    planner: PlannerConfig = Field(default_factory=PlannerConfig)
    reviewer: ReviewerConfig = Field(default_factory=ReviewerConfig)

    @field_validator("working_directory")
    @classmethod
    def validate_working_dir(cls, v: str) -> str:
        """Validate that working directory exists."""
        path = Path(v).resolve()
        if not path.is_dir():
            msg = f"working_directory does not exist: {v}"
            raise ValueError(msg)
        return str(path)


# === Configuration Normalization ===


def normalize_config(raw_config: dict) -> dict:
    """
    Normalize configuration for backward compatibility.

    IMPORTANT: Do NOT early return - all phases must run unconditionally.

    Handles four phases:
    1. Reviewer normalization (create if missing, copy from legacy codex block)
    2. Planner normalization (create if missing)
    3. Populate planner.claude from top-level claude block
    4. Ensure all providers have defaults
    """
    # === Phase 1: Reviewer normalization ===
    if "reviewer" not in raw_config:
        codex_block = raw_config.get("codex", {})
        reviewer_block = {
            "type": "codex" if codex_block else "claude",
            "claude": {},  # Empty dict - Pydantic applies defaults
            "codex": {},
            "gemini": {},
        }
        # Only copy fields that EXIST in source block (no placeholders)
        if codex_block and isinstance(codex_block, dict):
            reviewer_codex = {}
            if "command_template" in codex_block:
                reviewer_codex["command_template"] = codex_block["command_template"]
            if "timeout_seconds" in codex_block:
                reviewer_codex["timeout_seconds"] = codex_block["timeout_seconds"]
            if "findings_marker" in codex_block:
                reviewer_codex["findings_marker"] = codex_block["findings_marker"]
            if "env" in codex_block:
                reviewer_codex["env"] = codex_block["env"]
            if reviewer_codex:
                reviewer_block["codex"] = reviewer_codex
        raw_config["reviewer"] = reviewer_block

    # === Phase 2: Planner normalization ===
    if "planner" not in raw_config:
        raw_config["planner"] = {
            "type": "claude",
            "claude": {},
            "codex": {},
            "gemini": {},
        }

    planner_block = raw_config["planner"]

    # === Phase 3: Populate planner.claude from top-level claude block ===
    if "claude" not in planner_block or not planner_block["claude"]:
        top_level_claude = raw_config.get("claude", {})
        if top_level_claude:
            planner_claude = {}
            if "command_template" in top_level_claude:
                planner_claude["command_template"] = top_level_claude["command_template"]
            if "resume_template" in top_level_claude:
                planner_claude["resume_template"] = top_level_claude["resume_template"]
            if "timeout_seconds" in top_level_claude:
                planner_claude["timeout_seconds"] = top_level_claude["timeout_seconds"]
            if planner_claude:
                planner_block["claude"] = planner_claude

    # === Phase 4: Ensure all providers have defaults ===
    if "codex" not in planner_block:
        planner_block["codex"] = {}
    if "gemini" not in planner_block:
        planner_block["gemini"] = {}

    reviewer_block = raw_config.get("reviewer", {})
    if "claude" not in reviewer_block:
        reviewer_block["claude"] = {}
    if "codex" not in reviewer_block:
        reviewer_block["codex"] = {}
    if "gemini" not in reviewer_block:
        reviewer_block["gemini"] = {}

    return raw_config


# === Planner/Reviewer Abstraction ===


@dataclass
class PlannerResult:
    """Standardized planner output across implementations."""

    content: str  # Extracted response for display/next step
    raw_output: str  # Full output (for logging)
    duration_seconds: float  # Execution time
    success: bool  # Did execution succeed?
    error_message: str | None = None
    exit_code: int = 0
    session_id: str | None = None  # For session resumption


@dataclass
class ReviewResult:
    """Standardized review output across reviewer implementations."""

    findings: str  # Extracted findings for planner
    raw_output: str  # Full reviewer output (for logging)
    duration_seconds: float  # Execution time
    success: bool  # Did execution succeed?
    error_message: str | None = None
    exit_code: int = 0
    session_id: str | None = None  # For session resumption (Codex --json mode)


class ReviewerBase(ABC):
    """Abstract base for plan reviewers."""

    @abstractmethod
    def run_review(self, plan_path: Path, prompt: str, cycle_label: str = "") -> ReviewResult:
        """Execute review on plan document.

        Args:
            plan_path: Path to plan markdown file
            prompt: Review prompt template
            cycle_label: For logging, e.g., "[1/3]"

        Returns:
            ReviewResult with findings and metadata
        """

    @property
    @abstractmethod
    def name(self) -> str:
        """Human-readable reviewer name for display."""

    @property
    @abstractmethod
    def icon(self) -> str:
        """Unicode icon for console output."""

    @property
    def session_id(self) -> str | None:
        """Current session ID for resume (if available)."""
        return None


class PlannerBase(ABC):
    """Abstract base for plan creators (Claude, Codex, Gemini)."""

    @abstractmethod
    def run_initial(self, prompt: str) -> PlannerResult:
        """Execute initial planning prompt."""

    @abstractmethod
    def run_continuation(self, prompt: str) -> PlannerResult:
        """Continue with refinement prompt."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Human-readable planner name."""

    @property
    @abstractmethod
    def icon(self) -> str:
        """Unicode icon for console output."""

    @property
    def session_id(self) -> str | None:
        """Current session ID for resume (if available)."""
        return None


class ClaudeReviewer(ReviewerBase):
    """Claude Code as reviewer (clean context, read-only)."""

    def __init__(self, config: ClaudeReviewerConfig, working_directory: str, console_output: ConsoleOutput | None = None) -> None:
        self.config = config
        self.working_directory = working_directory
        self.console = console_output

    @property
    def name(self) -> str:
        model = _extract_model_from_command(self.config.command_template)
        return f"Reviewer ({model})" if model else "Reviewer"

    @property
    def icon(self) -> str:
        return ""

    def run_review(self, plan_path: Path, prompt: str, cycle_label: str = "") -> ReviewResult:
        """Execute review in fresh subprocess (NO --resume for clean context)."""
        cycle = cycle_label if cycle_label else ""
        formatted_prompt = prompt.format(plan_path=str(plan_path))
        cmd = self.config.command_template

        if logger:
            logger.debug(f"{cycle} Claude reviewer command: {cmd}")
            logger.debug(f"{cycle} Claude reviewer stdin prompt ({len(formatted_prompt)} chars)")

        start = time.perf_counter()
        result = subprocess.run(
            cmd,
            shell=True,
            cwd=self.working_directory,
            input=formatted_prompt,
            capture_output=True,
            text=True,
            timeout=self.config.timeout_seconds,
            check=False,
        )
        elapsed = time.perf_counter() - start

        if result.returncode != 0:
            if logger:
                logger.error(
                    f"{cycle} Claude reviewer failed (exit={result.returncode}, {elapsed:.1f}s): "
                    f"{result.stderr}"
                )
            return ReviewResult(
                findings="",
                raw_output=result.stdout + result.stderr,
                duration_seconds=elapsed,
                success=False,
                error_message=f"Claude reviewer failed: {result.stderr}",
                exit_code=result.returncode,
            )

        # Claude outputs JSON with result key
        try:
            response = json.loads(result.stdout.strip())
            findings = response.get("result", result.stdout.strip())
        except json.JSONDecodeError:
            # Fallback to raw stdout if not valid JSON
            findings = result.stdout.strip()

        if logger:
            logger.info(f"{cycle} Claude reviewer OK: findings={len(findings)}, {elapsed:.1f}s")

        return ReviewResult(
            findings=findings,
            raw_output=result.stdout,
            duration_seconds=elapsed,
            success=True,
            error_message=None,
            exit_code=0,
        )


class CodexReviewer(ReviewerBase):
    """Codex as reviewer (supports session resume via --json mode).

    Supports two modes:
    1. JSON mode (--json flag): Parses JSONL from stdout, extracts thread_id for resume
    2. Legacy mode (findings_marker): Reads from stderr, extracts via marker

    JSON mode is prioritized if --json is in command_template.
    """

    def __init__(self, config: CodexReviewerConfig, working_directory: str, console_output: ConsoleOutput | None = None) -> None:
        self.config = config
        self.working_directory = working_directory
        self.console = console_output
        self._session_id: str | None = None

    @property
    def name(self) -> str:
        model = _extract_model_from_command(self.config.command_template)
        return f"Reviewer ({model})" if model else "Reviewer"

    @property
    def icon(self) -> str:
        return ""

    @property
    def session_id(self) -> str | None:
        return self._session_id

    def run_review(self, plan_path: Path, prompt: str, cycle_label: str = "") -> ReviewResult:
        """Execute Codex review with support for JSON mode and session resume.

        Args:
            plan_path: Path to plan document being reviewed
            prompt: Review prompt (includes {plan_path} placeholder)
            cycle_label: For logging, e.g. "[1/3]"

        Precedence Logic:
        1. If --json in command_template: Use JSON parsing from stdout
        2. Else if findings_marker set: Use marker extraction from stderr
        3. Else: Fall back to raw output

        Resume Logic:
        - If resume_template and _session_id are both available, use resume command
        - Otherwise use command_template
        """
        # Merge config env vars with current environment
        env = os.environ.copy()
        env.update(self.config.env)

        # Format prompt (codex review takes prompt from stdin via '-')
        formatted_prompt = prompt.format(plan_path=str(plan_path))

        # Determine command: use resume if session exists (resume_template is required)
        if self._session_id:
            cmd = self.config.resume_template.format(session_id=self._session_id)
            if logger:
                logger.debug(f"{cycle_label} CodexReviewer: Resuming session {self._session_id}")
        else:
            cmd = self.config.command_template

        # Detect mode
        uses_json_mode = "--json" in cmd

        if logger:
            logger.debug(f"{cycle_label} Codex command: {cmd}")
            logger.debug(f"{cycle_label} Codex stdin prompt ({len(formatted_prompt)} chars)")
            logger.debug(f"{cycle_label} JSON mode: {uses_json_mode}")

        start = time.perf_counter()
        result = subprocess.run(
            cmd,
            shell=True,
            cwd=self.working_directory,
            input=formatted_prompt,
            capture_output=True,
            text=True,
            timeout=self.config.timeout_seconds,
            env=env,
            check=False,
        )
        elapsed = time.perf_counter() - start

        # Stream selection: --json outputs to stdout, non-json to stderr
        if uses_json_mode:
            raw_output = result.stdout.strip() if result.stdout else result.stderr.strip()
        else:
            raw_output = result.stderr.strip() if result.stderr else result.stdout.strip()

        if result.returncode != 0:
            if logger:
                logger.error(
                    f"{cycle_label} Codex failed (exit={result.returncode}, {elapsed:.1f}s): "
                    f"{result.stderr}"
                )
            return ReviewResult(
                findings="",
                raw_output=raw_output,
                duration_seconds=elapsed,
                success=False,
                error_message=f"Codex failed: {result.stderr}",
                exit_code=result.returncode,
            )

        # Check for empty output
        if not raw_output:
            if logger:
                logger.error(f"{cycle_label} Codex returned empty output after {elapsed:.1f}s")
            return ReviewResult(
                findings="",
                raw_output="",
                duration_seconds=elapsed,
                success=False,
                error_message="Codex review returned no findings - check codex command output",
                exit_code=0,
            )

        # Extract findings based on mode
        extracted_session_id: str | None = None
        if uses_json_mode:
            codex_result = _parse_codex_jsonl(raw_output)
            findings = codex_result.content
            extracted_session_id = codex_result.session_id
            # Update session_id for future resume
            if extracted_session_id:
                self._session_id = extracted_session_id
        elif self.config.findings_marker:
            findings = self._extract_findings_by_marker(raw_output, self.config.findings_marker)
        else:
            # Fallback to raw output
            findings = raw_output

        if logger:
            logger.info(
                f"{cycle_label} Codex OK: session_id={self._session_id}, "
                f"raw={len(raw_output)}, findings={len(findings)}, {elapsed:.1f}s"
            )

        return ReviewResult(
            findings=findings,
            raw_output=raw_output,
            duration_seconds=elapsed,
            success=True,
            error_message=None,
            exit_code=0,
            session_id=self._session_id,
        )

    def _extract_findings_by_marker(self, output: str, marker: str) -> str:
        """Extract findings from Codex output using configurable marker.

        Codex output includes thinking/execution traces before the final review.
        The marker identifies where the actual findings begin.

        Args:
            output: Full stderr output from Codex
            marker: String marking start of findings section

        Returns:
            Extracted findings text (everything at/after marker)
        """
        if marker in output:
            # Findings start at marker (include the marker line itself)
            return output[output.index(marker) :]
        else:
            # Marker not found - return full output and log warning
            if logger:
                logger.warning(
                    f"Codex findings marker '{marker}' not found in output. "
                    f"Using full output ({len(output)} chars)"
                )
            return output


class GeminiReviewer(ReviewerBase):
    """Gemini CLI as reviewer (stateless, fresh context per review)."""

    def __init__(
        self,
        config: GeminiReviewerConfig,
        working_directory: str,
        console_output: ConsoleOutput | None = None,
    ) -> None:
        self.config = config
        self.working_directory = working_directory
        self.console = console_output

    @property
    def name(self) -> str:
        model = _extract_model_from_command(self.config.command_template)
        return f"Reviewer ({model})" if model else "Reviewer"

    @property
    def icon(self) -> str:
        return ""

    def run_review(self, plan_path: Path, prompt: str, cycle_label: str = "") -> ReviewResult:
        """Execute Gemini review in fresh subprocess."""
        formatted_prompt = prompt.format(plan_path=str(plan_path))
        escaped_prompt = shlex.quote(formatted_prompt)
        cmd = f"{self.config.command_template} {escaped_prompt}"

        if logger:
            logger.debug(f"{cycle_label} GeminiReviewer command: {cmd}")
            logger.debug(f"{cycle_label} GeminiReviewer prompt ({len(formatted_prompt)} chars)")

        # Merge config env vars with current environment
        env = os.environ.copy()
        env.update(self.config.env)

        start = time.perf_counter()
        result = subprocess.run(
            cmd,
            shell=True,
            cwd=self.working_directory,
            capture_output=True,
            text=True,
            timeout=self.config.timeout_seconds,
            env=env,
            check=False,
        )
        elapsed = time.perf_counter() - start

        if result.returncode != 0:
            if logger:
                logger.error(
                    f"{cycle_label} GeminiReviewer failed (exit={result.returncode}, {elapsed:.1f}s): "
                    f"{result.stderr}"
                )
            return ReviewResult(
                findings="",
                raw_output=result.stdout + result.stderr,
                duration_seconds=elapsed,
                success=False,
                error_message=f"Gemini review failed: {result.stderr}",
                exit_code=result.returncode,
            )

        # Parse JSON response
        try:
            response = json.loads(result.stdout.strip())
            findings = response.get("response", response.get("result", result.stdout.strip()))
        except json.JSONDecodeError:
            # Gemini may return plain text
            findings = result.stdout.strip()

        if logger:
            logger.info(f"{cycle_label} GeminiReviewer OK: findings={len(findings)}, {elapsed:.1f}s")

        return ReviewResult(
            findings=findings,
            raw_output=result.stdout,
            duration_seconds=elapsed,
            success=True,
        )


# === Planner Implementations ===


class ClaudePlanner(PlannerBase):
    """Claude Code CLI as planner (creates and refines plans)."""

    def __init__(
        self,
        config: ClaudePlannerConfig,
        working_directory: str,
        console_output: ConsoleOutput | None = None,
    ) -> None:
        self.config = config
        self.working_directory = working_directory
        self.console = console_output
        self._session_id: str | None = None

    @property
    def name(self) -> str:
        model = _extract_model_from_command(self.config.command_template)
        return f"Planner ({model})" if model else "Planner"

    @property
    def icon(self) -> str:
        return ""

    @property
    def session_id(self) -> str | None:
        return self._session_id

    def run_initial(self, prompt: str) -> PlannerResult:
        """Execute initial planning prompt (starts new session)."""
        self._session_id = None
        cmd = self.config.command_template.strip()
        return self._execute(cmd, prompt)

    def run_continuation(self, prompt: str) -> PlannerResult:
        """Continue session using --resume with stored session_id."""
        if not self._session_id:
            # Fall back to initial command if no session_id
            cmd = self.config.command_template.strip()
            if logger:
                logger.warning("ClaudePlanner: No session_id, using initial command")
        else:
            cmd = self.config.resume_template.format(session_id=self._session_id)
        return self._execute(cmd, prompt)

    def _execute(self, cmd: str, prompt: str) -> PlannerResult:
        """Execute Claude CLI command, return PlannerResult."""
        if logger:
            logger.debug(f"ClaudePlanner command: {cmd}")
            logger.debug(f"ClaudePlanner prompt ({len(prompt)} chars)")

        start = time.perf_counter()
        result = subprocess.run(
            cmd,
            shell=True,
            cwd=self.working_directory,
            input=prompt,
            capture_output=True,
            text=True,
            timeout=self.config.timeout_seconds,
            check=False,
        )
        elapsed = time.perf_counter() - start

        if result.returncode != 0:
            if logger:
                logger.error(f"ClaudePlanner failed (exit={result.returncode}, {elapsed:.1f}s): {result.stderr}")
            return PlannerResult(
                content="",
                raw_output=result.stdout + result.stderr,
                duration_seconds=elapsed,
                success=False,
                error_message=f"Claude failed: {result.stderr}",
                exit_code=result.returncode,
            )

        # Parse JSON response
        try:
            response = json.loads(result.stdout.strip())
        except json.JSONDecodeError as e:
            if logger:
                logger.error(f"ClaudePlanner JSON parse error: {e}")
            return PlannerResult(
                content="",
                raw_output=result.stdout,
                duration_seconds=elapsed,
                success=False,
                error_message=f"Failed to parse JSON: {e}",
                exit_code=0,
            )

        # Extract and store session_id
        if "session_id" in response:
            self._session_id = response["session_id"]

        result_text = response.get("result", "")
        if logger:
            logger.info(f"ClaudePlanner OK: session_id={self._session_id}, len={len(result_text)}, {elapsed:.1f}s")

        return PlannerResult(
            content=result_text,
            raw_output=result.stdout,
            duration_seconds=elapsed,
            success=True,
            session_id=self._session_id,
        )


@dataclass
class CodexExecutionResult:
    """Internal result from Codex --json execution."""

    content: str  # Extracted content from agent_message items
    session_id: str | None  # thread_id from thread.started event


def _parse_codex_jsonl(raw_output: str) -> CodexExecutionResult:
    """Parse Codex JSONL output and extract content and session_id.

    Codex --json outputs newline-delimited JSON events like:
    - {"type":"thread.started","thread_id":"thread_abc123"}
    - {"type":"item.completed","item":{"type":"agent_message","text":"..."}}
    - {"type":"item.completed","item":{"type":"reasoning","text":"..."}}
    - {"type":"turn.completed"} or {"type":"turn.failed"}

    Returns CodexExecutionResult with:
    - content: Concatenated text from agent_message items (or reasoning as fallback)
    - session_id: thread_id extracted from thread.started event
    """
    agent_messages: list[str] = []
    reasoning_messages: list[str] = []
    session_id: str | None = None

    for line in raw_output.strip().split("\n"):
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
            event_type = event.get("type", "")

            # Extract thread_id from thread.started event
            if event_type == "thread.started":
                thread_id = event.get("thread_id")
                if thread_id:
                    session_id = thread_id
                    if logger:
                        logger.debug(f"Codex thread_id extracted: {thread_id}")

            # Accumulate content from item.completed events
            elif event_type == "item.completed":
                item = event.get("item", {})
                item_type = item.get("type", "")
                text = item.get("text", "")
                if item_type == "agent_message" and text:
                    agent_messages.append(text)
                elif item_type == "reasoning" and text:
                    reasoning_messages.append(text)

            # Stop parsing at turn completion/failure
            elif event_type in ("turn.completed", "turn.failed"):
                break

        except json.JSONDecodeError:
            # Skip non-JSON lines
            continue

    # Prefer agent_message content, fall back to reasoning
    if agent_messages:
        content = "\n\n".join(agent_messages)
    elif reasoning_messages:
        content = "\n\n".join(reasoning_messages)
    else:
        # Return raw output if no parseable content
        content = raw_output

    return CodexExecutionResult(content=content, session_id=session_id)


class CodexPlanner(PlannerBase):
    """Codex CLI as planner (supports session resume via --json mode)."""

    def __init__(
        self,
        config: CodexPlannerConfig,
        working_directory: str,
        console_output: ConsoleOutput | None = None,
    ) -> None:
        self.config = config
        self.working_directory = working_directory
        self.console = console_output
        self._session_id: str | None = None

    @property
    def name(self) -> str:
        model = _extract_model_from_command(self.config.command_template)
        return f"Planner ({model})" if model else "Planner"

    @property
    def icon(self) -> str:
        return ""

    @property
    def session_id(self) -> str | None:
        return self._session_id

    def run_initial(self, prompt: str) -> PlannerResult:
        """Execute initial planning prompt (starts new session)."""
        self._session_id = None
        cmd = self.config.command_template.strip()
        return self._execute(cmd, prompt)

    def run_continuation(self, prompt: str) -> PlannerResult:
        """Continue session using resume_template with session_id."""
        if not self._session_id:
            # No fallback - session_id is required for continuation
            error_msg = "CodexPlanner: Cannot continue without session_id from initial run"
            if logger:
                logger.error(error_msg)
            return PlannerResult(
                content="",
                raw_output="",
                duration_seconds=0.0,
                success=False,
                error_message=error_msg,
                exit_code=1,
            )
        cmd = self.config.resume_template.format(session_id=self._session_id)
        if logger:
            logger.debug(f"CodexPlanner: Resuming session {self._session_id}")
        return self._execute(cmd, prompt)

    def _execute(self, cmd: str, prompt: str) -> PlannerResult:
        """Execute Codex CLI command, return PlannerResult."""
        if logger:
            logger.debug(f"CodexPlanner command: {cmd}")
            logger.debug(f"CodexPlanner prompt ({len(prompt)} chars)")

        # Merge config env vars with current environment
        env = os.environ.copy()
        env.update(self.config.env)

        # Determine if --json mode is active
        uses_json_mode = "--json" in cmd

        start = time.perf_counter()
        result = subprocess.run(
            cmd,
            shell=True,
            cwd=self.working_directory,
            input=prompt,
            capture_output=True,
            text=True,
            timeout=self.config.timeout_seconds,
            env=env,
            check=False,
        )
        elapsed = time.perf_counter() - start

        # Stream selection: --json outputs to stdout, non-json to stderr
        if uses_json_mode:
            raw_output = result.stdout.strip() if result.stdout else result.stderr.strip()
        else:
            raw_output = result.stderr.strip() if result.stderr else result.stdout.strip()

        if result.returncode != 0:
            if logger:
                logger.error(f"CodexPlanner failed (exit={result.returncode}, {elapsed:.1f}s): {result.stderr}")
            return PlannerResult(
                content="",
                raw_output=raw_output,
                duration_seconds=elapsed,
                success=False,
                error_message=f"Codex failed: {result.stderr}",
                exit_code=result.returncode,
            )

        # Parse output based on mode
        if uses_json_mode:
            codex_result = _parse_codex_jsonl(raw_output)
            content = codex_result.content
            # Capture session_id for future resume
            if codex_result.session_id:
                self._session_id = codex_result.session_id
        else:
            content = raw_output

        if logger:
            logger.info(
                f"CodexPlanner OK: session_id={self._session_id}, "
                f"raw_len={len(raw_output)}, content_len={len(content)}, {elapsed:.1f}s"
            )

        return PlannerResult(
            content=content,
            raw_output=raw_output,
            duration_seconds=elapsed,
            success=True,
            session_id=self._session_id,
        )


class GeminiPlanner(PlannerBase):
    """Gemini CLI as planner (supports session resume via -r flag)."""

    def __init__(
        self,
        config: GeminiPlannerConfig,
        working_directory: str,
        console_output: ConsoleOutput | None = None,
    ) -> None:
        self.config = config
        self.working_directory = working_directory
        self.console = console_output
        self._session_id: str | None = None

    @property
    def name(self) -> str:
        model = _extract_model_from_command(self.config.command_template)
        return f"Planner ({model})" if model else "Planner"

    @property
    def icon(self) -> str:
        return ""

    @property
    def session_id(self) -> str | None:
        return self._session_id

    def run_initial(self, prompt: str) -> PlannerResult:
        """Execute initial planning prompt (starts new session)."""
        self._session_id = None
        cmd = self._build_command(self.config.command_template, prompt)
        return self._execute(cmd, prompt, is_initial=True)

    def run_continuation(self, prompt: str) -> PlannerResult:
        """Continue session using -r with stored session_id."""
        # Fall back to command_template if no session_id (v2.5 fix)
        if self._session_id:
            template = self.config.resume_template.format(session_id=self._session_id)
        else:
            template = self.config.command_template
            if logger:
                logger.warning("GeminiPlanner: No session_id, falling back to command_template")
        cmd = self._build_command(template, prompt)
        return self._execute(cmd, prompt, is_initial=False)

    def _build_command(self, template: str, prompt: str) -> str:
        """Build command with properly escaped prompt as positional arg."""
        escaped_prompt = shlex.quote(prompt)
        return f"{template} {escaped_prompt}"

    def _execute(self, cmd: str, prompt: str, is_initial: bool = False) -> PlannerResult:
        """Execute Gemini CLI command, return PlannerResult."""
        if logger:
            logger.debug(f"GeminiPlanner command: {cmd}")
            logger.debug(f"GeminiPlanner prompt ({len(prompt)} chars)")

        # Merge config env vars with current environment
        env = os.environ.copy()
        env.update(self.config.env)

        start = time.perf_counter()
        result = subprocess.run(
            cmd,
            shell=True,
            cwd=self.working_directory,
            capture_output=True,
            text=True,
            timeout=self.config.timeout_seconds,
            env=env,
            check=False,
        )
        elapsed = time.perf_counter() - start

        if result.returncode != 0:
            if logger:
                logger.error(f"GeminiPlanner failed (exit={result.returncode}, {elapsed:.1f}s): {result.stderr}")
            return PlannerResult(
                content="",
                raw_output=result.stdout + result.stderr,
                duration_seconds=elapsed,
                success=False,
                error_message=f"Gemini failed: {result.stderr}",
                exit_code=result.returncode,
            )

        # Parse JSON response
        try:
            response = json.loads(result.stdout.strip())
            content = response.get("response", response.get("result", result.stdout.strip()))
            # Extract session_id if present
            if "session_id" in response:
                self._session_id = response["session_id"]
        except json.JSONDecodeError:
            # Gemini may return plain text
            content = result.stdout.strip()

        if logger:
            logger.info(f"GeminiPlanner OK: session_id={self._session_id}, len={len(content)}, {elapsed:.1f}s")

        return PlannerResult(
            content=content,
            raw_output=result.stdout,
            duration_seconds=elapsed,
            success=True,
            session_id=self._session_id,
        )


def create_planner(config: Config, console_output: ConsoleOutput | None = None) -> PlannerBase:
    """Factory function to create appropriate planner based on config.

    Args:
        config: Main configuration with planner selection
        console_output: Optional console for display output

    Returns:
        Instantiated PlannerBase subclass

    Raises:
        ValueError: If planner type is unknown
    """
    planner_type = config.planner.type
    working_dir = config.working_directory

    if planner_type == ProviderType.CLAUDE:
        return ClaudePlanner(config.planner.claude, working_dir, console_output)
    elif planner_type == ProviderType.CODEX:
        return CodexPlanner(config.planner.codex, working_dir, console_output)
    elif planner_type == ProviderType.GEMINI:
        return GeminiPlanner(config.planner.gemini, working_dir, console_output)
    else:
        msg = f"Unknown planner type: {planner_type}"
        raise ValueError(msg)


def create_reviewer(config: Config, console_output: ConsoleOutput | None = None) -> ReviewerBase:
    """Factory function to create appropriate reviewer based on config.

    Args:
        config: Main configuration with reviewer selection
        console_output: Optional console for display output

    Returns:
        Instantiated ReviewerBase subclass

    Raises:
        ValueError: If reviewer type is unknown
    """
    if config.reviewer.type == ProviderType.CLAUDE:
        return ClaudeReviewer(config.reviewer.claude, config.working_directory, console_output)
    elif config.reviewer.type == ProviderType.CODEX:
        return CodexReviewer(config.reviewer.codex, config.working_directory, console_output)
    elif config.reviewer.type == ProviderType.GEMINI:
        return GeminiReviewer(config.reviewer.gemini, config.working_directory, console_output)
    else:
        msg = f"Unknown reviewer type: {config.reviewer.type}"
        raise ValueError(msg)


# === Session State ===


@dataclass
class SessionState:
    """Tracks state across the orchestration loop."""

    session_id: str | None = None  # Planner session ID
    reviewer_session_id: str | None = None  # Reviewer session ID (for Codex --json mode)
    iteration: int = 0
    max_iterations: int = 0
    plan_path: Path | None = None

    @property
    def cycle_label(self) -> str:
        """Return formatted cycle label like '[1/3]' only during review loop."""
        if self.iteration > 0 and self.max_iterations > 0:
            return f"[{self.iteration}/{self.max_iterations}]"
        return ""


# === Escape Handler (graceful exit) ===


@dataclass
class EscapeHandler:
    """Manages double-ESC graceful exit with debounce."""

    first_esc_time: float | None = None
    exit_requested: bool = False
    debounce_seconds: float = 2.0

    def handle_esc(self) -> bool:
        """Handle ESC keypress. Returns True if exit should happen (second ESC within debounce)."""
        now = time.time()
        if self.first_esc_time and (now - self.first_esc_time) < self.debounce_seconds:
            self.exit_requested = True
            return True
        self.first_esc_time = now
        return False

    def should_exit(self) -> bool:
        """Check if exit has been requested."""
        return self.exit_requested

    def reset_if_expired(self) -> None:
        """Reset first ESC state if debounce period has elapsed."""
        if self.first_esc_time and (time.time() - self.first_esc_time) >= self.debounce_seconds:
            self.first_esc_time = None


class KeyboardMonitor(threading.Thread):
    """Background thread that monitors for ESC keypresses."""

    def __init__(self, handler: EscapeHandler, console: Console) -> None:
        super().__init__(daemon=True, name="KeyboardMonitor")
        self.handler = handler
        self.console = console
        self._stop_event = threading.Event()

    def stop(self) -> None:
        """Signal the thread to stop."""
        self._stop_event.set()

    def run(self) -> None:
        """Poll for ESC keypresses and handle them."""
        try:
            import readchar
        except ImportError:
            # readchar not installed, gracefully disable ESC handling
            if logger:
                logger.warning("readchar not installed, ESC exit disabled")
            return

        while not self._stop_event.is_set():
            try:
                # readchar.readkey() blocks, so we use a short timeout via select
                import select
                import sys

                # Check if input is available (non-blocking on Unix)
                if sys.stdin.isatty():
                    rlist, _, _ = select.select([sys.stdin], [], [], 0.1)
                    if rlist:
                        key = readchar.readkey()
                        if key == readchar.key.ESCAPE:
                            if self.handler.handle_esc():
                                self.console.print(
                                    "[bold yellow]Exiting at next step...[/]"
                                )
                            else:
                                self.console.print(
                                    "[bold yellow]ESC pressed. Press ESC again within 2s to exit...[/]"
                                )
                else:
                    # Not a TTY, just sleep
                    time.sleep(0.1)
            except Exception:
                # Ignore read errors, just continue polling
                pass
            self.handler.reset_if_expired()


# === Console Output ===


class ConsoleOutput:
    """Rich console output wrapper with styling and Markdown rendering."""

    def __init__(self, colors: ColorsConfig, state: SessionState | None = None) -> None:
        self.console = Console()
        self.colors = colors
        self.state = state

    def _cycle_prefix(self) -> str:
        """Get cycle prefix for display."""
        if self.state and self.state.cycle_label:
            return f"{self.state.cycle_label} "
        return ""

    def stage(self, message: str) -> None:
        """Print a stage separator with cycle indicator."""
        prefix = self._cycle_prefix()
        self.console.print(Rule(f"{prefix}{message}", style=self.colors.stage))

    def claude_prompt(self, prompt: str) -> None:
        """Print prompt being sent to Claude."""
        prefix = self._cycle_prefix()
        self.console.print(
            Panel(rich_escape(prompt), title=f"{prefix}Claude Prompt", border_style=self.colors.codex_command)
        )

    def claude_response(self, content: str) -> None:
        """Print Claude's response with Markdown formatting."""
        prefix = self._cycle_prefix()
        # Render as Markdown for better formatting of code blocks, lists, etc.
        md = Markdown(content, code_theme="monokai")
        self.console.print(
            Panel(md, title=f"{prefix}Claude Response", border_style=self.colors.claude_response)
        )

    def codex_prompt(self, prompt: str) -> None:
        """Print Codex prompt in a panel."""
        prefix = self._cycle_prefix()
        self.console.print(
            Panel(rich_escape(prompt), title=f"{prefix}Codex Review Prompt", border_style=self.colors.codex_prompt)
        )

    def codex_findings(self, findings: str) -> None:
        """Print Codex review findings with Markdown formatting."""
        prefix = self._cycle_prefix()
        # Render as Markdown for better formatting
        md = Markdown(findings, code_theme="monokai")
        self.console.print(
            Panel(md, title=f"{prefix}Codex Findings", border_style=self.colors.codex_prompt)
        )


    def codex_thinking(self, content: str) -> None:
        """Print Codex thinking/reasoning traces with Rule separator."""
        prefix = self._cycle_prefix()
        # Section separator
        self.console.print(Rule(f"{prefix}Codex Thinking", style=self.colors.codex_prompt))
        # Content panel with Markdown
        md = Markdown(content, code_theme="monokai")
        self.console.print(
            Panel(md, title=f"{prefix}Reasoning & Execution", border_style=self.colors.codex_prompt)
        )

    def codex_review_findings(self, content: str) -> None:
        """Print final Codex review findings with Rule separator."""
        prefix = self._cycle_prefix()
        # Section separator (green to highlight importance)
        self.console.print(Rule(f"{prefix}Review Findings", style=self.colors.success))
        # Content panel with Markdown
        md = Markdown(content, code_theme="monokai")
        self.console.print(
            Panel(md, title=f"{prefix}Full Review Comments", border_style=self.colors.success)
        )

    def command(self, cmd: str) -> None:
        """Print command being executed."""
        prefix = self._cycle_prefix()
        self.console.print(
            Panel(
                Syntax(cmd, "bash", theme="monokai", word_wrap=True),
                title=f"{prefix}Executing",
                border_style=self.colors.codex_command,
            )
        )

    def error(self, msg: str) -> None:
        """Print error message with cycle context."""
        prefix = self._cycle_prefix()
        self.console.print(f"[{self.colors.error}]{prefix}ERROR: {rich_escape(msg)}[/]")

    def success(self, msg: str) -> None:
        """Print success message."""
        self.console.print(f"[{self.colors.success}]{rich_escape(msg)}[/]")

    # === Provider-agnostic methods ===

    def planner_prompt(self, prompt: str, planner_name: str = "Planner") -> None:
        """Print prompt being sent to planner with Markdown formatting."""
        prefix = self._cycle_prefix()
        md = Markdown(prompt, code_theme="monokai")
        self.console.print(
            Panel(md, title=f"{prefix}{planner_name} Prompt",
                  border_style=self.colors.codex_command)
        )

    def planner_response(self, content: str, planner_name: str = "Planner") -> None:
        """Print planner's response with Markdown formatting."""
        prefix = self._cycle_prefix()
        md = Markdown(content, code_theme="monokai")
        self.console.print(
            Panel(md, title=f"{prefix}{planner_name} Response",
                  border_style=self.colors.claude_response)
        )

    def reviewer_prompt(self, prompt: str, reviewer_name: str = "Reviewer") -> None:
        """Print prompt being sent to reviewer."""
        prefix = self._cycle_prefix()
        self.console.print(
            Panel(rich_escape(prompt), title=f"{prefix}{reviewer_name} Prompt",
                  border_style=self.colors.codex_prompt)
        )

    def reviewer_findings(self, findings: str, reviewer_name: str = "Reviewer") -> None:
        """Print reviewer findings with Markdown formatting."""
        prefix = self._cycle_prefix()
        md = Markdown(findings, code_theme="monokai")
        self.console.print(
            Panel(md, title=f"{prefix}{reviewer_name} Findings",
                  border_style=self.colors.success)
        )


# === Orchestrator ===


class Orchestrator:
    """Orchestrates the plan-review loop with polymorphic planner/reviewer."""

    def __init__(
        self,
        config: Config,
        touch_up_mode: bool = False,
        touch_up_text: str | None = None,
        original_description: str | None = None,
    ) -> None:
        self.config = config
        self.touch_up_mode = touch_up_mode
        self.touch_up_text = touch_up_text
        self.original_description = original_description

        # Create state first so console can reference it for cycle display
        self.state = SessionState(max_iterations=config.loop_count)
        self.console = ConsoleOutput(config.output.colors, self.state)

        # Polymorphic planner and reviewer
        self.planner = create_planner(config, self.console)
        self.reviewer = create_reviewer(config, self.console)

        self._setup_signal_handlers()
        # ESC key exit handling
        self.escape_handler = EscapeHandler()
        self.keyboard_monitor: KeyboardMonitor | None = None

    def _setup_signal_handlers(self) -> None:
        """Set up graceful shutdown handlers."""
        signal.signal(signal.SIGINT, self._handle_signal)
        signal.signal(signal.SIGTERM, self._handle_signal)

    def _handle_signal(self, signum: int, frame: FrameType | None) -> None:
        """Handle interrupt signals."""
        _ = frame  # unused
        if logger:
            logger.warning(f"Signal {signum} received, shutting down")
        self.console.error(f"Interrupted (signal {signum})")
        sys.exit(130)

    def _check_exit(self) -> bool:
        """Check if user requested graceful exit via ESC-ESC."""
        if self.escape_handler.should_exit():
            self.console.success("Graceful exit requested")
            if logger:
                logger.info("User requested exit via ESC-ESC")
            return True
        return False

    def _start_keyboard_monitor(self) -> None:
        """Start the background keyboard monitor thread."""
        self.keyboard_monitor = KeyboardMonitor(
            self.escape_handler, self.console.console
        )
        self.keyboard_monitor.start()
        if logger:
            logger.debug("Keyboard monitor started")

    def _stop_keyboard_monitor(self) -> None:
        """Stop the background keyboard monitor thread."""
        if self.keyboard_monitor:
            self.keyboard_monitor.stop()
            self.keyboard_monitor.join(timeout=1.0)
            if logger:
                logger.debug("Keyboard monitor stopped")

    def _generate_optimized_prompt(self) -> str:
        """Request planner to generate optimized full prompt incorporating touch-up."""
        optimization_request = f"""\
Based on the touch-up request and original description below, generate a single
optimized prompt that incorporates both coherently. This prompt should be suitable
for use as the new request.description in the config file.

The optimized prompt should:
1. Merge the touch-up requirements naturally into the original request
2. Remove redundancy or contradictions
3. Be clear and actionable for the {self.planner.name}
4. Be suitable for starting a fresh planning session

TOUCH-UP REQUEST:
{self.touch_up_text}

ORIGINAL DESCRIPTION:
{self.original_description}

Respond with ONLY the optimized prompt text. No explanations, no markdown fencing, no preamble.
"""

        result = self.planner.run_continuation(optimization_request)
        if not result.success:
            if logger:
                logger.warning(f"Failed to generate optimized prompt: {result.error_message}")
            return ""
        return result.content.strip()

    def run(self) -> int:
        """Run the orchestration loop."""
        # Resolve output_path to absolute using working_directory as base
        working_dir = Path(self.config.working_directory)
        output_path_abs = (working_dir / self.config.request.output_path).resolve()
        self.state.plan_path = output_path_abs

        if logger:
            logger.info("=" * 60)
            logger.info("Plan-review loop started")
            logger.info(
                f"Config: loop_count={self.config.loop_count}, "
                f"working_dir={working_dir}, output={output_path_abs}"
            )

        Path(self.config.output.temp_directory).mkdir(parents=True, exist_ok=True)

        # Start ESC key monitoring
        self._start_keyboard_monitor()

        try:
            # Stage 1: Initial Planning (version 1)
            self.state.iteration = 1
            if logger:
                logger.info("Stage 1: Initial planning")
                logger.info(f"Request description: {self.config.request.description}")
                logger.info(f"Output path (absolute): {output_path_abs}")
            self.console.stage(f"Stage 1: Initial Planning ({self.planner.icon} {self.planner.name})")
            initial_prompt = self.config.prompts.planner_initial.format(
                requirement=self.config.request.description,
                output_path=str(output_path_abs),  # Use absolute path
            )
            self.console.planner_prompt(initial_prompt, self.planner.name)

            # Check for exit before planner initial
            if self._check_exit():
                return 0

            try:
                planner_result = self.planner.run_initial(initial_prompt)
                if not planner_result.success:
                    raise RuntimeError(planner_result.error_message or "Initial planning failed")
                self.console.planner_response(planner_result.content, self.planner.name)
                # Store session_id for resume (if planner supports it)
                self.state.session_id = planner_result.session_id
            except Exception as e:
                if logger:
                    logger.exception(f"Stage 1 failed: {e}")
                self.console.error(str(e))
                return 1

            # Review Loop
            for _i in range(self.config.loop_count):
                # iteration was set before (1 for initial, incremented before each refinement)
                cycle = self.state.cycle_label  # e.g., "[1/4]"

                # Check for exit before reviewer
                if self._check_exit():
                    return 0

                # Reviewer Stage (polymorphic: Claude or Codex based on config)
                if logger:
                    logger.info(f"{cycle} Stage 2: {self.reviewer.name}")
                self.console.stage(self.reviewer.name)

                # Format and show the review prompt with Rule separator
                review_prompt = self.config.prompts.reviewer_prompt.format(
                    plan_path=str(self.state.plan_path)
                )
                if logger:
                    logger.debug(f"{cycle} Displaying review prompt ({len(review_prompt)} chars)")
                self.console.reviewer_prompt(review_prompt, self.reviewer.name)

                try:
                    if self.state.plan_path is None:
                        self.console.error("Plan path not set")
                        return 1
                    review_result = self.reviewer.run_review(
                        self.state.plan_path,
                        self.config.prompts.reviewer_prompt,  # Pass unformatted template
                        cycle,
                    )
                    if not review_result.success:
                        raise RuntimeError(review_result.error_message or "Review failed")

                    # Capture reviewer session_id for resume (Codex --json mode)
                    if review_result.session_id:
                        self.state.reviewer_session_id = review_result.session_id

                    # Split and display output based on reviewer type
                    raw = review_result.raw_output

                    if self.config.reviewer.type == ProviderType.CODEX and raw:
                        # Codex: Split at findings marker if not using --json mode
                        marker = self.config.reviewer.codex.findings_marker
                        uses_json = "--json" in self.config.reviewer.codex.command_template
                        if marker and not uses_json and marker in raw:
                            thinking_part = raw[: raw.index(marker)].strip()
                            findings_part = raw[raw.index(marker) :].strip()
                        else:
                            # JSON mode or no marker: no split, use findings from result
                            thinking_part = ""
                            findings_part = ""

                        # Show thinking traces (if any, legacy mode only)
                        if thinking_part:
                            self.console.codex_thinking(thinking_part)

                        # Show final review findings
                        if findings_part:
                            self.console.codex_review_findings(findings_part)
                        elif review_result.findings:
                            # JSON mode or fallback: use parsed findings
                            self.console.reviewer_findings(review_result.findings, self.reviewer.name)
                    else:
                        # Non-Codex reviewer (Gemini/Claude): use parsed findings
                        if review_result.findings:
                            self.console.reviewer_findings(review_result.findings, self.reviewer.name)

                    findings = review_result.findings
                except Exception as e:
                    if logger:
                        logger.exception(f"{cycle} {self.reviewer.name} failed: {e}")
                    self.console.error(str(e))
                    return 1

                # Check for exit before planner refinement
                if self._check_exit():
                    return 0

                # Increment iteration for refinement (but don't exceed max)
                if self.state.iteration < self.state.max_iterations:
                    self.state.iteration += 1
                cycle = self.state.cycle_label  # Update cycle label for refinement stage

                # Planner Refinement
                if logger:
                    logger.info(f"{cycle} Stage 3: {self.planner.name} refinement")
                self.console.stage(f"{self.planner.icon} {self.planner.name} Refinement")

                # CRITICAL (v2.6): Inject plan content for stateless planners
                plan_content_for_stateless = ""
                planner_has_session = (
                    hasattr(self.planner, 'session_id') and self.planner.session_id is not None
                )
                if not planner_has_session:
                    try:
                        plan_content_for_stateless = self.state.plan_path.read_text(encoding="utf-8")
                        if logger:
                            logger.debug(f"Injecting plan content ({len(plan_content_for_stateless)} chars)")
                    except Exception as e:
                        if logger:
                            logger.warning(f"Could not read plan for stateless planner: {e}")

                continue_prompt = self.config.prompts.planner_continue.format(
                    reviewer_findings=findings,
                    codex_findings=findings,  # Legacy alias
                    output_path=str(self.state.plan_path),  # Use absolute path
                    current_plan=plan_content_for_stateless,  # For stateless planners
                )
                self.console.planner_prompt(continue_prompt, self.planner.name)
                try:
                    planner_result = self.planner.run_continuation(continue_prompt)
                    if not planner_result.success:
                        raise RuntimeError(planner_result.error_message or "Refinement failed")
                    self.console.planner_response(planner_result.content, self.planner.name)
                except Exception as e:
                    if logger:
                        logger.exception(f"{cycle} {self.planner.name} refinement failed: {e}")
                    self.console.error(str(e))
                    return 1

            self.console.stage("Complete")
            self.console.success(f"Finished {self.config.loop_count} iterations")
            self.console.success(f"Plan: {self.state.plan_path}")

            # Generate optimized prompt if in touch-up mode
            if self.touch_up_mode:
                self.console.stage("Optimized Prompt Suggestion")
                optimized_prompt = self._generate_optimized_prompt()
                if optimized_prompt:
                    self.console.console.print(Panel(
                        optimized_prompt,
                        title="Proposed Optimized Prompt (copy to config if desired)",
                        border_style="bold magenta"
                    ))
                    if logger:
                        logger.info(f"Optimized prompt generated ({len(optimized_prompt)} chars)")
                        logger.info(f"Optimized prompt:\n{optimized_prompt}")
                else:
                    self.console.console.print("[yellow]Could not generate optimized prompt[/]")

            if logger:
                logger.info(f"Loop completed: {self.config.loop_count} iterations")
                logger.info("=" * 60)
            return 0
        finally:
            # Always stop keyboard monitor
            self._stop_keyboard_monitor()


# === CLI Entry Point ===

app = typer.Typer(name="plan-review-loop", help="Claude-Codex plan-review orchestrator")


def validate_cli_tools(config: Config, console: Console) -> bool:
    """Validate required CLI tools are available based on selected providers."""
    required_tools: set[str] = set()

    # Planner tool
    if config.planner.type == ProviderType.CLAUDE:
        required_tools.add("claude")
    elif config.planner.type == ProviderType.CODEX:
        required_tools.add("codex")
    elif config.planner.type == ProviderType.GEMINI:
        required_tools.add("gemini")

    # Reviewer tool
    if config.reviewer.type == ProviderType.CLAUDE:
        required_tools.add("claude")
    elif config.reviewer.type == ProviderType.CODEX:
        required_tools.add("codex")
    elif config.reviewer.type == ProviderType.GEMINI:
        required_tools.add("gemini")

    missing = [tool for tool in required_tools if not shutil.which(tool)]

    if missing:
        for tool in missing:
            console.print(f"[bold red]{tool} CLI not found in PATH[/]")
        return False

    if logger:
        logger.debug(f"CLI tools validated: {', '.join(required_tools)}")
    return True


@app.command()
def main(
    touch_up: str = typer.Option(
        None,
        "--touch-up",
        help="Touch-up prompt text for incremental plan refinement (not a file path)",
    ),
    loop_override: int = typer.Option(
        None,
        "--loop-override",
        help="Override loop_count from config file (1-10)",
    ),
) -> None:
    """Run the plan-review loop with optional touch-up mode."""
    global logger
    logger = setup_logging()
    logger.info("=" * 60)
    logger.info("Session started")

    console = Console()

    # Load config first to determine which tools are needed
    # (We'll validate tools after loading, based on reviewer type)
    if not CONFIG_FILE.exists():
        logger.error(f"Config not found: {CONFIG_FILE}")
        console.print(f"[bold red]Config not found: {CONFIG_FILE}[/]")
        raise typer.Exit(1)

    try:
        raw = yaml.safe_load(CONFIG_FILE.read_text(encoding="utf-8"))
        # Normalize config for backward compatibility
        raw = normalize_config(raw)
        config = Config.model_validate(raw)
        logger.info(f"Config loaded: {CONFIG_FILE}")
        logger.info(f"Planner type: {config.planner.type}, Reviewer type: {config.reviewer.type}")
    except Exception as e:
        logger.exception(f"Config error: {e}")
        console.print(f"[bold red]Config error: {e}[/]")
        raise typer.Exit(1) from e

    # Track original description for optimized prompt generation
    original_description = config.request.description
    touch_up_mode = False

    # Apply touch-up if provided
    if touch_up:
        touch_up_mode = True
        config.request.description = TOUCH_UP_PREFIX.format(
            touch_up_text=touch_up
        ) + original_description
        logger.info(f"Touch-up mode: prepended addendum ({len(touch_up)} chars)")

    # Apply loop override if provided (with validation)
    if loop_override is not None:
        if not 1 <= loop_override <= 10:
            console.print("[bold red]--loop-override must be 1-10[/]")
            raise typer.Exit(1)
        config.loop_count = loop_override
        logger.info(f"Loop override: {loop_override}")

    # Validate CLI tools based on planner/reviewer types
    if not validate_cli_tools(config, console):
        logger.error("Required CLI tools not found")
        raise typer.Exit(1)

    orchestrator = Orchestrator(
        config,
        touch_up_mode=touch_up_mode,
        touch_up_text=touch_up if touch_up_mode else None,
        original_description=original_description if touch_up_mode else None,
    )
    exit_code = orchestrator.run()

    logger.info(f"Session ended: exit_code={exit_code}")
    raise typer.Exit(exit_code)


if __name__ == "__main__":
    app()
