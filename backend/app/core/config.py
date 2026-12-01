"""Application configuration: loading, validation and safety enforcement.

Precedence, highest first:

    constructor argument  >  environment variable  >  .env  >  config/config.yaml
    >  model default

Three rules shape this module:

1. **Validate at startup, fail with actionable non-secret messages.**
   A misconfigured application refuses to start rather than running in an
   unknown state (specification sec. 11, AGENTS.md sec. 6).

2. **Fail closed on live execution.** `TRADING_MODE`,
   `LIVE_EXECUTION_ENABLED` and `SOLANA_EXECUTION_MODE` are *assertions*, not
   switches. A live value does not enable anything -- there is nothing to
   enable, because no live execution code exists -- it stops startup. The
   check lives in `enforce_safety_invariants`, a plain function rather than a
   Pydantic validator, so it raises exactly `UnsafeConfigurationError` and can
   be unit-tested on its own.

3. **Application configuration is separate from risk limits.** Risk limits
   live in `config/risk_limits.yaml` (Milestone 4) so that operational
   settings and risk authority remain separately reviewable.

Nothing here prints or logs a configuration *value* that could be a secret.
`.env` is never echoed.
"""

from __future__ import annotations

import sys
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Final

from pydantic import (
    BaseModel,
    Field,
    ValidationError,
    field_validator,
)
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    YamlConfigSettingsSource,
)

from app import __version__
from app.core.errors import ConfigurationError, UnsafeConfigurationError
from app.core.secrets import mask_url_credentials, secret_registry

__all__ = [
    "AppEnv",
    "LogFormat",
    "LogLevel",
    "Settings",
    "enforce_safety_invariants",
    "get_settings",
    "load_settings",
    "repo_root",
]

# backend/app/core/config.py -> backend/app/core -> backend/app -> backend -> repo root
_REPO_ROOT: Final[Path] = Path(__file__).resolve().parents[3]

# The only values this application will operate under. Anything else is a
# hard startup failure. See AGENTS.md sec. 2 rule 1.
ALLOWED_TRADING_MODE: Final[str] = "paper"
ALLOWED_SOLANA_EXECUTION_MODE: Final[str] = "simulated"

# Refusing the shipped example value prevents an unconfigured deployment from
# running with a publicly known signing key.
# S105 flags this as a hardcoded password. It is the opposite: this is the
# value configuration validation REFUSES, so that an unconfigured deployment
# cannot run with the publicly known key from .env.example.
_PLACEHOLDER_SECRET_KEY: Final[str] = (
    "replace-me-with-a-locally-generated-64-byte-url-safe-secret"  # noqa: S105
)
MIN_SECRET_KEY_LENGTH: Final[int] = 32


def repo_root() -> Path:
    """Absolute path to the repository root."""
    return _REPO_ROOT


