from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import json
import shlex
from typing import Any

from app.logs.loki_client import LokiLogRecord


FieldAliases = tuple[str, ...]

SERVICE_ALIASES: FieldAliases = (
    "service",
    "service.name",
    "service_name",
    "app",
    "application",
    "app_name",
    "job",
)
ENVIRONMENT_ALIASES: FieldAliases = (
    "environment",
    "env",
    "deployment.environment",
    "deployment_environment",
    "namespace",
)
SEVERITY_TEXT_ALIASES: FieldAliases = (
    "severity_text",
    "severity",
    "level",
    "lvl",
    "levelname",
    "log.level",
    "status",
    "priority",
)
SEVERITY_NUMBER_ALIASES: FieldAliases = (
    "severity_number",
    "severityNumber",
    "severity_num",
    "levelno",
    "level_number",
)
MESSAGE_ALIASES: FieldAliases = (
    "message",
    "msg",
    "body",
    "log",
    "event",
    "error_message",
    "error.message",
    "exception.message",
)
EVENT_NAME_ALIASES: FieldAliases = (
    "event_name",
    "event.name",
    "logger",
    "logger_name",
    "loggerName",
    "name",
)
ERROR_CATEGORY_ALIASES: FieldAliases = (
    "error_category",
    "error.category",
    "category",
    "error_kind",
    "kind",
)
ERROR_TYPE_ALIASES: FieldAliases = (
    "error_type",
    "error.type",
    "exception.type",
    "exception",
    "type",
)
ERROR_MESSAGE_ALIASES: FieldAliases = (
    "error_message",
    "error.message",
    "exception.message",
    "exception_message",
    "err",
    "error",
)
COMPONENT_ALIASES: FieldAliases = (
    "component",
    "module",
    "subsystem",
    "source",
    "source.file",
)
ENDPOINT_ALIASES: FieldAliases = (
    "endpoint",
    "route",
    "path",
    "url.path",
    "http.route",
    "http.target",
)
DEPENDENCY_ALIASES: FieldAliases = (
    "dependency",
    "dependency_name",
    "peer.service",
    "db.system",
    "external_service",
)
TRACE_ID_ALIASES: FieldAliases = (
    "trace_id",
    "traceId",
    "trace.id",
    "traceid",
)
SPAN_ID_ALIASES: FieldAliases = (
    "span_id",
    "spanId",
    "span.id",
    "spanid",
)
REQUEST_ID_ALIASES: FieldAliases = (
    "request_id",
    "requestId",
    "x-request-id",
    "correlation_id",
    "correlationId",
)

ALL_ALIAS_GROUPS: tuple[FieldAliases, ...] = (
    SERVICE_ALIASES,
    ENVIRONMENT_ALIASES,
    SEVERITY_TEXT_ALIASES,
    SEVERITY_NUMBER_ALIASES,
    MESSAGE_ALIASES,
    EVENT_NAME_ALIASES,
    ERROR_CATEGORY_ALIASES,
    ERROR_TYPE_ALIASES,
    ERROR_MESSAGE_ALIASES,
    COMPONENT_ALIASES,
    ENDPOINT_ALIASES,
    DEPENDENCY_ALIASES,
    TRACE_ID_ALIASES,
    SPAN_ID_ALIASES,
    REQUEST_ID_ALIASES,
)


@dataclass(frozen=True)
class NormalizedLogRecord:
    timestamp: datetime
    labels: dict[str, str]
    body: str
    message: str | None
    service: str | None
    environment: str | None
    severity_text: str | None
    severity_number: int | None
    event_name: str | None
    error_category: str | None
    error_type: str | None
    error_message: str | None
    component: str | None
    endpoint: str | None
    dependency: str | None
    trace_id: str | None
    span_id: str | None
    request_id: str | None
    attributes: dict[str, Any]
    raw: dict[str, Any]


def normalize_loki_records(records: list[LokiLogRecord]) -> list[NormalizedLogRecord]:
    return [normalize_loki_record(record) for record in records]


