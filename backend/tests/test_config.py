"""Configuration loading, validation and the actionability of its errors."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from app.core.config import (
    MIN_SECRET_KEY_LENGTH,
    AppEnv,
    LogFormat,
    LogLevel,
    Settings,
    get_settings,
    load_settings,
    repo_root,
)
from app.core.errors import ConfigurationError
from app.core.secrets import REDACTED, secret_registry
from tests.conftest import TEST_DB_PASSWORD, TEST_SECRET_KEY

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------


def test_valid_settings_load(settings: Settings) -> None:
    assert settings.app_name
    assert settings.app_env is AppEnv.TEST
    assert settings.log_level is LogLevel.INFO
    assert settings.log_format is LogFormat.JSON
    assert settings.app_version


def test_yaml_file_supplies_nested_sections(settings: Settings) -> None:
    """config/config.yaml populates the nested configuration sections."""
    config_file = repo_root() / "config" / "config.yaml"
    assert config_file.is_file(), "config/config.yaml is expected to exist"

    # Values as committed in config/config.yaml.
    assert settings.market_data.max_quote_age_seconds == 30
    assert settings.http.retry_only_idempotent is True
    assert settings.monitoring.latency_percentiles == [50, 95, 99]


def test_environment_overrides_yaml(monkeypatch: pytest.MonkeyPatch) -> None:
    """Environment variables take precedence over the YAML file."""
    monkeypatch.setenv("SECRET_KEY", TEST_SECRET_KEY)
    monkeypatch.setenv("POSTGRES_PASSWORD", TEST_DB_PASSWORD)
    monkeypatch.setenv("LOG_LEVEL", "ERROR")
    monkeypatch.setenv("MARKET_DATA__MAX_QUOTE_AGE_SECONDS", "7")

    settings = load_settings(_env_file=None)

    assert settings.log_level is LogLevel.ERROR
    assert settings.market_data.max_quote_age_seconds == 7


def test_constructor_argument_beats_environment(
    monkeypatch: pytest.MonkeyPatch,
    make_settings: Callable[..., Settings],
) -> None:
    monkeypatch.setenv("APP_PORT", "9999")
    settings = make_settings(app_port=8123)
    assert settings.app_port == 8123


# ---------------------------------------------------------------------------
# Signing key
# ---------------------------------------------------------------------------


def test_missing_secret_key_is_rejected_with_instructions(
    settings_kwargs: dict[str, Any],
) -> None:
    settings_kwargs.pop("secret_key")
    with pytest.raises(ConfigurationError) as exc_info:
        load_settings(**settings_kwargs)

    message = exc_info.value.message
    assert "SECRET_KEY" in message
    # The message must tell the operator exactly what to do.
    assert "token_urlsafe" in message
    assert ".env.example" in message


def test_placeholder_secret_key_is_rejected(
    make_settings: Callable[..., Settings],
) -> None:
    """The value shipped in .env.example must not be usable.

    Otherwise an unconfigured deployment would sign tokens with a publicly
    known key.
    """
    placeholder = "replace-me-with-a-locally-generated-64-byte-url-safe-secret"
    with pytest.raises(ConfigurationError) as exc_info:
        make_settings(secret_key=placeholder)

    assert "placeholder" in exc_info.value.message


def test_short_secret_key_is_rejected(
    make_settings: Callable[..., Settings],
) -> None:
    with pytest.raises(ConfigurationError) as exc_info:
        make_settings(secret_key="x" * (MIN_SECRET_KEY_LENGTH - 1))

    assert str(MIN_SECRET_KEY_LENGTH) in exc_info.value.message


def test_secret_key_of_exact_minimum_length_is_accepted(
    make_settings: Callable[..., Settings],
) -> None:
    settings = make_settings(secret_key="x" * MIN_SECRET_KEY_LENGTH)
    assert len(settings.secret_key) == MIN_SECRET_KEY_LENGTH


# ---------------------------------------------------------------------------
# Error messages must never echo a submitted value
# ---------------------------------------------------------------------------


def test_validation_error_does_not_echo_the_offending_value(
    settings_kwargs: dict[str, Any],
) -> None:
    """Pydantic includes the input in its default rendering; we must not.

    A rejected setting may itself be a credential, so the message reports the
    field and the rule only.
    """
    secretish = "super-secret-value-that-must-not-appear-in-any-error"
    settings_kwargs["app_port"] = secretish

    with pytest.raises(ConfigurationError) as exc_info:
        load_settings(**settings_kwargs)

    message = exc_info.value.message
    assert secretish not in message
    assert "APP_PORT" in message
    assert "values are omitted" in message


def test_consistency_error_does_not_echo_secret_values(
    make_settings: Callable[..., Settings],
) -> None:
    """A too-short key is reported by length, never by value."""
    bad_key = "short-secret"
    with pytest.raises(ConfigurationError) as exc_info:
        make_settings(secret_key=bad_key)

    assert bad_key not in exc_info.value.message


# ---------------------------------------------------------------------------
# Database and Redis
# ---------------------------------------------------------------------------


def test_missing_postgres_password_is_rejected(
    settings_kwargs: dict[str, Any],
) -> None:
    settings_kwargs.pop("postgres_password")
    with pytest.raises(ConfigurationError) as exc_info:
        load_settings(**settings_kwargs)

    assert "POSTGRES_PASSWORD" in exc_info.value.message
    assert "README" in exc_info.value.message


def test_explicit_database_url_removes_the_password_requirement(
    settings_kwargs: dict[str, Any],
) -> None:
    settings_kwargs.pop("postgres_password")
    settings_kwargs["database_url"] = (
        "postgresql+asyncpg://user:pw@127.0.0.1:5432/crypto_intel_hq"
    )
    settings = load_settings(**settings_kwargs)
    assert settings.effective_database_url == settings_kwargs["database_url"]


def test_database_url_is_assembled_from_parts(settings: Settings) -> None:
    url = settings.effective_database_url
    assert url.startswith("postgresql+asyncpg://")
    assert f"@{settings.postgres_host}:{settings.postgres_port}" in url
    assert url.endswith(f"/{settings.postgres_db}")


def test_database_url_percent_encodes_special_characters(
    make_settings: Callable[..., Settings],
) -> None:
    """A password containing URL metacharacters must not corrupt the URL."""
    settings = make_settings(postgres_password="p@ss:w/rd?#[]")
    url = settings.effective_database_url
    # The raw password must not appear; its characters must be encoded.
    assert "p@ss:w/rd?#[]" not in url
    assert "%40" in url  # @
    assert "%2F" in url  # /
    # Exactly one '@' separates userinfo from host.
    assert url.count("@") == 1


def test_safe_database_url_masks_the_password(settings: Settings) -> None:
    safe = settings.safe_database_url()
    assert TEST_DB_PASSWORD not in safe
    assert REDACTED in safe
    # Host and database remain diagnosable.
    assert settings.postgres_host in safe
    assert settings.postgres_db in safe


def test_redis_url_omits_auth_when_no_password(settings: Settings) -> None:
    assert settings.effective_redis_url == (
        f"redis://{settings.redis_host}:{settings.redis_port}/{settings.redis_db}"
    )


def test_safe_redis_url_masks_the_password(
    make_settings: Callable[..., Settings],
) -> None:
    settings = make_settings(redis_password="redis-test-password")
    safe = settings.safe_redis_url()
    assert "redis-test-password" not in safe
    assert REDACTED in safe


# ---------------------------------------------------------------------------
# Cross-field consistency
# ---------------------------------------------------------------------------


def test_binance_key_without_secret_is_rejected(
    make_settings: Callable[..., Settings],
) -> None:
    with pytest.raises(ConfigurationError) as exc_info:
        make_settings(binance_api_key="key-without-a-secret")
    assert "BINANCE_API_SECRET" in exc_info.value.message


def test_binance_secret_without_key_is_rejected(
    make_settings: Callable[..., Settings],
) -> None:
    with pytest.raises(ConfigurationError) as exc_info:
        make_settings(binance_api_secret="secret-without-a-key")
    assert "BINANCE_API_KEY" in exc_info.value.message


def test_binance_key_and_secret_together_are_accepted(
    make_settings: Callable[..., Settings],
) -> None:
    settings = make_settings(
        binance_api_key="fake-test-key",
        binance_api_secret="fake-test-secret",
    )
    assert settings.integration_status()["binance"] == "configured"


@pytest.mark.parametrize(
    ("omitted", "expected"),
    [
        ("telegram_bot_token", "TELEGRAM_BOT_TOKEN"),
        ("telegram_owner_user_id", "TELEGRAM_OWNER_USER_ID"),
        ("telegram_webhook_secret", "TELEGRAM_WEBHOOK_SECRET"),
    ],
)
def test_enabled_telegram_requires_full_configuration(
    make_settings: Callable[..., Settings],
    omitted: str,
    expected: str,
) -> None:
    """Approval authority requires a verified owner identity."""
    complete: dict[str, Any] = {
        "telegram_enabled": True,
        "telegram_bot_token": "0000000000:fake-test-token-value",
        "telegram_owner_user_id": 123456,
        "telegram_webhook_secret": "fake-test-webhook-secret",
    }
    complete[omitted] = "" if isinstance(complete[omitted], str) else 0

    with pytest.raises(ConfigurationError) as exc_info:
        make_settings(**complete)

    assert expected in exc_info.value.message


def test_enabled_fomo_requires_a_documented_source(
    make_settings: Callable[..., Settings],
) -> None:
    """No private-endpoint scraping: a base URL must be supplied."""
    with pytest.raises(ConfigurationError) as exc_info:
        make_settings(fomo_discovery_enabled=True)

    message = exc_info.value.message
    assert "FOMO_API_BASE_URL" in message
    assert "authorized" in message


# ---------------------------------------------------------------------------
# Field-level validation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("timezone", ["Asia/Kolkata", "UTC+5", "EST", "local"])
def test_non_utc_timezone_is_rejected(
    make_settings: Callable[..., Settings],
    timezone: str,
) -> None:
    """Internal timestamps are UTC-only."""
    with pytest.raises(ConfigurationError) as exc_info:
        make_settings(app_timezone=timezone)
    assert "APP_TIMEZONE" in exc_info.value.message


def test_jwt_algorithm_must_be_supported(
    make_settings: Callable[..., Settings],
) -> None:
    with pytest.raises(ConfigurationError) as exc_info:
        make_settings(jwt_algorithm="none")
    assert "JWT_ALGORITHM" in exc_info.value.message


def test_jwt_algorithm_is_normalised(
    make_settings: Callable[..., Settings],
) -> None:
    settings = make_settings(jwt_algorithm="hs512")
    assert settings.jwt_algorithm == "HS512"


@pytest.mark.parametrize("port", [0, -1, 65_536, 100_000])
def test_port_must_be_in_range(
    make_settings: Callable[..., Settings],
    port: int,
) -> None:
    with pytest.raises(ConfigurationError):
        make_settings(app_port=port)


def test_cors_origins_parse_from_comma_separated_string(
    make_settings: Callable[..., Settings],
) -> None:
    settings = make_settings(
        cors_allowed_origins="http://localhost:3000, http://127.0.0.1:3000 ,"
    )
    assert settings.cors_allowed_origins == [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]


def test_empty_cors_origins_yield_empty_list(
    make_settings: Callable[..., Settings],
) -> None:
    settings = make_settings(cors_allowed_origins="")
    assert settings.cors_allowed_origins == []


def test_invalid_latency_percentile_is_rejected(
    make_settings: Callable[..., Settings],
) -> None:
    with pytest.raises(ConfigurationError):
        make_settings(monitoring={"latency_percentiles": [50, 100]})


# ---------------------------------------------------------------------------
# Production hardening
# ---------------------------------------------------------------------------


def test_production_rejects_debug_mode(
    make_settings: Callable[..., Settings],
) -> None:
    with pytest.raises(ConfigurationError) as exc_info:
        make_settings(app_env="production", app_debug=True)
    assert "APP_DEBUG" in exc_info.value.message


def test_production_rejects_wildcard_cors(
    make_settings: Callable[..., Settings],
) -> None:
    with pytest.raises(ConfigurationError) as exc_info:
        make_settings(app_env="production", cors_allowed_origins="*")
    assert "CORS_ALLOWED_ORIGINS" in exc_info.value.message


def test_development_allows_debug_mode(
    make_settings: Callable[..., Settings],
) -> None:
    settings = make_settings(app_env="development", app_debug=True)
    assert settings.app_debug is True
    assert settings.is_production is False


# ---------------------------------------------------------------------------
# CONFIG_FILE override
# ---------------------------------------------------------------------------


def test_missing_config_file_override_is_an_error(
    monkeypatch: pytest.MonkeyPatch,
    settings_kwargs: dict[str, Any],
) -> None:
    """An operator who names a specific file must be told it is absent."""
    monkeypatch.setenv("CONFIG_FILE", "config/does-not-exist.yaml")

    with pytest.raises(ConfigurationError) as exc_info:
        load_settings(**settings_kwargs)

    assert "CONFIG_FILE" in exc_info.value.message


def test_custom_config_file_is_used(
    monkeypatch: pytest.MonkeyPatch,
    settings_kwargs: dict[str, Any],
    tmp_path: Any,
) -> None:
    custom = tmp_path / "custom.yaml"
    custom.write_text(
        "app_name: Custom Name\nmarket_data:\n  max_quote_age_seconds: 11\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("CONFIG_FILE", str(custom))

    settings = load_settings(**settings_kwargs)

    assert settings.app_name == "Custom Name"
    assert settings.market_data.max_quote_age_seconds == 11


# ---------------------------------------------------------------------------
# Integration status and secret registration
# ---------------------------------------------------------------------------


def test_integration_status_exposes_no_values(
    make_settings: Callable[..., Settings],
) -> None:
    """Status words only -- never a credential or any fragment of one."""
    settings = make_settings(
        binance_api_key="binance-fake-key-value",
        binance_api_secret="binance-fake-secret-value",
        anthropic_api_key="sk-ant-fake-key-value",
        openai_api_key="sk-fake-openai-key-value",
    )
    status = settings.integration_status()
    serialised = repr(status)

    for secret in (
        "binance-fake-key-value",
        "binance-fake-secret-value",
        "sk-ant-fake-key-value",
        "sk-fake-openai-key-value",
    ):
        assert secret not in serialised

    assert set(status.values()) <= {"configured", "not_configured", "disabled"}


def test_unconfigured_integrations_report_not_configured(
    settings: Settings,
) -> None:
    status = settings.integration_status()
    assert status["anthropic"] == "not_configured"
    assert status["openai"] == "not_configured"
    # Disabled by default rather than merely unconfigured.
    assert status["telegram"] == "disabled"
    assert status["fomo"] == "disabled"


def test_loading_registers_secrets_for_redaction(
    make_settings: Callable[..., Settings],
) -> None:
    """Every configured secret becomes scrubbable automatically."""
    secret_registry.clear()
    make_settings(
        binance_api_key="binance-fake-key-value",
        binance_api_secret="binance-fake-secret-value",
    )
    assert secret_registry.count >= 3  # secret_key, db password, 2 binance values
    assert secret_registry.scrub("leak: binance-fake-key-value") == f"leak: {REDACTED}"


# ---------------------------------------------------------------------------
# Caching
# ---------------------------------------------------------------------------


def test_get_settings_is_cached(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SECRET_KEY", TEST_SECRET_KEY)
    monkeypatch.setenv("POSTGRES_PASSWORD", TEST_DB_PASSWORD)

    get_settings.cache_clear()
    first = get_settings()
    second = get_settings()
    assert first is second