class AppEnv(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class LogLevel(StrEnum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class LogFormat(StrEnum):
    JSON = "json"
    CONSOLE = "console"


# ---------------------------------------------------------------------------
# Nested, non-secret configuration sections (sourced from config/config.yaml)
# ---------------------------------------------------------------------------


class MarketDataConfig(BaseModel):
    """Market-data freshness and request behaviour.

    Freshness thresholds are a risk control: stale data must block new entries
    (specification sec. 7). They are enforced by the risk engine in M4.
    """

    max_quote_age_seconds: Annotated[int, Field(gt=0, le=3600)] = 30
    max_candle_age_seconds: Annotated[int, Field(gt=0, le=86_400)] = 120
    default_candle_interval: str = "1m"
    request_timeout_seconds: Annotated[float, Field(gt=0, le=120)] = 10.0


class HttpConfig(BaseModel):
    """Defaults for outbound provider calls."""

    connect_timeout_seconds: Annotated[float, Field(gt=0, le=60)] = 5.0
    read_timeout_seconds: Annotated[float, Field(gt=0, le=300)] = 15.0
    max_retries: Annotated[int, Field(ge=0, le=10)] = 3
    retry_backoff_seconds: Annotated[float, Field(ge=0, le=30)] = 0.5
    # Non-idempotent operations (orders, transactions) are never blindly
    # retried -- AGENTS.md sec. 5.
    retry_only_idempotent: bool = True


class PaperTradingConfig(BaseModel):
    """Assumptions used by the simulated execution engine (M6).

    Recorded explicitly so simulated fills are never presented as
    exchange-confirmed fills (specification sec. 7). Monetary values are
    strings here and converted to Decimal at the point of use (ADR-004).
    """

    starting_balance_usdt: str = "10000.00"
    assumed_spread_bps: Annotated[int, Field(ge=0, le=10_000)] = 5
    assumed_slippage_bps: Annotated[int, Field(ge=0, le=10_000)] = 10
    taker_fee_bps: Annotated[int, Field(ge=0, le=1_000)] = 10
    maker_fee_bps: Annotated[int, Field(ge=0, le=1_000)] = 2
    assumed_latency_ms: Annotated[int, Field(ge=0, le=60_000)] = 250
    allow_partial_fills: bool = True


class MonitoringConfig(BaseModel):
    health_check_interval_seconds: Annotated[int, Field(gt=0, le=3600)] = 30
    latency_percentiles: list[int] = Field(default_factory=lambda: [50, 95, 99])

    @field_validator("latency_percentiles")
    @classmethod
    def _validate_percentiles(cls, value: list[int]) -> list[int]:
        for percentile in value:
            if not 0 < percentile < 100:
                raise ValueError(
                    f"latency percentile must be between 1 and 99, got {percentile}"
                )
        return value


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------


class Settings(BaseSettings):
    """Validated application settings.

    Field names match the environment variable names in `.env.example`
    one-for-one (case-insensitively), so there is no hidden mapping to get
    wrong.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        case_sensitive=False,
        extra="ignore",
        yaml_file=None,
        validate_default=True,
    )

    # --- Application -------------------------------------------------------
    app_name: str = "Crypto Intelligence HQ"
    app_env: AppEnv = AppEnv.DEVELOPMENT
    app_debug: bool = False
    app_host: str = "127.0.0.1"
    app_port: Annotated[int, Field(ge=1, le=65_535)] = 8000
    app_timezone: str = "UTC"

    log_level: LogLevel = LogLevel.INFO
    log_format: LogFormat = LogFormat.JSON

    cors_allowed_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000"]
    )

    # --- Security ----------------------------------------------------------
    # Required. Generate with:
    #   python -c "import secrets; print(secrets.token_urlsafe(64))"
    secret_key: str = ""
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: Annotated[int, Field(gt=0, le=1_440)] = 30
    refresh_token_ttl_days: Annotated[int, Field(gt=0, le=365)] = 7

    # --- PostgreSQL (connected in M2; validated here) ----------------------
    # 5433, not 5432: the application database is the containerized instance
    # started by `scripts/infra.ps1`. Port 5432 is a separate, pre-existing
    # native install that this project never touches (ADR-011). The default is
    # deliberately the project's own container, so a missing POSTGRES_PORT
    # cannot point the application at the owner's unrelated database.
    postgres_host: str = "127.0.0.1"
    postgres_port: Annotated[int, Field(ge=1, le=65_535)] = 5433
    postgres_db: str = "crypto_intel_hq"
    postgres_user: str = "crypto_intel_app"
    postgres_password: str = ""
    database_url: str = ""

    # --- Redis (connected in M2; validated here) ---------------------------
    redis_host: str = "127.0.0.1"
    redis_port: Annotated[int, Field(ge=1, le=65_535)] = 6379
    redis_db: Annotated[int, Field(ge=0, le=15)] = 0
    redis_password: str = ""
    redis_url: str = ""

    # --- Trading safety ----------------------------------------------------
    # Typed as plain strings so that `enforce_safety_invariants` can reject a
    # live value with a precise, loud error instead of a generic type error.
    trading_mode: str = ALLOWED_TRADING_MODE
    live_execution_enabled: bool = False
    solana_execution_mode: str = ALLOWED_SOLANA_EXECUTION_MODE

    # --- Binance (read-only research; adapters in M7) ----------------------
    binance_api_key: str = ""
    binance_api_secret: str = ""
    binance_spot_base_url: str = "https://api.binance.com"
    binance_futures_base_url: str = "https://fapi.binance.com"
    binance_futures_testnet_base_url: str = "https://testnet.binancefuture.com"
    binance_use_testnet: bool = True
    binance_recv_window_ms: Annotated[int, Field(gt=0, le=60_000)] = 5_000

    # --- Solana ------------------------------------------------------------
    solana_rpc_url: str = "https://api.mainnet-beta.solana.com"
    solana_rpc_api_key: str = ""
    solana_commitment: str = "confirmed"
    solscan_api_base_url: str = "https://public-api.solscan.io"
    solscan_api_key: str = ""
    rugcheck_api_base_url: str = "https://api.rugcheck.xyz"
    rugcheck_api_key: str = ""
    jupiter_api_base_url: str = "https://quote-api.jup.ag"

    # --- Meme-coin discovery ----------------------------------------------
    pumpfun_api_base_url: str = ""
    pumpfun_api_key: str = ""
    fomo_discovery_enabled: bool = False
    fomo_api_base_url: str = ""
    fomo_api_key: str = ""

    # --- AI providers ------------------------------------------------------
    # AI output is untrusted input and may never set or override a risk limit,
    # authorize a trade, or execute an order (AGENTS.md sec. 2 rule 8).
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-5-5"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    ai_request_timeout_seconds: Annotated[float, Field(gt=0, le=600)] = 60.0
    ai_monthly_budget_usd: Annotated[float, Field(ge=0)] = 25.0

    # --- Telegram ----------------------------------------------------------
    telegram_enabled: bool = False
    telegram_bot_token: str = ""
    telegram_owner_user_id: int = 0
    telegram_owner_chat_id: int = 0
    telegram_webhook_secret: str = ""

    # --- Nested sections (from config/config.yaml) -------------------------
    market_data: MarketDataConfig = Field(default_factory=MarketDataConfig)
    http: HttpConfig = Field(default_factory=HttpConfig)
    paper_trading: PaperTradingConfig = Field(default_factory=PaperTradingConfig)
    monitoring: MonitoringConfig = Field(default_factory=MonitoringConfig)

    # -- Validators ---------------------------------------------------------

    @field_validator("cors_allowed_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: Any) -> Any:
        """Accept a comma-separated string, as used in `.env`."""
        if isinstance(value, str):
            if not value.strip():
                return []
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("app_timezone")
    @classmethod
    def _require_utc(cls, value: str) -> str:
        """Internal timestamps are always UTC (AGENTS.md sec. 5)."""
        if value.strip().upper() != "UTC":
            raise ValueError(
                "APP_TIMEZONE must be UTC; internal timestamps are UTC-only. "
                "Display-time zone conversion belongs in the frontend."
            )
        return "UTC"

    @field_validator("jwt_algorithm")
    @classmethod
    def _supported_jwt_algorithm(cls, value: str) -> str:
        supported = {"HS256", "HS384", "HS512"}
        candidate = value.strip().upper()
        if candidate not in supported:
            raise ValueError(
                f"JWT_ALGORITHM must be one of {sorted(supported)}, got {candidate!r}"
            )
        return candidate

    # -- Derived values -----------------------------------------------------

    @property
    def app_version(self) -> str:
        return __version__

    @property
    def is_production(self) -> bool:
        return self.app_env is AppEnv.PRODUCTION

    @property
    def effective_database_url(self) -> str:
        """Assemble the async PostgreSQL URL unless one was supplied."""
        if self.database_url:
            return self.database_url
        from urllib.parse import quote

        password = quote(self.postgres_password, safe="")
        user = quote(self.postgres_user, safe="")
        return (
            f"postgresql+asyncpg://{user}:{password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def effective_redis_url(self) -> str:
        """Assemble the Redis URL unless one was supplied."""
        if self.redis_url:
            return self.redis_url
        from urllib.parse import quote

        auth = f":{quote(self.redis_password, safe='')}@" if self.redis_password else ""
        return f"redis://{auth}{self.redis_host}:{self.redis_port}/{self.redis_db}"

    def safe_database_url(self) -> str:
        """The database URL with its password masked, safe for logs."""
        return mask_url_credentials(self.effective_database_url)

    def safe_redis_url(self) -> str:
        """The Redis URL with its password masked, safe for logs."""
        return mask_url_credentials(self.effective_redis_url)

    def secret_values(self) -> list[str]:
        """Every configured secret value, for registration with the scrubber.

        Returned for redaction purposes only. Never log or serialise this.
        """
        return [
            self.secret_key,
            self.postgres_password,
            self.redis_password,
            self.binance_api_key,
            self.binance_api_secret,
            self.solana_rpc_api_key,
            self.solscan_api_key,
            self.rugcheck_api_key,
            self.pumpfun_api_key,
            self.fomo_api_key,
            self.anthropic_api_key,
            self.openai_api_key,
            self.telegram_bot_token,
            self.telegram_webhook_secret,
        ]

    def integration_status(self) -> dict[str, str]:
        """Per-integration configuration status, with no values exposed.

        Returns only `configured` / `not_configured` / `disabled`, so this is
        safe to serve over the API (specification sec. 9: never expose private
        integration credentials).

        `configured` means credentials are present -- NOT that the integration
        has been contacted or verified working. Live reachability is reported
        by the health endpoints once adapters exist (M7).
        """
        configured = "configured"
        missing = "not_configured"
        disabled = "disabled"

        return {
            "binance": configured if self.binance_api_key else missing,
            "binance_testnet": configured if self.binance_use_testnet else disabled,
            "solana_rpc": configured if self.solana_rpc_url else missing,
            "solscan": configured if self.solscan_api_key else missing,
            "rugcheck": configured if self.rugcheck_api_key else missing,
            "pumpfun": configured if self.pumpfun_api_base_url else missing,
            "fomo": (
                (configured if self.fomo_api_base_url else missing)
                if self.fomo_discovery_enabled
                else disabled
            ),
            "anthropic": configured if self.anthropic_api_key else missing,
            "openai": configured if self.openai_api_key else missing,
            "telegram": (
                (configured if self.telegram_bot_token else missing)
                if self.telegram_enabled
                else disabled
            ),
        }

    # -- Sources ------------------------------------------------------------

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Insert the YAML source below environment and `.env`.

        Order is highest-precedence first.
        """
        yaml_path = cls._yaml_path()
        sources: list[PydanticBaseSettingsSource] = [
            init_settings,
            env_settings,
            dotenv_settings,
        ]
        if yaml_path is not None:
            sources.append(YamlConfigSettingsSource(settings_cls, yaml_file=yaml_path))
        sources.append(file_secret_settings)
        return tuple(sources)

    @staticmethod
    def _yaml_path() -> Path | None:
        """Locate `config/config.yaml`, or None when absent.

        A missing file is not an error: environment variables and defaults are
        a complete configuration. `CONFIG_FILE` overrides the location, and a
        path given there that does not exist *is* an error, because the
        operator asked for a specific file.
        """
        import os

        override = os.environ.get("CONFIG_FILE")
        if override:
            candidate = Path(override).expanduser()
            if not candidate.is_absolute():
                candidate = _REPO_ROOT / candidate
            if not candidate.is_file():
                raise ConfigurationError(
                    f"CONFIG_FILE points to {candidate}, which does not exist. "
                    "Correct the path or unset CONFIG_FILE to use "
                    "config/config.yaml."
                )
            return candidate

        default = _REPO_ROOT / "config" / "config.yaml"
        return default if default.is_file() else None


# ---------------------------------------------------------------------------
# Safety enforcement
# ---------------------------------------------------------------------------


def enforce_safety_invariants(settings: Settings) -> None:
    """Refuse to run under any configuration that implies live execution.

    This is the fail-closed guard required by AGENTS.md sec. 2 rule 1 and
    specification sec. 11. It is intentionally a plain function, not a Pydantic
    validator, so that it raises exactly `UnsafeConfigurationError` and is
    directly unit-testable.

    Values are stripped and lower-cased before comparison. That only ever
    widens acceptance of genuinely safe values (`" PAPER "` is paper); it can
    never cause a live value to be accepted.

    Raises:
        UnsafeConfigurationError: if any setting names a live mode.
    """
    violations: list[str] = []

    trading_mode = settings.trading_mode.strip().lower()
    if trading_mode != ALLOWED_TRADING_MODE:
        violations.append(
            f"TRADING_MODE must be '{ALLOWED_TRADING_MODE}', got "
            f"'{settings.trading_mode}'"
        )

    if settings.live_execution_enabled:
        violations.append(
            "LIVE_EXECUTION_ENABLED must be false. Live execution is not "
            "implemented and must not be enabled"
        )

    solana_mode = settings.solana_execution_mode.strip().lower()
    if solana_mode != ALLOWED_SOLANA_EXECUTION_MODE:
        violations.append(
            f"SOLANA_EXECUTION_MODE must be '{ALLOWED_SOLANA_EXECUTION_MODE}', "
            f"got '{settings.solana_execution_mode}'"
        )

    if violations:
        raise UnsafeConfigurationError(
            "Refusing to start: configuration requests live execution, which "
            "this application does not implement and will not enable. "
            + "; ".join(violations)
            + ". Enabling live trading is not a configuration change; it "
            "requires a separate, explicitly authorized code change "
            "(see docs/DECISIONS.md ADR-003).",
            details={"violations": violations},
        )


def _validate_consistency(settings: Settings) -> None:
    """Cross-field checks that types alone cannot express.

    Every message names the setting to change and never includes its value,
    since the value may be a secret.
    """
    problems: list[str] = []

    # -- Signing key --
    if not settings.secret_key:
        problems.append(
            "SECRET_KEY is not set. Copy .env.example to .env and generate one "
            'with: python -c "import secrets; print(secrets.token_urlsafe(64))"'
        )
    elif settings.secret_key == _PLACEHOLDER_SECRET_KEY:
        problems.append(
            "SECRET_KEY is still the placeholder from .env.example. Generate a "
            'real one with: python -c "import secrets; '
            'print(secrets.token_urlsafe(64))"'
        )
    elif len(settings.secret_key) < MIN_SECRET_KEY_LENGTH:
        problems.append(
            f"SECRET_KEY must be at least {MIN_SECRET_KEY_LENGTH} characters "
            f"(got {len(settings.secret_key)})"
        )

    # -- Database --
    if not settings.database_url and not settings.postgres_password:
        problems.append(
            "POSTGRES_PASSWORD is not set and DATABASE_URL was not supplied. "
            "The local PostgreSQL instance requires password authentication; "
            "see the database setup section of README.md"
        )

    # -- Binance: a key without its secret cannot sign a request --
    if bool(settings.binance_api_key) != bool(settings.binance_api_secret):
        problems.append(
            "BINANCE_API_KEY and BINANCE_API_SECRET must be set together "
            "(exactly one of them is currently set)"
        )

    # -- Telegram: approval authority requires a verified owner identity --
    if settings.telegram_enabled:
        if not settings.telegram_bot_token:
            problems.append(
                "TELEGRAM_ENABLED is true but TELEGRAM_BOT_TOKEN is not set"
            )
        if not settings.telegram_owner_user_id:
            problems.append(
                "TELEGRAM_ENABLED is true but TELEGRAM_OWNER_USER_ID is not "
                "set. Approval requires a verified owner identity; an "
                "unidentified Telegram user must never be able to approve"
            )
        if not settings.telegram_webhook_secret:
            problems.append(
                "TELEGRAM_ENABLED is true but TELEGRAM_WEBHOOK_SECRET is not "
                "set. Inbound callbacks must be verified server-side"
            )

    # -- Fomo: documented, authorized sources only --
    if settings.fomo_discovery_enabled and not settings.fomo_api_base_url:
        problems.append(
            "FOMO_DISCOVERY_ENABLED is true but FOMO_API_BASE_URL is not set. "
            "Only documented, authorized data sources may be used; private "
            "endpoints must not be scraped"
        )

    # -- Production hardening --
    if settings.is_production:
        if settings.app_debug:
            problems.append("APP_DEBUG must be false when APP_ENV is production")
        if any(origin == "*" for origin in settings.cors_allowed_origins):
            problems.append(
                "CORS_ALLOWED_ORIGINS must not include '*' when APP_ENV is production"
            )

    if problems:
        raise ConfigurationError(
            "Configuration is invalid:\n  - " + "\n  - ".join(problems),
            details={"problems": problems},
        )


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------


def load_settings(**overrides: Any) -> Settings:
    """Build, validate and safety-check settings.

    Order matters: structure, then safety, then consistency. The safety check
    runs before the consistency check so that a configuration which is both
    unsafe and incomplete reports the unsafe condition -- the more serious one.

    Registers every configured secret with the scrubber so it can be removed
    from log output (see `core.secrets`).

    Raises:
        ConfigurationError: structure or consistency is invalid.
        UnsafeConfigurationError: configuration implies live execution.
    """
    try:
        settings = Settings(**overrides)
    except ValidationError as exc:
        raise ConfigurationError(
            _format_validation_error(exc),
            details={"error_count": exc.error_count()},
        ) from exc

    enforce_safety_invariants(settings)
    _validate_consistency(settings)

    secret_registry.register_many(settings.secret_values())
    return settings


def _format_validation_error(exc: ValidationError) -> str:
    """Render a Pydantic error without echoing any submitted value.

    Pydantic includes the offending input in its default rendering. For
    settings that input may be a credential, so only the field location and
    the rule that failed are reported.
    """
    lines: list[str] = []
    for error in exc.errors():
        location = ".".join(str(part) for part in error["loc"]) or "<root>"
        env_name = location.upper().replace(".", "__")
        lines.append(f"{env_name}: {error['msg']}")
    return (
        "Configuration is invalid:\n  - "
        + "\n  - ".join(lines)
        + "\n(values are omitted from this message because they may be secrets)"
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Process-wide settings, loaded once.

    Cached so that configuration is read and validated a single time per
    process. Tests call `get_settings.cache_clear()` between cases.
    """
    return load_settings()


def main() -> int:
    """`python -m app.core.config` -- validate configuration and report.

    Prints a non-secret summary. Exit code 0 means the configuration is valid
    and safe; 1 means the application would refuse to start.
    """
    try:
        settings = load_settings()
    except UnsafeConfigurationError as exc:
        print("UNSAFE CONFIGURATION -- startup refused\n", file=sys.stderr)
        print(exc.message, file=sys.stderr)
        return 1
    except ConfigurationError as exc:
        print("INVALID CONFIGURATION -- startup refused\n", file=sys.stderr)
        print(exc.message, file=sys.stderr)
        return 1

    print("Configuration valid.\n")
    print(f"  app            : {settings.app_name} v{settings.app_version}")
    print(f"  environment    : {settings.app_env}")
    print(f"  bind           : {settings.app_host}:{settings.app_port}")
    print(f"  log            : {settings.log_level} / {settings.log_format}")
    print(f"  database       : {settings.safe_database_url()}")
    print(f"  redis          : {settings.safe_redis_url()}")
    print(f"  trading mode   : {settings.trading_mode}")
    print(f"  live execution : {settings.live_execution_enabled} (must be False)")
    print(f"  solana exec    : {settings.solana_execution_mode}")
    print(f"  secrets scrubbed: {secret_registry.count}")
    print("\n  integrations:")
    for name, status in sorted(settings.integration_status().items()):
        print(f"    {name:<16} {status}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
