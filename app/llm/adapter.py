"""OpenAI-compatible LLM adapter with schema validation and a fake test client."""

from __future__ import annotations

import json
from typing import Any, TypeVar

from openai import OpenAI
from pydantic import BaseModel, ValidationError

from app.config import get_settings

ModelT = TypeVar("ModelT", bound=BaseModel)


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
    last_error: ValidationError | json.JSONDecodeError | ValueError
    for attempt in range(2):
        if settings.llm_provider.lower() == "fake":
            raw = chat(request_messages, model=model)
        else:
            request_options: dict[str, Any] = {}
            if settings.llm_provider.lower() == "ollama":
                request_options["extra_body"] = {"options": {"num_ctx": settings.llm_num_ctx}}
            response = _client().chat.completions.create(
                model=model or settings.llm_model,
                messages=request_messages,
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
            raw = response.choices[0].message.content or ""
        try:
            return schema.model_validate_json(raw)
        except (ValidationError, json.JSONDecodeError, ValueError) as exc:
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
    raise ValueError(f"LLM response did not match {schema.__name__} after retry: {last_error}")
