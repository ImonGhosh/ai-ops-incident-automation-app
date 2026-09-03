from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import re
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, settings as default_settings
from app.core.runtime_paths import RuntimePaths
from app.db.models import Incident, LogSourceConnection
from app.logs.fingerprinting import fingerprint_log_record
from app.logs.loki_client import LokiLogRecord, LokiQueryClient
from app.logs.normalization import NormalizedLogRecord, normalize_loki_records
from app.queue.messages import build_incident_analysis_requested_message
from app.queue.sqs_client import QueueConfigurationError, QueueSendError
from app.schemas.severity import (
    INCIDENT_SEVERITY_CRITICAL,
    INCIDENT_SEVERITY_HIGH,
    INCIDENT_SEVERITY_MEDIUM,
)
from app.services.incident_evidence_service import (
    LOGS_FILE_NAME,
    get_incident_artifact_dir,
    write_incident_log_evidence,
)
from app.services.job_service import (
    INCIDENT_STATUS_FAILED,
    INCIDENT_STATUS_QUEUED,
    JOB_TYPE_INCIDENT_ANALYSIS,
    RESOURCE_TYPE_INCIDENT,
    create_queued_job,
    mark_job_failed,
    store_sqs_message_id,
)


DETECTION_MODE_QUERY_ONLY = "query_only"
DETECTION_MODE_QUERY_PLUS_HEURISTICS = "query_plus_heuristics"

FAILURE_TERMS = (
    "error",
    "exception",
    "failed",
    "failure",
    "timeout",
    "panic",
    "fatal",
    "critical",
)
FAILURE_TERM_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_])("
    + "|".join(re.escape(term) for term in FAILURE_TERMS)
    + r")(?![A-Za-z0-9_])",
    re.IGNORECASE,
)


class LokiClientProtocol(Protocol):
    def query_range(
        self,
        *,
        base_url: str,
        query: str,
        start: datetime,
        end: datetime,
        limit: int | None = None,
        direction: str = "BACKWARD",
    ) -> list[LokiLogRecord]:
        ...


class QueueServiceProtocol(Protocol):
    def send_message(self, payload: dict) -> str:
        ...


@dataclass(frozen=True)
class IncidentDetectionResult:
    created_incident_ids: list[str]
    updated_incident_ids: list[str]
    analysis_job_ids: list[str]
    matched_log_count: int
    fingerprint_count: int


def detect_loki_incidents(
    *,
    db: Session,
    runtime_paths: RuntimePaths,
    log_connection: LogSourceConnection,
    repository_connection_id: str | None,
    query: str,
    start: datetime,
    end: datetime,
    limit: int | None = None,
    detection_mode: str = DETECTION_MODE_QUERY_PLUS_HEURISTICS,
    loki_client: LokiClientProtocol | None = None,
    queue_service: QueueServiceProtocol | None = None,
    app_settings: Settings | None = None,
) -> IncidentDetectionResult:
    settings = app_settings or default_settings
    settings.validate_loki_query_window(start, end)
    resolved_limit = settings.validate_loki_result_limit(limit)
    client = loki_client or LokiQueryClient(settings)

    raw_records = client.query_range(
        base_url=log_connection.base_url,
        query=query,
        start=start,
        end=end,
        limit=resolved_limit,
    )
    normalized_records = normalize_loki_records(raw_records)
    matched_records = filter_records_for_detection(
        normalized_records,
        detection_mode=detection_mode,
    )
    grouped_records = group_records_by_fingerprint(matched_records)

    created_incident_ids: list[str] = []
    updated_incident_ids: list[str] = []
    analysis_job_ids: list[str] = []

    for fingerprint, records in grouped_records.items():
        incident = get_incident_by_fingerprint(db, fingerprint)
        if incident is None:
            incident = create_detected_incident(
                db=db,
                fingerprint=fingerprint,
                records=records,
                log_connection_id=log_connection.id,
                repository_connection_id=repository_connection_id,
            )
            created_incident_ids.append(incident.id)
            job_id = queue_incident_analysis(
                db=db,
                incident=incident,
                queue_service=queue_service,
            )
            analysis_job_ids.append(job_id)
        else:
            new_occurrence_count = count_new_evidence_records(
                runtime_paths=runtime_paths,
                incident_id=incident.id,
                records=records,
            )
            if new_occurrence_count > 0:
                update_detected_incident(
                    db=db,
                    incident=incident,
                    records=records,
                    new_occurrence_count=new_occurrence_count,
                    log_connection_id=log_connection.id,
                    repository_connection_id=repository_connection_id,
                )
                updated_incident_ids.append(incident.id)

        write_incident_log_evidence(
            runtime_paths=runtime_paths,
            incident_id=incident.id,
            fingerprint=fingerprint,
            log_connection_id=log_connection.id,
            query=query,
            start=start,
            end=end,
            records=records,
            app_settings=settings,
        )

    return IncidentDetectionResult(
        created_incident_ids=created_incident_ids,
        updated_incident_ids=updated_incident_ids,
        analysis_job_ids=analysis_job_ids,
        matched_log_count=len(matched_records),
        fingerprint_count=len(grouped_records),
    )


