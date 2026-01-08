"""OpenAI-compatible HTTP provider with streaming and retries."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Any

import httpx

from aeo_crucible.providers.base import ProviderBase, ProviderResult
from aeo_crucible.schemas import OpenAIHttpProviderConfig


@dataclass
class HttpInvocation:
    model: str
    messages: list[dict[str, Any]]
    tools: list[dict[str, Any]] | None = None
    tool_choice: dict[str, Any] | str | None = None
    stream: bool = True
    response_format: dict[str, Any] | None = None
    extra: dict[str, Any] | None = None


class OpenAIHttpProvider(ProviderBase):
    def __init__(self, config: OpenAIHttpProviderConfig, api_key: str | None) -> None:
        self._config = config
        self._api_key = api_key

    @property
    def name(self) -> str:
        return "OpenAIHTTP"

    @property
    def icon(self) -> str:
        return ""

    def run(self, prompt: str, **kwargs: Any) -> ProviderResult:
        invocation = kwargs.get("invocation")
        if not isinstance(invocation, HttpInvocation):
            raise ValueError("invocation required")
        result = self._execute(invocation)
        return result

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    def _execute(self, invocation: HttpInvocation) -> ProviderResult:
        payload = self._build_payload(invocation)
        start = time.perf_counter()
        response = self._request_with_retries(payload)
        duration = time.perf_counter() - start
        if response is None:
            return ProviderResult(
                output="",
                raw_output="",
                duration_seconds=duration,
                success=False,
                error_message="HTTP request failed",
            )
        if response.get("success") is False:
            return ProviderResult(
                output=response.get("output", ""),
                raw_output=response.get("raw", ""),
                duration_seconds=duration,
                success=False,
                error_message=response.get("error"),
            )
        output, tool_calls = self._extract_from_response(response)
        return ProviderResult(
            output=output,
            raw_output=json.dumps(response, ensure_ascii=True),
            duration_seconds=duration,
            success=True,
            tool_calls=tool_calls,
        )

    def _build_payload(self, invocation: HttpInvocation) -> dict[str, Any]:
        payload = {
            "model": invocation.model,
            "messages": invocation.messages,
            "stream": invocation.stream,
        }
        if invocation.tools is not None:
            payload["tools"] = invocation.tools
        if invocation.tool_choice is not None:
            payload["tool_choice"] = invocation.tool_choice
        if invocation.response_format is not None:
            payload["response_format"] = invocation.response_format
        if invocation.extra:
            payload.update(invocation.extra)
        return payload

    def _flavor_order(self) -> list[str]:
        if self._config.api_flavor == "auto":
            return ["chat_completions", "responses"]
        return [self._config.api_flavor]

    def _request_with_retries(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        last_error: str | None = None
        for flavor in self._flavor_order():
            result = self._request_with_retries_for_flavor(payload, flavor)
            if result.get("_flavor_not_supported"):
                last_error = result.get("error")
                continue
            return result
        return {"success": False, "error": last_error or "All flavors failed"}

    def _request_with_retries_for_flavor(self, payload: dict[str, Any], flavor: str) -> dict[str, Any]:
        attempts = 0
        last_error: str | None = None
        while attempts <= self._config.max_retries:
            attempts += 1
            try:
                response = self._request_once(payload, flavor)
            except httpx.HTTPError as exc:
                last_error = str(exc)
                time.sleep(self._config.retry_backoff_min_s)
                continue
            if response.get("_retry"):
                last_error = response.get("error")
                time.sleep(response.get("retry_after", self._config.retry_backoff_min_s))
                continue
            if response.get("_flavor_not_supported"):
                return response
            return response
        return {"success": False, "error": last_error or "HTTP request failed"}

    def _request_once(self, payload: dict[str, Any], flavor: str) -> dict[str, Any]:
        base_url = self._config.base_url.rstrip("/")
        if flavor == "responses":
            url = f"{base_url}/v1/responses"
            payload = self._build_responses_payload(payload)
        else:
            url = f"{base_url}/v1/chat/completions"

        stream_requested = bool(payload.get("stream", self._config.streaming_default))
        payload["stream"] = stream_requested

        with httpx.Client(timeout=self._config.timeout_seconds) as client:
            if stream_requested:
                result = self._stream_request(client, url, payload)
                if result.get("_stream_not_supported"):
                    payload["stream"] = False
                    return self._non_stream_request(client, url, payload)
                return result
            return self._non_stream_request(client, url, payload)

    def _non_stream_request(self, client: httpx.Client, url: str, payload: dict[str, Any]) -> dict[str, Any]:
        response = client.post(url, headers=self._headers(), json=payload)
        if response.status_code in self._config.retry_statuses:
            return self._retry_response(response)
        if response.status_code in self._config.flavor_not_supported_statuses or self._matches_patterns(
            response.text, self._config.fallback_error_patterns
        ):
            return {"_flavor_not_supported": True, "error": response.text}
        if response.status_code >= 400:
            return {"success": False, "error": response.text, "raw": response.text}
        payload = response.json()
        if isinstance(payload, dict):
            return payload
        return {"success": False, "error": "Unexpected response shape", "raw": response.text}

    def _stream_request(self, client: httpx.Client, url: str, payload: dict[str, Any]) -> dict[str, Any]:
        with client.stream("POST", url, headers=self._headers(), json=payload) as response:
            if response.status_code in self._config.retry_statuses:
                return self._retry_response(response)
            if response.status_code in self._config.flavor_not_supported_statuses or self._matches_patterns(
                response.text, self._config.fallback_error_patterns
            ):
                return {"_flavor_not_supported": True, "error": response.text}
            if response.status_code in self._config.stream_unsupported_statuses and self._matches_patterns(
                response.text, self._config.stream_unsupported_error_patterns
            ):
                return {"_stream_not_supported": True, "error": response.text}
            if response.status_code >= 400:
                return {"success": False, "error": response.text, "raw": response.text}
            content_type = response.headers.get("Content-Type", "")
            if "text/event-stream" in content_type:
                return self._parse_sse(response)
            if "application/x-ndjson" in content_type or "application/jsonl" in content_type:
                return self._parse_json_lines(response)
            # Server returned non-streaming payload despite stream request
            text = response.read().decode("utf-8", errors="ignore")
            try:
                payload = json.loads(text)
                if isinstance(payload, dict):
                    return payload
                return {"success": False, "error": text, "raw": text}
            except json.JSONDecodeError:
                return {"success": False, "error": text, "raw": text}

    def _retry_response(self, response: httpx.Response) -> dict[str, Any]:
        retry_after = response.headers.get("Retry-After")
        delay = self._config.retry_backoff_min_s
        if retry_after:
            try:
                delay = float(retry_after)
            except ValueError:
                delay = self._config.retry_backoff_min_s
        return {"_retry": True, "retry_after": delay, "error": response.text}

    def _parse_sse(self, response: httpx.Response) -> dict[str, Any]:
        buffer: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        for line in response.iter_lines():
            if isinstance(line, bytes):
                line = line.decode("utf-8", errors="ignore")
            if not line:
                continue
            data = line[len("data:") :].strip() if line.startswith("data:") else line.strip()
            if data == "[DONE]":
                break
            try:
                payload = json.loads(data)
            except json.JSONDecodeError:
                continue
            chunk_text, chunk_tools = self._extract_from_response(payload)
            if chunk_text:
                buffer.append(chunk_text)
            if chunk_tools:
                tool_calls.extend(chunk_tools)
        return {"success": True, "output": "".join(buffer), "tool_calls": tool_calls}

    def _parse_json_lines(self, response: httpx.Response) -> dict[str, Any]:
        buffer: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        for line in response.iter_lines():
            if isinstance(line, bytes):
                line = line.decode("utf-8", errors="ignore")
            line = line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            chunk_text, chunk_tools = self._extract_from_response(payload)
            if chunk_text:
                buffer.append(chunk_text)
            if chunk_tools:
                tool_calls.extend(chunk_tools)
        return {"success": True, "output": "".join(buffer), "tool_calls": tool_calls}

    def _matches_patterns(self, text: str, patterns: list[str]) -> bool:
        for pattern in patterns:
            try:
                if re.search(pattern, text):
                    return True
            except re.error:
                continue
        return False

    def _build_responses_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        messages = payload.pop("messages", [])
        payload = dict(payload)
        payload["input"] = _messages_to_responses_input(messages)
        return payload

    def _extract_from_response(self, payload: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
        tool_calls: list[dict[str, Any]] = []
        output = ""
        if "choices" in payload:
            for choice in payload.get("choices", []):
                message = choice.get("message", {})
                output += message.get("content", "") or ""
                delta = choice.get("delta", {}) if isinstance(choice, dict) else {}
                output += delta.get("content", "") or ""
                for tool_call in message.get("tool_calls", []) or []:
                    tool_calls.append(tool_call)
                for tool_call in delta.get("tool_calls", []) or []:
                    tool_calls.append(tool_call)
        elif "output" in payload:
            for item in payload.get("output", []):
                if item.get("type") == "message":
                    for content in item.get("content", []):
                        if content.get("type") in {"output_text", "text"}:
                            output += content.get("text", "")
                if item.get("type") == "tool_call":
                    tool_calls.append(item)
        elif payload.get("type", "").endswith(".delta"):
            delta = payload.get("delta", "")
            if isinstance(delta, str):
                output += delta
        return output, tool_calls


def _messages_to_responses_input(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    converted: list[dict[str, Any]] = []
    for message in messages:
        role = message.get("role", "user")
        content = message.get("content")
        if isinstance(content, list):
            parts: list[dict[str, Any]] = []
            for part in content:
                if part.get("type") == "text":
                    parts.append({"type": "input_text", "text": part.get("text", "")})
                elif part.get("type") == "image_url":
                    parts.append({"type": "input_image", "image_url": part.get("image_url", {}).get("url")})
            converted.append({"role": role, "content": parts})
        else:
            converted.append({"role": role, "content": [{"type": "input_text", "text": content}]})
    return converted
