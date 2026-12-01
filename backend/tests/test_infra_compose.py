"""Static safety assertions for the local infrastructure definition.

These tests need neither Docker nor a running container. They read the tracked
files and assert the properties that make the stack safe, so that a later edit
which removes one fails the suite instead of failing quietly in production:

* no application, exchange or blockchain service is defined here;
* nothing is published on an interface other than 127.0.0.1;
* host port 5432 -- the owner's separate native PostgreSQL install -- is never
  published by this stack (ADR-011);
* Redis authentication is mandatory and fails closed when unset;
* no credential appears in any tracked file;
* data lives in named volumes, so `docker compose down` cannot delete it;
* image tags are pinned to an exact patch version.

A Compose file can state these properties but cannot enforce them. Tests can.
The complementary runtime check is `scripts/infra.ps1 config`, which applies
the same exposure rules to the *merged* configuration, catching an untracked
`docker-compose.override.yml` that these tests cannot see.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from app.core.config import repo_root

pytestmark = pytest.mark.unit

# The owner's pre-existing native PostgreSQL 17 service. Out of bounds.
NATIVE_POSTGRES_PORT = 5432
# This project's containerized PostgreSQL.
PROJECT_POSTGRES_PORT = 5433
PROJECT_REDIS_PORT = 6379

EXPECTED_SERVICES = {"postgres", "redis"}

# S104 flags this as "possible binding to all interfaces". It is the opposite:
# this is the value the tests below assert must NOT appear anywhere.
WILDCARD_INTERFACE = "0.0.0.0"  # noqa: S104

# Words that would indicate this infrastructure stack had grown an application,
# exchange or blockchain surface. Infrastructure only: AGENTS.md sec. 2.
FORBIDDEN_SUBSTRINGS = (
    "binance",
    "solana",
    "jupiter",
    "rugcheck",
    "pumpfun",
    "telegram",
    "anthropic",
    "openai",
    "private_key",
    "privatekey",
    "seed_phrase",
    "mnemonic",
    "withdraw",
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def compose_path() -> Path:
    return repo_root() / "docker-compose.yml"


@pytest.fixture(scope="module")
def compose_text(compose_path: Path) -> str:
    return compose_path.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def compose(compose_text: str) -> dict[str, Any]:
    parsed = yaml.safe_load(compose_text)
    assert isinstance(parsed, dict)
    return parsed


@pytest.fixture(scope="module")
def services(compose: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return compose["services"]


@pytest.fixture(scope="module")
def redis_conf_path() -> Path:
    return repo_root() / "docker" / "redis" / "redis.conf"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _published_ports(service: dict[str, Any]) -> list[tuple[str, int, int]]:
    """Return (host_interface, host_port, container_port) for each mapping.

    Handles both the short string form (`127.0.0.1:5433:5432`) and the long
    mapping form, so a future rewrite into long form stays covered.
    """
    mappings: list[tuple[str, int, int]] = []
    for entry in service.get("ports", []):
        if isinstance(entry, dict):
            mappings.append(
                (
                    str(entry.get("host_ip", "")),
                    int(entry["published"]),
                    int(entry["target"]),
                )
            )
            continue

        parts = str(entry).split(":")
        if len(parts) == 3:
            mappings.append((parts[0], int(parts[1]), int(parts[2])))
        elif len(parts) == 2:
            # "5433:5432" -- no interface, which means every interface.
            mappings.append(("", int(parts[0]), int(parts[1])))
        else:
            # "5432" -- container port only, host port chosen at random.
            mappings.append(("", 0, int(parts[0])))
    return mappings


# ---------------------------------------------------------------------------
# Scope: infrastructure only
# ---------------------------------------------------------------------------


def test_compose_file_exists(compose_path: Path) -> None:
    assert compose_path.is_file(), (
        "docker-compose.yml is missing from the repository root"
    )


def test_only_the_two_infrastructure_services_are_defined(
    services: dict[str, Any],
) -> None:
    """No application container, migration runner, exchange or node service.

    M2 covers infrastructure and persistence. An application container is not
    in scope, and an exchange or blockchain service must never appear here.
    """
    assert set(services) == EXPECTED_SERVICES


def test_no_service_builds_from_a_dockerfile(services: dict[str, Any]) -> None:
    """Both services run published upstream images, not locally built code."""
    for name, service in services.items():
        assert "build" not in service, f"{name} declares a build context"
        assert "image" in service, f"{name} has no image"


def test_compose_mentions_no_trading_or_exchange_surface(compose_text: str) -> None:
    lowered = compose_text.lower()
    found = [word for word in FORBIDDEN_SUBSTRINGS if word in lowered]
    assert not found, f"infrastructure stack references {found}; it must stay generic"


# ---------------------------------------------------------------------------
# Exposure: loopback only, and never the native PostgreSQL port
# ---------------------------------------------------------------------------


def test_every_published_port_is_bound_to_loopback(services: dict[str, Any]) -> None:
    """A missing interface means all interfaces, which is a network exposure."""
    for name, service in services.items():
        mappings = _published_ports(service)
        assert mappings, f"{name} publishes no port"
        for interface, host_port, _container_port in mappings:
            assert interface == "127.0.0.1", (
                f"{name} publishes host port {host_port} on "
                f"{interface or 'ALL INTERFACES'}; only 127.0.0.1 is allowed"
            )


def test_no_service_publishes_the_native_postgres_port(
    services: dict[str, Any],
) -> None:
    """Port 5432 belongs to the owner's separate native install (ADR-011)."""
    for name, service in services.items():
        for _interface, host_port, _container_port in _published_ports(service):
            assert host_port != NATIVE_POSTGRES_PORT, (
                f"{name} publishes host port {NATIVE_POSTGRES_PORT}, which would "
                "shadow the owner's native PostgreSQL service"
            )


