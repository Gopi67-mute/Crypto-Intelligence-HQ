"""Unit tests for the redaction primitives."""

from __future__ import annotations

import pytest

from app.core.secrets import (
    MIN_SCRUBBABLE_LENGTH,
    REDACTED,
    SecretRegistry,
    is_secret_key,
    mask_url_credentials,
    redact_value,
)

pytestmark = pytest.mark.security


# ---------------------------------------------------------------------------
# Key classification
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "key",
    [
        "password",
        "POSTGRES_PASSWORD",
        "api_key",
        "binance_api_secret",
        "secret_key",
        "telegram_bot_token",
        "access_token",
        "refresh_token",
        "private_key",
        "solana_keypair",
        "seed_phrase",
        "mnemonic",
        "Authorization",
        "cookie",
        "signature",
        "webhook_secret",
        "database_dsn",
        "credentials",
    ],
)
def test_credential_keys_are_detected(key: str) -> None:
    assert is_secret_key(key) is True


@pytest.mark.parametrize(
    "key",
    [
        "symbol",
        "price",
        "quantity",
        "status_code",
        "correlation_id",
        "token_address",
        "token_symbol",
        "token_mint",
        "auth_method",
        "authenticated",
        "secret_configured",
        "has_secret",
        "user_id",
        "duration_ms",
    ],
)
def test_benign_keys_are_not_redacted(key: str) -> None:
    """Over-redaction is safe but destroys diagnostics; allowlist these."""
    assert is_secret_key(key) is False


# ---------------------------------------------------------------------------
# URL credential masking
# ---------------------------------------------------------------------------


def test_database_url_password_is_masked() -> None:
    masked = mask_url_credentials(
        "postgresql+asyncpg://app_user:sup3r-s3cret@localhost:5432/mydb"
    )
    assert "sup3r-s3cret" not in masked
    assert REDACTED in masked
    # Everything useful for diagnosis survives.
    assert "app_user" in masked
    assert "localhost:5432" in masked
    assert masked.endswith("/mydb")


def test_redis_url_password_is_masked() -> None:
    masked = mask_url_credentials("redis://:my-redis-pass@127.0.0.1:6379/0")
    assert "my-redis-pass" not in masked
    assert REDACTED in masked


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://localhost:5432/db",  # no userinfo
        "redis://127.0.0.1:6379/0",
        "https://api.binance.com/api/v3/ticker",
        "not a url at all",
        "",
        "user@example.com",
    ],
)
def test_urls_without_credentials_are_unchanged(url: str) -> None:
    assert mask_url_credentials(url) == url


def test_userinfo_without_password_is_unchanged() -> None:
    url = "postgresql://just_a_user@localhost:5432/db"
    assert mask_url_credentials(url) == url


# ---------------------------------------------------------------------------
# Structural redaction
# ---------------------------------------------------------------------------


def test_secret_fields_are_redacted() -> None:
    result = redact_value({"api_key": "abc123", "symbol": "BTCUSDT"})
    assert result == {"api_key": REDACTED, "symbol": "BTCUSDT"}


def test_nested_structures_are_redacted() -> None:
    payload = {
        "request": {
            "headers": {"Authorization": "Bearer xyz", "Accept": "application/json"},
            "body": {"password": "hunter2", "symbol": "SOLUSDT"},
        },
        "providers": [
            {"name": "binance", "api_secret": "deadbeef"},
            {"name": "solscan", "api_key": "cafebabe"},
        ],
    }
    result = redact_value(payload)

    assert result["request"]["headers"]["Authorization"] == REDACTED
    assert result["request"]["headers"]["Accept"] == "application/json"
    assert result["request"]["body"]["password"] == REDACTED
    assert result["request"]["body"]["symbol"] == "SOLUSDT"
    assert result["providers"][0]["api_secret"] == REDACTED
    assert result["providers"][1]["api_key"] == REDACTED
    assert result["providers"][0]["name"] == "binance"


def test_none_secret_value_stays_none() -> None:
    """Distinguish 'not set' from 'set but hidden'."""
    assert redact_value({"api_key": None}) == {"api_key": None}


def test_bytes_are_summarised_not_rendered() -> None:
    result = redact_value({"payload": b"\x00\x01\x02\x03"})
    assert result["payload"] == "<4 bytes>"


