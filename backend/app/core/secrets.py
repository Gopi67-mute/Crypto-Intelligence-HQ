"""Secret redaction.

AGENTS.md sec. 5 forbids logging secrets or sensitive authorization material,
and specification sec. 9 forbids exposing integration credentials through API
responses. Relying on developers to remember that at every call site is not a
control. This module provides two complementary mechanisms:

1. **Redaction by key name** -- any mapping key that looks like a credential
   has its value replaced, recursively, wherever it appears in a log event.

2. **Redaction by value** -- every secret actually loaded from configuration is
   registered here at startup, and its literal text is scrubbed from all log
   output. This catches the cases key-name matching cannot: a token
   interpolated into a message, echoed inside a provider error, or embedded in
   a URL.

The second mechanism is the important one. A credential that reaches a log line
through an unexpected path is still removed, because the scrub is driven by the
secret's value rather than by where it appeared.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any, Final
from urllib.parse import urlsplit, urlunsplit

__all__ = [
    "REDACTED",
    "SecretRegistry",
    "is_secret_key",
    "mask_url_credentials",
    "redact_value",
    "secret_registry",
]

REDACTED: Final[str] = "***REDACTED***"

# A registered secret shorter than this is ignored, because scrubbing a very
# short string would corrupt unrelated log text (consider a secret set to
# "test" blanking every occurrence of that word).
MIN_SCRUBBABLE_LENGTH: Final[int] = 8

# Substrings that mark a mapping key as holding a credential. Matching is
# case-insensitive and deliberately broad: over-redacting a log field is
# harmless, under-redacting one is a disclosure.
_SECRET_KEY_SUBSTRINGS: Final[frozenset[str]] = frozenset(
    {
        "api_key",
        "apikey",
        "api_secret",
        "apisecret",
        "access_key",
        "secret",
        "password",
        "passwd",
        "pwd",
        "token",
        "private_key",
        "privatekey",
        "keypair",
        "seed_phrase",
        "mnemonic",
        "credential",
        "authorization",
        "auth",
        "cookie",
        "session_id",
        "signature",
        "bearer",
        "webhook_secret",
        "dsn",
    }
)

# Keys that contain a secret-looking substring but are safe, and whose value is
# operationally useful in logs. Checked before the substring rules.
_SECRET_KEY_ALLOWLIST: Final[frozenset[str]] = frozenset(
    {
        "token_address",
        "token_symbol",
        "token_name",
        "token_mint",
        "token_count",
        "tokens_scanned",
        "auth_method",
        "authenticated",
        "secret_configured",
        "has_secret",
    }
)

# URL schemes whose netloc may carry user:password credentials.
_CREDENTIAL_URL_SCHEMES: Final[frozenset[str]] = frozenset(
    {
        "postgres",
        "postgresql",
        "postgresql+asyncpg",
        "postgresql+psycopg",
        "redis",
        "rediss",
        "amqp",
        "amqps",
        "mongodb",
        "mysql",
        "http",
        "https",
    }
)


def is_secret_key(key: str) -> bool:
    """Return True if a mapping key's value should be redacted."""
    lowered = key.lower()
    if lowered in _SECRET_KEY_ALLOWLIST:
        return False
    return any(marker in lowered for marker in _SECRET_KEY_SUBSTRINGS)


def mask_url_credentials(url: str) -> str:
    """Replace the password in a URL's userinfo, keeping the rest readable.

    `postgresql+asyncpg://app:s3cret@localhost:5432/db` becomes
    `postgresql+asyncpg://app:***REDACTED***@localhost:5432/db`, so the host,
    port and database stay diagnosable while the credential does not appear.

    A string that is not a parseable URL is returned unchanged; callers that
    need unconditional removal should use `redact_value`.
    """
    if "@" not in url or "//" not in url:
        return url
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    if parts.scheme.lower() not in _CREDENTIAL_URL_SCHEMES:
        return url
    if "@" not in parts.netloc:
        return url

    userinfo, _, hostinfo = parts.netloc.rpartition("@")
    if not userinfo:
        return url
    user, sep, _password = userinfo.partition(":")
    if not sep:
        # Userinfo with no password component -- nothing to mask.
        return url
    masked_netloc = f"{user}:{REDACTED}@{hostinfo}"
    return urlunsplit(
        (parts.scheme, masked_netloc, parts.path, parts.query, parts.fragment)
    )