def test_postgres_is_published_on_the_project_port(services: dict[str, Any]) -> None:
    mappings = _published_ports(services["postgres"])
    assert mappings == [("127.0.0.1", PROJECT_POSTGRES_PORT, NATIVE_POSTGRES_PORT)]


def test_redis_is_published_on_the_project_port(services: dict[str, Any]) -> None:
    mappings = _published_ports(services["redis"])
    assert mappings == [("127.0.0.1", PROJECT_REDIS_PORT, PROJECT_REDIS_PORT)]


def test_no_wildcard_interface_appears_anywhere_in_the_file(
    compose_text: str,
) -> None:
    # Comments are stripped first: the file's own header documents the rule by
    # naming the value, and that prose must not fail the check.
    directives = "\n".join(
        line for line in compose_text.splitlines() if not line.lstrip().startswith("#")
    )
    assert WILDCARD_INTERFACE not in directives


# ---------------------------------------------------------------------------
# Credentials: required, fail closed, never in a tracked file
# ---------------------------------------------------------------------------


@pytest.mark.security
def test_redis_password_is_required_and_fails_closed(
    services: dict[str, Any],
) -> None:
    """`${VAR:?message}` makes Compose refuse to start when VAR is unset.

    `${VAR:-default}` or a bare `${VAR}` would start an UNAUTHENTICATED Redis,
    which is the exact failure mode ADR-011 forbids.
    """
    value = services["redis"]["environment"]["REDIS_PASSWORD"]
    assert value.startswith("${REDIS_PASSWORD:?"), (
        "REDIS_PASSWORD must use the ${VAR:?message} required form so that an "
        f"unset password aborts startup; found {value!r}"
    )


@pytest.mark.security
def test_postgres_password_is_required_and_fails_closed(
    services: dict[str, Any],
) -> None:
    value = services["postgres"]["environment"]["POSTGRES_PASSWORD"]
    assert value.startswith("${POSTGRES_PASSWORD:?")


@pytest.mark.security
def test_no_environment_value_is_a_literal_credential(
    services: dict[str, Any],
) -> None:
    """Every credential-shaped variable must be interpolated, never literal."""
    credential_pattern = re.compile(
        r"(password|passwd|secret|token|api_?key|auth)", re.IGNORECASE
    )
    for name, service in services.items():
        environment = service.get("environment", {})
        assert isinstance(environment, dict), f"{name} uses list-form environment"
        for key, value in environment.items():
            if not credential_pattern.search(key):
                continue
            assert isinstance(value, str) and value.startswith("${"), (
                f"{name} sets {key} to a literal value. Credentials must be "
                "interpolated from the git-ignored .env."
            )


