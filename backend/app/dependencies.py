"""FastAPI dependency providers.

Every externally-supplied collaborator reaches a route through one of these, so
tests can substitute it with `app.dependency_overrides` instead of patching
module globals (AGENTS.md sec. 5: make external dependencies injectable).

Settings are resolved from the *application instance* rather than from the
process-wide cache. That matters: `create_app(settings)` can be given explicit
settings, and a route that consulted the global cache instead would silently
ignore them and read the ambient environment -- which is both a correctness bug
and a test-isolation hazard.
"""

from __future__ import annotations

from starlette.requests import Request

from app.core.config import Settings, get_settings
from app.core.health import HealthRegistry, health_registry

__all__ = ["get_health_registry", "get_settings_dep"]


def get_settings_dep(request: Request) -> Settings:
    """The settings the running application was built with.

    Falls back to the cached process-wide settings only when an application was
    constructed without them, which `create_app` never does.
    """
    settings: Settings | None = getattr(request.app.state, "settings", None)
    if settings is not None:
        return settings
    return get_settings()  # pragma: no cover - create_app always sets state


def get_health_registry() -> HealthRegistry:
    """The process-wide component health registry."""
    return health_registry
