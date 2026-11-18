from __future__ import annotations

import random
import threading
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Callable

import httpx


class CircuitOpenError(RuntimeError):
    """Raised while a remote dependency circuit is open."""


class CircuitBreaker:
    def __init__(self, failure_threshold: int = 4, reset_seconds: float = 30.0,
                 clock: Callable[[], float] = time.monotonic) -> None:
        if failure_threshold < 1 or reset_seconds <= 0:
            raise ValueError("invalid circuit breaker configuration")
        self.failure_threshold = failure_threshold
        self.reset_seconds = reset_seconds
        self.clock = clock
        self.failures = 0
        self.opened_at: float | None = None
        self._half_open_probe = False
        self._lock = threading.Lock()

    def before_request(self) -> None:
        with self._lock:
            if self.opened_at is None:
                return
            if self.clock() - self.opened_at < self.reset_seconds:
                raise CircuitOpenError("market-data circuit is open")
            if self._half_open_probe:
                raise CircuitOpenError("market-data circuit half-open probe is in progress")
            self._half_open_probe = True

    def status(self) -> str:
        with self._lock:
            if self.opened_at is None:
                return "closed"
            if self._half_open_probe or self.clock() - self.opened_at >= self.reset_seconds:
                return "half-open"
            return "open"

    def success(self) -> None:
        with self._lock:
            self.failures = 0
            self.opened_at = None
            self._half_open_probe = False

    def failure(self) -> None:
        with self._lock:
            if self._half_open_probe:
                self.failures = self.failure_threshold
                self.opened_at = self.clock()
                self._half_open_probe = False
                return
            self.failures += 1
            if self.failures >= self.failure_threshold:
                self.opened_at = self.clock()


class ResilientHttp:
    """Bounded synchronous GET client with retries, circuit breaking, and telemetry."""

    def __init__(
        self,
        client: Any,
        *,
        max_attempts: int = 3,
        base_backoff_seconds: float = 0.25,
        max_backoff_seconds: float = 3.0,
        sleeper: Callable[[float], None] = time.sleep,
        random_value: Callable[[], float] = random.random,
        clock: Callable[[], float] = time.monotonic,
        circuit: CircuitBreaker | None = None,
    ) -> None:
        if max_attempts < 1 or base_backoff_seconds < 0 or max_backoff_seconds < base_backoff_seconds:
            raise ValueError("invalid retry configuration")
        self.client = client
        self.max_attempts = max_attempts
        self.base_backoff_seconds = base_backoff_seconds
        self.max_backoff_seconds = max_backoff_seconds
        self.sleeper = sleeper
        self.random_value = random_value
        self.circuit = circuit or CircuitBreaker(clock=clock)
        self._metrics_lock = threading.Lock()
        self._metrics: dict[str, Any] = {
            "requests": 0, "attempts": 0, "retries": 0, "successes": 0,
            "failures": 0, "circuit_rejections": 0, "latency_ms_total": 0.0,
            "last_success_at": None, "last_error": None,
        }

    def _increment(self, key: str, amount: int = 1) -> None:
        with self._metrics_lock:
            self._metrics[key] += amount

    def _record_error(self, error: Exception) -> None:
        with self._metrics_lock:
            self._metrics["failures"] += 1
            self._metrics["last_error"] = type(error).__name__

    def stats_snapshot(self) -> dict[str, Any]:
        with self._metrics_lock:
            values = dict(self._metrics)
        values["average_latency_ms"] = (
            round(values["latency_ms_total"] / values["requests"], 2)
            if values["requests"] else 0.0
        )
        attempts = values["attempts"]
        values.pop("latency_ms_total", None)
        values["attempts_per_request"] = (
            round(attempts / values["requests"], 2) if values["requests"] else 0.0
        )
        values["circuit_state"] = self.circuit.status()
        return values

    @staticmethod
    def _retry_after(response: Any) -> float | None:
        value = response.headers.get("Retry-After")
        if not value:
            return None
        try:
            return max(0.0, float(value))
        except (TypeError, ValueError):
            try:
                parsed = parsedate_to_datetime(value)
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                return max(0.0, (parsed - datetime.now(timezone.utc)).total_seconds())
            except (TypeError, ValueError, OverflowError):
                return None

    def get_json(self, url: str, *, params: dict[str, str] | None = None,
                 headers: dict[str, str] | None = None) -> Any:
        self._increment("requests")
        started = time.perf_counter()
        try:
            self.circuit.before_request()
        except CircuitOpenError as exc:
            self._increment("circuit_rejections")
            self._record_error(exc)
            with self._metrics_lock:
                self._metrics["latency_ms_total"] += (time.perf_counter() - started) * 1000
            raise

        last_error: Exception | None = None
        try:
            for attempt in range(self.max_attempts):
                try:
                    kwargs: dict[str, Any] = {}
                    if params is not None:
                        kwargs["params"] = params
                    if headers is not None:
                        kwargs["headers"] = headers
                    self._increment("attempts")
                    response = self.client.get(url, **kwargs)
                    status = int(response.status_code)
                    if status == 429 or status >= 500:
                        error = httpx.HTTPStatusError(
                            f"retryable HTTP status {status}",
                            request=response.request,
                            response=response,
                        )
                        if attempt + 1 >= self.max_attempts:
                            raise error
                        self._increment("retries")
                        retry_after = self._retry_after(response)
                        ceiling = min(self.max_backoff_seconds,
                                      self.base_backoff_seconds * (2 ** attempt))
                        delay = (
                            min(retry_after, self.max_backoff_seconds)
                            if retry_after is not None
                            else ceiling * (0.5 + self.random_value() * 0.5)
                        )
                        self.sleeper(delay)
                        last_error = error
                        continue
                    response.raise_for_status()
                    try:
                        payload = response.json()
                    except ValueError as exc:
                        last_error = exc
                        if attempt + 1 >= self.max_attempts:
                            self.circuit.failure()
                            raise
                        self._increment("retries")
                        ceiling = min(self.max_backoff_seconds,
                                      self.base_backoff_seconds * (2 ** attempt))
                        self.sleeper(ceiling * (0.5 + self.random_value() * 0.5))
                        continue
                    self.circuit.success()
                    with self._metrics_lock:
                        self._metrics["successes"] += 1
                        self._metrics["last_success_at"] = datetime.now(timezone.utc).isoformat()
                        self._metrics["last_error"] = None
                    return payload
                except (httpx.TimeoutException, httpx.TransportError, httpx.HTTPStatusError) as exc:
                    last_error = exc
                    retryable = not isinstance(exc, httpx.HTTPStatusError) or (
                        exc.response.status_code == 429 or exc.response.status_code >= 500
                    )
                    if not retryable or attempt + 1 >= self.max_attempts:
                        self.circuit.failure()
                        raise
                    self._increment("retries")
                    ceiling = min(self.max_backoff_seconds,
                                  self.base_backoff_seconds * (2 ** attempt))
                    self.sleeper(ceiling * (0.5 + self.random_value() * 0.5))
            self.circuit.failure()
            raise RuntimeError("market-data request exhausted retries") from last_error
        except Exception as exc:
            self._record_error(exc)
            raise
        finally:
            with self._metrics_lock:
                self._metrics["latency_ms_total"] += (time.perf_counter() - started) * 1000
