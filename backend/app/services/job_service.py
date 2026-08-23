from datetime import datetime, timezone
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Job

JOB_STATUS_QUEUED = "queued"
JOB_STATUS_RUNNING = "running"
JOB_STATUS_COMPLETED = "completed"
JOB_STATUS_FAILED = "failed"
JOB_STATUS_CANCELLED = "cancelled"

INCIDENT_STATUS_NEW = "new"
INCIDENT_STATUS_QUEUED = "queued"
INCIDENT_STATUS_ANALYZING = "analyzing"
INCIDENT_STATUS_ANALYSIS_COMPLETED = "analysis_completed"
INCIDENT_STATUS_NOTIFIED = "notified"
INCIDENT_STATUS_FAILED = "failed"

JOB_TYPE_REPO_SYNC = "repo_sync"
JOB_TYPE_INCIDENT_ANALYSIS = "incident_analysis"
JOB_TYPE_INCIDENT_DELIVERY = "incident_delivery"

RESOURCE_TYPE_REPOSITORY_CONNECTION = "repository_connection"
RESOURCE_TYPE_INCIDENT = "incident"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def serialize_payload(payload: dict[str, Any] | None) -> str | None:
    if payload is None:
        return None
    return json.dumps(payload, separators=(",", ":"), sort_keys=True)


def create_queued_job(
    db: Session,
    job_type: str,
    resource_type: str | None = None,
    resource_id: str | None = None,
    payload: dict[str, Any] | None = None,
) -> Job:
    job = Job(
        job_type=job_type,
        status=JOB_STATUS_QUEUED,
        resource_type=resource_type,
        resource_id=resource_id,
        payload_json=serialize_payload(payload),
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def get_job(db: Session, job_id: str) -> Job | None:
    return db.get(Job, job_id)


def list_jobs(db: Session, limit: int = 100) -> list[Job]:
    statement = select(Job).order_by(Job.created_at.desc()).limit(limit)
    return list(db.scalars(statement).all())


def store_sqs_message_id(db: Session, job: Job, sqs_message_id: str) -> Job:
    job.sqs_message_id = sqs_message_id
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def mark_job_running(db: Session, job: Job) -> Job:
    job.status = JOB_STATUS_RUNNING
    job.started_at = utc_now()
    job.error_message = None
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def mark_job_completed(db: Session, job: Job) -> Job:
    job.status = JOB_STATUS_COMPLETED
    job.completed_at = utc_now()
    job.error_message = None
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def mark_job_failed(db: Session, job: Job, error_message: str) -> Job:
    job.status = JOB_STATUS_FAILED
    job.completed_at = utc_now()
    job.error_message = error_message
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def mark_job_cancelled(db: Session, job: Job, reason: str | None = None) -> Job:
    job.status = JOB_STATUS_CANCELLED
    job.completed_at = utc_now()
    job.error_message = reason
    db.add(job)
    db.commit()
    db.refresh(job)
    return job
