"""Activity engine and plan/review orchestration."""

from __future__ import annotations

import base64
import json
import mimetypes
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from jsonschema import ValidationError as JsonSchemaError
from jsonschema import validate as jsonschema_validate

from aeo_crucible.command_runner import CommandRunner
from aeo_crucible.db import ensure_db
from aeo_crucible.env import load_env_file
from aeo_crucible.http_provider import HttpInvocation, OpenAIHttpProvider
from aeo_crucible.logging_utils import LogContext, get_logger, log_error, log_info
from aeo_crucible.models import ProfileRecord, PromptRecord, ProviderRecord, RecipeRecord, RolePresetRecord
from aeo_crucible.providers import ClaudeCliProvider, CodexCliProvider, GeminiCliProvider, LocalRunnerProvider
from aeo_crucible.providers.base import ProviderResult
from aeo_crucible.providers.claude import ClaudeCliConfig
from aeo_crucible.providers.codex import CodexCliConfig
from aeo_crucible.providers.gemini import GeminiCliConfig
from aeo_crucible.providers.local_runner import LocalRunnerConfig
from aeo_crucible.schemas import (
    CapabilityPolicy,
    CliRoleConfig,
    OpenAIHttpProviderConfig,
    OpenAIRoleConfig,
    ParamPolicy,
    ProviderConfig,
    ProviderType,
    RolePresetConfig,
)
from aeo_crucible.unit_of_work import UnitOfWork

TOUCH_UP_PREFIX = """=== TOUCH-UP ADDENDUM ===\nThe user has requested the following additions/changes to a plan already in progress:\n\n{touch_up_text}\n\nIncorporate these requirements into the existing plan document at the most appropriate locations.\nPreserve existing content where it doesn't conflict with these new requirements.\n=== END ADDENDUM ===\n\nOriginal planning request:\n"""


@dataclass
class StepResult:
    success: bool
    prompt: str
    output: str
    session_id: str | None
    duration_ms: int
    error: str | None = None


@dataclass
class RunResult:
    run_id: int
    status: str
    output_path: str | None
    artifact_dir: str
    loops_configured: int
    loops_completed: int


@dataclass
class SlotRuntime:
    slot_name: str
    role: RolePresetRecord
    provider: ProviderRecord
    prompt_family: str | None
    provider_impl: Any
    role_config: Any
    provider_config: Any


