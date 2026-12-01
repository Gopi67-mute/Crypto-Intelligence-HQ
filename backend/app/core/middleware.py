"""HTTP middleware: correlation IDs and request logging."""

from __future__ import annotations

import time

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp

from app.core.correlation import (
    CORRELATION_ID_HEADER,
    bind_correlation_id,
    reset_correlation_id,
)
from app.core.logging import get_logger

__all__ = ["CorrelationIdMiddleware", "RequestLoggingMiddleware"]

logger = get_logger(__name__)


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """Attach a correlation ID to every request and return it to the caller.

    An inbound `X-Correlation-ID` is honoured after sanitization, so a trace
    can span the frontend and backend. Anything unacceptable is replaced with
    a server-generated identifier rather than rejected, because a malformed
    trace header is not a reason to fail a request.
    """

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        incoming = request.headers.get(CORRELATION_ID_HEADER)
        correlation_id, token = bind_correlation_id(incoming)
        request.state.correlation_id = correlation_id
        try:
            response = await call_next(request)
        finally:
            reset_correlation_id(token)
        response.headers[CORRELATION_ID_HEADER] = correlation_id
        return response


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Log one structured line per request, with its duration.

    The query string is deliberately **not** logged. Query parameters are a
    common accidental carrier of tokens, and omitting them entirely is a
    stronger guarantee than relying on redaction to catch every shape.
    """

    def __init__(self, app: ASGIApp, *, excluded_paths: frozenset[str] | None = None):
        super().__init__(app)
        # Liveness probes are polled frequently and would otherwise dominate
        # the log.
        self._excluded = excluded_paths or frozenset({"/api/v1/health"})

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        path = request.url.path
        if path in self._excluded:
            return await call_next(request)

        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            duration_ms = (time.perf_counter() - started) * 1000
            # The exception handlers turn this into a response; log it here so
            # the failure is recorded with its timing and correlation ID.
            logger.exception(
                "request_failed",
                http_method=request.method,
                path=path,
                duration_ms=round(duration_ms, 2),
            )
            raise

        duration_ms = (time.perf_counter() - started) * 1000
        logger.info(
            "request_completed",
            http_method=request.method,
            path=path,
            status_code=response.status_code,
            duration_ms=round(duration_ms, 2),
        )
        return response
