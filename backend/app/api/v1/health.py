"""Health endpoints.

Two distinct questions, deliberately separated:

* `GET /health` -- **liveness.** Is the process up and serving? Used by a
  supervisor to decide whether to restart. It performs no dependency I/O, so a
  database outage never causes a restart loop.

* `GET /health/ready` -- **readiness.** Are the components this application
  needs actually working? Returns 503 when a required component is unhealthy,
  so a caller can tell "serving" from "able to do useful work".

Neither endpoint exposes a connection string, credential or internal address
(specification sec. 13: do not expose sensitive information in health
endpoints).
"""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, Field

from app.core.config import Settings
from app.core.health import ComponentStatus, HealthRegistry
from app.dependencies import get_health_registry, get_settings_dep

__all__ = ["router"]

router = APIRouter(prefix="/health", tags=["health"])

# Captured at import so uptime is measured from process start.
_PROCESS_STARTED_AT: Final[float] = time.monotonic()
_PROCESS_STARTED_WALL: Final[datetime] = datetime.now(UTC)


def _uptime_seconds() -> float:
    return round(time.monotonic() - _PROCESS_STARTED_AT, 3)


class LivenessResponse(BaseModel):
    """Process is up. Says nothing about dependencies."""

    status: str = Field(examples=["ok"])
    service: str
    version: str
    environment: str
    uptime_seconds: float
    timestamp: datetime = Field(description="UTC, ISO 8601")


class ComponentResponse(BaseModel):
    name: str
    status: ComponentStatus
    detail: str = ""
    latency_ms: float | None = None


class ReadinessResponse(BaseModel):
    """Aggregated dependency health."""

    status: ComponentStatus
    ready: bool
    components: list[ComponentResponse]
    not_yet_covered: list[str] = Field(
        default_factory=list,
        description=(
            "Components that exist in the architecture but have no health "
            "check yet, because the milestone implementing them has not "
            "landed. Listed explicitly so readiness is not read as a "
            "stronger statement than it is."
        ),
    )
    timestamp: datetime


@router.get(
    "",
    response_model=LivenessResponse,
    summary="Liveness probe",
    status_code=status.HTTP_200_OK,
)
async def liveness(
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> LivenessResponse:
    """Return 200 whenever the process is serving requests."""
    return LivenessResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=str(settings.app_env),
        uptime_seconds=_uptime_seconds(),
        timestamp=datetime.now(UTC),
    )


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    summary="Readiness probe",
    responses={
        503: {
            "description": (
                "A required component is unhealthy. The body reports which."
            )
        }
    },
)
async def readiness(
    response: Response,
    registry: Annotated[HealthRegistry, Depends(get_health_registry)],
) -> ReadinessResponse:
    """Aggregate every registered component check.

    Fails closed: a required component that is unhealthy, raised, or timed out
    yields 503.
    """
    report = await registry.run_all()

    if not report.is_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return ReadinessResponse(
        status=report.status,
        ready=report.is_ready,
        components=[
            ComponentResponse(
                name=component.name,
                status=component.status,
                detail=component.detail,
                latency_ms=component.latency_ms,
            )
            for component in report.components
        ],
        not_yet_covered=list(report.not_yet_covered),
        timestamp=datetime.now(UTC),
    )