@dataclass
class RunContext:
    uow: UnitOfWork
    run_id: int
    activity: str
    recipe: RecipeRecord | None
    profile: ProfileRecord | None
    cwd: Path
    output_path: Path | None
    artifact_dir: Path
    loops_configured: int
    loops_completed: int = 0
    input_text: str | None = None
    touch_up_text: str | None = None
    original_text: str | None = None
    plan_path: Path | None = None
    findings: str = ""
    stream_override: bool | None = None
    session_by_slot: dict[str, str | None] = field(default_factory=dict)
    slot_runtimes: dict[str, SlotRuntime] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def resolve_prompt(self, activity: str, slot_name: str, stage: str, slot: SlotRuntime) -> PromptRecord:
        prompt = self.uow.prompts.resolve(activity, slot_name, stage, slot.prompt_family, slot.role.id)
        if prompt is None:
            raise ValueError(f"Prompt missing for {activity}/{slot_name}/{stage}")
        return prompt

    def invoke(self, slot: SlotRuntime, prompt: str, use_resume: bool, images: list[str] | None) -> StepResult:
        if isinstance(slot.provider_impl, OpenAIHttpProvider):
            return self._invoke_openai(slot, prompt, images)
        result: ProviderResult = slot.provider_impl.run(
            prompt,
            session_id=self.session_by_slot.get(slot.slot_name),
            use_resume=use_resume,
        )
        should_write_output = slot.provider.type in {
            ProviderType.LOCAL_RUNNER.value,
            ProviderType.OPENAI_HTTP.value,
        }
        if (
            self.output_path
            and slot.slot_name == "planner"
            and result.success
            and result.output
            and should_write_output
        ):
            self.output_path.parent.mkdir(parents=True, exist_ok=True)
            self.output_path.write_text(result.output, encoding="utf-8")
        return StepResult(
            success=result.success,
            prompt=prompt,
            output=result.output,
            session_id=result.session_id,
            duration_ms=int(result.duration_seconds * 1000),
            error=result.error_message,
        )

    def _invoke_openai(self, slot: SlotRuntime, prompt: str, images: list[str] | None) -> StepResult:
        role_cfg = OpenAIRoleConfig.model_validate(slot.role_config.config)
        provider_cfg = OpenAIHttpProviderConfig.model_validate(slot.provider_config.config)
        if role_cfg.requires.tools and not provider_cfg.supports_tools:
            raise ValueError("Tools required but provider does not support tools")
        if role_cfg.requires.vision and not provider_cfg.supports_vision:
            raise ValueError("Vision required but provider does not support vision")

        response_format, structured_mode = _prepare_structured_output(role_cfg, provider_cfg)
        params = _filter_params(role_cfg.parameters, role_cfg.param_policy)
        messages = _build_messages(prompt, images)
        stream = role_cfg.stream if role_cfg.stream is not None else provider_cfg.streaming_default
        if self.stream_override is not None:
            stream = self.stream_override
        invocation = HttpInvocation(
            model=role_cfg.model,
            messages=messages,
            tools=role_cfg.tools,
            tool_choice=role_cfg.tool_choice,
            stream=stream,
            response_format=response_format,
            extra=params,
        )

        result = slot.provider_impl.run(prompt, invocation=invocation)
        if not result.success:
            return StepResult(
                success=False,
                prompt=prompt,
                output=result.output,
                session_id=result.session_id,
                duration_ms=int(result.duration_seconds * 1000),
                error=result.error_message,
            )

        if structured_mode == "prompt_validate" and role_cfg.structured_output and role_cfg.structured_output.schema_:
            try:
                output = _validate_or_repair_json(slot, prompt, role_cfg, provider_cfg, invocation, result.output)
            except ValueError as exc:
                raise RuntimeError(str(exc)) from exc
        else:
            output = result.output

        return StepResult(
            success=True,
            prompt=prompt,
            output=output,
            session_id=result.session_id,
            duration_ms=int(result.duration_seconds * 1000),
        )


class Step:
    name: str

    def run(
        self, ctx: RunContext, loop_number: int, images: list[str] | None
    ) -> StepResult:  # pragma: no cover - interface
        raise NotImplementedError


class Activity:
    name: str

    def initial_steps(self, ctx: RunContext) -> list[Step]:
        return []

    def loop_steps(self, ctx: RunContext, loop_number: int) -> list[Step]:
        return []

    def finalize(self, ctx: RunContext) -> None:
        return None


