"""Resilience retry, breaker, and idempotency behavior."""

import httpx
import pytest

from app.tools.resilience import (
    CircuitBreaker,
    CircuitOpenError,
    ResilientHTTPClient,
    action_idempotency_key,
)


class FakeHTTP:
    def __init__(self, outcomes) -> None:
        self.outcomes = list(outcomes)
        self.calls: list[tuple[str, str, dict[str, object]]] = []

    def request(self, method: str, url: str, **kwargs):
        self.calls.append((method, url, kwargs))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def test_retries_timeout_with_exponential_jitter_and_keeps_idempotency_key() -> None:
    http = FakeHTTP(
        [
            httpx.ReadTimeout("slow", request=httpx.Request("POST", "/refunds")),
            httpx.Response(
                201,
                json={"refund_id": "R-1"},
                request=httpx.Request("POST", "/refunds"),
            ),
        ]
    )
    delays: list[float] = []
    resilient = ResilientHTTPClient(
        http, sleep=delays.append, random_value=lambda: 0.5, max_attempts=3
    )

    response = resilient.request(
        "POST",
        "/refunds",
        headers={"Idempotency-Key": "case-1-refund"},
        json={"amount": 20},
    )

    assert response.status_code == 201
    assert len(http.calls) == 2
    assert http.calls[0][2]["headers"] == http.calls[1][2]["headers"]
    assert delays == pytest.approx([0.15])
    assert resilient.breaker.state == "closed"


def test_open_circuit_rejects_calls_until_a_successful_trial() -> None:
    now = [0.0]
    breaker = CircuitBreaker(failure_threshold=1, reset_timeout_seconds=5, clock=lambda: now[0])
    http = FakeHTTP(
        [
            httpx.Response(503, request=httpx.Request("GET", "/health")),
            httpx.Response(200, request=httpx.Request("GET", "/health")),
        ]
    )
    resilient = ResilientHTTPClient(
        http, breaker=breaker, max_attempts=1, base_delay_seconds=0, sleep=lambda _: None
    )

    with pytest.raises(httpx.HTTPStatusError):
        resilient.request("GET", "/health")
    with pytest.raises(CircuitOpenError):
        resilient.request("GET", "/health")
    now[0] = 5.0
    assert resilient.request("GET", "/health").status_code == 200
    assert breaker.state == "closed"


def test_post_without_idempotency_key_is_rejected_before_network_call() -> None:
    http = FakeHTTP([])
    resilient = ResilientHTTPClient(http)

    with pytest.raises(ValueError, match="Idempotency-Key"):
        resilient.request("POST", "/refunds", json={"amount": 10})
    assert http.calls == []


def test_action_idempotency_key_is_stable_and_action_scoped() -> None:
    first = action_idempotency_key("case-1", "refund")

    assert first == action_idempotency_key("case-1", "refund")
    assert first != action_idempotency_key("case-1", "email")
    assert first != action_idempotency_key("case-2", "refund")
    with pytest.raises(ValueError):
        action_idempotency_key(" ", "refund")
