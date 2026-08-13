from pydantic import BaseModel, ConfigDict


class ApiErrorDetail(BaseModel):
    code: str
    message: str


class ApiErrorResponse(BaseModel):
    detail: ApiErrorDetail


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

