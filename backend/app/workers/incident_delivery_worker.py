import argparse
from collections.abc import Callable, Sequence
from dataclasses import dataclass
import json
import sys
import time

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.artifacts import (
    IncidentAnalysisArtifactError,
    load_json_object,
    resolve_incident_analysis_path,
)
from app.agents.models import IncidentAnalysisOutput
from app.core.config import Settings, settings
from app.core.runtime_paths import RuntimePaths, get_runtime_paths
from app.db.init_db import init_db
from app.db.models import Job
from app.db.session import SessionLocal
from app.services.delivery_service import (
    DeliveryServiceError,
    IncidentDeliveryServiceRequest,
    IncidentDeliveryServiceResult,
    process_incident_delivery,
)
from app.services.incident_service import get_incident
from app.services.job_service import (
    JOB_STATUS_QUEUED,
    JOB_TYPE_INCIDENT_DELIVERY,
    RESOURCE_TYPE_INCIDENT,
    get_job,
    mark_job_completed,
    mark_job_failed,
    mark_job_running,
)


class IncidentDeliveryWorkerError(RuntimeError):
    """Raised when a local incident delivery worker cannot process a job."""


@dataclass(frozen=True)
class IncidentDeliveryWorkerRunResult:
    processed: bool
    result: IncidentDeliveryServiceResult | None = None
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
            "job_id": self.job_id,
            "incident_id": self.result.incident_id,
            "overall_status": self.result.overall_status,
            "sent_count": self.result.sent_count,
            "failed_count": self.result.failed_count,
            "skipped_count": self.result.skipped_count,
        }


def get_next_queued_incident_delivery_job(db: Session) -> Job | None:
    statement = (
        select(Job)
        .where(
            Job.job_type == JOB_TYPE_INCIDENT_DELIVERY,
            Job.status == JOB_STATUS_QUEUED,
        )
        .order_by(Job.created_at.asc())
        .limit(1)
    )
    return db.scalars(statement).first()


def process_incident_delivery_job_by_id(
    *,
    db: Session,
    runtime_paths: RuntimePaths,
    job_id: str,
    app_settings: Settings | None = None,
) -> IncidentDeliveryServiceResult:
    job = get_job(db, job_id)
    if job is None:
        raise IncidentDeliveryWorkerError(f"Incident delivery job was not found: {job_id}")
    if job.job_type != JOB_TYPE_INCIDENT_DELIVERY:
        raise IncidentDeliveryWorkerError(f"Job is not an incident delivery job: {job_id}")
    if job.resource_type not in {None, RESOURCE_TYPE_INCIDENT}:
        raise IncidentDeliveryWorkerError(
            f"Job resource type is not supported for incident delivery: {job.resource_type}"
        )

    incident_id = incident_id_from_job(job)
    incident = get_incident(db, incident_id)
    if incident is None:
        raise IncidentDeliveryWorkerError(f"Incident was not found: {incident_id}")

    delivery_flags = delivery_flags_from_job(job)

    mark_job_running(db, job)
    try:
        analysis = load_incident_analysis(runtime_paths, incident_id)
        result = process_incident_delivery(
            db=db,
            request=IncidentDeliveryServiceRequest(
                incident=incident,
                analysis=analysis,
                deliver_slack=delivery_flags["deliver_slack"],
                deliver_ticket=delivery_flags["deliver_ticket"],
                force_retry=delivery_flags["force_retry"],
            ),
            settings=app_settings or settings,
        )
    except (DeliveryServiceError, IncidentDeliveryWorkerError, ValueError) as exc:
        mark_job_failed(db, job, str(exc))
        raise IncidentDeliveryWorkerError(str(exc)) from exc

    if result.failed_count:
        error_message = (
            f"Incident delivery completed with {result.failed_count} failed target(s)."
        )
        mark_job_failed(db, job, error_message)
    else:
        mark_job_completed(db, job)
    return result


def incident_id_from_job(job: Job) -> str:
    if job.resource_id:
        return job.resource_id
    payload = parse_job_payload(job)
    incident_id = payload.get("incident_id")
    if not isinstance(incident_id, str) or not incident_id:
        raise IncidentDeliveryWorkerError(
            f"Job payload does not contain incident_id: {job.id}"
        )
    return incident_id


def delivery_flags_from_job(job: Job) -> dict[str, bool]:
    payload = parse_job_payload(job)
    return {
        "deliver_slack": optional_bool(payload, "deliver_slack", True),
        "deliver_ticket": optional_bool(payload, "deliver_ticket", True),
        "force_retry": optional_bool(payload, "force_retry", False),
    }


def optional_bool(payload: dict[str, object], key: str, default: bool) -> bool:
    value = payload.get(key, default)
    if not isinstance(value, bool):
        raise IncidentDeliveryWorkerError(f"Job payload field must be boolean: {key}")
    return value


def parse_job_payload(job: Job) -> dict[str, object]:
    if not job.payload_json:
        return {}
    try:
        payload = json.loads(job.payload_json)
    except json.JSONDecodeError as exc:
        raise IncidentDeliveryWorkerError(
            f"Job payload is not valid JSON: {job.id}"
        ) from exc
    if not isinstance(payload, dict):
        raise IncidentDeliveryWorkerError(f"Job payload must be a JSON object: {job.id}")
    return payload


def load_incident_analysis(
    runtime_paths: RuntimePaths,
    incident_id: str,
) -> IncidentAnalysisOutput:
    analysis_path = resolve_incident_analysis_path(runtime_paths, incident_id)
    try:
        payload = load_json_object(analysis_path, "incident analysis")
        analysis = IncidentAnalysisOutput.model_validate(payload)
        analysis.validate_incident_id(incident_id)
    except (IncidentAnalysisArtifactError, ValidationError, ValueError) as exc:
        raise IncidentDeliveryWorkerError(str(exc)) from exc
    return analysis


def run_incident_delivery_once(
    *,
    db: Session,
    runtime_paths: RuntimePaths,
    job_id: str | None = None,
    app_settings: Settings | None = None,
) -> IncidentDeliveryWorkerRunResult:
    job = get_job(db, job_id) if job_id is not None else get_next_queued_incident_delivery_job(db)
    if job is None:
        if job_id is not None:
            raise IncidentDeliveryWorkerError(f"Incident delivery job was not found: {job_id}")
        return IncidentDeliveryWorkerRunResult(
            processed=False,
            message="No queued incident_delivery jobs were found.",
        )

    result = process_incident_delivery_job_by_id(
        db=db,
        runtime_paths=runtime_paths,
        job_id=job.id,
        app_settings=app_settings,
    )
    return IncidentDeliveryWorkerRunResult(
        processed=True,
        result=result,
        job_id=job.id,
    )


def print_worker_result(result: IncidentDeliveryWorkerRunResult) -> None:
    print(json.dumps(result.to_dict(), indent=2, sort_keys=True))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Process queued local incident_delivery jobs."
    )
    parser.add_argument(
        "--job-id",
        default=None,
        help="Specific queued incident_delivery job to process.",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Process one queued incident_delivery job and exit.",
    )
    parser.add_argument(
        "--loop",
        action="store_true",
        help="Keep processing queued incident_delivery jobs until interrupted.",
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
            result = run_incident_delivery_once(
                db=db,
                runtime_paths=runtime_paths,
                job_id=args.job_id,
                app_settings=settings,
            )
        except IncidentDeliveryWorkerError as exc:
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
