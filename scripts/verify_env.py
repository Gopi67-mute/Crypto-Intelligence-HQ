"""Verify the local development environment for Crypto Intelligence HQ.

Run this after creating the virtual environment, after any dependency change,
and whenever something behaves unexpectedly on a fresh machine:

    .\\.venv\\Scripts\\python.exe scripts/verify_env.py

It reports only what it actually observed. It never fabricates a successful
result, never prints secrets, makes no outbound internet request, touches no
exchange, and places no orders.

Exit code 0 = every required check passed. 1 = at least one required check
failed. Optional infrastructure that is absent is reported as UNAVAILABLE and
does not fail the run (see docs/DECISIONS.md ADR-002).
"""

from __future__ import annotations

import socket
import sys
from dataclasses import dataclass
from decimal import Decimal
from typing import Callable

PASS = "PASS"
FAIL = "FAIL"
UNAVAILABLE = "UNAVAILABLE"

# Smart App Control may transiently block a freshly installed compiled wheel.
# See docs/DECISIONS.md ADR-005.
SAC_MARKER = "Application Control policy"


@dataclass
class Result:
    name: str
    status: str
    detail: str
    required: bool


class Checker:
    def __init__(self) -> None:
        self.results: list[Result] = []

    def check(self, name: str, fn: Callable[[], str], *, required: bool = True) -> None:
        try:
            detail = fn()
        except Unavailable as exc:
            self.results.append(Result(name, UNAVAILABLE, str(exc), required))
        except Exception as exc:  # noqa: BLE001 - a checker reports, never hides
            detail = f"{type(exc).__name__}: {exc}"
            if SAC_MARKER in str(exc):
                detail += (
                    "  <-- transient Smart App Control block; "
                    "re-run this command (ADR-005)"
                )
            self.results.append(Result(name, FAIL, detail, required))
        else:
            self.results.append(Result(name, PASS, detail, required))


class Unavailable(Exception):
    """Optional component is genuinely absent -- reported, not treated as a pass."""


# ---------------------------------------------------------------------------
# Interpreter and toolchain
# ---------------------------------------------------------------------------


def check_python_version() -> str:
    major, minor = sys.version_info[:2]
    actual = f"{major}.{minor}.{sys.version_info[2]}"
    if (major, minor) != (3, 12):
        raise AssertionError(
            f"expected Python 3.12 per ADR-001, got {actual}. "
            "Recreate the venv with: py -3.12 -m venv .venv"
        )
    return f"Python {actual}"


# ---------------------------------------------------------------------------
# Backend dependency stack
# ---------------------------------------------------------------------------


