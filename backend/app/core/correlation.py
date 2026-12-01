"""Correlation IDs.

Every inbound request gets an identifier that appears on each log line it
produces and is returned in the response. This is what makes it possible to
reconstruct, after the fact, exactly what a single request did -- a
prerequisite for the auditability the specification requires (sec. 13).

The identifier is held in a `ContextVar`, so it follows the request across
`await` boundaries without being threaded through every function signature.
"""

from __future__ import annotations

import uuid
from contextvars import ContextVar, Token
from typing import Final

import structlog

__all__ = [
    "CORRELATION_ID_HEADER",
    "bind_correlation_id",
    "get_correlation_id",
    "new_correlation_id",
    "reset_correlation_id",
]

CORRELATION_ID_HEADER: Final[str] = "X-Correlation-ID"

_correlation_id: ContextVar[str | None] = ContextVar(
    "correlation_id",
    default=None,
)

# A client-supplied value longer than this is replaced rather than trusted, so
# a caller cannot inflate log lines with arbitrary content.
MAX_CORRELATION_ID_LENGTH: Final[int] = 64


def new_correlation_id() -> str:
    """Generate a fresh correlation identifier."""
    return uuid.uuid4().hex


def _sanitize(value: str) -> str | None:
    """Accept a client-supplied correlation ID only if it is benign.

    Client input reaches log output, so it must not carry newlines (log
    forging) or unbounded length. Rejected values cause a server-generated ID
    to be used instead.
    """
    candidate = value.strip()
    if not candidate or len(candidate) > MAX_CORRELATION_ID_LENGTH:
        return None
    if not all(char.isalnum() or char in "-_" for char in candidate):
        return None
    return candidate


def bind_correlation_id(value: str | None = None) -> tuple[str, Token[str | None]]:
    """Set the correlation ID for the current context and bind it to logging.

    Returns the identifier in use and a token for `reset_correlation_id`. A
    supplied value is sanitized; anything unacceptable is replaced with a
    freshly generated identifier.
    """
    correlation_id = (_sanitize(value) if value else None) or new_correlation_id()
    token = _correlation_id.set(correlation_id)
    structlog.contextvars.bind_contextvars(correlation_id=correlation_id)
    return correlation_id, token


def get_correlation_id() -> str | None:
    """The correlation ID for the current context, if one is set."""
    return _correlation_id.get()


def reset_correlation_id(token: Token[str | None]) -> None:
    """Restore the previous correlation ID and clear the logging binding."""
    _correlation_id.reset(token)
    structlog.contextvars.unbind_contextvars("correlation_id")
