from typing import Any

from fastapi import Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


def normalize_error_detail(detail: Any, fallback_code: str) -> dict[str, Any]:
    if isinstance(detail, dict):
        code = detail.get("code")
        message = detail.get("message")
        normalized = {
            "code": code if isinstance(code, str) and code else fallback_code,
            "message": message if isinstance(message, str) and message else fallback_code,
        }
        for key, value in detail.items():
            if key not in normalized:
                normalized[key] = value
        return normalized

    if isinstance(detail, str) and detail:
        return {
            "code": fallback_code,
            "message": detail,
        }

    return {
        "code": fallback_code,
        "message": fallback_code,
    }


async def http_exception_handler(
    request: Request,
    exc: StarletteHTTPException,
) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "detail": normalize_error_detail(
                exc.detail,
                fallback_code="http_error",
            )
        },
        headers=getattr(exc, "headers", None),
    )


async def validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    fields = []
    for error in exc.errors():
        fields.append(
            {
                "loc": list(error.get("loc", [])),
                "message": str(error.get("msg", "Invalid value.")),
                "type": str(error.get("type", "value_error")),
            }
        )

    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "detail": {
                "code": "request_validation_failed",
                "message": "Request validation failed.",
                "fields": fields,
            }
        },
    )


async def unhandled_exception_handler(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "detail": {
                "code": "internal_server_error",
                "message": "Internal server error.",
            }
        },
    )


def register_error_handlers(app) -> None:
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)