def normalize_loki_record(record: LokiLogRecord) -> NormalizedLogRecord:
    parsed_body, parse_format = parse_log_body(record.line)
    labels = dict(record.labels)

    service = _extract_field(parsed_body, labels, SERVICE_ALIASES)
    environment = _extract_field(parsed_body, labels, ENVIRONMENT_ALIASES)
    severity_text = _normalize_severity_text(
        _extract_field(parsed_body, labels, SEVERITY_TEXT_ALIASES)
    )
    severity_number = _normalize_int(
        _extract_field(parsed_body, labels, SEVERITY_NUMBER_ALIASES)
    )
    error_message = _extract_field(parsed_body, labels, ERROR_MESSAGE_ALIASES)
    message = _extract_field(parsed_body, labels, MESSAGE_ALIASES) or error_message
    if message is None:
        message = record.line

    attributes = _unknown_body_attributes(parsed_body)
    attributes["body_parse_format"] = parse_format

    return NormalizedLogRecord(
        timestamp=record.timestamp,
        labels=labels,
        body=record.line,
        message=message,
        service=service,
        environment=environment,
        severity_text=severity_text,
        severity_number=severity_number,
        event_name=_extract_field(parsed_body, labels, EVENT_NAME_ALIASES),
        error_category=_extract_field(parsed_body, labels, ERROR_CATEGORY_ALIASES),
        error_type=_extract_field(parsed_body, labels, ERROR_TYPE_ALIASES),
        error_message=error_message,
        component=_extract_field(parsed_body, labels, COMPONENT_ALIASES),
        endpoint=_extract_field(parsed_body, labels, ENDPOINT_ALIASES),
        dependency=_extract_field(parsed_body, labels, DEPENDENCY_ALIASES),
        trace_id=_extract_field(parsed_body, labels, TRACE_ID_ALIASES),
        span_id=_extract_field(parsed_body, labels, SPAN_ID_ALIASES),
        request_id=_extract_field(parsed_body, labels, REQUEST_ID_ALIASES),
        attributes=attributes,
        raw={
            "labels": labels,
            "value": list(record.raw_value),
            "stream": record.raw_stream,
        },
    )


def parse_log_body(body: str) -> tuple[dict[str, Any], str]:
    stripped = body.strip()
    if not stripped:
        return {}, "empty"

    parsed_json = _parse_json_object(stripped)
    if parsed_json is not None:
        return parsed_json, "json"

    parsed_logfmt = _parse_logfmt(stripped)
    if parsed_logfmt:
        return parsed_logfmt, "logfmt"

    return {}, "plain_text"


def _parse_json_object(body: str) -> dict[str, Any] | None:
    if not body.startswith("{"):
        return None
    try:
        parsed = json.loads(body)
    except json.JSONDecodeError:
        return None
    if not isinstance(parsed, dict):
        return None
    return parsed


def _parse_logfmt(body: str) -> dict[str, str]:
    try:
        tokens = shlex.split(body)
    except ValueError:
        return {}

    parsed: dict[str, str] = {}
    for token in tokens:
        if "=" not in token:
            continue
        key, value = token.split("=", 1)
        key = key.strip()
        if not key:
            continue
        parsed[key] = value.strip()
    return parsed


def _extract_field(
    body_fields: dict[str, Any],
    labels: dict[str, str],
    aliases: FieldAliases,
) -> str | None:
    value = _find_alias_value(body_fields, aliases)
    if value is not None:
        return _stringify_value(value)

    label_value = _find_alias_value(labels, aliases)
    if label_value is not None:
        return _stringify_value(label_value)

    return None


def _find_alias_value(
    values: dict[str, Any],
    aliases: FieldAliases,
) -> Any | None:
    normalized_aliases = {_normalize_key(alias) for alias in aliases}
    for key, value in values.items():
        if _normalize_key(key) in normalized_aliases and value not in (None, ""):
            return value
    return None


def _unknown_body_attributes(body_fields: dict[str, Any]) -> dict[str, Any]:
    known_keys = {_normalize_key(alias) for group in ALL_ALIAS_GROUPS for alias in group}
    return {
        key: value
        for key, value in body_fields.items()
        if _normalize_key(key) not in known_keys
    }


def _normalize_key(value: str) -> str:
    return value.strip().lower().replace("-", "_").replace(".", "_")


def _stringify_value(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, (dict, list)):
        return json.dumps(value, separators=(",", ":"), sort_keys=True)
    return str(value)


def _normalize_severity_text(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip().upper()
    if normalized == "WARNING":
        return "WARN"
    if normalized in {"ERR", "ERROR"}:
        return "ERROR"
    if normalized in {"FATAL", "CRITICAL", "CRIT"}:
        return "CRITICAL" if normalized == "CRIT" else normalized
    return normalized or None


def _normalize_int(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        return None
