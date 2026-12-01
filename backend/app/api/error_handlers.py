"""Exception handlers and the single error-response envelope.

Every error the API returns has the same shape, so clients never branch on
response structure (specification sec. 9):

    {
      "error": {"code": "...", "message": "...", "details": {...}},
      "correlation_id": "..."
    }

Two safety properties:

* An unexpected exception returns a generic message. Internal detail -- which
  may name a host, a query or a credential -- is logged, never returned.
* Validation errors report the field and the rule that failed, but not the
  submitted value, which may itself be a secret.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError as FastAPIValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.correlation import get_correlation_id
from app.core.errors import AppError, ErrorCode
from app.core.logging import get_logger

__all__ = ["ErrorEnvelope", "register_exception_handlers"]

logger = get_logger(__name__)


class ErrorDetail(BaseModel):
    code: str = Field(description="Stable, machine-readable error code.")
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class ErrorEnvelope(BaseModel):
    """The response body for every error returned by this API."""

    error: ErrorDetail
    correlation_id: str | None = Field(
        default=None,
        description="Identifier correlating this response with server logs.",
    )


def _envelope(
    *,
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return ErrorEnvelope(
        error=ErrorDetail(code=code, message=message, details=details or {}),
        correlation_id=get_correlation_id(),
    ).model_dump(mode="json")


def register_exception_handlers(app: FastAPI) -> None:
    """Install handlers covering every error path out of the application."""

    @app.exception_handler(AppError)
    async def _handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        """Deliberate application errors."""
        log = logger.warning if exc.http_status < 500 else logger.error
        log(
            "app_error",
            error_code=exc.code,
            error_type=type(exc).__name__,
            http_status=exc.http_status,
            # exc.message is safe to log; it is constructed by this codebase.
            error_message=exc.message,
        )
        return JSONResponse(
            status_code=exc.http_status,
            content=_envelope(
                code=exc.code,
                # Falls back to a generic message when the error is not marked
                # safe to expose.
                message=exc.public_message(),
                details=exc.details if exc.safe_to_expose else {},
            ),
        )

    @app.exception_handler(FastAPIValidationError)
    async def _handle_validation_error(
        _request: Request,
        exc: FastAPIValidationError,
    ) -> JSONResponse:
        """Request validation failures, reported without echoing input."""
        fields = [
            {
                "location": ".".join(str(part) for part in error["loc"]),
                "problem": error["msg"],
                "type": error["type"],
            }
            for error in exc.errors()
        ]
        logger.info("request_validation_failed", field_count=len(fields))
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content=_envelope(
                code=ErrorCode.VALIDATION_FAILED,
                message="Request validation failed.",
                # `fields` carries locations and rules only. The submitted
                # values are intentionally omitted: an invalid value may be a
                # credential, and echoing it would place it in client logs.
                details={"fields": fields},
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def _handle_http_exception(
        _request: Request,
        exc: StarletteHTTPException,
    ) -> JSONResponse:
        """Framework-raised HTTP errors, e.g. 404 and 405."""
        code_by_status = {
            status.HTTP_401_UNAUTHORIZED: ErrorCode.UNAUTHORIZED,
            status.HTTP_403_FORBIDDEN: ErrorCode.FORBIDDEN,
            status.HTTP_404_NOT_FOUND: ErrorCode.NOT_FOUND,
            status.HTTP_409_CONFLICT: ErrorCode.CONFLICT,
            status.HTTP_429_TOO_MANY_REQUESTS: ErrorCode.RATE_LIMITED,
            status.HTTP_503_SERVICE_UNAVAILABLE: ErrorCode.SERVICE_UNAVAILABLE,
        }
        code = code_by_status.get(
            exc.status_code,
            ErrorCode.INTERNAL_ERROR
            if exc.status_code >= 500
            else ErrorCode.VALIDATION_FAILED,
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=_envelope(code=code, message=str(exc.detail)),
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(Exception)
    async def _handle_unexpected(_request: Request, exc: Exception) -> JSONResponse:
        """Anything not anticipated.

        The exception is logged with its traceback -- where the secret scrubber
        also applies -- and the client receives a generic message.
        """
        logger.exception("unhandled_exception", error_type=type(exc).__name__)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_envelope(
                code=ErrorCode.INTERNAL_ERROR,
                message="An internal error occurred.",
            ),
        )
