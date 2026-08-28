from typing import Any

from pydantic import BaseModel, ConfigDict


class ApiFieldError(BaseModel):
    loc: list[str | int]
    message: str
    type: str


class ApiErrorDetail(BaseModel):
    model_config = ConfigDict(extra="allow")

    code: str
    message: str
    fields: list[ApiFieldError] | None = None


class ApiErrorResponse(BaseModel):
    detail: ApiErrorDetail | dict[str, Any]


class OrmModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class HealthResponse(BaseModel):
    status: str
    service: str
    environment: str


class ReadinessChecks(BaseModel):
    database: str
    runtime_directories: str


class ReadinessResponse(BaseModel):
    status: str
    service: str
    environment: str
    checks: ReadinessChecks


class VersionResponse(BaseModel):
    app_name: str
    app_version: str
    environment: str
    api_version: str
