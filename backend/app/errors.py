"""Application exceptions and FastAPI error-envelope handlers."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


def error_envelope(
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the standard API error envelope."""
    return {
        "error": {
            "code": code,
            "message": message,
            "details": {} if details is None else details,
        }
    }


class AppError(Exception):
    """Base class for domain and HTTP errors rendered in the standard envelope."""

    status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR
    code: str = "internal_error"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        status_code: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        self.details: dict[str, Any] = {} if details is None else details


class UnauthorizedError(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    code = "unauthorized"

    def __init__(
        self, message: str = "A valid bearer token is required.", *, code: str | None = None
    ) -> None:
        super().__init__(message, code=code)


class NotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "not_found"

    def __init__(self, message: str = "Resource not found.") -> None:
        super().__init__(message)


class RevisionConflictError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "revision_conflict"

    def __init__(
        self,
        current_revision: int,
        message: str = "The event changed elsewhere.",
    ) -> None:
        super().__init__(message, details={"currentRevision": current_revision})
        self.current_revision = current_revision


class LimitExceededError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "limit_exceeded"

    def __init__(self, limit: str, max_value: int, actual: int, message: str) -> None:
        super().__init__(
            message,
            details={"limit": limit, "max": max_value, "actual": actual},
        )


class PayloadTooLargeError(AppError):
    status_code = status.HTTP_413_CONTENT_TOO_LARGE
    code = "payload_too_large"

    def __init__(
        self,
        message: str = "Payload exceeds the allowed size.",
        max_bytes: int | None = None,
    ) -> None:
        details = {"maxBytes": max_bytes} if max_bytes is not None else {}
        super().__init__(message, details=details)


class PreconditionRequiredError(AppError):
    status_code = status.HTTP_428_PRECONDITION_REQUIRED
    code = "precondition_required"

    def __init__(self, message: str = "If-Match is required.") -> None:
        super().__init__(message)


class RequestFieldValidationError(AppError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "validation_error"

    def __init__(self, path: str, message: str) -> None:
        super().__init__(
            "Request validation failed.",
            details={"fields": [{"path": path, "message": message}]},
        )


class PlanGenerationUnavailableError(AppError):
    status_code = status.HTTP_501_NOT_IMPLEMENTED
    code = "plan_generation_unavailable"

    def __init__(self, message: str = "Plan generation arrives in the next phase.") -> None:
        super().__init__(message)


class SeatingConstraintsError(AppError):
    """The available chairs cannot satisfy mandatory seating rules."""

    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "validation_error"


class SeatingSearchTimeoutError(AppError):
    """The solver could not find a complete valid plan within its time limit."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "plan_generation_unavailable"


def _format_loc(loc: tuple[Any, ...]) -> str:
    parts = [p for p in loc if p not in ("body", "query", "path", "header")]
    if not parts:
        return "request"
    out = ""
    for part in parts:
        if isinstance(part, int):
            out += f"[{part}]"
        elif out:
            out += f".{part}"
        else:
            out = str(part)
    return out


def register_exception_handlers(app: FastAPI) -> None:
    """Register global exception handlers producing the contract error envelope."""
    from app.repo.base import ConditionFailed

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=error_envelope(exc.code, exc.message, exc.details),
        )

    @app.exception_handler(ConditionFailed)
    async def handle_condition_failed(_request: Request, exc: ConditionFailed) -> JSONResponse:
        code = {
            "cluster_full": "cluster_full",
            "cluster_closed": "cluster_closed",
            "already_in_cluster": "already_in_cluster",
            "member_of_other_cluster": "member_of_other_cluster",
        }.get(exc.reason or "", "condition_failed")
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content=error_envelope(code, exc.message, {}),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        fields = [
            {
                "path": _format_loc(tuple(err.get("loc", ()))),
                "message": str(err.get("msg", "Invalid value.")),
            }
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content=error_envelope(
                "validation_error",
                "Request validation failed.",
                {"fields": fields},
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        _request: Request,
        exc: StarletteHTTPException,
    ) -> JSONResponse:
        if exc.status_code == status.HTTP_404_NOT_FOUND:
            return JSONResponse(
                status_code=status.HTTP_404_NOT_FOUND,
                content=error_envelope("not_found", "Not found.", {}),
            )
        if exc.status_code == status.HTTP_401_UNAUTHORIZED:
            return JSONResponse(
                status_code=status.HTTP_401_UNAUTHORIZED,
                content=error_envelope("unauthorized", str(exc.detail or "Unauthorized."), {}),
            )
        if exc.status_code == status.HTTP_413_CONTENT_TOO_LARGE:
            return JSONResponse(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                content=error_envelope(
                    "payload_too_large",
                    str(exc.detail or "Payload exceeds the allowed size."),
                    {},
                ),
            )
        code = "internal_error" if exc.status_code >= 500 else "validation_error"
        message = (
            "An internal server error occurred."
            if exc.status_code >= 500
            else str(exc.detail or "Request error.")
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=error_envelope(code, message, {}),
        )

    @app.exception_handler(Exception)
    async def handle_unhandled_exception(_request: Request, _exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=error_envelope(
                "internal_error",
                "An internal server error occurred.",
                {},
            ),
        )
