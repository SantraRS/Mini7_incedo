"""Tests for structured output and the fake LLM client."""

from pydantic import BaseModel

from app.llm.adapter import (
    FakeLLM,
    LLMStructuredOutputError,
    set_fake_client,
    structured,
)


class ExampleOutput(BaseModel):
    answer: int


def test_structured_retries_with_validation_error(monkeypatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    from app.config import get_settings

    get_settings.cache_clear()
    client = FakeLLM(['{"answer":"bad"}', '{"answer":42}'])
    set_fake_client(client)
    try:
        result = structured([{"role": "user", "content": "Answer"}], ExampleOutput)
        assert result.answer == 42
        assert len(client.calls) == 2
        assert "failed validation" in client.calls[1]["messages"][-1]["content"]
    finally:
        set_fake_client(None)
        get_settings.cache_clear()


def test_fake_llm_returns_valid_structured_output(monkeypatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    from app.config import get_settings

    get_settings.cache_clear()
    set_fake_client(FakeLLM(['{"answer":7}']))
    try:
        assert structured([], ExampleOutput).answer == 7
    finally:
        set_fake_client(None)
        get_settings.cache_clear()


def test_structured_uses_fallback_after_primary_retry(monkeypatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    monkeypatch.setenv("LLM_FALLBACK_MODEL", "backup-model")
    from app.config import get_settings

    get_settings.cache_clear()
    client = FakeLLM(['{"answer":"bad"}', '{"answer":null}', '{"answer":42}'])
    set_fake_client(client)
    try:
        assert structured([], ExampleOutput).answer == 42
        assert [call["model"] for call in client.calls] == [
            get_settings().llm_model,
            get_settings().llm_model,
            "backup-model",
        ]
        assert len(client.calls) == 3
    finally:
        set_fake_client(None)
        get_settings.cache_clear()


def test_structured_raises_escalation_error_after_fallback_fails(monkeypatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    monkeypatch.setenv("LLM_FALLBACK_MODEL", "backup-model")
    from app.config import get_settings

    get_settings.cache_clear()
    client = FakeLLM(['not json', 'still not json', '{"answer":null}'])
    set_fake_client(client)
    try:
        try:
            structured([], ExampleOutput)
        except LLMStructuredOutputError as exc:
            assert "escalate to human" in str(exc)
            assert len(client.calls) == 3
        else:
            raise AssertionError("Expected structured-output escalation")
    finally:
        set_fake_client(None)
        get_settings.cache_clear()
