from datetime import datetime, timezone

from app.logs.loki_client import LokiLogRecord
from app.logs.normalization import (
    normalize_loki_record,
    normalize_loki_records,
    parse_log_body,
)


def make_loki_record(
    line: str,
    labels: dict[str, str] | None = None,
) -> LokiLogRecord:
    labels = labels or {}
    timestamp = datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)
    return LokiLogRecord(
        labels=labels,
        timestamp_ns="1786010400000000000",
        timestamp=timestamp,
        line=line,
        raw_value=["1786010400000000000", line],
        raw_stream={"stream": labels, "values": [["1786010400000000000", line]]},
    )


def test_normalize_json_log_extracts_common_fields_and_attributes():
    record = make_loki_record(
        """
        {
          "timestamp": "2026-08-06T10:00:00Z",
          "level": "error",
          "service": "checkout-api",
          "environment": "prod",
          "message": "payment provider timed out",
          "logger": "payments",
          "error_category": "payment_timeout",
          "error_type": "TimeoutError",
          "error_message": "payment provider timed out after 30s",
          "endpoint": "/orders",
          "dependency": "payment-provider",
          "trace_id": "trace-123",
          "span_id": "span-456",
          "request_id": "req-789",
          "user_id": "user-1"
        }
        """,
        labels={"service": "label-service", "environment": "label-env"},
    )

    normalized = normalize_loki_record(record)

    assert normalized.service == "checkout-api"
    assert normalized.environment == "prod"
    assert normalized.severity_text == "ERROR"
    assert normalized.message == "payment provider timed out"
    assert normalized.event_name == "payments"
    assert normalized.error_category == "payment_timeout"
    assert normalized.error_type == "TimeoutError"
    assert normalized.error_message == "payment provider timed out after 30s"
    assert normalized.endpoint == "/orders"
    assert normalized.dependency == "payment-provider"
    assert normalized.trace_id == "trace-123"
    assert normalized.span_id == "span-456"
    assert normalized.request_id == "req-789"
    assert normalized.attributes["user_id"] == "user-1"
    assert normalized.attributes["body_parse_format"] == "json"
    assert normalized.raw["labels"] == {
        "service": "label-service",
        "environment": "label-env",
    }


def test_normalize_uses_labels_when_body_lacks_structured_fields():
    record = make_loki_record(
        "failed to connect to database",
        labels={
            "app": "inventory-api",
            "namespace": "staging",
            "level": "ERROR",
            "trace_id": "trace-from-label",
        },
    )

    normalized = normalize_loki_record(record)

    assert normalized.service == "inventory-api"
    assert normalized.environment == "staging"
    assert normalized.severity_text == "ERROR"
    assert normalized.trace_id == "trace-from-label"
    assert normalized.message == "failed to connect to database"
    assert normalized.attributes["body_parse_format"] == "plain_text"


def test_normalize_prefers_body_fields_over_labels():
    record = make_loki_record(
        '{"service":"body-service","env":"prod","level":"warn","msg":"slow query"}',
        labels={
            "service": "label-service",
            "environment": "label-env",
            "level": "ERROR",
        },
    )

    normalized = normalize_loki_record(record)

    assert normalized.service == "body-service"
    assert normalized.environment == "prod"
    assert normalized.severity_text == "WARN"
    assert normalized.message == "slow query"


def test_normalize_logfmt_log_extracts_fields():
    record = make_loki_record(
        'level=ERROR service=orders env=prod msg="worker failed" '
        'trace_id=abc span_id=def component=worker route=/jobs dependency=redis',
        labels={"job": "fallback-service"},
    )

    normalized = normalize_loki_record(record)

    assert normalized.service == "orders"
    assert normalized.environment == "prod"
    assert normalized.severity_text == "ERROR"
    assert normalized.message == "worker failed"
    assert normalized.trace_id == "abc"
    assert normalized.span_id == "def"
    assert normalized.component == "worker"
    assert normalized.endpoint == "/jobs"
    assert normalized.dependency == "redis"
    assert normalized.attributes["body_parse_format"] == "logfmt"


def test_normalize_plain_text_and_malformed_json_preserve_raw_body():
    plain = normalize_loki_record(make_loki_record("panic: worker crashed"))
    malformed = normalize_loki_record(make_loki_record('{"level":"ERROR", bad json'))

    assert plain.message == "panic: worker crashed"
    assert plain.body == "panic: worker crashed"
    assert plain.attributes["body_parse_format"] == "plain_text"
    assert malformed.message == '{"level":"ERROR", bad json'
    assert malformed.body == '{"level":"ERROR", bad json'
    assert malformed.attributes["body_parse_format"] == "plain_text"


def test_normalize_handles_nested_or_non_string_values():
    record = make_loki_record(
        """
        {
          "severity_number": 17,
          "service.name": "billing",
          "exception": {"type": "RuntimeError"},
          "message": {"text": "structured message"},
          "details": {"retryable": true}
        }
        """
    )

    normalized = normalize_loki_record(record)

    assert normalized.service == "billing"
    assert normalized.severity_number == 17
    assert normalized.error_type == '{"type":"RuntimeError"}'
    assert normalized.message == '{"text":"structured message"}'
    assert normalized.attributes["details"] == {"retryable": True}


def test_parse_log_body_reports_empty_json_logfmt_and_plain_text():
    assert parse_log_body("   ") == ({}, "empty")
    assert parse_log_body('{"level":"INFO"}') == ({"level": "INFO"}, "json")
    assert parse_log_body('level=INFO msg="hello"') == (
        {"level": "INFO", "msg": "hello"},
        "logfmt",
    )
    assert parse_log_body("hello world") == ({}, "plain_text")


def test_normalize_multiple_records_preserves_order():
    records = [
        make_loki_record('{"message":"first"}'),
        make_loki_record('{"message":"second"}'),
    ]

    normalized = normalize_loki_records(records)

    assert [record.message for record in normalized] == ["first", "second"]
