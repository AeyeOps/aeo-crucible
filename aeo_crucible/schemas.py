"""Pydantic schemas and validation helpers."""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ProviderType(str, Enum):
    CLAUDE_CLI = "claude_cli"
    CODEX_CLI = "codex_cli"
    GEMINI_CLI = "gemini_cli"
    OPENAI_HTTP = "openai_http"
    LOCAL_RUNNER = "local_runner"


class CapabilityPolicy(str, Enum):
    ADAPT = "adapt"
    STRICT = "strict"


class ParamPolicy(str, Enum):
    WARN_DROP = "warn_drop"
    DROP = "drop"
    STRICT = "strict"


class SecretRef(str, Enum):
    ENV = "env"


def validate_secret_ref(value: str | None) -> str | None:
    if value is None:
        return None
    if not value.startswith("env:"):
        raise ValueError("secret_ref must use env:VAR_NAME format")
    var_name = value.split(":", 1)[1]
    if not var_name or not var_name.replace("_", "").isalnum():
        raise ValueError("secret_ref must be env:VAR_NAME with alnum/underscore")
    return value


class CliProviderConfig(BaseModel):
    env: dict[str, str] = Field(default_factory=dict)


class OpenAIHttpProviderConfig(BaseModel):
    base_url: str
    api_key_ref: str | None = None
    api_flavor: Literal["auto", "chat_completions", "responses"] = "auto"
    timeout_seconds: int = Field(default=60, ge=1, le=600)
    streaming_default: bool = True
    retry_statuses: list[int] = Field(default_factory=lambda: [408, 429, 500, 502, 503, 504])
    flavor_not_supported_statuses: list[int] = Field(default_factory=lambda: [404, 405, 501])
    stream_unsupported_statuses: list[int] = Field(default_factory=lambda: [400, 404, 405, 422, 501])
    fallback_error_patterns: list[str] = Field(default_factory=list)
    stream_unsupported_error_patterns: list[str] = Field(default_factory=list)
    max_retries: int = Field(default=3, ge=0, le=10)
    retry_backoff_min_s: float = Field(default=0.5, ge=0)
    retry_backoff_max_s: float = Field(default=8.0, ge=0)
    supports_tools: bool = True
    supports_vision: bool = True
    supports_json_schema: bool = True
    supports_json_object: bool = True
    capability_policy: CapabilityPolicy = CapabilityPolicy.ADAPT
    param_policy: ParamPolicy = ParamPolicy.WARN_DROP

    @field_validator("api_key_ref")
    @classmethod
    def _validate_api_key_ref(cls, value: str | None) -> str | None:
        return validate_secret_ref(value)


class LocalRunnerProviderConfig(BaseModel):
    env: dict[str, str] = Field(default_factory=dict)


class ProviderConfig(BaseModel):
    type: ProviderType
    config: dict[str, Any] = Field(default_factory=dict)
    secret_ref: str | None = None

    @model_validator(mode="after")
    def _validate_by_type(self) -> ProviderConfig:
        validate_secret_ref(self.secret_ref)
        if self.type in {ProviderType.CLAUDE_CLI, ProviderType.CODEX_CLI, ProviderType.GEMINI_CLI}:
            CliProviderConfig.model_validate(self.config)
        elif self.type == ProviderType.OPENAI_HTTP:
            OpenAIHttpProviderConfig.model_validate(self.config)
        elif self.type == ProviderType.LOCAL_RUNNER:
            LocalRunnerProviderConfig.model_validate(self.config)
        else:
            raise ValueError(f"Unsupported provider type: {self.type}")
        return self


class RoleRequirements(BaseModel):
    tools: bool = False
    vision: bool = False
    structured_output: bool = False


def _default_mode_preference() -> list[Literal["schema", "json_object", "prompt_validate"]]:
    return ["schema", "json_object", "prompt_validate"]


class StructuredOutputConfig(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    schema_: dict[str, Any] | None = Field(default=None, alias="schema")
    mode_preference: list[Literal["schema", "json_object", "prompt_validate"]] = Field(
        default_factory=_default_mode_preference
    )


class CliRoleConfig(BaseModel):
    command_template: str
    resume_template: str | None = None
    env: dict[str, str] = Field(default_factory=dict)
    findings_marker: str | None = None


class OpenAIRoleConfig(BaseModel):
    model: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    tools: list[dict[str, Any]] | None = None
    tool_choice: dict[str, Any] | str | None = None
    requires: RoleRequirements = Field(default_factory=RoleRequirements)
    capability_policy: CapabilityPolicy = CapabilityPolicy.ADAPT
    param_policy: ParamPolicy = ParamPolicy.WARN_DROP
    stream: bool | None = None
    structured_output: StructuredOutputConfig | None = None


class LocalRunnerRoleConfig(BaseModel):
    responses: list[str] = Field(default_factory=list)
    echo: bool = False


class RolePresetConfig(BaseModel):
    provider_type: ProviderType
    config: dict[str, Any]

    @model_validator(mode="after")
    def _validate_role_config(self) -> RolePresetConfig:
        if self.provider_type in {ProviderType.CLAUDE_CLI, ProviderType.CODEX_CLI, ProviderType.GEMINI_CLI}:
            CliRoleConfig.model_validate(self.config)
        elif self.provider_type == ProviderType.OPENAI_HTTP:
            OpenAIRoleConfig.model_validate(self.config)
        elif self.provider_type == ProviderType.LOCAL_RUNNER:
            LocalRunnerRoleConfig.model_validate(self.config)
        else:
            raise ValueError(f"Unsupported provider type: {self.provider_type}")
        return self


class ProfileSlotConfig(BaseModel):
    slot_name: str
    role_preset: str


class ProfileConfig(BaseModel):
    name: str
    description: str | None = None
    slots: list[ProfileSlotConfig] = Field(default_factory=list)


class RecipeConfig(BaseModel):
    name: str
    activity: str
    profile: str
    loops: int = Field(ge=1, le=10)
    output_template: str
    default_cwd: str | None = None


class PromptConfig(BaseModel):
    activity: str
    slot_name: str
    stage: str
    prompt_family: str | None = None
    role_preset: str | None = None
    template: str


class ValidationSummary(BaseModel):
    ok: bool
    errors: list[str] = Field(default_factory=list)
