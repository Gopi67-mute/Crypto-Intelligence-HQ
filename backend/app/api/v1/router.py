"""Aggregate router for API version 1.

Endpoint groups from specification sec. 9 are mounted here by the milestone
that implements them. A group is not mounted until it has working logic, so the
generated OpenAPI document never advertises an endpoint that does not work.

Mounted now (M1):      /health, /system
Scheduled:             /auth (M3), /risk (M4), /proposals + /approvals (M5),
                       /orders + /positions (M6), /market + /tokens + /meme +
                       /wallets + /security + /binance/* + /ai (M7),
                       /notifications (M8), /dashboard + /portfolio +
                       /analytics + /settings (M9)
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import health, system

__all__ = ["api_v1_router"]

api_v1_router = APIRouter()

api_v1_router.include_router(health.router)
api_v1_router.include_router(system.router)
