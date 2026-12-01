"""The operator-facing entrypoints: the config validation CLI and `app.main`.

These are the commands a human actually runs, so they are tested rather than
assumed. `python -m app.core.config` is the documented way to check a
deployment before starting it; if its exit code were wrong, an unsafe
configuration could look fine in a terminal or pass a CI gate.
"""

from __future__ import annotations

import importlib
import sys

import pytest

from app.core.config import main as config_main

TEST_KEY = "entrypoint-test-signing-key-not-a-real-secret-0123456789"


@pytest.mark.unit
def test_config_cli_reports_success_for_valid_configuration(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("SECRET_KEY", TEST_KEY)
    monkeypatch.setenv("POSTGRES_PASSWORD", "entrypoint-test-password")

    exit_code = config_main()
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "Configuration valid." in captured.out
    assert "trading mode   : paper" in captured.out
    assert "integrations:" in captured.out


@pytest.mark.security
def test_config_cli_does_not_print_secret_values(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The summary must be safe to paste into an issue or a screenshot."""
    monkeypatch.setenv("SECRET_KEY", TEST_KEY)
    monkeypatch.setenv("POSTGRES_PASSWORD", "cli-test-db-password")
    monkeypatch.setenv("BINANCE_API_KEY", "cli-test-binance-key")
    monkeypatch.setenv("BINANCE_API_SECRET", "cli-test-binance-secret")

    assert config_main() == 0
    output = capsys.readouterr().out

    for secret in (
        TEST_KEY,
        "cli-test-db-password",
        "cli-test-binance-key",
        "cli-test-binance-secret",
    ):
        assert secret not in output

    # The database URL is still shown, with its password masked.
    assert "postgresql+asyncpg://" in output
    assert "***REDACTED***" in output
    # Binance is reported as configured without revealing anything.
    assert "binance" in output


@pytest.mark.security
def test_config_cli_exits_nonzero_for_unsafe_configuration(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A live-mode request must make the validation command fail.

    This is what makes the CLI usable as a deployment gate.
    """
    monkeypatch.setenv("SECRET_KEY", TEST_KEY)
    monkeypatch.setenv("POSTGRES_PASSWORD", "entrypoint-test-password")
    monkeypatch.setenv("LIVE_EXECUTION_ENABLED", "true")

    exit_code = config_main()
    captured = capsys.readouterr()

    assert exit_code == 1
    assert "UNSAFE CONFIGURATION" in captured.err
    assert "Refusing to start" in captured.err
    assert "Configuration valid." not in captured.out


@pytest.mark.unit
def test_config_cli_exits_nonzero_for_invalid_configuration(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """No signing key: invalid, and reported as such."""
    monkeypatch.setenv("POSTGRES_PASSWORD", "entrypoint-test-password")

    exit_code = config_main()
    captured = capsys.readouterr()

    assert exit_code == 1
    assert "INVALID CONFIGURATION" in captured.err
    assert "SECRET_KEY" in captured.err


@pytest.mark.unit
def test_app_main_builds_an_asgi_application(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`app.main:app` -- the documented uvicorn target -- must import cleanly."""
    monkeypatch.setenv("SECRET_KEY", TEST_KEY)
    monkeypatch.setenv("POSTGRES_PASSWORD", "entrypoint-test-password")

    monkeypatch.delitem(sys.modules, "app.main", raising=False)
    module = importlib.import_module("app.main")
    module = importlib.reload(module)

    from fastapi import FastAPI

    assert isinstance(module.app, FastAPI)
    assert module.app.state.settings.trading_mode == "paper"

    monkeypatch.delitem(sys.modules, "app.main", raising=False)


@pytest.mark.security
def test_app_main_refuses_to_import_in_live_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Importing the ASGI target must fail, so uvicorn cannot serve.

    The guard has to bite at import time: if it only applied later, the server
    would already be accepting requests.
    """
    from app.core.errors import UnsafeConfigurationError

    monkeypatch.setenv("SECRET_KEY", TEST_KEY)
    monkeypatch.setenv("POSTGRES_PASSWORD", "entrypoint-test-password")
    monkeypatch.setenv("TRADING_MODE", "live")

    monkeypatch.delitem(sys.modules, "app.main", raising=False)
    with pytest.raises(UnsafeConfigurationError):
        importlib.import_module("app.main")

    monkeypatch.delitem(sys.modules, "app.main", raising=False)
