"""System information endpoints.

Everything returned here is non-sensitive by construction. Integration status
is reported as `configured` / `not_configured` / `disabled` -- never a key, a
token, a connection string or a masked fragment of one (specification sec. 9:
never expose private integration credentials through API responses).

`configured` means credentials are present. It does **not** mean the
integration has been contacted or verified; claiming otherwise would be
fabricating a verification result (AGENTS.md sec. 2 rule 11).
"""

from __future__ import annotations

import platform
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.core.config import Settings
from app.dependencies import get_settings_dep

__all__ = ["router"]

router = APIRouter(prefix="/system", tags=["system"])


class SafetyStatus(BaseModel):
    """The operating-mode guarantees this build enforces."""

    trading_mode: str = Field(description="Always 'paper'.")
    live_execution_enabled: bool = Field(
        description="Always false. Live execution is not implemented."
    )
    solana_execution_mode: str = Field(description="Always 'simulated'.")
    live_execution_implemented: bool = Field(
        description=(
            "Whether any live order-placement code path exists in this build. "
            "Always false: enabling live trading is not a configuration "
            "change, it requires a separate authorized code change."
        )
    )
    human_approval_required: bool = Field(
        description="Every trade entry requires explicit human authorization."
    )


class RuntimeInfo(BaseModel):
    python_version: str
    platform: str


class SystemInfoResponse(BaseModel):
    service: str
    version: str
    environment: str
    debug: bool
    timezone: str = Field(description="Internal timestamps are always UTC.")
    safety: SafetyStatus
    runtime: RuntimeInfo
    timestamp: datetime


class IntegrationsResponse(BaseModel):
    """Configuration status per integration. Contains no credential material."""

    integrations: dict[str, str]
    legend: dict[str, str]
    timestamp: datetime


@router.get("", response_model=SystemInfoResponse, summary="System information")
async def system_info(
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> SystemInfoResponse:
    """Non-sensitive build, environment and safety information."""
    return SystemInfoResponse(
        service=settings.app_name,
        version=settings.app_version,
        environment=str(settings.app_env),
        debug=settings.app_debug,
        timezone=settings.app_timezone,
        safety=SafetyStatus(
            trading_mode=settings.trading_mode,
            live_execution_enabled=settings.live_execution_enabled,
            solana_execution_mode=settings.solana_execution_mode,
            # Hard-coded false, not read from configuration: no live
            # execution adapter exists in this repository.
            live_execution_implemented=False,
            human_approval_required=True,
        ),
        runtime=RuntimeInfo(
            python_version=platform.python_version(),
            platform=f"{platform.system()} {platform.release()}",
        ),
        timestamp=datetime.now(UTC),
    )


@router.get(
    "/integrations",
    response_model=IntegrationsResponse,
    summary="Integration configuration status",
)
async def integrations(
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> IntegrationsResponse:
    """Report which integrations have credentials configured.

    Returns status words only. No value, prefix or length of any credential is
    included.
    """
    return IntegrationsResponse(
        integrations=settings.integration_status(),
        legend={
            "configured": (
                "credentials are present; NOT a statement that the "
                "integration has been contacted or verified"
            ),
            "not_configured": "no credentials supplied",
            "disabled": "switched off by configuration",
        },
        timestamp=datetime.now(UTC),
    )
