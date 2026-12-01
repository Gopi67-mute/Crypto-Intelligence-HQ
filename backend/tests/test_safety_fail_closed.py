"""The fail-closed live-execution guard.

These are the most important tests in the suite. They assert that no
configuration value can put this application into a live-trading mode.

AGENTS.md sec. 2 rule 1: never enable live trading.
Specification sec. 11: live execution must not be enabled by changing one
ordinary configuration value.

The guarantee is layered. These tests cover the configuration layer: startup
*refuses* a live value rather than honouring it. `test_no_live_execution_code`
covers the layer beneath -- that there is no live code path for a flag to
switch on in the first place.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from app.core.config import (
    ALLOWED_SOLANA_EXECUTION_MODE,
    ALLOWED_TRADING_MODE,
    Settings,
    enforce_safety_invariants,
    load_settings,
)
from app.core.errors import ConfigurationError, UnsafeConfigurationError

pytestmark = pytest.mark.security


# ---------------------------------------------------------------------------
# The safe baseline
# ---------------------------------------------------------------------------


def test_default_configuration_is_paper_only(settings: Settings) -> None:
    """With nothing overridden, the application is in paper mode."""
    assert settings.trading_mode == ALLOWED_TRADING_MODE
    assert settings.live_execution_enabled is False
    assert settings.solana_execution_mode == ALLOWED_SOLANA_EXECUTION_MODE


def test_safe_configuration_passes_the_guard(settings: Settings) -> None:
    """The guard accepts a correctly configured application."""
    enforce_safety_invariants(settings)  # must not raise


# ---------------------------------------------------------------------------
# TRADING_MODE
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "trading_mode",
    [
        "live",
        "LIVE",
        "Live",
        "real",
        "production",
        "prod",
        "mainnet",
        "spot",
        "futures",
        "",
        "   ",
        "paper_live",
        "live_paper",
        "paper,live",
        "papers",
        "pape",
    ],
)
def test_non_paper_trading_mode_is_refused(
    make_settings: Callable[..., Settings],
    trading_mode: str,
) -> None:
    """Any TRADING_MODE other than exactly 'paper' stops startup."""
    with pytest.raises(UnsafeConfigurationError) as exc_info:
        make_settings(trading_mode=trading_mode)

    assert "TRADING_MODE" in exc_info.value.message
    assert "Refusing to start" in exc_info.value.message


@pytest.mark.parametrize(
    "trading_mode", ["paper", "PAPER", "Paper", " paper ", "paper\t"]
)
def test_paper_mode_accepts_case_and_whitespace(
    make_settings: Callable[..., Settings],
    trading_mode: str,
) -> None:
    """Normalization only ever widens acceptance of genuinely safe values.

    Tolerating case and surrounding whitespace cannot cause a live value to be
    accepted -- the tests above prove the live spellings are still refused.
    """
    settings = make_settings(trading_mode=trading_mode)
    assert settings.trading_mode.strip().lower() == ALLOWED_TRADING_MODE


# ---------------------------------------------------------------------------
# LIVE_EXECUTION_ENABLED
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("truthy", [True, "true", "True", "1", "yes", "on", "y"])
def test_live_execution_enabled_is_refused(
    make_settings: Callable[..., Settings],
    truthy: Any,
) -> None:
    """Every spelling of 'true' that Pydantic accepts is refused by the guard."""
    with pytest.raises(UnsafeConfigurationError) as exc_info:
        make_settings(live_execution_enabled=truthy)

    assert "LIVE_EXECUTION_ENABLED" in exc_info.value.message


@pytest.mark.parametrize("falsy", [False, "false", "False", "0", "no", "off"])
def test_live_execution_disabled_is_accepted(
    make_settings: Callable[..., Settings],
    falsy: Any,
) -> None:
    settings = make_settings(live_execution_enabled=falsy)
    assert settings.live_execution_enabled is False


def test_uninterpretable_live_execution_flag_still_fails(
    make_settings: Callable[..., Settings],
) -> None:
    """A value Pydantic cannot read as a boolean fails closed, not open."""
    with pytest.raises(ConfigurationError):
        make_settings(live_execution_enabled="maybe")


# ---------------------------------------------------------------------------
# SOLANA_EXECUTION_MODE
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "mode",
    ["live", "real", "mainnet", "broadcast", "", "simulate", "simulated_live"],
)
def test_non_simulated_solana_mode_is_refused(
    make_settings: Callable[..., Settings],
    mode: str,
) -> None:
    """Solana execution must be simulated; real swaps are not implemented."""
    with pytest.raises(UnsafeConfigurationError) as exc_info:
        make_settings(solana_execution_mode=mode)

    assert "SOLANA_EXECUTION_MODE" in exc_info.value.message


# ---------------------------------------------------------------------------
# Behaviour of the guard itself
# ---------------------------------------------------------------------------


def test_all_violations_are_reported_together(
    make_settings: Callable[..., Settings],
) -> None:
    """An operator fixing configuration sees every problem at once."""
    with pytest.raises(UnsafeConfigurationError) as exc_info:
        make_settings(
            trading_mode="live",
            live_execution_enabled=True,
            solana_execution_mode="real",
        )

    violations = exc_info.value.details["violations"]
    assert len(violations) == 3
    message = exc_info.value.message
    for setting in (
        "TRADING_MODE",
        "LIVE_EXECUTION_ENABLED",
        "SOLANA_EXECUTION_MODE",
    ):
        assert setting in message


def test_unsafe_error_is_a_configuration_error() -> None:
    """Catching ConfigurationError must also catch the unsafe case."""
    assert issubclass(UnsafeConfigurationError, ConfigurationError)


def test_unsafe_configuration_is_reported_before_incompleteness(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The more serious problem wins.

    A configuration that is both unsafe *and* missing its signing key must
    report the unsafe condition, so a live-mode attempt is never masked by an
    unrelated validation message.
    """
    monkeypatch.setenv("TRADING_MODE", "live")

    with pytest.raises(UnsafeConfigurationError):
        # No secret_key supplied: consistency validation would also fail.
        load_settings(_env_file=None)


