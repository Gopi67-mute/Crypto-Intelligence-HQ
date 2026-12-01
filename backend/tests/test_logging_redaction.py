"""End-to-end logging: structure, correlation IDs, and secret redaction.

These tests read the text the logging handler actually emitted, not the log
record before formatting. Redaction happens in the formatter, so only the
emitted text proves a secret was removed.
"""

from __future__ import annotations

import io
import json
import logging
from collections.abc import Callable
from typing import Any

import pytest

from app.core.config import Settings
from app.core.correlation import bind_correlation_id, reset_correlation_id
from app.core.logging import configure_logging, get_logger
from app.core.secrets import REDACTED, secret_registry

pytestmark = pytest.mark.security

LEAKED = "binance-api-secret-value-that-must-never-be-logged"


def _lines(buffer: io.StringIO) -> list[dict[str, Any]]:
    """Parse emitted output as JSON log lines."""
    return [
        json.loads(line)
        for line in buffer.getvalue().splitlines()
        if line.strip().startswith("{")
    ]


# ---------------------------------------------------------------------------
# Structure
# ---------------------------------------------------------------------------


def test_output_is_structured_json(log_stream: io.StringIO) -> None:
    get_logger("test").info("something_happened", symbol="BTCUSDT", count=3)

    lines = _lines(log_stream)
    assert len(lines) == 1
    entry = lines[0]
    assert entry["event"] == "something_happened"
    assert entry["symbol"] == "BTCUSDT"
    assert entry["count"] == 3
    assert entry["level"] == "info"
    assert "timestamp" in entry


def test_timestamps_are_utc_iso8601(log_stream: io.StringIO) -> None:
    get_logger("test").info("timed_event")
    entry = _lines(log_stream)[0]
    # structlog's ISO formatter emits a trailing Z for UTC.
    assert entry["timestamp"].endswith("Z")


def test_correlation_id_appears_on_every_line(log_stream: io.StringIO) -> None:
    correlation_id, token = bind_correlation_id()
    try:
        get_logger("test").info("first")
        get_logger("test").info("second")
    finally:
        reset_correlation_id(token)

    lines = _lines(log_stream)
    assert len(lines) == 2
    assert all(entry["correlation_id"] == correlation_id for entry in lines)


def test_correlation_id_is_cleared_after_reset(log_stream: io.StringIO) -> None:
    _, token = bind_correlation_id()
    reset_correlation_id(token)
    get_logger("test").info("unbound_event")

    entry = _lines(log_stream)[0]
    assert "correlation_id" not in entry


# ---------------------------------------------------------------------------
# Redaction by key name
# ---------------------------------------------------------------------------


def test_secret_named_fields_are_redacted(log_stream: io.StringIO) -> None:
    get_logger("test").info(
        "provider_call",
        api_key="some-key-value",
        password="some-password",
        symbol="SOLUSDT",
    )

    entry = _lines(log_stream)[0]
    assert entry["api_key"] == REDACTED
    assert entry["password"] == REDACTED
    assert entry["symbol"] == "SOLUSDT"


def test_nested_secret_fields_are_redacted(log_stream: io.StringIO) -> None:
    get_logger("test").info(
        "request_context",
        request={"headers": {"Authorization": "Bearer abc"}, "path": "/api/v1/system"},
    )

    entry = _lines(log_stream)[0]
    assert entry["request"]["headers"]["Authorization"] == REDACTED
    assert entry["request"]["path"] == "/api/v1/system"


# ---------------------------------------------------------------------------
# Redaction by value -- the important guarantee
# ---------------------------------------------------------------------------


def test_registered_secret_is_scrubbed_from_a_message(
    log_stream: io.StringIO,
) -> None:
    """A secret interpolated into a message is still removed.

    Key-name matching cannot help here; value-based scrubbing must.
    """
    secret_registry.register(LEAKED)
    get_logger("test").error(f"upstream rejected credential {LEAKED}")

    output = log_stream.getvalue()
    assert LEAKED not in output
    assert REDACTED in output