def test_generators_are_not_consumed() -> None:
    """Logging must never change program behaviour."""

    def numbers():  # type: ignore[no-untyped-def]
        yield from (1, 2, 3)

    generator = numbers()
    redact_value({"items": generator})
    # Still fully available: redaction did not drain it.
    assert list(generator) == [1, 2, 3]


def test_recursion_is_bounded() -> None:
    """A self-referential structure must not cause a stack overflow."""
    payload: dict[str, object] = {}
    current = payload
    for _ in range(50):
        child: dict[str, object] = {}
        current["child"] = child
        current = child

    result = redact_value(payload)
    rendered = repr(result)
    assert "max-depth-exceeded" in rendered


def test_tuple_type_is_preserved() -> None:
    result = redact_value({"values": ("a", "b")})
    assert isinstance(result["values"], tuple)


# ---------------------------------------------------------------------------
# SecretRegistry
# ---------------------------------------------------------------------------


def test_registered_secret_is_scrubbed_from_text() -> None:
    registry = SecretRegistry()
    registry.register("my-super-secret-token-value")

    scrubbed = registry.scrub("Request failed with token my-super-secret-token-value!")
    assert "my-super-secret-token-value" not in scrubbed
    assert REDACTED in scrubbed


def test_multiple_occurrences_are_all_scrubbed() -> None:
    registry = SecretRegistry()
    registry.register("repeated-secret-value")
    result = registry.scrub("repeated-secret-value and repeated-secret-value again")
    assert "repeated-secret-value" not in result
    assert result.count(REDACTED) == 2


def test_short_values_are_ignored() -> None:
    """Scrubbing a short string would corrupt unrelated log text."""
    registry = SecretRegistry()
    registry.register("test")  # shorter than the minimum
    assert registry.count == 0
    assert registry.scrub("this is a test message") == "this is a test message"


def test_minimum_length_boundary() -> None:
    registry = SecretRegistry()
    registry.register("a" * (MIN_SCRUBBABLE_LENGTH - 1))
    assert registry.count == 0
    registry.register("b" * MIN_SCRUBBABLE_LENGTH)
    assert registry.count == 1


def test_empty_and_none_values_are_ignored() -> None:
    registry = SecretRegistry()
    registry.register("", None, "   ")
    assert registry.count == 0


def test_overlapping_secrets_are_fully_replaced() -> None:
    """A secret containing another must be replaced as a whole."""
    registry = SecretRegistry()
    registry.register("secret-value-inner", "prefix-secret-value-inner-suffix")

    result = registry.scrub("prefix-secret-value-inner-suffix")
    assert result == REDACTED


def test_regex_metacharacters_in_secrets_are_literal() -> None:
    """A secret containing regex syntax must be matched literally."""
    registry = SecretRegistry()
    registry.register("p@ss.*w+rd[special]")

    assert registry.scrub("value=p@ss.*w+rd[special]") == f"value={REDACTED}"
    # Must not behave as a pattern and match something else.
    assert registry.scrub("value=pXssYwZrdQ") == "value=pXssYwZrdQ"


def test_scrub_structure_walks_nested_values() -> None:
    registry = SecretRegistry()
    registry.register("nested-secret-value")

    result = registry.scrub_structure(
        {
            "message": "contains nested-secret-value here",
            "items": ["nested-secret-value", {"deep": "nested-secret-value"}],
        }
    )
    assert REDACTED in result["message"]
    assert result["items"][0] == REDACTED
    assert result["items"][1]["deep"] == REDACTED


def test_registry_repr_does_not_reveal_secrets() -> None:
    registry = SecretRegistry()
    registry.register("do-not-print-this-secret")
    assert "do-not-print-this-secret" not in repr(registry)
    assert "registered=1" in repr(registry)


def test_clear_removes_all_secrets() -> None:
    registry = SecretRegistry()
    registry.register("some-secret-value")
    registry.clear()
    assert registry.count == 0
    assert registry.scrub("some-secret-value") == "some-secret-value"


def test_scrub_with_no_secrets_is_a_passthrough() -> None:
    registry = SecretRegistry()
    assert registry.scrub("nothing to do here") == "nothing to do here"