@pytest.mark.security
def test_redis_conf_contains_no_credential(redis_conf_path: Path) -> None:
    """redis.conf is tracked in git, so a password there would be committed."""
    assert redis_conf_path.is_file()
    text = redis_conf_path.read_text(encoding="utf-8")
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#") or not stripped:
            continue
        directive = stripped.split()[0].lower()
        assert directive not in {"requirepass", "masterauth", "masteruser", "user"}, (
            f"docker/redis/redis.conf sets '{directive}', which would commit a "
            "credential. The password is supplied at runtime from REDIS_PASSWORD."
        )


@pytest.mark.security
def test_redis_password_is_not_passed_on_the_command_line(
    services: dict[str, Any],
) -> None:
    """The password must be expanded inside the container, not by Compose.

    `$$VAR` is an escaped `$`: Compose passes it through and the container's
    shell expands it. A single `$VAR` would be interpolated by Compose, writing
    the real password into the container's command, where `docker inspect`
    would show it.
    """
    command = services["redis"]["command"]
    joined = " ".join(command) if isinstance(command, list) else str(command)
    assert "$$REDIS_PASSWORD" in joined
    assert not re.search(r"(?<!\$)\$REDIS_PASSWORD", joined)


@pytest.mark.security
def test_healthchecks_do_not_interpolate_credentials(
    services: dict[str, Any],
) -> None:
    for name, service in services.items():
        test = service["healthcheck"]["test"]
        joined = " ".join(test) if isinstance(test, list) else str(test)
        for variable in ("REDIS_PASSWORD", "POSTGRES_PASSWORD", "POSTGRES_USER"):
            assert not re.search(rf"(?<!\$)\${variable}\b", joined), (
                f"{name} healthcheck lets Compose interpolate {variable}; "
                "use $$ so the container expands it instead"
            )


# ---------------------------------------------------------------------------
# Persistence and reproducibility
# ---------------------------------------------------------------------------


def test_data_directories_use_named_volumes(compose: dict[str, Any]) -> None:
    """Named volumes only. A host bind mount for data would put database files
    inside the repository tree, where an ignore-rule mistake could commit them,
    and `docker compose down` would not protect them.

    The single permitted bind mount is the read-only Redis configuration.
    """
    declared = compose["volumes"]
    assert set(declared) == {"postgres-data", "redis-data"}

    for name, service in compose["services"].items():
        for mount in service.get("volumes", []):
            assert isinstance(mount, str), f"{name} uses long-form volume syntax"
            source = mount.split(":")[0]
            if source.startswith("."):
                assert mount.endswith(":ro"), (
                    f"{name} bind-mounts {source} writable; only read-only "
                    "configuration may be bind-mounted"
                )
                assert source == "./docker/redis/redis.conf"
            else:
                assert source in declared, (
                    f"{name} mounts '{source}', which is not a declared volume"
                )


def test_volumes_have_explicit_project_scoped_names(compose: dict[str, Any]) -> None:
    """Explicit names keep these volumes distinguishable from another
    project's, so a cleanup of one project cannot delete the other's data.
    """
    for key, definition in compose["volumes"].items():
        assert definition and definition.get("name") == f"crypto-intel-hq-{key}"


def test_compose_project_and_network_are_explicitly_named(
    compose: dict[str, Any],
) -> None:
    assert compose["name"] == "crypto-intel-hq"
    assert compose["networks"]["default"]["name"] == "crypto-intel-hq-net"


def test_image_tags_are_pinned_to_an_exact_patch_version(
    services: dict[str, Any],
) -> None:
    """A floating tag can change the engine under committed migrations."""
    for name, service in services.items():
        image = service["image"]
        assert ":" in image, f"{name} image {image!r} has no tag"
        tag = image.split(":", 1)[1]
        assert tag != "latest", f"{name} uses the floating 'latest' tag"
        # At least two numeric components, so a major-only tag such as
        # `postgres:17-alpine` -- which moves on every minor release -- fails.
        # PostgreSQL's patch level is the second component (17.10); Redis uses
        # three (8.4.x) but publishes two-component tags, so both are allowed.
        assert re.match(r"^\d+\.\d+(\.\d+)?(-[a-z0-9.]+)?$", tag), (
            f"{name} image tag {tag!r} is not pinned to an exact release"
        )


def test_postgres_major_version_matches_the_native_install(
    services: dict[str, Any],
) -> None:
    """Specification prerequisite: PostgreSQL 16+. The native install is 17, so
    keeping the container on 17 avoids two different engine majors in play.
    """
    assert services["postgres"]["image"].startswith("postgres:17.")


