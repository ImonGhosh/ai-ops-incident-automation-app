from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import RepositorySnapshot

SNAPSHOT_STATUS_SYNCING = "syncing"
SNAPSHOT_STATUS_COMPLETED = "completed"
SNAPSHOT_STATUS_FAILED = "failed"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def create_repository_snapshot(
    db: Session,
    repository_connection_id: str,
    branch: str | None = None,
    job_id: str | None = None,
) -> RepositorySnapshot:
    snapshot = RepositorySnapshot(
        repository_connection_id=repository_connection_id,
        branch=branch,
        job_id=job_id,
        status=SNAPSHOT_STATUS_SYNCING,
    )
    db.add(snapshot)
    db.commit()
    db.refresh(snapshot)
    return snapshot


def get_repository_snapshot(
    db: Session,
    snapshot_id: str,
) -> RepositorySnapshot | None:
    return db.get(RepositorySnapshot, snapshot_id)


def get_repository_snapshot_by_commit(
    db: Session,
    repository_connection_id: str,
    commit_sha: str,
) -> RepositorySnapshot | None:
    statement = select(RepositorySnapshot).where(
        RepositorySnapshot.repository_connection_id == repository_connection_id,
        RepositorySnapshot.commit_sha == commit_sha,
    )
    return db.scalars(statement).first()


def get_latest_successful_repository_snapshot(
    db: Session,
    repository_connection_id: str,
) -> RepositorySnapshot | None:
    statement = (
        select(RepositorySnapshot)
        .where(
            RepositorySnapshot.repository_connection_id == repository_connection_id,
            RepositorySnapshot.status == SNAPSHOT_STATUS_COMPLETED,
            RepositorySnapshot.commit_sha.is_not(None),
        )
        .order_by(
            RepositorySnapshot.completed_at.desc(),
            RepositorySnapshot.created_at.desc(),
        )
        .limit(1)
    )
    return db.scalars(statement).first()


def mark_repository_snapshot_completed(
    db: Session,
    snapshot: RepositorySnapshot,
    branch: str,
    commit_sha: str,
    local_path: str,
) -> RepositorySnapshot:
    snapshot.branch = branch
    snapshot.commit_sha = commit_sha
    snapshot.local_path = local_path
    snapshot.status = SNAPSHOT_STATUS_COMPLETED
    snapshot.completed_at = utc_now()
    snapshot.error_message = None
    db.add(snapshot)
    db.commit()
    db.refresh(snapshot)
    return snapshot


def mark_repository_snapshot_failed(
    db: Session,
    snapshot: RepositorySnapshot,
    error_message: str,
) -> RepositorySnapshot:
    snapshot.status = SNAPSHOT_STATUS_FAILED
    snapshot.completed_at = utc_now()
    snapshot.error_message = error_message
    db.add(snapshot)
    db.commit()
    db.refresh(snapshot)
    return snapshot