def filter_records_for_detection(
    records: list[NormalizedLogRecord],
    *,
    detection_mode: str,
) -> list[NormalizedLogRecord]:
    if detection_mode == DETECTION_MODE_QUERY_ONLY:
        return records
    if detection_mode != DETECTION_MODE_QUERY_PLUS_HEURISTICS:
        raise ValueError(f"Unsupported detection mode: {detection_mode}")
    return [record for record in records if record_looks_failure_like(record)]


def record_looks_failure_like(record: NormalizedLogRecord) -> bool:
    severity = (record.severity_text or "").strip().upper()
    if severity in {"ERROR", "FATAL", "CRITICAL", "ERR"}:
        return True

    if record.error_type or record.error_message:
        return True

    search_text = " ".join(
        value for value in (record.error_category, record.message) if value
    )
    return bool(FAILURE_TERM_PATTERN.search(search_text))


def group_records_by_fingerprint(
    records: list[NormalizedLogRecord],
) -> dict[str, list[NormalizedLogRecord]]:
    grouped_records: dict[str, list[NormalizedLogRecord]] = {}
    for record in records:
        grouped_records.setdefault(fingerprint_log_record(record), []).append(record)
    return grouped_records


def get_incident_by_fingerprint(db: Session, fingerprint: str) -> Incident | None:
    statement = (
        select(Incident)
        .where(Incident.fingerprint == fingerprint)
        .order_by(Incident.created_at.asc())
    )
    return db.scalars(statement).first()


def create_detected_incident(
    *,
    db: Session,
    fingerprint: str,
    records: list[NormalizedLogRecord],
    log_connection_id: str,
    repository_connection_id: str | None,
) -> Incident:
    first_seen_at, last_seen_at = record_time_range(records)
    first_record = records[0]
    incident = Incident(
        title=infer_incident_title(first_record),
        service_name=infer_service_name(first_record),
        environment=infer_environment(first_record),
        severity=infer_severity(first_record),
        status=INCIDENT_STATUS_QUEUED,
        fingerprint=fingerprint,
        source_log_connection_id=log_connection_id,
        repository_connection_id=repository_connection_id,
        first_seen_at=first_seen_at,
        last_seen_at=last_seen_at,
        occurrence_count=len(records),
        summary=infer_incident_summary(first_record, len(records)),
    )
    db.add(incident)
    db.commit()
    db.refresh(incident)
    return incident


def update_detected_incident(
    *,
    db: Session,
    incident: Incident,
    records: list[NormalizedLogRecord],
    new_occurrence_count: int,
    log_connection_id: str,
    repository_connection_id: str | None,
) -> Incident:
    first_seen_at, last_seen_at = record_time_range(records)
    existing_first_seen_at = (
        normalize_datetime(incident.first_seen_at) if incident.first_seen_at else None
    )
    existing_last_seen_at = (
        normalize_datetime(incident.last_seen_at) if incident.last_seen_at else None
    )
    if existing_first_seen_at is None or first_seen_at < existing_first_seen_at:
        incident.first_seen_at = first_seen_at
    if existing_last_seen_at is None or last_seen_at > existing_last_seen_at:
        incident.last_seen_at = last_seen_at

    incident.occurrence_count += new_occurrence_count
    incident.source_log_connection_id = log_connection_id
    if repository_connection_id is not None:
        incident.repository_connection_id = repository_connection_id
    incident.resolved_at = None
    incident.summary = infer_incident_summary(records[0], incident.occurrence_count)
    db.add(incident)
    db.commit()
    db.refresh(incident)
    return incident