class ActivityEngine:
    def __init__(self, db_path: Path, env_file: Path | None = None) -> None:
        self._db_path = db_path
        self._env_file = env_file
        self._logger = get_logger()

    def run(
        self,
        activity: Activity,
        recipe_name: str | None,
        input_text: str | None,
        output_override: Path | None,
        loops_override: int | None,
        cwd_override: Path | None,
        touch_up_text: str | None,
        input_path: Path | None,
        images: list[str] | None,
        stream_override: bool | None = None,
    ) -> RunResult:
        conn = ensure_db(self._db_path)
        with UnitOfWork(conn) as uow:
            recipe, profile = self._resolve_recipe(uow, activity.name, recipe_name)
            if recipe is None or profile is None:
                raise ValueError(f"No recipe configured for activity '{activity.name}'")
            if cwd_override:
                cwd = cwd_override
            elif recipe.default_cwd:
                cwd = Path(recipe.default_cwd).expanduser()
                cwd = (Path.cwd() / cwd).resolve() if not cwd.is_absolute() else cwd.resolve()
            else:
                cwd = Path.cwd()
            if not cwd.exists():
                raise ValueError(f"working directory does not exist: {cwd}")
            loops_configured = loops_override or (recipe.loops if recipe else 1)
            output_path = self._resolve_output(recipe, output_override, cwd, input_path, activity.name)
            run_id = uow.runs.create(
                recipe_id=recipe.id if recipe else None,
                activity=activity.name,
                input_text=input_text,
                output_path=str(output_path) if output_path else None,
                artifact_dir=None,
                cwd=str(cwd),
                loops_configured=loops_configured,
            )
            db_path = Path(self._db_path).expanduser()
            db_path = (Path.cwd() / db_path).resolve() if not db_path.is_absolute() else db_path.resolve()
            artifact_dir = db_path.parent / "runs" / str(run_id)
            artifact_dir.mkdir(parents=True, exist_ok=True)
            uow.runs.update_artifact_dir(run_id, str(artifact_dir))
            uow.runs.set_running(run_id)
            uow.commit()

            ctx = RunContext(
                uow=uow,
                run_id=run_id,
                activity=activity.name,
                recipe=recipe,
                profile=profile,
                cwd=cwd,
                output_path=output_path,
                artifact_dir=artifact_dir,
                loops_configured=loops_configured,
                input_text=input_text,
                touch_up_text=touch_up_text,
                original_text=input_text,
                stream_override=stream_override,
            )
            if input_path is not None:
                ctx.plan_path = input_path.resolve()
            elif output_path:
                ctx.plan_path = output_path

            try:
                self._build_slot_runtimes(uow, ctx, env_file=self._env_file)
                for step in activity.initial_steps(ctx):
                    self._run_step(ctx, step, loop_number=0, images=images)
                for loop_idx in range(loops_configured):
                    loop_number = loop_idx + 1
                    for step in activity.loop_steps(ctx, loop_number):
                        self._run_step(ctx, step, loop_number=loop_number, images=images)
                    ctx.loops_completed = loop_number
                activity.finalize(ctx)
                uow.runs.update_status(run_id, "completed", ctx.loops_completed)
                uow.commit()
            except Exception as exc:
                uow.runs.update_status(run_id, "failed", ctx.loops_completed)
                uow.commit()
                log_error(
                    self._logger,
                    f"Run failed: {exc}",
                    LogContext(command=activity.name, db_path=str(self._db_path), run_id=run_id, status="failed"),
                )
                raise

        return RunResult(
            run_id=run_id,
            status="completed",
            output_path=str(output_path) if output_path else None,
            artifact_dir=str(artifact_dir),
            loops_configured=loops_configured,
            loops_completed=ctx.loops_completed,
        )

    def _resolve_recipe(
        self, uow: UnitOfWork, activity: str, recipe_name: str | None
    ) -> tuple[RecipeRecord | None, ProfileRecord | None]:
        if recipe_name:
            selected = uow.recipes.get_by_name(recipe_name)
            if selected is None:
                raise ValueError(f"Recipe not found: {recipe_name}")
            recipe = selected
        else:
            matches = [candidate for candidate in uow.recipes.list() if candidate.activity == activity]
            if not matches:
                return None, None
            if len(matches) == 1:
                recipe = matches[0]
            else:
                names = ", ".join(sorted(candidate.name for candidate in matches))
                raise ValueError(
                    f"Multiple recipes available for activity '{activity}': {names}. Use --recipe to select."
                )
        profile = uow.profiles.get_by_id(recipe.profile_id)
        return recipe, profile

    def _resolve_output(
        self,
        recipe: RecipeRecord | None,
        output_override: Path | None,
        cwd: Path,
        input_path: Path | None,
        activity: str,
    ) -> Path | None:
        if output_override:
            return (cwd / output_override).resolve() if not output_override.is_absolute() else output_override
        if activity == "review":
            return (cwd / ".aeo-crucible" / "review.md").resolve()
        if recipe is None:
            return None
        return (cwd / recipe.output_template).resolve()

    def _build_slot_runtimes(self, uow: UnitOfWork, ctx: RunContext, env_file: Path | None) -> None:
        if ctx.profile is None:
            return
        slots = uow.profile_slots.list_for_profile(ctx.profile.id)
        for slot in slots:
            role = uow.roles.get_by_id(slot.role_preset_id)
            if role is None:
                raise ValueError(f"Role preset missing for slot {slot.slot_name}")
            provider = uow.providers.get_by_id(role.provider_id)
            if provider is None:
                raise ValueError(f"Provider missing for role {role.name}")
            provider_config = ProviderConfig.model_validate(
                {"type": provider.type, "config": json.loads(provider.config_json), "secret_ref": provider.secret_ref}
            )
            role_config = RolePresetConfig.model_validate(
                {"provider_type": provider.type, "config": json.loads(role.config_json)}
            )
            provider_impl = self._create_provider(provider, provider_config, role, role_config, ctx.cwd, env_file)
            ctx.slot_runtimes[slot.slot_name] = SlotRuntime(
                slot_name=slot.slot_name,
                role=role,
                provider=provider,
                prompt_family=role.prompt_family,
                provider_impl=provider_impl,
                role_config=role_config,
                provider_config=provider_config,
            )
            ctx.session_by_slot[slot.slot_name] = None

    def _create_provider(
        self,
        provider: ProviderRecord,
        provider_config: ProviderConfig,
        role: RolePresetRecord,
        role_config: RolePresetConfig,
        cwd: Path,
        env_file: Path | None,
    ) -> Any:
        runner = CommandRunner(env_file=env_file)
        provider_type = ProviderType(provider.type)
        if provider_type == ProviderType.CLAUDE_CLI:
            cfg = CliRoleConfig.model_validate(role_config.config)
            env = {**provider_config.config.get("env", {}), **cfg.env}
            return ClaudeCliProvider(
                config=ClaudeCliConfig(
                    command_template=cfg.command_template,
                    resume_template=cfg.resume_template,
                    timeout_seconds=role.timeout_seconds,
                    env=env,
                ),
                runner=runner,
                cwd=cwd,
            )
        if provider_type == ProviderType.CODEX_CLI:
            cfg = CliRoleConfig.model_validate(role_config.config)
            env = {**provider_config.config.get("env", {}), **cfg.env}
            return CodexCliProvider(
                config=CodexCliConfig(
                    command_template=cfg.command_template,
                    resume_template=cfg.resume_template,
                    timeout_seconds=role.timeout_seconds,
                    env=env,
                    findings_marker=cfg.findings_marker,
                ),
                runner=runner,
                cwd=cwd,
            )
        if provider_type == ProviderType.GEMINI_CLI:
            cfg = CliRoleConfig.model_validate(role_config.config)
            env = {**provider_config.config.get("env", {}), **cfg.env}
            return GeminiCliProvider(
                config=GeminiCliConfig(
                    command_template=cfg.command_template,
                    resume_template=cfg.resume_template,
                    timeout_seconds=role.timeout_seconds,
                    env=env,
                ),
                runner=runner,
                cwd=cwd,
            )
        if provider_type == ProviderType.LOCAL_RUNNER:
            config = role_config.config
            responses = config.get("responses", []) if isinstance(config, dict) else []
            echo = bool(config.get("echo", False)) if isinstance(config, dict) else False
            return LocalRunnerProvider(config=LocalRunnerConfig(responses=responses, echo=echo))
        if provider_type == ProviderType.OPENAI_HTTP:
            http_config = OpenAIHttpProviderConfig.model_validate(provider_config.config)
            api_key = None
            if provider.secret_ref and provider.secret_ref.startswith("env:"):
                key_name = provider.secret_ref.split(":", 1)[1]
                api_key = os.environ.get(key_name)
                if api_key is None and env_file:
                    api_key = load_env_file(env_file).get(key_name)
            return OpenAIHttpProvider(config=http_config, api_key=api_key)
        raise ValueError(f"Unsupported provider type: {provider.type}")

    def _run_step(self, ctx: RunContext, step: Step, loop_number: int, images: list[str] | None) -> None:
        result = step.run(ctx, loop_number, images)
        slot_runtime = ctx.slot_runtimes.get(step.name)
        if slot_runtime is None:
            return
        ctx.uow.interactions.create(
            run_id=ctx.run_id,
            loop_number=loop_number,
            slot_name=slot_runtime.slot_name,
            role_preset_id=slot_runtime.role.id,
            provider_id=slot_runtime.provider.id,
            prompt=result.prompt,
            response=result.output,
            session_id=result.session_id,
            duration_ms=result.duration_ms,
            success=result.success,
        )
        ctx.uow.commit()
        ctx.session_by_slot[slot_runtime.slot_name] = result.session_id
        if not result.success:
            raise RuntimeError(result.error or f"{step.name} failed")
        log_info(
            self._logger,
            f"Step {step.name} completed",
            LogContext(
                command=ctx.activity,
                db_path=str(self._db_path),
                run_id=ctx.run_id,
                activity=ctx.activity,
                slot=slot_runtime.slot_name,
                provider=slot_runtime.provider.name,
                role_preset=slot_runtime.role.name,
                status="ok" if result.success else "failed",
                duration_ms=result.duration_ms,
            ),
        )


