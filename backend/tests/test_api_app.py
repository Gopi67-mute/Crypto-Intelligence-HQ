"""Application factory, middleware, error envelope and the system endpoints."""

from __future__ import annotations

import json
from collections.abc import Callable

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.correlation import CORRELATION_ID_HEADER
from app.core.errors import (
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
    UpstreamError,
)
from tests.conftest import TEST_DB_PASSWORD, TEST_SECRET_KEY

# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_create_app_returns_configured_application(app: FastAPI) -> None:
    assert isinstance(app, FastAPI)
    assert app.title
    assert app.version


@pytest.mark.unit
def test_settings_are_attached_to_app_state(
    app: FastAPI,
    settings: Settings,
) -> None:
    assert app.state.settings is settings


@pytest.mark.unit
def test_only_implemented_route_groups_are_mounted(app: FastAPI) -> None:
    """The OpenAPI document must not advertise endpoints that do not exist.

    Read from the generated schema rather than `app.routes`: FastAPI 0.165
    nests included routers in an internal `_IncludedRouter` instead of
    flattening them, so `app.routes` does not expose leaf paths. The schema is
    both stable across versions and the thing this test is really about.
    """
    api_paths = {path for path in app.openapi()["paths"] if path.startswith("/api/")}

    assert "/api/v1/health" in api_paths
    assert "/api/v1/health/ready" in api_paths
    assert "/api/v1/system" in api_paths
    assert "/api/v1/system/integrations" in api_paths

    # Scheduled for later milestones; must not be present yet.
    for unimplemented in (
        "/api/v1/auth",
        "/api/v1/proposals",
        "/api/v1/approvals",
        "/api/v1/orders",
        "/api/v1/positions",
        "/api/v1/risk",
    ):
        assert not any(path.startswith(unimplemented) for path in api_paths), (
            f"{unimplemented} is mounted but its milestone has not landed"
        )


@pytest.mark.unit
def test_openapi_schema_is_generated(client: TestClient) -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    assert "/api/v1/health" in schema["paths"]


@pytest.mark.unit
def test_lifespan_runs_without_error(app: FastAPI) -> None:
    with TestClient(app) as client:
        assert client.get("/api/v1/health").status_code == 200