def queue_incident_analysis(
    *,
    db: Session,
    incident: Incident,
    queue_service: QueueServiceProtocol | None,
) -> str:
    job = create_queued_job(
        db,
        job_type=JOB_TYPE_INCIDENT_ANALYSIS,
        resource_type=RESOURCE_TYPE_INCIDENT,
        resource_id=incident.id,
        payload={
            "incident_id": incident.id,
            "repository_connection_id": incident.repository_connection_id,
            "log_connection_id": incident.source_log_connection_id,
        },
    )
    message = build_incident_analysis_requested_message(
        job_id=job.id,
        incident_id=incident.id,
        repository_connection_id=incident.repository_connection_id,
        log_connection_id=incident.source_log_connection_id,
    )

    if queue_service is None:
        return job.id

    try:
        sqs_message_id = queue_service.send_message(message)
    except (QueueConfigurationError, QueueSendError) as exc:
        mark_job_failed(db, job, str(exc))
        incident.status = INCIDENT_STATUS_FAILED
        db.add(incident)
        db.commit()
        raise

    store_sqs_message_id(db, job, sqs_message_id)
    return job.id


def count_new_evidence_records(
    *,
    runtime_paths: RuntimePaths,
    incident_id: str,
    records: list[NormalizedLogRecord],
) -> int:
    existing_keys = read_existing_evidence_keys(runtime_paths, incident_id)
    if not existing_keys:
        return len(records)
    return sum(1 for record in records if evidence_record_key(record) not in existing_keys)


def read_existing_evidence_keys(
    runtime_paths: RuntimePaths,
    incident_id: str,
) -> set[str]:
    evidence_path = get_incident_artifact_dir(runtime_paths, incident_id) / LOGS_FILE_NAME
    if not evidence_path.exists():
        return set()
    try:
        payload = json.loads(evidence_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return set()
    records = payload.get("records", [])
    if not isinstance(records, list):
        return set()
    return {
        evidence_record_key_from_payload(record)
        for record in records
        if isinstance(record, dict)
    }


def evidence_record_key(record: NormalizedLogRecord) -> str:
    raw_value = record.raw.get("value")
    if isinstance(raw_value, list) and len(raw_value) >= 2:
        return json.dumps(raw_value[:2], separators=(",", ":"), sort_keys=True)
    return json.dumps(
        [record.timestamp.isoformat(), record.body],
        separators=(",", ":"),
        sort_keys=True,
    )


def evidence_record_key_from_payload(record: dict) -> str:
    raw = record.get("raw", {})
    if isinstance(raw, dict):
        raw_value = raw.get("value")
        if isinstance(raw_value, list) and len(raw_value) >= 2:
            return json.dumps(raw_value[:2], separators=(",", ":"), sort_keys=True)
    return json.dumps(
        [record.get("timestamp"), record.get("body")],
        separators=(",", ":"),
        sort_keys=True,
    )


def record_time_range(records: list[NormalizedLogRecord]) -> tuple[datetime, datetime]:
    timestamps = [normalize_datetime(record.timestamp) for record in records]
    return min(timestamps), max(timestamps)


def normalize_datetime(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def infer_service_name(record: NormalizedLogRecord) -> str:
    return record.service or first_label_value(record, ("service", "app", "job")) or "unknown"


def infer_environment(record: NormalizedLogRecord) -> str:
    return (
        record.environment
        or first_label_value(record, ("environment", "env", "namespace"))
        or "unknown"
    )


def infer_severity(record: NormalizedLogRecord) -> str:
    severity = (record.severity_text or "").strip().upper()
    message = " ".join(
        value
        for value in (record.error_category, record.error_type, record.error_message, record.message)
        if value
    ).lower()
    if severity in {"CRITICAL", "FATAL"} or any(
        term in message for term in ("critical", "fatal", "panic")
    ):
        return INCIDENT_SEVERITY_CRITICAL
    if severity in {"ERROR", "ERR"} or any(
        term in message for term in ("exception", "timeout", "failed", "failure", "error")
    ):
        return INCIDENT_SEVERITY_HIGH
    if severity in {"WARN", "WARNING"}:
        return INCIDENT_SEVERITY_MEDIUM
    return INCIDENT_SEVERITY_MEDIUM


def infer_incident_title(record: NormalizedLogRecord) -> str:
    service_name = infer_service_name(record)
    descriptor = record.error_type or record.error_category or record.event_name
    if descriptor:
        return f"{service_name}: {descriptor}"[:300]
    message = record.error_message or record.message or record.body
    return f"{service_name}: {message}"[:300]


def infer_incident_summary(record: NormalizedLogRecord, occurrence_count: int) -> str:
    message = record.error_message or record.message or record.body
    return f"{occurrence_count} matching log occurrence(s). Latest sample: {message}"[:1000]


def first_label_value(record: NormalizedLogRecord, keys: tuple[str, ...]) -> str | None:
    wanted_keys = {_normalize_key(key) for key in keys}
    for key, value in record.labels.items():
        if _normalize_key(key) in wanted_keys and value:
            return value
    return None


def _normalize_key(value: str) -> str:
    return value.strip().lower().replace("-", "_").replace(".", "_")
