from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import re
from typing import Any

from pydantic import ValidationError

from app.agents.models import IncidentAnalysisOutput, SanitizedLogEvidenceRecord
from app.core.runtime_paths import RuntimePaths
from app.services.incident_evidence_service import (
    LOGS_FILE_NAME,
    get_incident_artifact_dir,
    resolve_incident_artifact_path,
)


ANALYSIS_FILE_NAME = "analysis.json"
DEFAULT_MAX_LOG_BODY_CHARS = 4_000
REDACTED_VALUE = "[REDACTED]"
REDACTED_EMAIL = "[REDACTED_EMAIL]"
TRUNCATION_SUFFIX = "...[TRUNCATED]"

SENSITIVE_KEY_TERMS = (
    "authorization",
    "cookie",
    "credential",
    "password",
    "passwd",
    "secret",
    "token",
    "api_key",
    "apikey",
    "access_key",
    "refresh_token",
    "client_secret",
    "private_key",
)
EMAIL_PATTERN = re.compile(
    r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"
)
AUTH_VALUE_PATTERN = re.compile(
    r"\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+",
    re.IGNORECASE,
)
KEY_VALUE_SECRET_PATTERN = re.compile(
    r"(?i)\b(password|passwd|secret|token|api[_-]?key|client[_-]?secret)"
    r"(\s*[:=]\s*)"
    r"([\"']?)[^\"'\s,;}\]]+",
)


class IncidentAnalysisArtifactError(ValueError):
    """Raised when incident analysis artifacts cannot be loaded or written."""


def resolve_incident_logs_path(
    runtime_paths: RuntimePaths,
    incident_id: str,
) -> Path:
    incident_dir = get_incident_artifact_dir(runtime_paths, incident_id)
    return resolve_incident_artifact_path(incident_dir, LOGS_FILE_NAME)


def resolve_incident_analysis_path(
    runtime_paths: RuntimePaths,
    incident_id: str,
) -> Path:
    incident_dir = get_incident_artifact_dir(runtime_paths, incident_id)
    return resolve_incident_artifact_path(incident_dir, ANALYSIS_FILE_NAME)


def load_incident_logs_payload(
    runtime_paths: RuntimePaths,
    incident_id: str,
) -> dict[str, Any]:
    logs_path = resolve_incident_logs_path(runtime_paths, incident_id)
    return load_json_object(logs_path, "incident log evidence")


def load_sanitized_log_evidence(
    runtime_paths: RuntimePaths,
    incident_id: str,
    *,
    max_records: int,
    max_body_chars: int = DEFAULT_MAX_LOG_BODY_CHARS,
) -> list[SanitizedLogEvidenceRecord]:
    if max_records <= 0:
        raise IncidentAnalysisArtifactError("Maximum log records must be positive.")
    if max_body_chars <= 0:
        raise IncidentAnalysisArtifactError("Maximum log body characters must be positive.")

    payload = load_incident_logs_payload(runtime_paths, incident_id)
    payload_incident_id = payload.get("incident_id")
    if payload_incident_id not in {None, incident_id}:
        raise IncidentAnalysisArtifactError(
            "Incident log evidence belongs to a different incident."
        )

    records = payload.get("records")
    if not isinstance(records, list):
        raise IncidentAnalysisArtifactError(
            "Incident log evidence must contain a records list."
        )

    sanitized_records: list[SanitizedLogEvidenceRecord] = []
    for index, record in enumerate(records[:max_records]):
        if not isinstance(record, dict):
            raise IncidentAnalysisArtifactError(
                f"Incident log evidence record {index} must be an object."
            )
        sanitized_records.append(
            sanitized_log_record_from_payload(
                record,
                source=f"{LOGS_FILE_NAME}#records[{index}]",
                max_body_chars=max_body_chars,
            )
        )

    if not sanitized_records:
        raise IncidentAnalysisArtifactError(
            "Incident log evidence does not contain any retained records."
        )
    return sanitized_records


