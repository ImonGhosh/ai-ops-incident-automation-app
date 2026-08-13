import argparse
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import sys
import time

from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.core.runtime_paths import RuntimePaths, get_runtime_paths
from app.db.init_db import init_db
from app.db.session import SessionLocal
from app.logs.loki_client import LokiClientError, LokiQueryClient
from app.queue.sqs_client import QueueConfigurationError, QueueSendError
from app.services.connection_service import get_github_connection, get_loki_connection
from app.services.incident_detection_service import (
    DETECTION_MODE_QUERY_PLUS_HEURISTICS,
    IncidentDetectionResult,
    LokiClientProtocol,
    QueueServiceProtocol,
    detect_loki_incidents,
)
from app.services.queue_service import get_queue_service


class LokiPollWorkerError(RuntimeError):
    """Raised when a local Loki polling worker command cannot complete."""


@dataclass(frozen=True)
class LokiPollRunResult:
    log_connection_id: str
    repository_connection_id: str | None
    query: str
    start: datetime
    end: datetime
    detection_mode: str
    detection: IncidentDetectionResult

    def to_dict(self) -> dict[str, object]:
        return {
            "log_connection_id": self.log_connection_id,
            "repository_connection_id": self.repository_connection_id,
            "query": self.query,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "detection_mode": self.detection_mode,
            "created_incident_ids": self.detection.created_incident_ids,
            "updated_incident_ids": self.detection.updated_incident_ids,
            "analysis_job_ids": self.detection.analysis_job_ids,
            "matched_log_count": self.detection.matched_log_count,
            "fingerprint_count": self.detection.fingerprint_count,
        }


def run_loki_poll_once(
    *,
    db: Session,
    runtime_paths: RuntimePaths,
    log_connection_id: str,
    repository_connection_id: str | None = None,
    query: str | None = None,
    lookback_minutes: int | None = None,
    limit: int | None = None,
    detection_mode: str = DETECTION_MODE_QUERY_PLUS_HEURISTICS,
    now: datetime | None = None,
    loki_client: LokiClientProtocol | None = None,
    queue_service: QueueServiceProtocol | None = None,
    app_settings: Settings | None = None,
) -> LokiPollRunResult:
    resolved_settings = app_settings or settings
    log_connection = get_loki_connection(db, log_connection_id)
    if log_connection is None:
        raise LokiPollWorkerError(f"Loki connection was not found: {log_connection_id}")

    if repository_connection_id is not None and get_github_connection(
        db, repository_connection_id
    ) is None:
        raise LokiPollWorkerError(
            f"Repository connection was not found: {repository_connection_id}"
        )

    resolved_query = resolve_poll_query(query, log_connection.default_query)
    start, end = build_poll_window(
        now=now,
        lookback_minutes=lookback_minutes,
        app_settings=resolved_settings,
    )

    try:
        detection = detect_loki_incidents(
            db=db,
            runtime_paths=runtime_paths,
            log_connection=log_connection,
            repository_connection_id=repository_connection_id,
            query=resolved_query,
            start=start,
            end=end,
            limit=limit,
            detection_mode=detection_mode,
            loki_client=loki_client,
            queue_service=queue_service,
            app_settings=resolved_settings,
        )
    except (ValueError, LokiClientError, QueueConfigurationError, QueueSendError) as exc:
        raise LokiPollWorkerError(str(exc)) from exc

    return LokiPollRunResult(
        log_connection_id=log_connection.id,
        repository_connection_id=repository_connection_id,
        query=resolved_query,
        start=start,
        end=end,
        detection_mode=detection_mode,
        detection=detection,
    )


def resolve_poll_query(query: str | None, default_query: str) -> str:
    resolved_query = (query or default_query or "").strip()
    if not resolved_query:
        raise LokiPollWorkerError("A Loki query is required for polling.")
    return resolved_query


def build_poll_window(
    *,
    now: datetime | None,
    lookback_minutes: int | None,
    app_settings: Settings,
) -> tuple[datetime, datetime]:
    resolved_lookback_minutes = (
        app_settings.loki_default_lookback_minutes
        if lookback_minutes is None
        else lookback_minutes
    )
    if resolved_lookback_minutes <= 0:
        raise LokiPollWorkerError("lookback_minutes must be greater than 0.")

    end = normalize_datetime(now or datetime.now(timezone.utc))
    start = end - timedelta(minutes=resolved_lookback_minutes)
    try:
        app_settings.validate_loki_query_window(start, end)
    except ValueError as exc:
        raise LokiPollWorkerError(str(exc)) from exc
    return start, end


def normalize_datetime(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def print_poll_result(result: LokiPollRunResult) -> None:
    print(json.dumps(result.to_dict(), indent=2, sort_keys=True))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Poll a bounded Grafana Cloud Loki window and detect incidents."
    )
    parser.add_argument(
        "--log-connection-id",
        required=True,
        help="ID of the Loki connection to poll.",
    )
    parser.add_argument(
        "--repository-connection-id",
        default=None,
        help="Optional repository connection ID to attach to detected incidents.",
    )
    parser.add_argument(
        "--query",
        default=None,
        help="Optional LogQL query. Defaults to the Loki connection default_query.",
    )
    parser.add_argument(
        "--lookback-minutes",
        type=int,
        default=None,
        help="Polling lookback window. Defaults to LOKI_DEFAULT_LOOKBACK_MINUTES.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum Loki records to process. Defaults to LOKI_DEFAULT_LIMIT.",
    )
    parser.add_argument(
        "--detection-mode",
        default=DETECTION_MODE_QUERY_PLUS_HEURISTICS,
        choices=("query_only", "query_plus_heuristics"),
        help="Detection mode to apply to returned Loki logs.",
    )
    parser.add_argument(
        "--loop",
        action="store_true",
        help="Keep polling until interrupted.",
    )
    parser.add_argument(
        "--interval-seconds",
        type=int,
        default=60,
        help="Delay between polling runs in loop mode.",
    )
    parser.add_argument(
        "--max-iterations",
        type=int,
        default=None,
        help="Optional maximum loop iterations, useful for scripted local checks.",
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.interval_seconds <= 0:
        print("interval_seconds must be greater than 0.", file=sys.stderr)
        return 1
    if args.max_iterations is not None and args.max_iterations <= 0:
        print("max_iterations must be greater than 0.", file=sys.stderr)
        return 1

    init_db()
    runtime_paths = get_runtime_paths(settings.runtime_root)
    runtime_paths.ensure_directories()
    loki_client = LokiQueryClient(settings)
    queue_service = get_queue_service()

    iterations = 0
    while True:
        db = SessionLocal()
        try:
            result = run_loki_poll_once(
                db=db,
                runtime_paths=runtime_paths,
                log_connection_id=args.log_connection_id,
                repository_connection_id=args.repository_connection_id,
                query=args.query,
                lookback_minutes=args.lookback_minutes,
                limit=args.limit,
                detection_mode=args.detection_mode,
                loki_client=loki_client,
                queue_service=queue_service,
                app_settings=settings,
            )
        except LokiPollWorkerError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        finally:
            db.close()

        print_poll_result(result)
        iterations += 1

        if not args.loop:
            return 0
        if args.max_iterations is not None and iterations >= args.max_iterations:
            return 0
        sleep(float(args.interval_seconds))


if __name__ == "__main__":
    raise SystemExit(main())
