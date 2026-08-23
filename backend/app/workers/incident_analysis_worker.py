import argparse
from collections.abc import Callable, Sequence
from dataclasses import dataclass
import json
import sys
import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.core.runtime_paths import RuntimePaths, get_runtime_paths
from app.db.init_db import init_db
from app.db.models import Job
from app.db.session import SessionLocal
from app.services.incident_analysis_service import (
    IncidentAnalysisServiceError,
    IncidentAnalysisServiceResult,
    process_incident_analysis_job,
)
from app.services.job_service import (
    JOB_STATUS_QUEUED,
    JOB_TYPE_INCIDENT_ANALYSIS,
    get_job,
)


class IncidentAnalysisWorkerError(RuntimeError):
    """Raised when a local incident analysis worker cannot process a job."""


@dataclass(frozen=True)
class IncidentAnalysisWorkerRunResult:
    processed: bool
    result: IncidentAnalysisServiceResult | None = None
    message: str | None = None

    def to_dict(self) -> dict[str, object]:
        if self.result is None:
            return {
                "processed": self.processed,
                "message": self.message,
            }
        return {
            "processed": self.processed,
            "incident_id": self.result.incident_id,
            "job_id": self.result.job_id,
            "agent_run_id": self.result.agent_run_id,
            "delivery_job_id": self.result.delivery_job_id,
            "analysis_path": str(self.result.analysis_path),
            "severity": self.result.output.severity,
            "confidence": self.result.output.confidence,
        }


def get_next_queued_incident_analysis_job(db: Session) -> Job | None:
    statement = (
        select(Job)
        .where(
            Job.job_type == JOB_TYPE_INCIDENT_ANALYSIS,
            Job.status == JOB_STATUS_QUEUED,
        )
        .order_by(Job.created_at.asc())
        .limit(1)
    )
    return db.scalars(statement).first()


def process_incident_analysis_job_by_id(
    *,
    db: Session,
    runtime_paths: RuntimePaths,
    job_id: str,
    app_settings: Settings | None = None,
) -> IncidentAnalysisServiceResult:
    job = get_job(db, job_id)
    if job is None:
        raise IncidentAnalysisWorkerError(f"Incident analysis job was not found: {job_id}")
    if job.job_type != JOB_TYPE_INCIDENT_ANALYSIS:
        raise IncidentAnalysisWorkerError(f"Job is not an incident analysis job: {job_id}")

    try:
        return process_incident_analysis_job(
            db=db,
            runtime_paths=runtime_paths,
            job_id=job.id,
            app_settings=app_settings or settings,
        )
    except IncidentAnalysisServiceError as exc:
        raise IncidentAnalysisWorkerError(str(exc)) from exc


def run_incident_analysis_once(
    *,
    db: Session,
    runtime_paths: RuntimePaths,
    job_id: str | None = None,
    app_settings: Settings | None = None,
) -> IncidentAnalysisWorkerRunResult:
    job = get_job(db, job_id) if job_id is not None else get_next_queued_incident_analysis_job(db)
    if job is None:
        if job_id is not None:
            raise IncidentAnalysisWorkerError(f"Incident analysis job was not found: {job_id}")
        return IncidentAnalysisWorkerRunResult(
            processed=False,
            message="No queued incident_analysis jobs were found.",
        )

    result = process_incident_analysis_job_by_id(
        db=db,
        runtime_paths=runtime_paths,
        job_id=job.id,
        app_settings=app_settings,
    )
    return IncidentAnalysisWorkerRunResult(processed=True, result=result)


def print_worker_result(result: IncidentAnalysisWorkerRunResult) -> None:
    print(json.dumps(result.to_dict(), indent=2, sort_keys=True))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Process queued local incident_analysis jobs."
    )
    parser.add_argument(
        "--job-id",
        default=None,
        help="Specific queued incident_analysis job to process.",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Process one queued incident_analysis job and exit.",
    )
    parser.add_argument(
        "--loop",
        action="store_true",
        help="Keep processing queued incident_analysis jobs until interrupted.",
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

    iterations = 0
    while True:
        db = SessionLocal()
        try:
            result = run_incident_analysis_once(
                db=db,
                runtime_paths=runtime_paths,
                job_id=args.job_id,
                app_settings=settings,
            )
        except IncidentAnalysisWorkerError as exc:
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


if __name__ == "__main__":
    raise SystemExit(main())
