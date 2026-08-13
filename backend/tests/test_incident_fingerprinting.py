from datetime import datetime, timezone

from app.logs.fingerprinting import (
    fingerprint_log_record,
    fingerprint_payload,
    normalize_message_template,
)
from app.logs.normalization import NormalizedLogRecord


def make_normalized_record(
    *,
    labels: dict[str, str] | None = None,
    body: str = "raw body",
    message: str | None = "raw body",
    service: str | None = None,
    environment: str | None = None,
    severity_text: str | None = "ERROR",
    event_name: str | None = None,
    error_category: str | None = None,
    error_type: str | None = None,
    error_message: str | None = None,
    component: str | None = None,
    endpoint: str | None = None,
    dependency: str | None = None,
    trace_id: str | None = None,
    span_id: str | None = None,
    request_id: str | None = None,
) -> NormalizedLogRecord:
    return NormalizedLogRecord(
        timestamp=datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc),
        labels=labels or {},
        body=body,
        message=message,
        service=service,
        environment=environment,
        severity_text=severity_text,
        severity_number=None,
        event_name=event_name,
        error_category=error_category,
        error_type=error_type,
        error_message=error_message,
        component=component,
        endpoint=endpoint,
        dependency=dependency,
        trace_id=trace_id,
        span_id=span_id,
        request_id=request_id,
        attributes={},
        raw={"labels": labels or {}, "value": [], "stream": {}},
    )


def test_fingerprint_is_stable_across_volatile_message_values():
    first = make_normalized_record(
        service="orders",
        environment="prod",
        error_type="TimeoutError",
        endpoint="/orders",
        error_message=(
            "request_id=req-123 trace_id=abc123 user_id=99 order_id=123456 "
            "payment timeout at 2026-08-06T10:00:00Z from 10.1.2.3 "
            "url=https://api.example.com/payments?token=secret"
        ),
    )
    second = make_normalized_record(
        service="orders",
        environment="prod",
        error_type="TimeoutError",
        endpoint="/orders",
        error_message=(
            "request_id=req-999 trace_id=def456 user_id=88 order_id=654321 "
            "payment timeout at 2026-08-06T10:01:30Z from 10.9.8.7 "
            "url=https://api.example.com/payments?token=other"
        ),
    )

    assert fingerprint_log_record(first) == fingerprint_log_record(second)


def test_fingerprint_ignores_trace_request_and_span_fields():
    first = make_normalized_record(
        service="checkout",
        environment="prod",
        message="database connection failed",
        trace_id="trace-a",
        span_id="span-a",
        request_id="request-a",
    )
    second = make_normalized_record(
        service="checkout",
        environment="prod",
        message="database connection failed",
        trace_id="trace-b",
        span_id="span-b",
        request_id="request-b",
    )

    assert fingerprint_log_record(first) == fingerprint_log_record(second)


def test_fingerprint_uses_sorted_non_volatile_label_fallback():
    first = make_normalized_record(
        labels={
            "pod": "api-7f6d77b9f9-abcd1",
            "trace_id": "trace-a",
            "region": "eu-west-1",
            "team": "payments",
        },
        service=None,
        environment=None,
        message="worker panic: nil pointer",
    )
    second = make_normalized_record(
        labels={
            "team": "payments",
            "region": "eu-west-1",
            "trace_id": "trace-b",
            "pod": "api-7f6d77b9f9-efgh2",
        },
        service=None,
        environment=None,
        message="worker panic: nil pointer",
    )

    assert fingerprint_log_record(first) == fingerprint_log_record(second)
    payload = fingerprint_payload(first)
    assert payload["source"] == {"region": "eu-west-1", "team": "payments"}


def test_fingerprint_uses_stable_labels_when_structured_fields_are_missing():
    record = make_normalized_record(
        labels={
            "app": "inventory",
            "namespace": "prod",
            "container": "api",
            "pod": "inventory-1234567890-abcd",
        },
        service=None,
        environment=None,
        message="failed to reserve stock id=123456",
    )

    payload = fingerprint_payload(record)

    assert payload["source"]["app"] == "inventory"
    assert payload["source"]["namespace"] == "prod"
    assert payload["source"]["container"] == "api"
    assert "pod" not in payload["source"]


def test_fingerprint_changes_for_distinct_service_or_message_shape():
    base = make_normalized_record(
        service="orders",
        environment="prod",
        error_type="TimeoutError",
        message="payment timeout after 5000ms",
    )
    different_service = make_normalized_record(
        service="inventory",
        environment="prod",
        error_type="TimeoutError",
        message="payment timeout after 5000ms",
    )
    different_message = make_normalized_record(
        service="orders",
        environment="prod",
        error_type="TimeoutError",
        message="database unavailable",
    )

    assert fingerprint_log_record(base) != fingerprint_log_record(different_service)
    assert fingerprint_log_record(base) != fingerprint_log_record(different_message)


def test_fingerprint_prefers_error_message_over_generic_message():
    record = make_normalized_record(
        service="orders",
        environment="prod",
        message="request completed with status 500",
        error_message="database unavailable",
    )

    payload = fingerprint_payload(record)

    assert payload["message_template"] == "database unavailable"


def test_normalize_message_template_removes_common_volatile_values():
    template = normalize_message_template(
        "User 123456 hit 2026-08-06T10:00:00Z id="
        "550e8400-e29b-41d4-a716-446655440000 hex=abcdef1234567890 "
        "ip=192.168.1.10 url=https://example.com/a/b?token=secret"
    )

    assert template == (
        "user <number> hit <timestamp> id=<id> hex=<hex> "
        "ip=<ip> url=https://example.com/a/b"
    )


def test_fingerprint_payload_is_deterministic_and_structured():
    record = make_normalized_record(
        service="billing",
        environment="prod",
        severity_text="CRITICAL",
        error_category="configuration_error",
        component="settings",
        message="missing env var SECRET_KEY",
    )

    assert fingerprint_payload(record) == {
        "source": {
            "environment": "prod",
            "service": "billing",
        },
        "event": "configuration_error",
        "component": "settings",
        "severity": "critical",
        "message_template": "missing env var secret_key",
    }
