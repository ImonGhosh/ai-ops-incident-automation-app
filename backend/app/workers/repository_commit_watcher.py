import argparse
from collections.abc import Callable, Sequence
import json
import sys
import time

from sqlalchemy.orm import Session

from app.db.init_db import init_db
from app.db.session import SessionLocal
from app.repositories.git_client import LocalGitClient
from app.services.connection_service import get_github_connection
from app.services.queue_service import get_queue_service
from app.services.repository_commit_watcher_service import (
    RepositoryCloneUrlBuilder,
    RepositoryCommitWatcherRunResult,
    RepositoryRemoteHeadClient,
    RepositorySyncQueue,
    WATCH_STATUS_NO_REPOSITORY,
    RepositoryCommitWatchResult,
    resolve_active_repository_connection,
    scan_repository_connection,
)
from app.services.repository_sync_service import build_default_clone_url


class RepositoryCommitWatcherError(RuntimeError):
    """Raised when the local repository commit watcher cannot complete."""


def run_repository_commit_watch_once(
    *,
    db: Session,
    repository_id: str | None = None,
    git_client: RepositoryRemoteHeadClient | None = None,
    queue_service: RepositorySyncQueue | None = None,
    clone_url_builder: RepositoryCloneUrlBuilder = build_default_clone_url,
) -> RepositoryCommitWatcherRunResult:
    repository = (
        get_github_connection(db, repository_id)
        if repository_id is not None
        else resolve_active_repository_connection(db)
    )

    if repository is None:
        if repository_id is not None:
            raise RepositoryCommitWatcherError(
                f"Repository connection was not found: {repository_id}"
            )
        return RepositoryCommitWatcherRunResult(
            checked_count=0,
            results=[
                RepositoryCommitWatchResult(
                    status=WATCH_STATUS_NO_REPOSITORY,
                    error_message=(
                        "No configured GitHub repository connection was found."
                    ),
                )
            ],
        )

    result = scan_repository_connection(
        db,
        repository,
        git_client=git_client,
        clone_url_builder=clone_url_builder,
        queue_service=queue_service,
    )
    return RepositoryCommitWatcherRunResult(
        checked_count=1,
        results=[result],
    )


def print_worker_result(result: RepositoryCommitWatcherRunResult) -> None:
    print(json.dumps(result.to_dict(), indent=2, sort_keys=True))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Watch the configured repository for new branch commits."
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run one repository commit scan and exit.",
    )
    parser.add_argument(
        "--interval-seconds",
        type=int,
        default=60,
        help="Delay between polling scans when --once is not supplied.",
    )
    parser.add_argument(
        "--repository-id",
        default=None,
        help="Optional repository connection ID override for focused testing.",
    )
    parser.add_argument(
        "--max-iterations",
        type=int,
        default=None,
        help="Optional polling iteration limit for scripted local checks.",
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
    git_client = LocalGitClient()
    queue_service = get_queue_service()

    iterations = 0
    try:
        while True:
            db = SessionLocal()
            try:
                result = run_repository_commit_watch_once(
                    db=db,
                    repository_id=args.repository_id,
                    git_client=git_client,
                    queue_service=queue_service,
                )
            except RepositoryCommitWatcherError as exc:
                print(str(exc), file=sys.stderr)
                return 1
            finally:
                db.close()

            print_worker_result(result)
            iterations += 1

            if args.once:
                return 0
            if args.max_iterations is not None and iterations >= args.max_iterations:
                return 0
            sleep(float(args.interval_seconds))
    except KeyboardInterrupt:
        print("Repository commit watcher stopped.", file=sys.stderr)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