def test_guard_message_explains_that_code_change_is_required(
    make_settings: Callable[..., Settings],
) -> None:
    """The error tells the operator this is not a configuration problem."""
    with pytest.raises(UnsafeConfigurationError) as exc_info:
        make_settings(trading_mode="live")

    message = exc_info.value.message
    assert "not a configuration change" in message
    assert "ADR-003" in message


# ---------------------------------------------------------------------------
# Via real environment variables, not just constructor arguments
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("TRADING_MODE", "live"),
        ("LIVE_EXECUTION_ENABLED", "true"),
        ("SOLANA_EXECUTION_MODE", "real"),
    ],
)
def test_environment_variables_cannot_enable_live_execution(
    monkeypatch: pytest.MonkeyPatch,
    variable: str,
    value: str,
) -> None:
    """The realistic attack: edit the environment and restart.

    Constructor arguments are a test convenience; this exercises the path an
    operator would actually take.
    """
    monkeypatch.setenv("SECRET_KEY", "test-only-signing-key-padded-to-32-bytes-min")
    monkeypatch.setenv("POSTGRES_PASSWORD", "test-only-password")
    monkeypatch.setenv(variable, value)

    with pytest.raises(UnsafeConfigurationError):
        load_settings(_env_file=None)


# ---------------------------------------------------------------------------
# The application must not start
# ---------------------------------------------------------------------------


def test_application_refuses_to_start_when_live_execution_requested(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`create_app` propagates the guard: no app object is produced."""
    from app.core.app_factory import create_app

    monkeypatch.setenv("SECRET_KEY", "test-only-signing-key-padded-to-32-bytes-min")
    monkeypatch.setenv("POSTGRES_PASSWORD", "test-only-password")
    monkeypatch.setenv("LIVE_EXECUTION_ENABLED", "true")

    with pytest.raises(UnsafeConfigurationError):
        create_app()


def test_safety_posture_is_reported_as_paper_only(client: Any) -> None:
    """The running application reports its own mode truthfully."""
    response = client.get("/api/v1/system")
    assert response.status_code == 200

    safety = response.json()["safety"]
    assert safety["trading_mode"] == ALLOWED_TRADING_MODE
    assert safety["live_execution_enabled"] is False
    assert safety["solana_execution_mode"] == ALLOWED_SOLANA_EXECUTION_MODE
    assert safety["live_execution_implemented"] is False
    assert safety["human_approval_required"] is True
