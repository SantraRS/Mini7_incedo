"""Timeout, retry, circuit-breaker, and action-idempotency helpers."""

from __future__ import annotations

import hashlib
import random
import threading
import time
from collections.abc import Callable
from typing import Any

import httpx


class CircuitOpenError(RuntimeError):
    """Raised when a dependency's circuit breaker is open."""


class CircuitBreaker:
    """Thread-safe breaker with one trial request after the reset interval."""

    def __init__(
        self,
        *,
        failure_threshold: int = 3,
        reset_timeout_seconds: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if failure_threshold < 1 or reset_timeout_seconds <= 0:
            raise ValueError("Circuit breaker threshold and timeout must be positive")
        self.failure_threshold = failure_threshold
        self.reset_timeout_seconds = reset_timeout_seconds
        self._clock = clock
        self._failures = 0
        self._opened_at: float | None = None
        self._half_open_probe = False
        self._lock = threading.Lock()

    @property
    def state(self) -> str:
        with self._lock:
            if self._opened_at is None:
                return "closed"
            if self._clock() - self._opened_at >= self.reset_timeout_seconds:
                return "half_open"
            return "open"

    def before_call(self) -> None:
        with self._lock:
            if self._opened_at is None:
                return
            if self._clock() - self._opened_at < self.reset_timeout_seconds:
                raise CircuitOpenError("Upstream circuit is open")
            if self._half_open_probe:
                raise CircuitOpenError("Upstream circuit trial is already in progress")
            self._half_open_probe = True

    def record_success(self) -> None:
        with self._lock:
            self._failures = 0
            self._opened_at = None
            self._half_open_probe = False

    def record_failure(self) -> None:
        with self._lock:
            self._failures += 1
            self._half_open_probe = False
            if self._failures >= self.failure_threshold:
                self._opened_at = self._clock()


class ResilientHTTPClient:
    """HTTP client wrapper with bounded retries and service-level circuit state."""

    def __init__(
        self,
        client: Any,
        *,
        breaker: CircuitBreaker | None = None,
        max_attempts: int = 3,
        base_delay_seconds: float = 0.1,
        max_delay_seconds: float = 2.0,
        sleep: Callable[[float], None] = time.sleep,
        random_value: Callable[[], float] = random.random,
    ) -> None:
        if max_attempts < 1 or base_delay_seconds < 0 or max_delay_seconds < 0:
            raise ValueError("Retry attempts and delays must be non-negative")
        self.client = client
        self.breaker = breaker or CircuitBreaker()
        self.max_attempts = max_attempts
        self.base_delay_seconds = base_delay_seconds
        self.max_delay_seconds = max_delay_seconds
        self.sleep = sleep
        self.random_value = random_value

    def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        """Send an HTTP request with safe retries for timeouts and transient errors."""
        method = method.upper()
        headers = kwargs.get("headers") or {}
        if method == "POST" and not headers.get("Idempotency-Key"):
            raise ValueError("POST retries require an Idempotency-Key header")
        self.breaker.before_call()
        for attempt in range(self.max_attempts):
            try:
                response = self.client.request(method, url, **kwargs)
                if response.status_code == 429 or response.status_code >= 500:
                    if attempt + 1 < self.max_attempts:
                        self._wait(attempt)
                        continue
                    response.raise_for_status()
                response.raise_for_status()
            except (httpx.TimeoutException, httpx.NetworkError):
                if attempt + 1 >= self.max_attempts:
                    self.breaker.record_failure()
                    raise
                self._wait(attempt)
                continue
            except httpx.HTTPStatusError:
                response_status = response.status_code
                if response_status < 500 and response_status != 429:
                    self.breaker.record_success()
                    raise
                self.breaker.record_failure()
                raise
            self.breaker.record_success()
            return response
        raise RuntimeError("Request exhausted retries without a response")

    def _wait(self, attempt: int) -> None:
        exponential = self.base_delay_seconds * (2**attempt)
        jitter = self.base_delay_seconds * max(0.0, min(1.0, self.random_value()))
        self.sleep(min(self.max_delay_seconds, exponential + jitter))


def action_idempotency_key(case_id: str, action: str) -> str:
    """Create a stable API key for one action within a persisted dispute case."""
    if not case_id.strip() or not action.strip():
        raise ValueError("Case ID and action are required to make an idempotency key")
    digest = hashlib.sha256(f"{case_id.strip()}:{action.strip()}".encode()).hexdigest()
    return f"dispute-{digest[:40]}"