class PlannerInitialStep(Step):
    name = "planner"

    def run(self, ctx: RunContext, loop_number: int, images: list[str] | None) -> StepResult:
        slot = ctx.slot_runtimes[self.name]
        if ctx.touch_up_text:
            requirement = TOUCH_UP_PREFIX.format(touch_up_text=ctx.touch_up_text) + (ctx.original_text or "")
        else:
            requirement = ctx.original_text or ""
        template = ctx.resolve_prompt("plan", "planner", "initial", slot)
        prompt = template.template.format(requirement=requirement, output_path=str(ctx.output_path))
        return ctx.invoke(slot, prompt, use_resume=False, images=images)


class ReviewerStep(Step):
    name = "reviewer"

    def __init__(self, activity: str) -> None:
        self._activity = activity

    def run(self, ctx: RunContext, loop_number: int, images: list[str] | None) -> StepResult:
        slot = ctx.slot_runtimes[self.name]
        template = ctx.resolve_prompt(self._activity, "reviewer", "review", slot)
        prompt = template.template.format(plan_path=str(ctx.plan_path))
        result = ctx.invoke(slot, prompt, use_resume=False, images=images)
        ctx.findings = result.output
        if self._activity == "review" and ctx.output_path and result.success:
            ctx.output_path.parent.mkdir(parents=True, exist_ok=True)
            ctx.output_path.write_text(result.output, encoding="utf-8")
        return result