def check_fastapi() -> str:
    import warnings

    import fastapi
    from fastapi import FastAPI

    # Starlette warns that its TestClient will prefer httpx2 in future. That is
    # an upstream migration notice, not a defect here; silence it so it cannot
    # be mistaken for a verification failure.
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=".*httpx.*starlette.testclient.*")
        warnings.filterwarnings("ignore", category=DeprecationWarning)
        from fastapi.testclient import TestClient

    app = FastAPI()

    @app.get("/api/v1/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    with TestClient(app) as client:
        response = client.get("/api/v1/health")
    if response.status_code != 200 or response.json() != {"status": "ok"}:
        raise AssertionError(f"unexpected response: {response.status_code}")
    return f"fastapi {fastapi.__version__} served a 200 health response"


def check_pydantic_decimal() -> str:
    """Financial values must round-trip exactly -- see ADR-004."""
    import pydantic
    from pydantic import BaseModel, ValidationError

    class Order(BaseModel):
        quantity: Decimal
        price: Decimal

    order = Order(quantity="0.00000001", price="63145.12345678")
    if order.quantity != Decimal("0.00000001"):
        raise AssertionError("Decimal precision lost")
    if order.quantity * order.price != Decimal("0.00000001") * Decimal("63145.12345678"):
        raise AssertionError("Decimal arithmetic inexact")

    try:
        Order(quantity="not-a-number", price="1")
    except ValidationError:
        pass
    else:
        raise AssertionError("invalid decimal input was accepted")

    return f"pydantic {pydantic.__version__} exact Decimal, bad input rejected"


def check_sqlalchemy() -> str:
    import sqlalchemy
    from sqlalchemy import util
    from sqlalchemy.ext.asyncio import create_async_engine

    # Resolves the dialect and driver without opening a connection.
    create_async_engine("postgresql+asyncpg://user:pw@127.0.0.1:5433/db")
    ext = "cython extensions" if util.has_compiled_ext() else "pure-python fallback"
    return f"sqlalchemy {sqlalchemy.__version__} asyncpg dialect resolved ({ext})"


def check_asyncpg() -> str:
    import asyncpg
    from asyncpg.protocol import protocol  # compiled; sensitive to ADR-005

    if protocol is None:  # pragma: no cover
        raise AssertionError("asyncpg protocol module missing")
    return f"asyncpg {asyncpg.__version__} compiled protocol module loaded"


def check_alembic() -> str:
    import alembic

    return f"alembic {alembic.__version__}"


def check_redis_client() -> str:
    import fakeredis
    import redis

    client = fakeredis.FakeStrictRedis(decode_responses=True)
    client.set("verify", "ok")
    if client.get("verify") != "ok":
        raise AssertionError("fakeredis round-trip failed")
    return f"redis {redis.__version__} client + fakeredis round-trip ok"


def check_argon2() -> str:
    from argon2 import PasswordHasher
    from argon2.exceptions import VerifyMismatchError

    hasher = PasswordHasher()
    digest = hasher.hash("verification-only-not-a-real-password")
    hasher.verify(digest, "verification-only-not-a-real-password")
    try:
        hasher.verify(digest, "wrong-password")
    except VerifyMismatchError:
        pass
    else:
        raise AssertionError("an incorrect password verified successfully")
    return "argon2 hash verified, incorrect password rejected"


def check_jwt() -> str:
    import jwt

    # A throwaway key of adequate length, used only inside this check.
    key = "verification-only-key-not-a-secret-padded-to-32-bytes"
    token = jwt.encode({"sub": "verification"}, key, algorithm="HS256")
    if jwt.decode(token, key, algorithms=["HS256"])["sub"] != "verification":
        raise AssertionError("round-trip failed")
    try:
        jwt.decode(token, key + "-tampered", algorithms=["HS256"])
    except jwt.InvalidSignatureError:
        pass
    else:
        raise AssertionError("a token with an invalid signature was accepted")
    return f"pyjwt {jwt.__version__} sign/verify ok, bad signature rejected"


def check_structlog() -> str:
    import structlog

    structlog.get_logger("verify_env").debug("environment verification")
    return f"structlog {structlog.__version__}"


def check_support_libs() -> str:
    import httpx
    import yaml
    from tenacity import retry, stop_after_attempt

    attempts = {"count": 0}

    @retry(stop=stop_after_attempt(3), reraise=True)
    def transient() -> str:
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise RuntimeError("simulated transient failure")
        return "recovered"

    if transient() != "recovered" or attempts["count"] != 3:
        raise AssertionError("tenacity retry did not behave as expected")
    if yaml.safe_load("key: value") != {"key": "value"}:
        raise AssertionError("yaml parsing failed")
    return f"httpx {httpx.__version__}, tenacity bounded retry, pyyaml ok"


def check_pytest() -> str:
    import pytest

    return f"pytest {pytest.__version__}"


# ---------------------------------------------------------------------------
# Local infrastructure (optional at this stage)
# ---------------------------------------------------------------------------


def _tcp_open(host: str, port: int, timeout: float = 1.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def check_postgres_port() -> str:
    """Check the PROJECT database on 5433, not the native install on 5432.

    Port 5432 is a separate, pre-existing native PostgreSQL service that this
    project never connects to, modifies or migrates (ADR-011). Probing it here
    would report a healthy database that the application does not use.
    """
    if not _tcp_open("127.0.0.1", 5433):
        raise Unavailable(
            "nothing listening on 127.0.0.1:5433 -- the project database is not "
            "running. Start it with: .\\scripts\\infra.ps1 up"
        )
    return "127.0.0.1:5433 accepting TCP connections (credentials not tested here)"


def check_redis_port() -> str:
    if not _tcp_open("127.0.0.1", 6379):
        raise Unavailable(
            "nothing listening on 127.0.0.1:6379 -- Redis is not running. Start "
            "it with: .\\scripts\\infra.ps1 up  (ADR-002, ADR-011)"
        )
    return "127.0.0.1:6379 accepting TCP connections (authentication not tested here)"


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> int:
    checker = Checker()

    checker.check("interpreter version", check_python_version)
    checker.check("fastapi + testclient", check_fastapi)
    checker.check("pydantic exact decimals", check_pydantic_decimal)
    checker.check("sqlalchemy + asyncpg dialect", check_sqlalchemy)
    checker.check("asyncpg compiled module", check_asyncpg)
    checker.check("alembic", check_alembic)
    checker.check("redis client", check_redis_client)
    checker.check("argon2 password hashing", check_argon2)
    checker.check("jwt sign/verify", check_jwt)
    checker.check("structlog", check_structlog)
    checker.check("httpx / tenacity / pyyaml", check_support_libs)
    checker.check("pytest", check_pytest)
    checker.check("postgresql listener (5433)", check_postgres_port, required=False)
    checker.check("redis listener (6379)", check_redis_port, required=False)

    width = max(len(r.name) for r in checker.results)
    print("Crypto Intelligence HQ -- environment verification")
    print("=" * (width + 48))
    for r in checker.results:
        tag = r.status if r.required or r.status != UNAVAILABLE else "UNAVAIL"
        print(f"  [{tag:<7}] {r.name:<{width}}  {r.detail}")
    print("=" * (width + 48))

    failures = [r for r in checker.results if r.status == FAIL]
    unavailable = [r for r in checker.results if r.status == UNAVAILABLE]
    passed = sum(1 for r in checker.results if r.status == PASS)

    print(
        f"{passed} passed, {len(failures)} failed, "
        f"{len(unavailable)} unavailable (optional)"
    )
    if unavailable:
        print("\nOptional components not available yet:")
        for r in unavailable:
            print(f"  - {r.name}: {r.detail}")
    if failures:
        print("\nRequired checks FAILED:")
        for r in failures:
            print(f"  - {r.name}: {r.detail}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
