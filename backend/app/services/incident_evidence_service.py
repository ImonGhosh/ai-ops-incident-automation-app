from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from typing import Any

from app.core.config import Settings, settings as default_settings
from app.core.runtime_paths import RuntimePaths
from app.logs.normalization import NormalizedLogRecord


INCIDENT_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")
LOGS_FILE_NAME = "logs.json"


class IncidentEvidenceError(ValueError):
    """Raised when incident evidence cannot be written safely."""


def write_incident_log_evidence(
    *,
    runtime_paths: RuntimePaths,
    incident_id: str,
    fingerprint: str,
    log_connection_id: str | None,
    query: str,
    start: datetime,
    end: datetime,
    records: list[NormalizedLogRecord],
    app_settings: Settings | None = None,
) -> Path:
    settings = app_settings or default_settings
    max_records = settings.incident_evidence_max_records
    if max_records <= 0:
        raise IncidentEvidenceError("Incident evidence record limit must be positive.")

    incident_dir = get_incident_artifact_dir(runtime_paths, incident_id)
    incident_dir.mkdir(parents=True, exist_ok=True)
    evidence_path = resolve_incident_artifact_path(incident_dir, LOGS_FILE_NAME)

    retained_records = records[:max_records]
    payload = {
        "incident_id": incident_id,
        "fingerprint": fingerprint,
        "source": {
            "provider": "loki",
            "log_connection_id": log_connection_id,
            "query": query,
            "start": _datetime_to_iso(start),
            "end": _datetime_to_iso(end),
        },
        "record_count": len(records),
        "retained_record_count": len(retained_records),
        "truncated": len(records) > len(retained_records),
        "records": [_record_to_json(record) for record in retained_records],
    }

    evidence_path.write_text(
        json.dumps(payload, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    return evidence_path


def get_incident_artifact_dir(
    runtime_paths: RuntimePaths,
    incident_id: str,
) -> Path:
    safe_incident_id = validate_incident_id(incident_id)
    incidents_root = runtime_paths.incidents.resolve()
    incident_dir = (incidents_root / safe_incident_id).resolve()
    if not incident_dir.is_relative_to(incidents_root):
        raise IncidentEvidenceError("Incident artifact path escaped runtime incidents.")
    return incident_dir


def resolve_incident_artifact_path(incident_dir: Path, file_name: str) -> Path:
    if file_name != Path(file_name).name:
        raise IncidentEvidenceError("Incident artifact file name must be a file name.")
    artifact_path = (incident_dir / file_name).resolve()
    if not artifact_path.is_relative_to(incident_dir.resolve()):
        raise IncidentEvidenceError("Incident artifact path escaped incident directory.")
    return artifact_path


def validate_incident_id(incident_id: str) -> str:
    if not incident_id:
        raise IncidentEvidenceError("Incident id must not be empty.")
    if incident_id in {".", ".."}:
        raise IncidentEvidenceError("Incident id must be a path segment.")
    if not INCIDENT_ID_PATTERN.fullmatch(incident_id):
        raise IncidentEvidenceError("Incident id contains unsupported characters.")
    return incident_id


def _record_to_json(record: NormalizedLogRecord) -> dict[str, Any]:
    return _to_json_safe(asdict(record))


def _to_json_safe(value: Any) -> Any:
    if isinstance(value, datetime):
        return _datetime_to_iso(value)
    if isinstance(value, dict):
        return {str(key): _to_json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_to_json_safe(item) for item in value]
    if isinstance(value, tuple):
        return [_to_json_safe(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _datetime_to_iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
