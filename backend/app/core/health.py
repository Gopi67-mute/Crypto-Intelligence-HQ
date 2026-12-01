"""Component health reporting.

A registry of named checks that the health endpoints aggregate. Milestones add
their own components as real clients appear -- the database and Redis in M2,
providers in M7 -- so the endpoint reports exactly what exists and nothing
more.

Two rules:

* **Only real checks are registered.** A component with no client yet is
  absent from the report rather than listed as healthy. Reporting an unbuilt
  dependency as `ok` would be fabricating a verification result, which
  AGENTS.md sec. 2 rule 11 forbids.

* **Checks fail closed.** A check that raises, or exceeds its timeout, is
  reported `unavailable`. A hung dependency must not hang the health endpoint
  or be mistaken for a healthy one.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Final

from app.core.logging import get_logger

__all__ = [
    "ComponentHealth",
    "ComponentStatus",
    "HealthRegistry",
    "HealthReport",
    "health_registry",
]

logger = get_logger(__name__)

DEFAULT_CHECK_TIMEOUT_SECONDS: Final[float] = 5.0


class ComponentStatus(StrEnum):
    """The health of a single component.

    `NOT_CONFIGURED` is distinct from `UNAVAILABLE` on purpose: a component the
    operator never configured is not a fault, whereas one that is configured
    and unreachable is.
    """

    OK = "ok"
    DEGRADED = "degraded"
    UNAVAILABLE = "unavailable"
    NOT_CONFIGURED = "not_configured"


@dataclass(frozen=True, slots=True)
class ComponentHealth:
    """The outcome of one component check."""

    name: str
    status: ComponentStatus
    detail: str = ""
    latency_ms: float | None = None

    @property
    def is_healthy(self) -> bool:
        return self.status is ComponentStatus.OK


@dataclass(frozen=True, slots=True)
class HealthReport:
    """Aggregated health across every registered component."""

    status: ComponentStatus
    components: tuple[ComponentHealth, ...]
    # Components deliberately not covered yet, so a reader can tell the
    # difference between "healthy" and "not checked".
    not_yet_covered: tuple[str, ...] = ()

    @property
    def is_ready(self) -> bool:
        return self.status is ComponentStatus.OK


CheckFn = Callable[[], Awaitable[ComponentHealth]]


@dataclass
class _RegisteredCheck:
    name: str
    check: CheckFn
    required: bool
    timeout_seconds: float


@dataclass
class HealthRegistry:
    """Holds the component checks the health endpoints aggregate."""

    _checks: dict[str, _RegisteredCheck] = field(default_factory=dict)
    _not_yet_covered: list[str] = field(default_factory=list)

    def register(
        self,
        name: str,
        check: CheckFn,
        *,
        required: bool = True,
        timeout_seconds: float = DEFAULT_CHECK_TIMEOUT_SECONDS,
    ) -> None:
        """Register a component check.

        `required=True` means the component's health gates readiness. A
        re-registered name replaces the previous check, which keeps tests
        independent.
        """
        self._checks[name] = _RegisteredCheck(
            name=name,
            check=check,
            required=required,
            timeout_seconds=timeout_seconds,
        )
        if name in self._not_yet_covered:
            self._not_yet_covered.remove(name)

    def declare_not_yet_covered(self, *names: str) -> None:
        """Record components that exist in the design but have no check yet.

        These appear in the report as explicitly uncovered, so readiness is
        never read as a stronger statement than it is.
        """
        for name in names:
            if name not in self._checks and name not in self._not_yet_covered:
                self._not_yet_covered.append(name)

    def unregister(self, name: str) -> None:
        self._checks.pop(name, None)

    def clear(self) -> None:
        """Remove all checks. Used by tests."""
        self._checks.clear()
        self._not_yet_covered.clear()

    @property
    def registered_names(self) -> tuple[str, ...]:
        return tuple(self._checks)

    @property
    def pending_names(self) -> tuple[str, ...]:
        """Components declared as having no health check yet."""
        return tuple(self._not_yet_covered)

    async def _run_one(self, registered: _RegisteredCheck) -> ComponentHealth:
        started = time.perf_counter()
        try:
            result = await asyncio.wait_for(
                registered.check(),
                timeout=registered.timeout_seconds,
            )
        except TimeoutError:
            elapsed = (time.perf_counter() - started) * 1000
            logger.warning(
                "health_check_timeout",
                component=registered.name,
                timeout_seconds=registered.timeout_seconds,
            )
            return ComponentHealth(
                name=registered.name,
                status=ComponentStatus.UNAVAILABLE,
                detail=(
                    f"check did not complete within {registered.timeout_seconds:g}s"
                ),
                latency_ms=round(elapsed, 2),
            )
        # A broad catch is correct here: a check that raises for any reason is
        # a component that is not healthy, which is a result, not a crash.
        except Exception as exc:
            elapsed = (time.perf_counter() - started) * 1000
            logger.warning(
                "health_check_failed",
                component=registered.name,
                error_type=type(exc).__name__,
            )
            return ComponentHealth(
                name=registered.name,
                status=ComponentStatus.UNAVAILABLE,
                # The exception type is safe to surface; its message may embed
                # a connection string, so it is not included.
                detail=f"check raised {type(exc).__name__}",
                latency_ms=round(elapsed, 2),
            )

        elapsed = (time.perf_counter() - started) * 1000
        if result.latency_ms is None:
            return ComponentHealth(
                name=result.name,
                status=result.status,
                detail=result.detail,
                latency_ms=round(elapsed, 2),
            )
        return result

    async def run_all(self) -> HealthReport:
        """Run every registered check concurrently and aggregate the result.

        Aggregation is fail-closed: any required component that is not `ok`
        makes the overall status unhealthy. A non-required component that is
        unhealthy degrades the report without blocking readiness.
        """
        if not self._checks:
            return HealthReport(
                status=ComponentStatus.OK,
                components=(),
                not_yet_covered=tuple(self._not_yet_covered),
            )

        registered = list(self._checks.values())
        results = await asyncio.gather(
            *(self._run_one(item) for item in registered),
        )

        required_names = {item.name for item in registered if item.required}
        overall = ComponentStatus.OK
        for result in results:
            if result.is_healthy:
                continue
            if result.name in required_names:
                overall = ComponentStatus.UNAVAILABLE
                break
            overall = ComponentStatus.DEGRADED

        return HealthReport(
            status=overall,
            components=tuple(results),
            not_yet_covered=tuple(self._not_yet_covered),
        )


# Process-wide registry, populated by the application factory.
health_registry: Final[HealthRegistry] = HealthRegistry()
