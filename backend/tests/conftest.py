"""Shared fixtures.

Isolation is the priority. Two things would otherwise make these tests
unreliable or, worse, falsely passing:

* **A developer's real `.env`.** Every fixture builds settings with
  `_env_file=None`, so a `.env` on the machine running the tests cannot
  influence a result.
* **Leaked process state.** The settings cache, the secret registry and the
  health registry are all process-wide. They are reset around every test.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings, load_settings
from app.core.health import health_registry
from app.core.secrets import secret_registry

# A signing key that satisfies the length rule. Obviously fake, never a real
# credential, and never used against anything.
TEST_SECRET_KEY = "test-only-signing-key-not-a-real-secret-0123456789abcdef"
TEST_DB_PASSWORD = "test-only-postgres-password"


@pytest.fixture(autouse=True)
def _isolate_environment(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Remove every application environment variable for the duration of a test.

    Autouse, because a single leaked variable -- `TRADING_MODE` above all --
    could make a safety test pass for the wrong reason.
    """
    for field_name in Settings.model_fields:
        monkeypatch.delenv(field_name.upper(), raising=False)
    monkeypatch.delenv("CONFIG_FILE", raising=False)
    yield


@pytest.fixture(autouse=True)
def _reset_process_state() -> Iterator[None]:
    """Clear process-wide caches and registries around each test."""
    get_settings.cache_clear()
    secret_registry.clear()
    health_registry.clear()
    yield
    get_settings.cache_clear()
    secret_registry.clear()
    health_registry.clear()


@pytest.fixture
def settings_kwargs() -> dict[str, Any]:
    """The minimum keyword arguments that produce valid, safe settings."""
    return {
        "_env_file": None,
        "secret_key": TEST_SECRET_KEY,
        "postgres_password": TEST_DB_PASSWORD,
        "app_env": "test",
        "log_format": "json",
    }


@pytest.fixture
def make_settings(
    settings_kwargs: dict[str, Any],
) -> Callable[..., Settings]:
    """Factory building validated settings with overrides applied.

    Use this rather than constructing `Settings` directly, so that every test
    exercises the real `load_settings` path: structural validation, then the
    safety invariants, then consistency checks.
    """

    def _factory(**overrides: Any) -> Settings:
        merged = {**settings_kwargs, **overrides}
        return load_settings(**merged)

    return _factory


@pytest.fixture
def settings(make_settings: Callable[..., Settings]) -> Settings:
    """Valid, safe settings for a test."""
    return make_settings()


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    """An application built from the test settings."""
    from app.core.app_factory import create_app

    return create_app(settings)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    """A test client that runs the application's lifespan."""
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def log_stream() -> Iterator[Any]:
    """Capture configured log output as text.

    Reads what the logging *handlers* actually emitted, rather than pytest's
    `caplog`, which sees records before formatting. Redaction happens in the
    formatter, so only the emitted text proves a secret was removed.
    """
    import io

    buffer = io.StringIO()

    from app.core.logging import configure_logging

    configure_logging(level="DEBUG", log_format="json", stream=buffer, force=True)
    yield buffer

    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)
