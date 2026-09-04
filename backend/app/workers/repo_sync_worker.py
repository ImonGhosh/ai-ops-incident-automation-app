import argparse
import json
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.runtime_paths import RuntimePaths, get_runtime_paths
from app.db.init_db import init_db
from app.db.models import Job
from app.db.session import SessionLocal
from app.services.job_service import (
    JOB_STATUS_QUEUED,
    JOB_TYPE_REPO_SYNC,
    RESOURCE_TYPE_REPOSITORY_CONNECTION,
    get_job,
)
from app.services.repository_sync_service import (
    CloneUrlBuilder,
    RepositorySyncError,
    RepositorySyncResult,
    build_default_clone_url,
    process_repository_sync_job,
)


class RepoSyncWorkerError(RuntimeError):
    """Raised when a local repo sync worker command cannot process a job."""


@dataclass(frozen=True)
class RepoSyncWorkerRunResult:
    processed: bool
    result: RepositorySyncResult | None = None
    job_id: str | None = None
    message: str | None = None

    def to_dict(self) -> dict[str, object]:
        if self.result is None:
            return {
                "processed": self.processed,
                "job_id": self.job_id,
                "message": self.message,
            }
        return {
            "processed": self.processed,
            "repository_connection_id": self.result.repository_connection_id,
            "job_id": self.result.job_id,
            "branch": self.result.branch,
            "commit_sha": self.result.commit_sha,
            "snapshot_id": self.result.snapshot_id,
            "snapshot_path": str(self.result.snapshot_path),
            "current_reference_path": str(self.result.current_reference_path),
        }


def get_next_queued_repo_sync_job(db: Session) -> Job | None:
    statement = (
        select(Job)
        .where(
            Job.job_type == JOB_TYPE_REPO_SYNC,
            Job.status == JOB_STATUS_QUEUED,
        )
        .order_by(Job.created_at.asc())
        .limit(1)
    )
    return db.scalars(statement).first()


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


def run_repo_sync_once(
    *,
    db: Session,
    runtime_paths: RuntimePaths,
    job_id: str | None = None,
    clone_url_builder: CloneUrlBuilder = build_default_clone_url,
) -> RepoSyncWorkerRunResult:
    job = (
        get_job(db, job_id)
        if job_id is not None
        else get_next_queued_repo_sync_job(db)
    )
    if job is None:
        if job_id is not None:
            raise RepoSyncWorkerError(f"Repo sync job was not found: {job_id}")
        return RepoSyncWorkerRunResult(
            processed=False,
            message="No queued repo_sync jobs were found.",
        )

    result = process_repo_sync_job_by_id(
        db,
        runtime_paths,
        job.id,
        clone_url_builder=clone_url_builder,
    )
    return RepoSyncWorkerRunResult(
        processed=True,
        result=result,
        job_id=job.id,
    )


def print_worker_result(result: RepoSyncWorkerRunResult) -> None:
    print(json.dumps(result.to_dict(), indent=2, sort_keys=True))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Process queued local repository sync jobs."
    )
    parser.add_argument(
        "--job-id",
        default=None,
        help="ID of the queued repo_sync job to process.",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Process one queued repo_sync job and exit.",
    )
    parser.add_argument(
        "--loop",
        action="store_true",
        help="Keep processing queued repo_sync jobs until interrupted.",
    )
    parser.add_argument(
        "--interval-seconds",
        type=int,
        default=10,
        help="Delay between loop checks when no job is processed.",
    )
    parser.add_argument(
        "--max-iterations",
        type=int,
        default=None,
        help="Optional loop iteration limit for scripted local checks.",
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.job_id and args.loop:
        print("--job-id cannot be combined with --loop.", file=sys.stderr)
        return 1
    if args.interval_seconds <= 0:
        print("interval_seconds must be greater than 0.", file=sys.stderr)
        return 1
    if args.max_iterations is not None and args.max_iterations <= 0:
        print("max_iterations must be greater than 0.", file=sys.stderr)
        return 1

    init_db()
    runtime_paths = get_runtime_paths(settings.runtime_root)
    runtime_paths.ensure_directories()

    try:
        iterations = 0
        while True:
            db = SessionLocal()
            try:
                result = run_repo_sync_once(
                    db=db,
                    runtime_paths=runtime_paths,
                    job_id=args.job_id,
                )
            except RepoSyncWorkerError as exc:
                print(str(exc), file=sys.stderr)
                return 1
            finally:
                db.close()

            print_worker_result(result)
            iterations += 1

            if args.job_id or not args.loop:
                return 0
            if args.max_iterations is not None and iterations >= args.max_iterations:
                return 0
            if not result.processed:
                sleep(float(args.interval_seconds))
    except KeyboardInterrupt:
        print("Repository sync worker stopped.", file=sys.stderr)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