class PlannerRefineStep(Step):
    name = "planner"

    def run(self, ctx: RunContext, loop_number: int, images: list[str] | None) -> StepResult:
        slot = ctx.slot_runtimes[self.name]
        current_plan = ""
        if (
            (not slot.role.supports_resume or not ctx.session_by_slot.get(self.name))
            and ctx.plan_path
            and ctx.plan_path.exists()
        ):
            current_plan = ctx.plan_path.read_text(encoding="utf-8")
        template = ctx.resolve_prompt("plan", "planner", "continue", slot)
        prompt = template.template.format(
            reviewer_findings=ctx.findings,
            codex_findings=ctx.findings,
            output_path=str(ctx.plan_path),
            current_plan=current_plan,
        )
        return ctx.invoke(slot, prompt, use_resume=True, images=images)


class PlanReviewActivity(Activity):
    name = "plan"

    def initial_steps(self, ctx: RunContext) -> list[Step]:
        return [PlannerInitialStep()]

    def loop_steps(self, ctx: RunContext, loop_number: int) -> list[Step]:
        return [ReviewerStep("plan"), PlannerRefineStep()]

    def finalize(self, ctx: RunContext) -> None:
        if not ctx.touch_up_text or not ctx.original_text:
            return
        slot = ctx.slot_runtimes.get("planner")
        if slot is None:
            return
        prompt = _optimized_prompt_request(ctx.touch_up_text, ctx.original_text)
        result = ctx.invoke(slot, prompt, use_resume=True, images=None)
        if result.success and result.output:
            optimized_path = ctx.artifact_dir / "optimized_prompt.txt"
            optimized_path.write_text(result.output, encoding="utf-8")


class ReviewActivity(Activity):
    name = "review"

    def initial_steps(self, ctx: RunContext) -> list[Step]:
        return [ReviewerStep("review")]


