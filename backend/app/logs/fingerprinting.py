from __future__ import annotations

import hashlib
import json
import re
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from app.logs.normalization import NormalizedLogRecord


STABLE_LABEL_KEYS = (
    "service",
    "service_name",
    "service.name",
    "app",
    "application",
    "job",
    "namespace",
    "environment",
    "env",
    "deployment.environment",
    "cluster",
    "container",
    "component",
)

VOLATILE_LABEL_KEYS = {
    "filename",
    "instance",
    "pod",
    "pod_name",
    "container_id",
    "stream",
    "trace_id",
    "traceid",
    "span_id",
    "spanid",
    "request_id",
    "requestid",
    "correlation_id",
    "correlationid",
}

UUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)
HEX_RE = re.compile(r"\b(?:0x)?[0-9a-fA-F]{12,}\b")
ISO_TIMESTAMP_RE = re.compile(
    r"\b\d{4}-\d{2}-\d{2}[T ][0-9:.]+(?:Z|[+-]\d{2}:?\d{2})?\b"
)
IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
LONG_NUMBER_RE = re.compile(r"\b\d{4,}\b")
QUOTED_ID_RE = re.compile(
    r"(?i)\b(id|user_id|order_id|request_id|trace_id|span_id|session_id)="
    r"([\"']?)[^\"'\s,]+(\2)"
)
URL_RE = re.compile(r"https?://[^\s\"']+")
WHITESPACE_RE = re.compile(r"\s+")


def fingerprint_log_record(record: NormalizedLogRecord) -> str:
    payload = fingerprint_payload(record)
    serialized_payload = json.dumps(payload, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(serialized_payload.encode("utf-8")).hexdigest()


def fingerprint_payload(record: NormalizedLogRecord) -> dict[str, Any]:
    return {
        "source": _stable_source_identity(record),
        "event": _clean_part(
            record.error_type or record.error_category or record.event_name
        ),
        "component": _clean_part(
            record.component or record.endpoint or record.dependency
        ),
        "severity": _clean_part(record.severity_text),
        "message_template": normalize_message_template(
            record.error_message or record.message or record.body
        ),
    }


def normalize_message_template(message: str | None) -> str:
    if not message:
        return ""
    normalized = message.strip()
    normalized = URL_RE.sub(_strip_url_query, normalized)
    normalized = QUOTED_ID_RE.sub(lambda match: f"{match.group(1)}=<id>", normalized)
    normalized = UUID_RE.sub("<uuid>", normalized)
    normalized = ISO_TIMESTAMP_RE.sub("<timestamp>", normalized)
    normalized = IPV4_RE.sub("<ip>", normalized)
    normalized = HEX_RE.sub("<hex>", normalized)
    normalized = LONG_NUMBER_RE.sub("<number>", normalized)
    normalized = WHITESPACE_RE.sub(" ", normalized)
    return normalized.lower().strip()


def _stable_source_identity(record: NormalizedLogRecord) -> dict[str, str]:
    identity: dict[str, str] = {}
    for field_name, value in (
        ("service", record.service),
        ("environment", record.environment),
    ):
        cleaned = _clean_part(value)
        if cleaned:
            identity[field_name] = cleaned

    for key in STABLE_LABEL_KEYS:
        label_value = _find_label(record.labels, key)
        if label_value is not None:
            identity[_normalize_key(key)] = _clean_label_value(label_value)

    if identity:
        return identity

    return _fallback_label_identity(record.labels)


def _fallback_label_identity(labels: dict[str, str]) -> dict[str, str]:
    identity: dict[str, str] = {}
    for key, value in sorted(labels.items()):
        normalized_key = _normalize_key(key)
        if normalized_key in VOLATILE_LABEL_KEYS:
            continue
        cleaned_value = _clean_label_value(value)
        if cleaned_value:
            identity[normalized_key] = cleaned_value
    return identity


def _find_label(labels: dict[str, str], wanted_key: str) -> str | None:
    normalized_wanted_key = _normalize_key(wanted_key)
    for key, value in labels.items():
        if _normalize_key(key) == normalized_wanted_key and value:
            return value
    return None


def _clean_label_value(value: str) -> str:
    cleaned = value.strip().lower()
    cleaned = UUID_RE.sub("<uuid>", cleaned)
    cleaned = HEX_RE.sub("<hex>", cleaned)
    cleaned = LONG_NUMBER_RE.sub("<number>", cleaned)
    cleaned = WHITESPACE_RE.sub(" ", cleaned)
    return cleaned


def _clean_part(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = WHITESPACE_RE.sub(" ", value.strip().lower())
    return cleaned or None


def _normalize_key(value: str) -> str:
    return value.strip().lower().replace("-", "_").replace(".", "_")


def _strip_url_query(match: re.Match[str]) -> str:
    parsed = urlsplit(match.group(0))
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))