def sanitized_log_record_from_payload(
    record: dict[str, Any],
    *,
    source: str,
    max_body_chars: int,
) -> SanitizedLogEvidenceRecord:
    try:
        return SanitizedLogEvidenceRecord(
            source=source,
            timestamp=record.get("timestamp"),
            severity_text=optional_redacted_text(record.get("severity_text")),
            service=optional_redacted_text(record.get("service")),
            environment=optional_redacted_text(record.get("environment")),
            message=optional_redacted_text(
                record.get("message"),
                max_chars=max_body_chars,
            ),
            body=redacted_text(
                record.get("body") or record.get("message") or "",
                max_chars=max_body_chars,
            ),
            error_category=optional_redacted_text(record.get("error_category")),
            error_type=optional_redacted_text(record.get("error_type")),
            error_message=optional_redacted_text(
                record.get("error_message"),
                max_chars=max_body_chars,
            ),
            labels=redacted_string_mapping(record.get("labels")),
            attributes=redact_sensitive_values(record.get("attributes") or {}),
        )
    except ValidationError as exc:
        raise IncidentAnalysisArtifactError(
            f"Incident log evidence record {source} is invalid: {exc}"
        ) from exc


def write_incident_analysis_output(
    runtime_paths: RuntimePaths,
    analysis: IncidentAnalysisOutput,
) -> Path:
    analysis_path = resolve_incident_analysis_path(runtime_paths, analysis.incident_id)
    analysis_path.parent.mkdir(parents=True, exist_ok=True)
    analysis_path.write_text(
        json.dumps(
            analysis.model_dump(mode="json"),
            indent=2,
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    return analysis_path


def load_json_object(path: Path, description: str) -> dict[str, Any]:
    if not path.exists():
        raise IncidentAnalysisArtifactError(f"Missing {description}: {path}")
    if not path.is_file():
        raise IncidentAnalysisArtifactError(f"{description.capitalize()} is not a file.")

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise IncidentAnalysisArtifactError(
            f"Could not read {description}: {path}"
        ) from exc
    except json.JSONDecodeError as exc:
        raise IncidentAnalysisArtifactError(
            f"Invalid JSON in {description}: {path}"
        ) from exc

    if not isinstance(payload, dict):
        raise IncidentAnalysisArtifactError(
            f"{description.capitalize()} must be a JSON object."
        )
    return payload


def redact_sensitive_values(value: Any) -> Any:
    if isinstance(value, dict):
        redacted: dict[str, Any] = {}
        for key, item in value.items():
            string_key = str(key)
            if is_sensitive_key(string_key):
                redacted[string_key] = REDACTED_VALUE
            else:
                redacted[string_key] = redact_sensitive_values(item)
        return redacted
    if isinstance(value, list):
        return [redact_sensitive_values(item) for item in value]
    if isinstance(value, tuple):
        return [redact_sensitive_values(item) for item in value]
    if isinstance(value, str):
        return redact_sensitive_text(value)
    return value


def redacted_string_mapping(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    redacted = redact_sensitive_values(value)
    return {str(key): stringify_mapping_value(item) for key, item in redacted.items()}


def optional_redacted_text(value: Any, *, max_chars: int | None = None) -> str | None:
    if value is None:
        return None
    return redacted_text(value, max_chars=max_chars)


def redacted_text(value: Any, *, max_chars: int | None = None) -> str:
    text = str(value)
    text = redact_sensitive_text(text)
    if max_chars is not None:
        text = truncate_text(text, max_chars=max_chars)
    return text


def redact_sensitive_text(value: str) -> str:
    redacted = EMAIL_PATTERN.sub(REDACTED_EMAIL, value)
    redacted = AUTH_VALUE_PATTERN.sub(lambda match: f"{match.group(1)} {REDACTED_VALUE}", redacted)
    redacted = KEY_VALUE_SECRET_PATTERN.sub(
        lambda match: f"{match.group(1)}{match.group(2)}{match.group(3)}{REDACTED_VALUE}",
        redacted,
    )
    return redacted


def truncate_text(value: str, *, max_chars: int) -> str:
    if len(value) <= max_chars:
        return value
    retained_length = max(0, max_chars - len(TRUNCATION_SUFFIX))
    return value[:retained_length] + TRUNCATION_SUFFIX


def stringify_mapping_value(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, (dict, list)):
        return json.dumps(value, separators=(",", ":"), sort_keys=True)
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def is_sensitive_key(key: str) -> bool:
    normalized = key.strip().lower().replace("-", "_").replace(".", "_")
    return any(term in normalized for term in SENSITIVE_KEY_TERMS)
