"""Application factory.

`create_app()` builds a fully wired FastAPI application. Configuration is
loaded and validated *here*, before the first request can be served, so a
misconfigured or unsafe deployment fails at startup rather than part-way
through handling traffic.

Startup order is deliberate:

1. Load and validate configuration -- including the fail-closed live-execution
   guard. A failure here propagates and the process does not start.
2. Register configured secrets with the scrubber, then configure logging, so
   no log line can be emitted before redaction is active.
3. Build the app, install middleware and handlers, mount routes.
4. Register health checks for components that actually exist.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.error_handlers import register_exception_handlers
from app.api.v1 import API_V1_PREFIX
from app.api.v1.router import api_v1_router
from app.core.config import Settings, load_settings
from app.core.health import ComponentHealth, ComponentStatus, health_registry
from app.core.logging import configure_logging, get_logger, is_logging_configured
from app.core.middleware import CorrelationIdMiddleware, RequestLoggingMiddleware
from app.core.secrets import secret_registry

__all__ = ["create_app"]

logger = get_logger(__name__)

# Architectural components with no health check yet. Declared explicitly so
# readiness is never read as covering more than it does.
_COMPONENTS_PENDING = ("postgresql", "redis")


def _register_core_health_checks(settings: Settings) -> None:
    """Register checks for the components that exist at this milestone.

    Only `configuration` is a real check today. The database and Redis are
    declared pending rather than reported healthy -- claiming health for an
    unbuilt dependency would be fabricating a verification result.
    """

    async def check_configuration() -> ComponentHealth:
        # Reaching here means configuration loaded, validated and passed the
        # safety invariants, since the app would not have started otherwise.
        return ComponentHealth(
            name="configuration",
            status=ComponentStatus.OK,
            detail=f"validated; trading_mode={settings.trading_mode}",
        )

    async def check_logging() -> ComponentHealth:
        if is_logging_configured():
            return ComponentHealth(
                name="logging",
                status=ComponentStatus.OK,
                detail=f"{settings.log_format} at {settings.log_level}",
            )
        return ComponentHealth(
            name="logging",
            status=ComponentStatus.DEGRADED,
            detail="logging was not configured by the application factory",
        )

    health_registry.register("configuration", check_configuration, required=True)
    health_registry.register("logging", check_logging, required=True)
    health_registry.declare_not_yet_covered(*_COMPONENTS_PENDING)


def _build_lifespan(settings: Settings):  # type: ignore[no-untyped-def]
    """Construct the lifespan context manager for this settings instance."""

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "application_starting",
            service=settings.app_name,
            version=settings.app_version,
            environment=str(settings.app_env),
            # Safety posture is logged at every startup so the operating mode
            # is always evidenced in the record.
            trading_mode=settings.trading_mode,
            live_execution_enabled=settings.live_execution_enabled,
            solana_execution_mode=settings.solana_execution_mode,
            # Named to avoid the redaction allowlist: a field whose key
            # contains "secret" would have this count replaced with
            # ***REDACTED***, which is useless.
            redaction_registry_size=secret_registry.count,
        )
        logger.info(
            "safety_posture",
            live_execution_implemented=False,
            human_approval_required=True,
            note=(
                "paper trading only; no live order-placement or real swap "
                "code path exists in this build"
            ),
        )
        try:
            yield
        finally:
            # Graceful shutdown (specification sec. 13). Background task
            # supervision and state reconciliation are added by the milestones
            # that introduce them.
            logger.info("application_stopped", service=settings.app_name)

    return lifespan


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the application.

    Args:
        settings: pre-built settings, used by tests. When omitted,
            configuration is loaded and validated from the environment,
            `.env` and `config/config.yaml`.

    Raises:
        ConfigurationError: configuration is missing or inconsistent.
        UnsafeConfigurationError: configuration implies live execution. The
            process must not start.
    """
    # Step 1-2: configuration (with the safety guard) before any logging.
    resolved = settings if settings is not None else load_settings()
    if settings is not None:
        # Settings supplied directly still need their secrets scrubbed.
        secret_registry.register_many(resolved.secret_values())

    configure_logging(level=resolved.log_level, log_format=resolved.log_format)

    # Step 3: build and wire.
    app = FastAPI(
        title=resolved.app_name,
        version=resolved.app_version,
        description=(
            "Cryptocurrency intelligence and research platform. "
            "**Paper trading only** -- no live order execution or real Solana "
            "swap code path exists in this build."
        ),
        docs_url="/docs",
        redoc_url=None,
        openapi_url="/openapi.json",
        lifespan=_build_lifespan(resolved),
    )

    app.state.settings = resolved

    # Middleware executes in reverse registration order, so the correlation ID
    # is bound before request logging runs and is present on its log line.
    app.add_middleware(RequestLoggingMiddleware)
    app.add_middleware(CorrelationIdMiddleware)

    if resolved.cors_allowed_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=resolved.cors_allowed_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "X-Correlation-ID"],
            expose_headers=["X-Correlation-ID"],
        )

    register_exception_handlers(app)
    app.include_router(api_v1_router, prefix=API_V1_PREFIX)

    # Step 4: health checks for what exists.
    _register_core_health_checks(resolved)

    return app