def redact_value(value: Any, *, _depth: int = 0) -> Any:
    """Recursively redact credential-looking entries in a structure.

    Mapping values are redacted when their key looks like a secret. Strings
    that parse as credential-bearing URLs have their password masked. Nesting
    is bounded to avoid pathological recursion on malformed input.
    """
    max_depth = 12
    if _depth > max_depth:
        return "<max-depth-exceeded>"

    if isinstance(value, Mapping):
        result: dict[Any, Any] = {}
        for key, item in value.items():
            if isinstance(key, str) and is_secret_key(key):
                result[key] = REDACTED if item is not None else None
            else:
                result[key] = redact_value(item, _depth=_depth + 1)
        return result

    if isinstance(value, str):
        return mask_url_credentials(value)

    if isinstance(value, bytes | bytearray):
        return f"<{len(value)} bytes>"

    # Iterate sequences and sets, but never consume a generator or file object:
    # draining it would change program behaviour just because we logged.
    if isinstance(value, list | tuple | set | frozenset):
        items = [redact_value(item, _depth=_depth + 1) for item in value]
        if isinstance(value, tuple):
            return tuple(items)
        if isinstance(value, set | frozenset):
            # Redacted members may be unhashable; a list keeps output faithful.
            return items
        return items

    return value


class SecretRegistry:
    """Holds the literal secret values to scrub from all output.

    Populated from configuration at startup. The registry stores secrets in
    memory only; it never writes them anywhere, and `__repr__` does not reveal
    them.
    """

    def __init__(self) -> None:
        self._secrets: set[str] = set()
        self._pattern: re.Pattern[str] | None = None

    def register(self, *values: str | None) -> None:
        """Add secret values. Short, empty and placeholder values are ignored."""
        added = False
        for value in values:
            if not value or not isinstance(value, str):
                continue
            candidate = value.strip()
            if len(candidate) < MIN_SCRUBBABLE_LENGTH:
                continue
            if candidate in self._secrets:
                continue
            self._secrets.add(candidate)
            added = True
        if added:
            self._rebuild()

    def register_many(self, values: Iterable[str | None]) -> None:
        self.register(*values)

    def _rebuild(self) -> None:
        if not self._secrets:
            self._pattern = None
            return
        # Longest first, so a secret that contains another is replaced whole.
        ordered = sorted(self._secrets, key=len, reverse=True)
        self._pattern = re.compile("|".join(re.escape(s) for s in ordered))

    def scrub(self, text: str) -> str:
        """Replace every registered secret occurring in `text`."""
        if self._pattern is None or not text:
            return text
        return self._pattern.sub(REDACTED, text)

    def scrub_structure(self, value: Any, *, _depth: int = 0) -> Any:
        """Scrub registered secrets from every string inside a structure."""
        if self._pattern is None:
            return value
        max_depth = 12
        if _depth > max_depth:
            return value
        if isinstance(value, str):
            return self.scrub(value)
        if isinstance(value, Mapping):
            return {
                key: self.scrub_structure(item, _depth=_depth + 1)
                for key, item in value.items()
            }
        if isinstance(value, list | tuple):
            items = [self.scrub_structure(i, _depth=_depth + 1) for i in value]
            return tuple(items) if isinstance(value, tuple) else items
        return value

    def clear(self) -> None:
        """Forget all registered secrets. Used by tests."""
        self._secrets.clear()
        self._pattern = None

    @property
    def count(self) -> int:
        return len(self._secrets)

    def __repr__(self) -> str:
        # Never render the values themselves.
        return f"SecretRegistry(registered={len(self._secrets)})"


# Process-wide registry. Populated by `core.config` during startup validation.
secret_registry: Final[SecretRegistry] = SecretRegistry()
