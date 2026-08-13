from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.runtime_paths import RuntimePaths, get_runtime_paths
from app.db.session import get_db
from app.repositories.guardrails import RepositoryAccessError
from app.repositories.inspection import (
    RepositoryInspectionError,
    inspect_repository,
    list_files,
    read_file,
    search_text,
)
from app.schemas.repositories import (
    RepositoryFileContentResponse,
    RepositoryFileEntryResponse,
    RepositoryInspectionSummaryResponse,
    RepositorySearchMatchResponse,
)
from app.services.connection_service import get_github_connection

router = APIRouter(
    prefix=f"/api/{settings.api_version}/repos",
    tags=["repo-inspection"],
)


def get_request_runtime_paths() -> RuntimePaths:
    return get_runtime_paths(settings.runtime_root)


def commit_sha_from_snapshot_ref(snapshot_ref: str) -> str | None:
    return None if snapshot_ref == "current" else snapshot_ref


def _not_found(resource_name: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={
            "code": "resource_not_found",
            "message": f"{resource_name} was not found.",
        },
    )


def _bad_request(message: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail={
            "code": "invalid_repository_inspection_request",
            "message": message,
        },
    )


def _inspection_error(exc: RepositoryInspectionError) -> HTTPException:
    message = str(exc)
    if "not found" in message or "does not exist" in message:
        return _not_found("Repository snapshot")
    return _bad_request(message)


def _ensure_repository_exists(db: Session, repo_id: str) -> None:
    if get_github_connection(db, repo_id) is None:
        raise _not_found("Repository connection")


@router.get(
    "/{repo_id}/snapshots/{snapshot_ref}/files",
    response_model=list[RepositoryFileEntryResponse],
)
def list_repository_files_endpoint(
    repo_id: str,
    snapshot_ref: str,
    path: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=5000)] = 1000,
    db: Session = Depends(get_db),
    runtime_paths: RuntimePaths = Depends(get_request_runtime_paths),
) -> list[RepositoryFileEntryResponse]:
    _ensure_repository_exists(db, repo_id)
    try:
        return list_files(
            db,
            runtime_paths,
            repo_id,
            commit_sha=commit_sha_from_snapshot_ref(snapshot_ref),
            path=path,
            limit=limit,
        )
    except RepositoryAccessError as exc:
        raise _bad_request(str(exc)) from exc
    except RepositoryInspectionError as exc:
        raise _inspection_error(exc) from exc


@router.get(
    "/{repo_id}/snapshots/{snapshot_ref}/files/{file_path:path}",
    response_model=RepositoryFileContentResponse,
)
def read_repository_file_endpoint(
    repo_id: str,
    snapshot_ref: str,
    file_path: str,
    max_bytes: Annotated[int, Query(ge=1, le=10_000_000)] = 1_000_000,
    db: Session = Depends(get_db),
    runtime_paths: RuntimePaths = Depends(get_request_runtime_paths),
) -> RepositoryFileContentResponse:
    _ensure_repository_exists(db, repo_id)
    try:
        return read_file(
            db,
            runtime_paths,
            repo_id,
            Path(file_path),
            commit_sha=commit_sha_from_snapshot_ref(snapshot_ref),
            max_bytes=max_bytes,
        )
    except RepositoryAccessError as exc:
        raise _bad_request(str(exc)) from exc
    except RepositoryInspectionError as exc:
        raise _inspection_error(exc) from exc


@router.get(
    "/{repo_id}/snapshots/{snapshot_ref}/search",
    response_model=list[RepositorySearchMatchResponse],
)
def search_repository_text_endpoint(
    repo_id: str,
    snapshot_ref: str,
    q: Annotated[str, Query(min_length=1)],
    include_globs: Annotated[list[str] | None, Query()] = None,
    exclude_globs: Annotated[list[str] | None, Query()] = None,
    max_results: Annotated[int, Query(ge=1, le=1000)] = 100,
    db: Session = Depends(get_db),
    runtime_paths: RuntimePaths = Depends(get_request_runtime_paths),
) -> list[RepositorySearchMatchResponse]:
    _ensure_repository_exists(db, repo_id)
    try:
        return search_text(
            db,
            runtime_paths,
            repo_id,
            q,
            commit_sha=commit_sha_from_snapshot_ref(snapshot_ref),
            include_globs=include_globs,
            exclude_globs=exclude_globs,
            max_results=max_results,
        )
    except RepositoryAccessError as exc:
        raise _bad_request(str(exc)) from exc
    except RepositoryInspectionError as exc:
        raise _inspection_error(exc) from exc


@router.get(
    "/{repo_id}/snapshots/{snapshot_ref}/inspect",
    response_model=RepositoryInspectionSummaryResponse,
)
def inspect_repository_endpoint(
    repo_id: str,
    snapshot_ref: str,
    db: Session = Depends(get_db),
    runtime_paths: RuntimePaths = Depends(get_request_runtime_paths),
) -> RepositoryInspectionSummaryResponse:
    _ensure_repository_exists(db, repo_id)
    try:
        return inspect_repository(
            db,
            runtime_paths,
            repo_id,
            commit_sha=commit_sha_from_snapshot_ref(snapshot_ref),
        )
    except RepositoryAccessError as exc:
        raise _bad_request(str(exc)) from exc
    except RepositoryInspectionError as exc:
        raise _inspection_error(exc) from exc