# ---------------------------------------------------------------------------
# Operational safety
# ---------------------------------------------------------------------------


def test_both_services_declare_a_healthcheck(services: dict[str, Any]) -> None:
    """Readiness must be observable. "The container started" is not readiness."""
    for name, service in services.items():
        healthcheck = service.get("healthcheck")
        assert healthcheck, f"{name} has no healthcheck"
        assert healthcheck["test"], f"{name} healthcheck has no test"
        for field in ("interval", "timeout", "retries"):
            assert field in healthcheck, f"{name} healthcheck has no {field}"


def test_redis_does_not_silently_evict(redis_conf_path: Path) -> None:
    """`noeviction` makes a full Redis fail writes loudly.

    Under an LRU policy it would delete keys instead, and a consumer could not
    distinguish a key that was evicted from one that was never written. For
    background-job and event state that is a silent-failure mode, which the
    fail-closed rule (specification sec. 7) does not permit.
    """
    text = redis_conf_path.read_text(encoding="utf-8")
    assert re.search(r"(?m)^\s*maxmemory-policy\s+noeviction\s*$", text)


def test_redis_refuses_writes_when_snapshots_fail(redis_conf_path: Path) -> None:
    text = redis_conf_path.read_text(encoding="utf-8")
    assert re.search(r"(?m)^\s*stop-writes-on-bgsave-error\s+yes\s*$", text)


def test_postgres_runs_in_utc(services: dict[str, Any]) -> None:
    """Internal timestamps are UTC-only (AGENTS.md sec. 5)."""
    environment = services["postgres"]["environment"]
    assert environment["TZ"] == "UTC"
    assert environment["PGTZ"] == "UTC"
    command = " ".join(str(part) for part in services["postgres"]["command"])
    assert "timezone=UTC" in command


def test_postgres_requires_scram_for_host_connections(
    services: dict[str, Any],
) -> None:
    initdb_args = services["postgres"]["environment"]["POSTGRES_INITDB_ARGS"]
    assert "--auth-host=scram-sha-256" in initdb_args


def test_services_drop_privilege_escalation(services: dict[str, Any]) -> None:
    for name, service in services.items():
        assert "no-new-privileges:true" in service.get("security_opt", []), (
            f"{name} does not set no-new-privileges"
        )


# ---------------------------------------------------------------------------
# Repository hygiene
# ---------------------------------------------------------------------------


@pytest.mark.security
def test_local_compose_override_is_git_ignored() -> None:
    """An override file is where a developer would put a local credential or a
    wider port binding. It must never be committable.
    """
    ignore_text = (repo_root() / ".gitignore").read_text(encoding="utf-8")
    assert "/docker-compose.override.yml" in ignore_text


@pytest.mark.security
def test_env_example_documents_the_required_redis_password() -> None:
    """`.env.example` must show REDIS_PASSWORD as required, with a fake value."""
    text = (repo_root() / ".env.example").read_text(encoding="utf-8")
    match = re.search(r"(?m)^REDIS_PASSWORD=(.*)$", text)
    assert match, "REDIS_PASSWORD is missing from .env.example"
    value = match.group(1).strip()
    assert value, "REDIS_PASSWORD in .env.example must carry a fake placeholder"
    assert "example" in value.lower() or "placeholder" in value.lower(), (
        f"REDIS_PASSWORD placeholder {value!r} must be obviously fake"
    )


def test_env_example_points_at_the_containerized_postgres_port() -> None:
    text = (repo_root() / ".env.example").read_text(encoding="utf-8")
    match = re.search(r"(?m)^POSTGRES_PORT=(\d+)", text)
    assert match, "POSTGRES_PORT is missing from .env.example"
    assert int(match.group(1)) == PROJECT_POSTGRES_PORT, (
        "POSTGRES_PORT must point at this project's container on "
        f"{PROJECT_POSTGRES_PORT}, not the owner's native install on "
        f"{NATIVE_POSTGRES_PORT}"
    )


def test_infra_script_exists_and_guards_the_native_port() -> None:
    script = (repo_root() / "scripts" / "infra.ps1").read_text(encoding="utf-8")
    assert "docker-compose.yml" in script
    assert str(NATIVE_POSTGRES_PORT) in script, (
        "infra.ps1 must reference port 5432 explicitly, as the port it refuses "
        "to publish"
    )
    assert "Read-Host" in script, (
        "destroy must require a typed confirmation before deleting volumes"
    )