def _optimized_prompt_request(touch_up_text: str, original_text: str) -> str:
    return f"""
Based on the touch-up request and original description below, generate a single
optimized prompt that incorporates both coherently. This prompt should be suitable
for use as the new request.description in the config file.

The optimized prompt should:
1. Merge the touch-up requirements naturally into the original request
2. Remove redundancy or contradictions
3. Be clear and actionable for the planner
4. Be suitable for starting a fresh planning session

TOUCH-UP REQUEST:
{touch_up_text}

ORIGINAL DESCRIPTION:
{original_text}

Respond with ONLY the optimized prompt text. No explanations, no markdown fencing, no preamble.
""".strip()


def _build_messages(prompt: str, images: list[str] | None) -> list[dict[str, Any]]:
    if not images:
        return [{"role": "user", "content": prompt}]
    content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
    for image in images:
        if image.startswith("http://") or image.startswith("https://"):
            content.append({"type": "image_url", "image_url": {"url": image}})
        else:
            mime_type, _ = mimetypes.guess_type(image)
            if not mime_type or not mime_type.startswith("image/"):
                raise ValueError(f"Unsupported image type for {image}")
            data = Path(image).read_bytes()
            b64 = base64.b64encode(data).decode("ascii")
            content.append({"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{b64}"}})
    return [{"role": "user", "content": content}]


def _prepare_structured_output(
    role_cfg: OpenAIRoleConfig, provider_cfg: OpenAIHttpProviderConfig
) -> tuple[dict[str, Any] | None, str | None]:
    if role_cfg.structured_output is None:
        return None, None
    preferences = role_cfg.structured_output.mode_preference
    for mode in preferences:
        if mode == "schema" and role_cfg.structured_output.schema_ and provider_cfg.supports_json_schema:
            return {"type": "json_schema", "json_schema": role_cfg.structured_output.schema_}, None
        if mode == "json_object" and provider_cfg.supports_json_object:
            return {"type": "json_object"}, None
        if mode == "prompt_validate" and role_cfg.capability_policy == CapabilityPolicy.ADAPT:
            return None, "prompt_validate"
    if role_cfg.capability_policy == CapabilityPolicy.ADAPT:
        return None, "prompt_validate"
    raise ValueError("Structured output not supported by provider")


def _filter_params(params: dict[str, Any], policy: ParamPolicy) -> dict[str, Any]:
    allowed = {
        "temperature",
        "top_p",
        "max_tokens",
        "max_output_tokens",
        "seed",
        "presence_penalty",
        "frequency_penalty",
        "logit_bias",
    }
    unknown = set(params.keys()) - allowed
    if unknown and policy == ParamPolicy.STRICT:
        raise ValueError(f"Unsupported parameters: {sorted(unknown)}")
    if unknown and policy in {ParamPolicy.DROP, ParamPolicy.WARN_DROP}:
        return {k: v for k, v in params.items() if k in allowed}
    return params


def _validate_or_repair_json(
    slot: SlotRuntime,
    prompt: str,
    role_cfg: OpenAIRoleConfig,
    provider_cfg: OpenAIHttpProviderConfig,
    invocation: HttpInvocation,
    output: str,
) -> str:
    if role_cfg.structured_output is None or role_cfg.structured_output.schema_ is None:
        raise ValueError("Structured output schema is required for validation")
    last_error: str | None = None
    for attempt in range(3):
        try:
            parsed = json.loads(output)
            jsonschema_validate(instance=parsed, schema=role_cfg.structured_output.schema_)
            return json.dumps(parsed, ensure_ascii=True)
        except (json.JSONDecodeError, JsonSchemaError) as exc:
            last_error = str(exc)
            if attempt >= 2:
                break
            repair_prompt = (
                f"The previous response did not match the required JSON schema. Error: {exc}\n"
                "Return ONLY valid JSON that matches the schema."
            )
            messages = _build_messages(prompt + "\n\n" + repair_prompt, None)
            retry_invocation = HttpInvocation(
                model=role_cfg.model,
                messages=messages,
                tools=role_cfg.tools,
                tool_choice=role_cfg.tool_choice,
                stream=False,
                response_format=None,
                extra=_filter_params(role_cfg.parameters, role_cfg.param_policy),
            )
            result = slot.provider_impl.run(prompt, invocation=retry_invocation)
            if not result.success:
                break
            output = result.output
    raise ValueError(f"Structured output validation failed: {last_error}")
