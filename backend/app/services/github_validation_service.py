from dataclasses import dataclass
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from app.core.config import settings
from app.schemas.connections import GitHubConnectionCreate


GitHubHttpGet = Callable[[str, dict[str, str], float], int]


@dataclass(frozen=True)
class GitHubValidationError(Exception):
    code: str
    message: str
    field: str | None = None
    http_status_code: int = 422


def validate_github_connection(
    payload: GitHubConnectionCreate,
    *,
    http_get: GitHubHttpGet | None = None,
    api_base_url: str | None = None,
    api_token: str | None = None,
    timeout: float | None = None,
) -> None:
    base_url = (api_base_url or settings.github_api_base_url).rstrip("/")
    token = settings.github_api_token if api_token is None else api_token
    request_timeout = timeout or settings.github_validation_timeout
    getter = http_get or github_http_get

    owner = payload.owner.strip()
    repo = payload.repo.strip()
    branch = payload.default_branch.strip()
    headers = github_headers(token)

    repository_status = request_status(
        getter,
        github_repository_url(base_url, owner, repo),
        headers,
        request_timeout,
    )
    ensure_repository_accessible(repository_status)

    branch_status = request_status(
        getter,
        github_branch_url(base_url, owner, repo, branch),
        headers,
        request_timeout,
    )
    ensure_branch_accessible(branch_status)


def github_headers(api_token: str | None = None) -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "ai-ops-incident-automation",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if api_token:
        headers["Authorization"] = f"Bearer {api_token}"
    return headers


def github_repository_url(base_url: str, owner: str, repo: str) -> str:
    return (
        f"{base_url}/repos/"
        f"{quote(owner, safe='')}/"
        f"{quote(repo, safe='')}"
    )


def github_branch_url(base_url: str, owner: str, repo: str, branch: str) -> str:
    return (
        f"{github_repository_url(base_url, owner, repo)}/branches/"
        f"{quote(branch, safe='')}"
    )


def request_status(
    http_get: GitHubHttpGet,
    url: str,
    headers: dict[str, str],
    timeout: float,
) -> int:
    try:
        return http_get(url, headers, timeout)
    except GitHubValidationError:
        raise
    except (OSError, TimeoutError, URLError) as exc:
        raise GitHubValidationError(
            code="github_validation_unavailable",
            message="GitHub validation is unavailable. Check network access and try again.",
            http_status_code=503,
        ) from exc


def ensure_repository_accessible(status_code: int) -> None:
    if 200 <= status_code < 300:
        return
    if status_code == 404:
        raise GitHubValidationError(
            code="github_repository_not_found",
            message="GitHub repository was not found or is not accessible.",
            field="repo",
        )
    if status_code in {401, 403}:
        raise GitHubValidationError(
            code="github_repository_access_denied",
            message=(
                "GitHub rejected repository validation. Configure a valid GitHub "
                "token or use an accessible repository."
            ),
            field="repo",
        )
    raise GitHubValidationError(
        code="github_validation_unavailable",
        message="GitHub repository validation returned an unexpected response.",
        http_status_code=503,
    )


def ensure_branch_accessible(status_code: int) -> None:
    if 200 <= status_code < 300:
        return
    if status_code == 404:
        raise GitHubValidationError(
            code="github_branch_not_found",
            message="GitHub branch was not found or is not accessible.",
            field="default_branch",
        )
    if status_code in {401, 403}:
        raise GitHubValidationError(
            code="github_branch_access_denied",
            message=(
                "GitHub rejected branch validation. Configure a valid GitHub "
                "token or use an accessible branch."
            ),
            field="default_branch",
        )
    raise GitHubValidationError(
        code="github_validation_unavailable",
        message="GitHub branch validation returned an unexpected response.",
        http_status_code=503,
    )


def github_http_get(
    url: str,
    headers: dict[str, str],
    timeout: float,
) -> int:
    request = Request(url, headers=headers, method="GET")
    try:
        with urlopen(request, timeout=timeout) as response:
            return response.status
    except HTTPError as exc:
        return exc.code