def test_registered_secret_is_scrubbed_from_a_benignly_named_field(
    log_stream: io.StringIO,
) -> None:
    """Even a field called 'detail' cannot carry a known secret out."""
    secret_registry.register(LEAKED)
    get_logger("test").info("provider_error", detail=f"sent {LEAKED}")

    output = log_stream.getvalue()
    assert LEAKED not in output


def test_registered_secret_is_scrubbed_from_a_traceback(
    log_stream: io.StringIO,
) -> None:
    """The hardest case: a secret inside exception text.

    Tracebacks are rendered by the formatter, which is exactly where the scrub
    runs, so the secret cannot escape through an unhandled error.
    """
    secret_registry.register(LEAKED)

    try:
        raise ValueError(f"connection refused using token {LEAKED}")
    except ValueError:
        get_logger("test").exception("operation_failed")

    output = log_stream.getvalue()
    assert LEAKED not in output
    assert "ValueError" in output
    assert REDACTED in output


def test_secret_from_a_foreign_logger_is_scrubbed(
    log_stream: io.StringIO,
) -> None:
    """Third-party libraries route through the same formatter.

    A dependency that logs a request URL containing a token must not defeat
    redaction.
    """
    secret_registry.register(LEAKED)
    logging.getLogger("some.third.party").warning("calling api with key=%s", LEAKED)

    output = log_stream.getvalue()
    assert LEAKED not in output


def test_database_url_password_is_masked_in_logs(
    log_stream: io.StringIO,
) -> None:
    get_logger("test").info(
        "db_configured",
        url="postgresql+asyncpg://app:the-db-password@localhost:5432/db",
    )

    output = log_stream.getvalue()
    assert "the-db-password" not in output
    assert "localhost:5432" in output


def test_settings_secrets_are_scrubbed_after_load(
    make_settings: Callable[..., Settings],
    log_stream: io.StringIO,
) -> None:
    """Loading configuration makes its secrets scrubbable automatically.

    No explicit registration call at the logging site is required, which is
    what makes the control reliable in code nobody re-reviews.
    """
    settings = make_settings(
        binance_api_key="loaded-binance-key-value",
        binance_api_secret="loaded-binance-secret-value",
    )
    assert settings.binance_api_key  # value is available to the application

    get_logger("test").info(
        "accidental_leak",
        note=(
            f"key={settings.binance_api_key} "
            f"secret={settings.binance_api_secret} "
            f"signing={settings.secret_key}"
        ),
    )

    output = log_stream.getvalue()
    assert "loaded-binance-key-value" not in output
    assert "loaded-binance-secret-value" not in output
    assert settings.secret_key not in output


# ---------------------------------------------------------------------------
# Configuration of the logging system itself
# ---------------------------------------------------------------------------


def test_level_filtering_is_applied() -> None:
    buffer = io.StringIO()
    configure_logging(level="WARNING", log_format="json", stream=buffer, force=True)

    logger = get_logger("test")
    logger.debug("suppressed_debug")
    logger.info("suppressed_info")
    logger.warning("emitted_warning")

    output = buffer.getvalue()
    assert "suppressed_debug" not in output
    assert "suppressed_info" not in output
    assert "emitted_warning" in output

    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)


def test_console_format_is_human_readable() -> None:
    buffer = io.StringIO()
    configure_logging(level="INFO", log_format="console", stream=buffer, force=True)

    get_logger("test").info("readable_event", symbol="ETHUSDT")

    output = buffer.getvalue()
    assert "readable_event" in output
    # Console output is not JSON.
    assert not output.strip().startswith("{")

    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)


def test_console_format_also_scrubs_secrets() -> None:
    """Redaction must not depend on the output format."""
    buffer = io.StringIO()
    configure_logging(level="INFO", log_format="console", stream=buffer, force=True)
    secret_registry.register(LEAKED)

    get_logger("test").info(f"leaking {LEAKED}")

    assert LEAKED not in buffer.getvalue()

    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)


def test_is_logging_configured_reflects_state(log_stream: io.StringIO) -> None:
    from app.core.logging import is_logging_configured

    assert is_logging_configured() is True
