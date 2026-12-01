"""OpenAI-compatible LLM adapter with schema validation and a fake test client."""

from __future__ import annotations

from typing import Any, TypeVar

from openai import OpenAI
from pydantic import BaseModel

from app.config import get_settings

ModelT = TypeVar("ModelT", bound=BaseModel)
_token_usage = {"input_tokens": 0, "output_tokens": 0}


def reset_token_usage() -> None:
    """Reset the approximate/exact token counters for one measured request."""
    _token_usage.update(input_tokens=0, output_tokens=0)


def get_token_usage() -> dict[str, int]:
    """Return accumulated prompt and completion token counts."""
    return dict(_token_usage)


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def _record_estimated_usage(messages: list[dict[str, str]], completion: str) -> None:
    prompt = "\n".join(item["content"] for item in messages)
    _token_usage["input_tokens"] += _estimate_tokens(prompt)
    _token_usage["output_tokens"] += _estimate_tokens(completion)


class FakeLLM:
    """Deterministic in-memory response source for tests and offline development."""

    def __init__(self, responses: list[str] | None = None) -> None:
        self.responses = list(responses or ['{"status":"ok"}'])
        self.calls: list[dict[str, Any]] = []

    def chat(self, messages: list[dict[str, str]], *, model: str | None = None) -> str:
        """Return the next configured response, reusing the final response if exhausted."""
        self.calls.append({"messages": messages, "model": model})
        if not self.responses:
            return "{}"
        return self.responses.pop(0)


class LLMStructuredOutputError(ValueError):
    """Raised when the primary and fallback models cannot produce valid output."""


_fake_client: FakeLLM | None = None


def set_fake_client(client: FakeLLM | None) -> None:
    """Set a fake client explicitly, primarily for tests."""
    global _fake_client
    _fake_client = client


def _client() -> OpenAI:
    settings = get_settings()
    return OpenAI(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key,
        timeout=settings.llm_timeout_seconds,
    )


def chat(messages: list[dict[str, str]], *, model: str | None = None) -> str:
    """Send chat messages through the configured OpenAI-compatible endpoint."""
    settings = get_settings()
    if settings.llm_provider.lower() == "fake":
        global _fake_client
        _fake_client = _fake_client or FakeLLM()
        return _fake_client.chat(messages, model=model or settings.llm_model)
    request_options: dict[str, Any] = {}
    if settings.llm_provider.lower() == "ollama":
        request_options["extra_body"] = {"options": {"num_ctx": settings.llm_num_ctx}}
    response = _client().chat.completions.create(
        model=model or settings.llm_model,
        messages=messages,
        max_tokens=settings.llm_max_tokens,
        **request_options,
    )
    content = response.choices[0].message.content
    if content is None:
        raise ValueError("LLM returned an empty response")
    return content


def structured(
    messages: list[dict[str, str]], schema: type[ModelT], *, model: str | None = None
) -> ModelT:
    """Request JSON-schema output, validate it, and retry once with validation feedback."""
    settings = get_settings()
    request_messages = list(messages)
    last_error: Exception
    for attempt in range(2):
        try:
            raw = _structured_raw(request_messages, schema, model or settings.llm_model)
            return schema.model_validate_json(raw)
        except Exception as exc:
            last_error = exc
            if attempt == 0:
                request_messages.append(
                    {
                        "role": "user",
                        "content": (
                            f"Your previous response failed validation: {exc}. "
                            "Return valid JSON only."
                        ),
                    }
                )
    fallback_model = settings.llm_fallback_model.strip()
    primary_model = model or settings.llm_model
    if fallback_model and fallback_model != primary_model:
        try:
            raw = _structured_raw(request_messages, schema, fallback_model)
            return schema.model_validate_json(raw)
        except Exception as exc:
            last_error = exc
    raise LLMStructuredOutputError(
        f"LLM could not produce valid {schema.__name__}; escalate to human. "
        f"Last error: {last_error}"
    ) from last_error


def _structured_raw(
    messages: list[dict[str, str]], schema: type[ModelT], model: str
) -> str:
    """Request one schema-constrained completion from the configured adapter."""
    settings = get_settings()
    if settings.llm_provider.lower() == "fake":
        raw = chat(messages, model=model)
        _record_estimated_usage(messages, raw)
        return raw
    request_options: dict[str, Any] = {}
    if settings.llm_provider.lower() == "ollama":
        request_options["extra_body"] = {"options": {"num_ctx": settings.llm_num_ctx}}
    response = _client().chat.completions.create(
        model=model,
        messages=messages,
        max_tokens=settings.llm_max_tokens,
        response_format={
            "type": "json_schema",
            "json_schema": {
                "name": schema.__name__.lower(),
                "strict": True,
                "schema": schema.model_json_schema(),
            },
        },
        **request_options,
    )
    content = response.choices[0].message.content
    if content is None:
        raise ValueError("LLM returned an empty response")
    usage = response.usage
    if usage is not None:
        _token_usage["input_tokens"] += usage.prompt_tokens
        _token_usage["output_tokens"] += usage.completion_tokens
    else:
        _record_estimated_usage(messages, content)
    return content
