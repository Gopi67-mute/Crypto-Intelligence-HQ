"""Structured logging with secret redaction.

Two redaction passes run on every line, including lines emitted by third-party
libraries such as uvicorn:

1. **By key name**, as a structlog processor -- any event field whose key looks
   like a credential has its value replaced.

2. **By value**, on the fully rendered output string -- every secret loaded
   from configuration is scrubbed from the final text.

Pass 2 operates last, on the rendered line, which is what makes it reliable: it
catches secrets inside exception tracebacks, inside messages formatted by
libraries that know nothing about this module, and inside provider error bodies
that happen to echo a request header. A credential cannot reach the log by
taking an unexpected route, because the scrub is driven by the secret's value
rather than by where it appeared.

AGENTS.md sec. 5: never log secrets or sensitive authorization material.
"""

from __future__ import annotations

import logging
import logging.config
import sys
from typing import Any, Final

import structlog
from structlog.types import EventDict, Processor, WrappedLogger

from app.core.config import LogFormat, LogLevel
from app.core.secrets import redact_value, secret_registry

__all__ = [
    "configure_logging",
    "get_logger",
    "is_logging_configured",
]

# Third-party loggers that are either duplicative or too chatty at INFO.
_NOISY_LOGGERS: Final[dict[str, int]] = {
    # uvicorn.access is replaced by this application's own request logging,
    # which includes the correlation ID.
    "uvicorn.access": logging.WARNING,
    "uvicorn.error": logging.INFO,
    "asyncio": logging.WARNING,
    "multipart": logging.WARNING,
}

_configured = False


def is_logging_configured() -> bool:
    """Whether `configure_logging` has run in this process."""
    return _configured


def _redact_processor(
    _logger: WrappedLogger,
    _method_name: str,
    event_dict: EventDict,
) -> EventDict:
    """Redact credential-looking fields anywhere in the event."""
    redacted = redact_value(event_dict)
    # `redact_value` returns a plain dict for mappings; structlog requires a
    # mutable mapping back.
    return dict(redacted) if isinstance(redacted, dict) else event_dict


class _ScrubbingFormatter(structlog.stdlib.ProcessorFormatter):
    """A ProcessorFormatter that scrubs registered secrets from its output.

    Overriding `format` is deliberate: it is the single point every log line
    passes through, whatever produced it, so no caller can bypass the scrub.
    """

    def format(self, record: logging.LogRecord) -> str:
        rendered = super().format(record)
        return secret_registry.scrub(rendered)


def _shared_processors() -> list[Processor]:
    """Processors applied to this application's and foreign log records alike."""
    return [
        # Correlation ID and any other context-bound values.
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.UnicodeDecoder(),
        # Redaction by key name. Placed last so it sees every field the
        # preceding processors added.
        _redact_processor,
    ]


def configure_logging(
    *,
    level: LogLevel | str = LogLevel.INFO,
    log_format: LogFormat | str = LogFormat.JSON,
    stream: Any | None = None,
    force: bool = True,
) -> None:
    """Configure structlog and the standard library's logging together.

    Routing stdlib logging through structlog means uvicorn's output is
    structured and, critically, passes through the same redaction.

    Args:
        level: minimum level to emit.
        log_format: `json` for machine-readable output, `console` for
            human-readable local development.
        stream: output stream; defaults to stderr.
        force: replace any existing root handlers. Tests rely on this.
    """
    global _configured

    resolved_level = LogLevel(str(level).upper())
    resolved_format = LogFormat(str(log_format).lower())
    numeric_level = getattr(logging, resolved_level.value)

    shared = _shared_processors()

    structlog.configure(
        processors=[
            *shared,
            # Hands the event off to the stdlib formatter below.
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    renderer: Processor
    if resolved_format is LogFormat.JSON:
        renderer = structlog.processors.JSONRenderer()
    else:
        renderer = structlog.dev.ConsoleRenderer(colors=stream is None)

    formatter = _ScrubbingFormatter(
        # Applied to records from libraries that do not use structlog.
        foreign_pre_chain=shared,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            # Render exceptions before the final scrub, so traceback text is
            # scrubbed too.
            structlog.processors.format_exc_info,
            renderer,
        ],
    )

    handler = logging.StreamHandler(stream or sys.stderr)
    handler.setFormatter(formatter)

    root = logging.getLogger()
    if force:
        for existing in list(root.handlers):
            root.removeHandler(existing)
    root.addHandler(handler)
    root.setLevel(numeric_level)

    for logger_name, logger_level in _NOISY_LOGGERS.items():
        logging.getLogger(logger_name).setLevel(max(logger_level, numeric_level))

    # Uvicorn installs its own handlers; let records propagate to ours instead
    # so they are structured and scrubbed.
    for logger_name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uvicorn_logger = logging.getLogger(logger_name)
        uvicorn_logger.handlers.clear()
        uvicorn_logger.propagate = True

    _configured = True


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    """Return a bound structlog logger.

    Safe to call before `configure_logging`; structlog applies the
    configuration lazily on first use.
    """
    return structlog.stdlib.get_logger(name) if name else structlog.stdlib.get_logger()
