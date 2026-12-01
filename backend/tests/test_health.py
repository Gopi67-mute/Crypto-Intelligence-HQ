"""Health registry behaviour and the health endpoints."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from app.core.health import (
    ComponentHealth,
    ComponentStatus,
    HealthRegistry,
    health_registry,
)

# ---------------------------------------------------------------------------
# Registry aggregation
# ---------------------------------------------------------------------------


@pytest.mark.unit
async def test_empty_registry_is_ready() -> None:
    registry = HealthRegistry()
    report = await registry.run_all()
    assert report.is_ready is True
    assert report.components == ()


@pytest.mark.unit
async def test_healthy_components_aggregate_to_ok() -> None:
    registry = HealthRegistry()

    async def ok() -> ComponentHealth:
        return ComponentHealth(name="thing", status=ComponentStatus.OK)

    registry.register("thing", ok)
    report = await registry.run_all()

    assert report.status is ComponentStatus.OK
    assert report.is_ready is True


@pytest.mark.unit
async def test_unhealthy_required_component_blocks_readiness() -> None:
    """Fail closed: a required component that is down means not ready."""
    registry = HealthRegistry()

    async def down() -> ComponentHealth:
        return ComponentHealth(
            name="database",
            status=ComponentStatus.UNAVAILABLE,
            detail="connection refused",
        )

    registry.register("database", down, required=True)
    report = await registry.run_all()

    assert report.status is ComponentStatus.UNAVAILABLE
    assert report.is_ready is False


@pytest.mark.unit
async def test_unhealthy_optional_component_only_degrades() -> None:
    registry = HealthRegistry()

    async def ok() -> ComponentHealth:
        return ComponentHealth(name="core", status=ComponentStatus.OK)

    async def down() -> ComponentHealth:
        return ComponentHealth(name="extra", status=ComponentStatus.UNAVAILABLE)

    registry.register("core", ok, required=True)
    registry.register("extra", down, required=False)
    report = await registry.run_all()

    assert report.status is ComponentStatus.DEGRADED
    assert report.is_ready is False


@pytest.mark.unit
async def test_raising_check_is_reported_unavailable_not_healthy() -> None:
    """A check that explodes must never be read as success."""
    registry = HealthRegistry()

    async def broken() -> ComponentHealth:
        raise RuntimeError("connection string postgres://user:pw@host/db failed")

    registry.register("broken", broken)
    report = await registry.run_all()

    assert report.is_ready is False
    component = report.components[0]
    assert component.status is ComponentStatus.UNAVAILABLE
    assert "RuntimeError" in component.detail
    # The exception message may embed a connection string, so it is not shown.
    assert "postgres://" not in component.detail
    assert "pw" not in component.detail


@pytest.mark.unit
async def test_hanging_check_times_out_and_fails_closed() -> None:
    """A hung dependency must not hang the health endpoint."""
    registry = HealthRegistry()

    async def hangs() -> ComponentHealth:
        await asyncio.sleep(10)
        raise AssertionError("should never be reached")

    registry.register("hangs", hangs, timeout_seconds=0.05)
    report = await registry.run_all()

    assert report.is_ready is False
    assert report.components[0].status is ComponentStatus.UNAVAILABLE
    assert "did not complete" in report.components[0].detail


@pytest.mark.unit
async def test_latency_is_measured() -> None:
    registry = HealthRegistry()

    async def slow() -> ComponentHealth:
        await asyncio.sleep(0.02)
        return ComponentHealth(name="slow", status=ComponentStatus.OK)

    registry.register("slow", slow)
    report = await registry.run_all()

    latency = report.components[0].latency_ms
    assert latency is not None
    assert latency >= 15


@pytest.mark.unit
async def test_checks_run_concurrently() -> None:
    """Three 50ms checks must take ~50ms in total, not ~150ms."""
    registry = HealthRegistry()

    async def slow_check(name: str) -> ComponentHealth:
        await asyncio.sleep(0.05)
        return ComponentHealth(name=name, status=ComponentStatus.OK)

    for name in ("a", "b", "c"):
        registry.register(name, lambda n=name: slow_check(n))  # type: ignore[misc]

    loop = asyncio.get_running_loop()
    started = loop.time()
    await registry.run_all()
    elapsed = loop.time() - started

    assert elapsed < 0.14, f"checks appear to run serially ({elapsed:.3f}s)"


@pytest.mark.unit
async def test_reregistering_a_name_replaces_the_check() -> None:
    registry = HealthRegistry()

    async def first() -> ComponentHealth:
        return ComponentHealth(name="x", status=ComponentStatus.UNAVAILABLE)

    async def second() -> ComponentHealth:
        return ComponentHealth(name="x", status=ComponentStatus.OK)

    registry.register("x", first)
    registry.register("x", second)
    report = await registry.run_all()

    assert len(report.components) == 1
    assert report.is_ready is True


@pytest.mark.unit
def test_declaring_pending_components_is_visible() -> None:
    registry = HealthRegistry()
    registry.declare_not_yet_covered("postgresql", "redis")
    assert registry.pending_names == ("postgresql", "redis")


@pytest.mark.unit
def test_declaring_pending_components_is_idempotent() -> None:
    registry = HealthRegistry()
    registry.declare_not_yet_covered("redis")
    registry.declare_not_yet_covered("redis")
    assert registry.pending_names == ("redis",)


@pytest.mark.unit
async def test_registering_a_pending_component_removes_it_from_pending() -> None:
    """Once a real check exists, the component is no longer 'uncovered'."""
    registry = HealthRegistry()
    registry.declare_not_yet_covered("redis")

    async def redis_ok() -> ComponentHealth:
        return ComponentHealth(name="redis", status=ComponentStatus.OK)

    registry.register("redis", redis_ok)
    report = await registry.run_all()

    assert "redis" not in report.not_yet_covered
    assert report.components[0].name == "redis"


# ---------------------------------------------------------------------------
# Liveness endpoint
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_liveness_returns_ok(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200

    body = response.json()
    assert body["status"] == "ok"
    assert body["service"]
    assert body["version"]
    assert body["environment"] == "test"
    assert body["uptime_seconds"] >= 0
    assert body["timestamp"].endswith(("Z", "+00:00"))


@pytest.mark.unit
def test_liveness_does_not_depend_on_components(client: TestClient) -> None:
    """Liveness must stay 200 even when a dependency is down.

    Otherwise a database outage would trigger a restart loop, which cannot fix
    it and loses in-process state.
    """

    async def down() -> ComponentHealth:
        return ComponentHealth(name="database", status=ComponentStatus.UNAVAILABLE)

    health_registry.register("database", down, required=True)

    assert client.get("/api/v1/health").status_code == 200
    assert client.get("/api/v1/health/ready").status_code == 503


# ---------------------------------------------------------------------------
# Readiness endpoint
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_readiness_reports_registered_components(client: TestClient) -> None:
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 200

    body = response.json()
    assert body["ready"] is True
    assert body["status"] == "ok"

    names = {component["name"] for component in body["components"]}
    assert {"configuration", "logging"} <= names


@pytest.mark.unit
def test_readiness_declares_uncovered_components(client: TestClient) -> None:
    """Readiness must not be read as covering the database or Redis yet.

    Reporting an unbuilt dependency as healthy would be fabricating a
    verification result; listing it as uncovered is the honest alternative.
    """
    body = client.get("/api/v1/health/ready").json()
    assert set(body["not_yet_covered"]) == {"postgresql", "redis"}


@pytest.mark.unit
def test_readiness_returns_503_when_a_required_component_fails(
    client: TestClient,
) -> None:
    async def down() -> ComponentHealth:
        return ComponentHealth(
            name="redis",
            status=ComponentStatus.UNAVAILABLE,
            detail="not installed",
        )

    health_registry.register("redis", down, required=True)

    response = client.get("/api/v1/health/ready")
    assert response.status_code == 503

    body = response.json()
    assert body["ready"] is False
    failing = next(c for c in body["components"] if c["name"] == "redis")
    assert failing["status"] == "unavailable"


@pytest.mark.security
def test_health_endpoints_expose_no_credentials(
    client: TestClient,
    settings: object,
) -> None:
    """No connection string, password or token in either health response."""
    from tests.conftest import TEST_DB_PASSWORD, TEST_SECRET_KEY

    for path in ("/api/v1/health", "/api/v1/health/ready"):
        text = client.get(path).text
        assert TEST_SECRET_KEY not in text
        assert TEST_DB_PASSWORD not in text
        assert "postgresql+asyncpg://" not in text
        assert "password" not in text.lower()
