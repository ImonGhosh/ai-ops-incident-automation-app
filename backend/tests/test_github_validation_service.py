import pytest

from app.schemas.connections import GitHubConnectionCreate
from app.services.github_validation_service import (
    GitHubValidationError,
    github_headers,
    validate_github_connection,
)


def build_payload(branch: str = "main") -> GitHubConnectionCreate:
    return GitHubConnectionCreate(
        name="Demo Repository",
        owner="owner-name",
        repo="repo_name",
        default_branch=branch,
    )


def test_validate_github_connection_checks_repository_and_branch():
    calls = []

    def fake_get(url: str, headers: dict[str, str], timeout: float) -> int:
        calls.append((url, headers, timeout))
        return 200

    validate_github_connection(
        build_payload(branch="feature/test"),
        http_get=fake_get,
        api_base_url="https://github.example/api",
        api_token="github-token",
        timeout=3.0,
    )

    assert [call[0] for call in calls] == [
        "https://github.example/api/repos/owner-name/repo_name",
        "https://github.example/api/repos/owner-name/repo_name/branches/feature%2Ftest",
    ]
    assert calls[0][1]["Authorization"] == "Bearer github-token"
    assert calls[0][2] == 3.0


def test_validate_github_connection_rejects_missing_repository():
    calls = []

    def fake_get(url: str, headers: dict[str, str], timeout: float) -> int:
        calls.append(url)
        return 404

    with pytest.raises(GitHubValidationError) as error:
        validate_github_connection(
            build_payload(),
            http_get=fake_get,
            api_base_url="https://github.example/api",
        )

    assert error.value.code == "github_repository_not_found"
    assert error.value.field == "repo"
    assert calls == ["https://github.example/api/repos/owner-name/repo_name"]


def test_validate_github_connection_rejects_missing_branch():
    responses = iter([200, 404])

    def fake_get(url: str, headers: dict[str, str], timeout: float) -> int:
        return next(responses)

    with pytest.raises(GitHubValidationError) as error:
        validate_github_connection(
            build_payload(branch="missing"),
            http_get=fake_get,
            api_base_url="https://github.example/api",
        )

    assert error.value.code == "github_branch_not_found"
    assert error.value.field == "default_branch"


def test_validate_github_connection_rejects_denied_access():
    def fake_get(url: str, headers: dict[str, str], timeout: float) -> int:
        return 403

    with pytest.raises(GitHubValidationError) as error:
        validate_github_connection(
            build_payload(),
            http_get=fake_get,
            api_base_url="https://github.example/api",
        )

    assert error.value.code == "github_repository_access_denied"
    assert error.value.field == "repo"


def test_validate_github_connection_reports_transport_failure():
    def fake_get(url: str, headers: dict[str, str], timeout: float) -> int:
        raise OSError("network unavailable")

    with pytest.raises(GitHubValidationError) as error:
        validate_github_connection(
            build_payload(),
            http_get=fake_get,
            api_base_url="https://github.example/api",
        )

    assert error.value.code == "github_validation_unavailable"
    assert error.value.field is None
    assert error.value.http_status_code == 503


def test_github_headers_omit_authorization_without_token():
    headers = github_headers()

    assert "Authorization" not in headers
    assert headers["Accept"] == "application/vnd.github+json"
