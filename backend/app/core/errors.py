"""Typed application exceptions and the single error-response envelope.

Design rules:

* Every error returned by the API has the same shape, so clients never have to
  guess (specification sec. 9).
* Error messages are safe to show: they never embed secrets, credentials or
  raw provider payloads.
* Configuration and safety failures are distinct types, because they must
  prevent startup rather than return a response.
"""

from __future__ import annotations

from typing import Any

__all__ = [
    "AppError",
    "ConfigurationError",
    "ConflictError",
    "ErrorCode",
    "ForbiddenError",
    "NotFoundError",
    "RateLimitedError",
    "RequestValidationError",
    "ServiceUnavailableError",
    "UnauthorizedError",
    "UnsafeConfigurationError",
    "UpstreamError",
]


class ErrorCode:
    """Stable, machine-readable error codes.

    These are part of the API contract. Values are never reused for a
    different meaning once published.
    """

    # Client errors
    VALIDATION_FAILED = "validation_failed"
    UNAUTHORIZED = "unauthorized"
    FORBIDDEN = "forbidden"
    NOT_FOUND = "not_found"
    CONFLICT = "conflict"
    RATE_LIMITED = "rate_limited"

    # Server / infrastructure errors
    INTERNAL_ERROR = "internal_error"
    SERVICE_UNAVAILABLE = "service_unavailable"
    UPSTREAM_ERROR = "upstream_error"

    # Startup / configuration errors (never returned over HTTP)
    CONFIGURATION_INVALID = "configuration_invalid"
    UNSAFE_CONFIGURATION = "unsafe_configuration"


class AppError(Exception):
    """Base class for every deliberate application error.

    Subclasses set `code` and `http_status`. `details` carries structured,
    non-sensitive context for the client; it must never contain credentials.
    """

    code: str = ErrorCode.INTERNAL_ERROR
    http_status: int = 500
    # When False, the message is replaced by a generic one before being sent
    # to a client, so internal detail cannot leak through an error body.
    safe_to_expose: bool = True

    def __init__(
        self,
        message: str,
        *,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.details: dict[str, Any] = details or {}

    def public_message(self) -> str:
        """The message safe to return to an API client."""
        if self.safe_to_expose:
            return self.message
        return "An internal error occurred."

    def __repr__(self) -> str:
        return f"{type(self).__name__}(code={self.code!r}, message={self.message!r})"


# ---------------------------------------------------------------------------
# Startup / configuration failures
#
# These are raised before the application is serving and are never converted
# into an HTTP response. They exist to stop the process.
# ---------------------------------------------------------------------------


class ConfigurationError(AppError):
    """Configuration is missing, malformed or internally inconsistent.

    Raised during startup validation. The application must not start.
    """

    code = ErrorCode.CONFIGURATION_INVALID
    http_status = 500
    safe_to_expose = False


class UnsafeConfigurationError(ConfigurationError):
    """Configuration requests a mode this application refuses to operate in.

    This is the fail-closed guard for live execution. It is a distinct type so
    that it can never be caught accidentally by a generic configuration
    handler, and so tests can assert on it precisely.

    AGENTS.md sec. 2 rule 1 and specification sec. 11: live execution must not
    be enabled by changing an ordinary configuration value. Rather than
    honouring such a value, startup validation raises this.
    """

    code = ErrorCode.UNSAFE_CONFIGURATION
    http_status = 500
    safe_to_expose = False


# ---------------------------------------------------------------------------
# Request-time failures
# ---------------------------------------------------------------------------


class RequestValidationError(AppError):
    """Input failed validation."""

    code = ErrorCode.VALIDATION_FAILED
    http_status = 422


class UnauthorizedError(AppError):
    """Caller is not authenticated."""

    code = ErrorCode.UNAUTHORIZED
    http_status = 401


class ForbiddenError(AppError):
    """Caller is authenticated but not permitted.

    Used for approval authority: only the configured owner may approve.
    """

    code = ErrorCode.FORBIDDEN
    http_status = 403


class NotFoundError(AppError):
    """Requested resource does not exist."""

    code = ErrorCode.NOT_FOUND
    http_status = 404


class ConflictError(AppError):
    """Request conflicts with current state.

    Used for duplicate approvals and already-consumed tokens.
    """

    code = ErrorCode.CONFLICT
    http_status = 409


class RateLimitedError(AppError):
    """Caller exceeded a rate limit."""

    code = ErrorCode.RATE_LIMITED
    http_status = 429


class ServiceUnavailableError(AppError):
    """A required component is unavailable, so the request fails closed.

    Raised when a dependency the request genuinely needs (database, Redis,
    risk service) cannot be reached. Per specification sec. 7 an unavailable
    required component blocks the operation rather than proceeding on
    assumptions.
    """

    code = ErrorCode.SERVICE_UNAVAILABLE
    http_status = 503


class UpstreamError(AppError):
    """An external provider failed or returned something unusable.

    The provider's raw response is never forwarded to the client, because it
    may echo request headers or credentials.
    """

    code = ErrorCode.UPSTREAM_ERROR
    http_status = 502
    safe_to_expose = False
