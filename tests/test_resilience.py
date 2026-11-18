import httpx
import pytest
from solana_agent.resilience import CircuitBreaker, CircuitOpenError, ResilientHttp

class SequenceClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0
    def get(self, url, **kwargs):
        self.calls += 1
        value = self.responses.pop(0)
        if isinstance(value, Exception):
            raise value
        return value

def response(status, payload, headers=None):
    return httpx.Response(status, json=payload, headers=headers or {},
                           request=httpx.Request("GET", "https://example.test"))

def test_retries_rate_limit_then_returns_payload():
    client = SequenceClient([response(429, {}, {"Retry-After": "0"}),
                             response(200, {"ok": True})])
    delays = []
    http = ResilientHttp(client, max_attempts=2, sleeper=delays.append)
    assert http.get_json("https://example.test") == {"ok": True}
    assert client.calls == 2 and delays == [0.0]

def test_retries_server_error_with_bounded_backoff():
    client = SequenceClient([response(503, {}), response(200, [1])])
    delays = []
    http = ResilientHttp(client, max_attempts=2, sleeper=delays.append,
                         random_value=lambda: 0.5)
    assert http.get_json("https://example.test") == [1]
    assert len(delays) == 1 and 0 < delays[0] <= 0.25

def test_does_not_retry_client_error():
    client = SequenceClient([response(400, {})])
    http = ResilientHttp(client, max_attempts=5, sleeper=lambda _: None)
    with pytest.raises(httpx.HTTPStatusError):
        http.get_json("https://example.test")
    assert client.calls == 1

def test_transport_timeout_retries_then_fails_closed():
    client = SequenceClient([httpx.TimeoutException("timeout"),
                             httpx.TimeoutException("timeout")])
    http = ResilientHttp(client, max_attempts=2, sleeper=lambda _: None)
    with pytest.raises(httpx.TimeoutException):
        http.get_json("https://example.test")
    assert client.calls == 2

def test_circuit_breaker_opens_and_requires_reset_window():
    now = [10.0]
    breaker = CircuitBreaker(failure_threshold=2, reset_seconds=5, clock=lambda: now[0])
    breaker.failure()
    breaker.failure()
    with pytest.raises(CircuitOpenError):
        breaker.before_request()
    now[0] += 6
    breaker.before_request()
    breaker.success()
    breaker.before_request()


def test_retry_after_is_capped_by_retry_budget():
    client = SequenceClient([
        response(429, {}, {"Retry-After": "3600"}),
        response(200, {"ok": True}),
    ])
    delays = []
    http = ResilientHttp(
        client, max_attempts=2, max_backoff_seconds=3, sleeper=delays.append
    )
    assert http.get_json("https://example.test") == {"ok": True}
    assert delays == [3]


def test_malformed_json_retries_before_failing():
    invalid = httpx.Response(
        200,
        text="{not valid json",
        request=httpx.Request("GET", "https://example.test"),
    )
    client = SequenceClient([invalid, response(200, {"recovered": True})])
    delays = []
    http = ResilientHttp(client, max_attempts=2, sleeper=delays.append)
    assert http.get_json("https://example.test") == {"recovered": True}
    assert client.calls == 2
    assert len(delays) == 1


def test_half_open_circuit_allows_only_one_probe():
    now = [10.0]
    breaker = CircuitBreaker(failure_threshold=1, reset_seconds=5, clock=lambda: now[0])
    breaker.failure()
    now[0] += 6
    breaker.before_request()
    with pytest.raises(CircuitOpenError):
        breaker.before_request()
    breaker.failure()
    with pytest.raises(CircuitOpenError):
        breaker.before_request()


def test_http_health_metrics_count_retries_and_expose_circuit_state():
    client = SequenceClient([response(503, {}), response(200, {"ok": True})])
    http = ResilientHttp(client, max_attempts=2, sleeper=lambda _: None)
    assert http.get_json("https://example.test") == {"ok": True}
    stats = http.stats_snapshot()
    assert stats["requests"] == 1
    assert stats["attempts"] == 2
    assert stats["retries"] == 1
    assert stats["successes"] == 1
    assert stats["failures"] == 0
    assert stats["circuit_state"] == "closed"
    assert stats["average_latency_ms"] >= 0


def test_http_health_metrics_record_final_failures_and_open_circuit():
    client = SequenceClient([response(503, {})])
    http = ResilientHttp(client, max_attempts=1,
                         circuit=CircuitBreaker(failure_threshold=1),
                         sleeper=lambda _: None)
    with pytest.raises(httpx.HTTPStatusError):
        http.get_json("https://example.test")
    stats = http.stats_snapshot()
    assert stats["requests"] == 1
    assert stats["attempts"] == 1
    assert stats["failures"] == 1
    assert stats["last_error"] == "HTTPStatusError"
    assert stats["circuit_state"] == "open"
    with pytest.raises(CircuitOpenError):
        http.get_json("https://example.test")
    assert http.stats_snapshot()["circuit_rejections"] == 1
