import argparse
import json
import sys
from collections.abc import Sequence

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.runtime_paths import RuntimePaths, get_runtime_paths
from app.db.init_db import init_db
from app.db.models import Job
from app.db.session import SessionLocal
from app.services.job_service import (
    JOB_TYPE_REPO_SYNC,
    RESOURCE_TYPE_REPOSITORY_CONNECTION,
    get_job,
)
from app.services.repository_sync_service import (
    CloneUrlBuilder,
    RepositorySyncError,
    build_default_clone_url,
    process_repository_sync_job,
)


class RepoSyncWorkerError(RuntimeError):
    """Raised when a local repo sync worker command cannot process a job."""


def repository_connection_id_from_job(job: Job) -> str:
    if job.job_type != JOB_TYPE_REPO_SYNC:
        raise RepoSyncWorkerError(f"Job is not a repo sync job: {job.id}")
    if job.resource_type not in {None, RESOURCE_TYPE_REPOSITORY_CONNECTION}:
        raise RepoSyncWorkerError(
            f"Job resource type is not supported for repo sync: {job.resource_type}"
        )
    if job.resource_id:
        return job.resource_id

    payload = parse_job_payload(job)
    repository_connection_id = payload.get("repository_connection_id")
    if not isinstance(repository_connection_id, str) or not repository_connection_id:
        raise RepoSyncWorkerError(
            f"Job does not contain a repository_connection_id: {job.id}"
        )
    return repository_connection_id


def parse_job_payload(job: Job) -> dict[str, object]:
    if not job.payload_json:
        return {}
    try:
        payload = json.loads(job.payload_json)
    except json.JSONDecodeError as exc:
        raise RepoSyncWorkerError(f"Job payload is not valid JSON: {job.id}") from exc
    if not isinstance(payload, dict):
        raise RepoSyncWorkerError(f"Job payload must be a JSON object: {job.id}")
    return payload


def process_repo_sync_job_by_id(
    db: Session,
    runtime_paths: RuntimePaths,
    job_id: str,
    clone_url_builder: CloneUrlBuilder = build_default_clone_url,
):
    job = get_job(db, job_id)
    if job is None:
        raise RepoSyncWorkerError(f"Repo sync job was not found: {job_id}")

    repository_connection_id = repository_connection_id_from_job(job)
    try:
        return process_repository_sync_job(
            db,
            runtime_paths,
            job_id=job.id,
            repository_connection_id=repository_connection_id,
            clone_url_builder=clone_url_builder,
        )
    except RepositorySyncError as exc:
        raise RepoSyncWorkerError(str(exc)) from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Process one queued local repository sync job."
    )
    parser.add_argument(
        "--job-id",
        required=True,
        help="ID of the queued repo_sync job to process.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    init_db()
    runtime_paths = get_runtime_paths(settings.runtime_root)
    runtime_paths.ensure_directories()

    db = SessionLocal()
    try:
        result = process_repo_sync_job_by_id(
            db,
            runtime_paths,
            job_id=args.job_id,
        )
    except RepoSyncWorkerError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    finally:
        db.close()

    print(
        json.dumps(
            {
                "repository_connection_id": result.repository_connection_id,
                "job_id": result.job_id,
                "branch": result.branch,
                "commit_sha": result.commit_sha,
                "snapshot_id": result.snapshot_id,
                "snapshot_path": str(result.snapshot_path),
                "current_reference_path": str(result.current_reference_path),
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