# ---------------------------------------------------------------------------
# Correlation ID middleware
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_correlation_id_is_returned(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.headers[CORRELATION_ID_HEADER]


@pytest.mark.unit
def test_supplied_correlation_id_is_honoured(client: TestClient) -> None:
    response = client.get(
        "/api/v1/health",
        headers={CORRELATION_ID_HEADER: "trace-abc-123"},
    )
    assert response.headers[CORRELATION_ID_HEADER] == "trace-abc-123"


@pytest.mark.security
@pytest.mark.parametrize(
    "hostile",
    [
        "has space",
        "semi;colon",
        "a" * 65,
        "<script>alert(1)</script>",
        "../../etc/passwd",
        "comma,separated",
        'quote"inside',
    ],
)
def test_hostile_correlation_id_is_replaced_not_echoed(
    client: TestClient,
    hostile: str,
) -> None:
    """Client input reaches log output, so unsafe values must be replaced.

    A rejected value yields a server-generated ID rather than a failed
    request: a malformed trace header is not a reason to reject traffic.
    """
    response = client.get(
        "/api/v1/health",
        headers={CORRELATION_ID_HEADER: hostile},
    )
    returned = response.headers[CORRELATION_ID_HEADER]

    assert response.status_code == 200
    assert returned != hostile, "hostile correlation ID was echoed back"
    # The replacement is a safe, bounded identifier.
    assert len(returned) <= 64
    assert all(char.isalnum() or char in "-_" for char in returned)


@pytest.mark.unit
def test_each_request_gets_a_distinct_correlation_id(client: TestClient) -> None:
    first = client.get("/api/v1/health").headers[CORRELATION_ID_HEADER]
    second = client.get("/api/v1/health").headers[CORRELATION_ID_HEADER]
    assert first != second


# ---------------------------------------------------------------------------
# Error envelope
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_unknown_route_returns_the_standard_envelope(client: TestClient) -> None:
    response = client.get("/api/v1/does-not-exist")
    assert response.status_code == 404

    body = response.json()
    assert body["error"]["code"] == "not_found"
    assert "message" in body["error"]
    assert body["correlation_id"]


@pytest.mark.unit
@pytest.mark.parametrize(
    ("exception", "expected_status", "expected_code"),
    [
        (NotFoundError("missing thing"), 404, "not_found"),
        (ConflictError("already approved"), 409, "conflict"),
        (ServiceUnavailableError("risk service down"), 503, "service_unavailable"),
    ],
)
def test_application_errors_map_to_their_envelope(
    app: FastAPI,
    exception: Exception,
    expected_status: int,
    expected_code: str,
) -> None:
    @app.get("/api/v1/_test/raises")
    async def _raises() -> None:
        raise exception

    with TestClient(app) as client:
        response = client.get("/api/v1/_test/raises")

    assert response.status_code == expected_status
    assert response.json()["error"]["code"] == expected_code


@pytest.mark.security
def test_unsafe_error_messages_are_replaced_with_a_generic_one(
    app: FastAPI,
) -> None:
    """An upstream error must not forward provider detail to the client.

    A provider's response can echo request headers, including credentials.
    """
    leaky = "provider said: Authorization: Bearer super-secret-token"

    @app.get("/api/v1/_test/upstream")
    async def _upstream() -> None:
        raise UpstreamError(leaky)

    with TestClient(app) as client:
        response = client.get("/api/v1/_test/upstream")

    assert response.status_code == 502
    text = response.text
    assert "super-secret-token" not in text
    assert leaky not in text
    assert response.json()["error"]["message"] == "An internal error occurred."


@pytest.mark.security
def test_unexpected_exception_returns_generic_message(app: FastAPI) -> None:
    """An unhandled error must not leak internal detail."""
    secret_detail = "postgres://app:db-password@localhost/prod unreachable"

    @app.get("/api/v1/_test/boom")
    async def _boom() -> None:
        raise RuntimeError(secret_detail)

    # raise_server_exceptions=False makes TestClient return the handler's
    # response instead of re-raising, which is what a real client would see.
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/api/v1/_test/boom")

    assert response.status_code == 500
    assert "db-password" not in response.text
    assert secret_detail not in response.text
    assert response.json()["error"]["code"] == "internal_error"


@pytest.mark.security
def test_validation_error_does_not_echo_submitted_values(app: FastAPI) -> None:
    """A rejected input may itself be a credential."""
    from fastapi import Body

    @app.post("/api/v1/_test/validate")
    async def _validate(count: int = Body(..., embed=True)) -> dict[str, int]:
        return {"count": count}

    submitted = "this-looks-like-a-leaked-token-value"
    with TestClient(app) as client:
        response = client.post("/api/v1/_test/validate", json={"count": submitted})

    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "validation_failed"

    rendered = json.dumps(body)
    # The field location and the rule that failed are reported...
    assert "count" in rendered
    assert body["error"]["details"]["fields"][0]["problem"]
    # ...but never the value that was sent, which may be a credential.
    assert submitted not in rendered


# ---------------------------------------------------------------------------
# System endpoints
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_system_info_reports_build_and_environment(client: TestClient) -> None:
    body = client.get("/api/v1/system").json()
    assert body["service"]
    assert body["version"]
    assert body["environment"] == "test"
    assert body["timezone"] == "UTC"
    assert body["runtime"]["python_version"].startswith("3.12")


@pytest.mark.unit
def test_integrations_endpoint_reports_status_words_only(
    make_settings: Callable[..., Settings],
) -> None:
    from app.core.app_factory import create_app

    settings = make_settings(
        binance_api_key="binance-key-must-not-appear",
        binance_api_secret="binance-secret-must-not-appear",
        anthropic_api_key="sk-ant-must-not-appear",
    )
    app = create_app(settings)

    with TestClient(app) as client:
        response = client.get("/api/v1/system/integrations")

    assert response.status_code == 200
    text = response.text
    for secret in (
        "binance-key-must-not-appear",
        "binance-secret-must-not-appear",
        "sk-ant-must-not-appear",
    ):
        assert secret not in text

    integrations = response.json()["integrations"]
    assert integrations["binance"] == "configured"
    assert set(integrations.values()) <= {
        "configured",
        "not_configured",
        "disabled",
    }


@pytest.mark.unit
def test_integrations_legend_states_configured_is_not_verified(
    client: TestClient,
) -> None:
    """`configured` must not be mistaken for `working`."""
    legend = client.get("/api/v1/system/integrations").json()["legend"]
    assert "not" in legend["configured"].lower()
    assert "verified" in legend["configured"].lower()


@pytest.mark.security
def test_no_endpoint_leaks_configured_secrets(client: TestClient) -> None:
    """Sweep every mounted GET route for known secret values."""
    paths = [
        "/api/v1/health",
        "/api/v1/health/ready",
        "/api/v1/system",
        "/api/v1/system/integrations",
        "/openapi.json",
    ]
    for path in paths:
        text = client.get(path).text
        assert TEST_SECRET_KEY not in text, f"{path} leaked the signing key"
        assert TEST_DB_PASSWORD not in text, f"{path} leaked the database password"
