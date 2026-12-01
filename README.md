# Crypto Intelligence HQ

A local, modular cryptocurrency intelligence and research platform: market
monitoring, Solana token discovery and security analysis, smart-money tracking,
Binance Spot and USD-M Futures research, AI-assisted research, deterministic
risk management, and human-in-the-loop trade authorization.

**Project 03** · Foundation v1.0 · see
[`docs/SPEC_FOUNDATION_V1.md`](docs/SPEC_FOUNDATION_V1.md) for the governing
specification.

---

## ⚠️ Operating mode and safety

This application is **paper trading only**.

| Guarantee | Status |
| --- | --- |
| Live order execution | **Not implemented.** No live order-placement code path exists. |
| Real Solana swaps | **Not implemented.** Swap execution is simulated only. |
| Withdrawal permissions | Never used. Exchange credentials must be read-only. |
| Trade entry without human approval | Impossible by design. |
| AI overriding risk limits | Impossible by design. AI output is untrusted input. |

Enabling live trading is **not** a configuration change. The settings
`TRADING_MODE`, `LIVE_EXECUTION_ENABLED` and `SOLANA_EXECUTION_MODE` are
redundant startup assertions: configuration validation **refuses to start** the
application if any is set to a live value, rather than honouring it. See
[ADR-003](docs/DECISIONS.md).

Paper-trading results are simulated and are **not** real trading performance.

---

## Build status

Foundation v1.0 is being built in reviewable milestones. Current state:

| Milestone | Status |
| --- | --- |
| M0 — Repository foundation and environment baseline | ✅ done |
| M1 — Backend core (config, logging, health) | ✅ done |
| M2a — Local infrastructure (PostgreSQL + Redis in Docker) | 🟨 in review |
| M2b — Persistence (models, migrations, Redis client) | ⬜ not started |
| M3 — Authentication foundation | ⬜ not started |
| M4 — Deterministic risk engine | ⬜ not started |
| M5 — Approval workflow and audit trail | ⬜ not started |
| M6 — Paper execution and positions | ⬜ not started |
| M7 — Adapter interfaces and mocks | ⬜ not started |
| M8 — WebSocket, notifications, Telegram | ⬜ not started |
| M9 — Frontend application | ⬜ scaffold adopted, pages not built |
| M10 — Observability, docs, acceptance report | ⬜ not started |

Full plan: [`docs/MILESTONES.md`](docs/MILESTONES.md).

The backend starts and serves health and system endpoints. PostgreSQL and Redis
now **run** locally (M2 part A), but the application does not yet **connect** to
either — there is no engine, no model, no migration and no Redis client until M2
part B, and readiness reports both components as `not_yet_covered` rather than
healthy. Nothing is authenticated, and there is no risk, approval or trading
logic. Nothing in this README describes functionality that does not exist.

---

## Prerequisites

| Requirement | Verified on this machine | Notes |
| --- | --- | --- |
| Windows 11 | 10.0.26300 | Locked target environment |
| Python 3.12 | 3.12.10 | **Required**; not 3.13+ — see [ADR-001](docs/DECISIONS.md) |
| Node.js 20+ | 24.14.1 | For the Next.js frontend |
| Docker Desktop | 4.101.0, engine 29.10.1, Compose v5.8.1 | Runs this project's PostgreSQL and Redis |
| PostgreSQL 16+ | 17.10 in Docker, on **port 5433** | Started by `scripts/infra.ps1` |
| Redis | 8.4 in Docker, on port 6379 | Password required ([ADR-011](docs/DECISIONS.md)) |
| Git | 2.52.0 | |

### Two PostgreSQL servers run on this machine — know which is which

| Port | Server | Used by this project? |
| --- | --- | --- |
| **5433** | PostgreSQL 17.10 in Docker, volume `crypto-intel-hq-postgres-data` | **Yes.** This is the application database. |
| 5432 | Pre-existing native install, service `postgresql-x64-17` | **No.** Never connected to, reconfigured, read, migrated or stopped. |

This separation is deliberate ([ADR-011](docs/DECISIONS.md)): two servers with
separate data directories, so nothing this project does — including
`infra.ps1 destroy`, which deletes volumes — can reach data on 5432.

`POSTGRES_PORT` therefore defaults to **5433**, in `.env.example` and in the
application's own defaults. If you set it to 5432, you are pointing the
application at an unrelated database; `scripts/infra.ps1` refuses to run when
`.env` disagrees with the published port.

### Redis authentication is mandatory

`REDIS_PASSWORD` must be set. Docker Compose **refuses to resolve the
configuration** without it rather than starting an open server, and there is no
unauthenticated fallback at any layer ([ADR-011](docs/DECISIONS.md)).

Per the fail-closed rule, an unavailable Redis **blocks new trade proposals**.
It does not degrade silently ([ADR-002](docs/DECISIONS.md)).

---

## Setup

### 1. Backend environment

```powershell
.\scripts\setup_backend.ps1
```

This creates `.venv` from Python 3.12, installs pinned dependencies, rebuilds
SQLAlchemy without its Cython extensions (required on this machine — see
[ADR-005](docs/DECISIONS.md)), and runs verification.

> **Do not** run `pip install -r backend/requirements.txt` on its own. It
> reinstalls SQLAlchemy's binary wheel, whose compiled modules are blocked by
> Windows Smart App Control, leaving `import sqlalchemy` failing
> unpredictably. The setup script is the only supported install path.

Expected final output:

```
12 passed, 0 failed, 2 unavailable (optional)
```

The two unavailable items are the PostgreSQL and Redis listeners, until you
start the infrastructure in step 3.

### 2. Local configuration

```powershell
Copy-Item .env.example .env
```

Then edit `.env` and set local values. `.env` is git-ignored and must never be
committed. **Copying the example file is not enough to start** — three values
are placeholders that are actively rejected.

Generate each of these yourself; they are never stored in the repository:

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(64))"   # SECRET_KEY
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"   # POSTGRES_PASSWORD
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"   # REDIS_PASSWORD
```

- `POSTGRES_PASSWORD` is used **twice**: Docker Compose creates the database
  role with it on first start, and the application then connects with it. Keep
  both in step by keeping it in this one file.
- `REDIS_PASSWORD` is required. Without it, Redis will not start at all.
- Leave `POSTGRES_PORT=5433`.
- Leave every API key blank for now. The application runs on public market data
  and reports unconfigured integrations as `UNAVAILABLE`.

**Never** paste real credentials into chat, commits, logs, screenshots or
issues. Never put a Solana private key or seed phrase in this repository.

### 3. Local infrastructure (PostgreSQL and Redis)

```powershell
.\scripts\infra.ps1 up
```

This starts the two containers defined in `docker-compose.yml`, waits until
both report healthy, and then verifies them with real credentialed queries. On
first run it creates the `crypto_intel_hq` database and the `crypto_intel_app`
role inside the container, so there is **no manual `psql` setup to do**.

| Command | Does |
| --- | --- |
| `.\scripts\infra.ps1 config` | Validate files, credentials and exposure rules. Starts nothing. |
| `.\scripts\infra.ps1 up` | Start both services, wait for health, then verify. |
| `.\scripts\infra.ps1 status` | Container, health, port and volume state. Starts nothing. |
| `.\scripts\infra.ps1 verify` | Re-run the credentialed checks against running services. |
| `.\scripts\infra.ps1 logs` | Tail logs (`-Service postgres` or `-Service redis`). |
| `.\scripts\infra.ps1 psql` | Interactive `psql` inside the container. |
| `.\scripts\infra.ps1 redis-cli` | Interactive `redis-cli` inside the container. |
| `.\scripts\infra.ps1 down` | Stop and remove containers. **Data is kept.** |
| `.\scripts\infra.ps1 destroy` | Remove containers **and delete all data**. Requires typing the project name. |

Use the script rather than raw `docker compose`. It locates Docker when it is
not on `PATH`, refuses to start without the required credentials, asserts that
nothing is published outside `127.0.0.1` or on port 5432 — checking the
*merged* configuration, so a local `docker-compose.override.yml` cannot change
that silently — and verifies readiness instead of assuming it.

What `verify` actually proves, rather than asserts: it authenticates to
PostgreSQL over TCP as the application role, round-trips a write, checks the
published mapping and the server time zone, PINGs Redis with its password and
round-trips a value — and separately confirms that an **unauthenticated** PING
is refused with `NOAUTH`. Without that last check, a passing PING would mean
nothing about whether the password is enforced.

Both services bind to `127.0.0.1` only. Neither is reachable from the local
network or the internet. Data lives in Docker named volumes
(`crypto-intel-hq-postgres-data`, `crypto-intel-hq-redis-data`), so
`infra.ps1 down` cannot delete it.

### 4. Frontend dependencies

The scaffold is already installed. To refresh it:

```powershell
cd frontend
npm install
```

---

## Running the backend

### Validate configuration first

```powershell
$env:PYTHONPATH = "backend"
.\.venv\Scripts\python.exe -m app.core.config
```

Prints a non-secret summary and exits 0 when the configuration is valid and
safe, or 1 when the application would refuse to start. Usable as a deployment
gate.

### Start the development server

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --app-dir backend
```

| Endpoint | Purpose |
| --- | --- |
| `GET /api/v1/health` | Liveness. 200 whenever the process serves. Performs no dependency I/O, so a database outage cannot cause a restart loop. |
| `GET /api/v1/health/ready` | Readiness. 503 when a required component is unhealthy. Lists components with no check yet, so it is not misread. |
| `GET /api/v1/system` | Build, environment and safety posture. |
| `GET /api/v1/system/integrations` | Which integrations have credentials. Status words only — never a credential. |
| `GET /docs` | Interactive API documentation. |

Every response carries an `X-Correlation-ID` header matching the `correlation_id`
on that request's log lines.

If configuration is invalid — or requests live execution — the server **does
not start**. That is intended:

```powershell
$env:LIVE_EXECUTION_ENABLED = "true"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend
# UnsafeConfigurationError: Refusing to start ... exit code 1, never listens
```

## Testing

```powershell
.\.venv\Scripts\python.exe -m pytest                       # whole suite
.\.venv\Scripts\python.exe -m pytest -m security            # security tests only
.\.venv\Scripts\python.exe -m pytest --cov=app              # with coverage
```

Markers: `unit`, `integration`, `security`, `simulation`.

No test places a real order, broadcasts a real Solana transaction, requires
real money, or needs live trading permissions.

Lint and type checks:

```powershell
.\.venv\Scripts\python.exe -m ruff check backend
.\.venv\Scripts\python.exe -m ruff format backend
.\.venv\Scripts\python.exe -m mypy
```

## Verifying the environment

```powershell
.\.venv\Scripts\python.exe scripts\verify_env.py
```

Checks the interpreter version, every backend dependency (including exact
`Decimal` handling, password hashing, and JWT signature rejection), and whether
the project's PostgreSQL (**5433**) and Redis (6379) listeners are reachable.
It reports only what it observed: absent optional infrastructure is reported as
`UNAVAILABLE`, never as a pass. Exit code 0 means all required checks passed.

It deliberately does **not** probe port 5432. That listener belongs to the
separate native install, so a check against it would pass while telling you
nothing about the database the application actually uses.

For the infrastructure itself, `scripts\infra.ps1 verify` is the stronger
check: it authenticates with real credentials rather than confirming that
something is listening.

---

## Repository layout

```
.
├── AGENTS.md                   Repository-wide instructions for AI coding agents
├── README.md                   This file
├── CHANGELOG.md                Meaningful changes and migration notes
├── .env.example                Example environment file (fake placeholders only)
├── .gitignore                  Secrets, keys, build output and local data excluded
├── pyproject.toml              pytest, coverage, ruff and mypy configuration
├── docker-compose.yml          Local infrastructure: PostgreSQL (5433) + Redis
├── config/
│   └── config.yaml             Non-secret structured settings
├── docker/
│   └── redis/redis.conf        Redis server config — contains NO credential
├── backend/
│   ├── requirements.txt        Runtime dependencies (range-constrained)
│   ├── requirements-dev.txt    Test and static-analysis dependencies
│   ├── requirements.lock.txt   Exact resolved versions
│   ├── app/
│   │   ├── main.py             ASGI entry point (uvicorn target)
│   │   ├── dependencies.py     FastAPI dependency providers
│   │   ├── core/               Config, logging, secrets, errors, health, factory
│   │   └── api/v1/             Versioned HTTP surface
│   └── tests/                  Test suite (unit, security, ...)
├── docs/
│   ├── SPEC_FOUNDATION_V1.md   Governing specification (source of truth)
│   ├── DECISIONS.md            Architecture decision record
│   └── MILESTONES.md           Milestone plan and exit criteria
├── frontend/                   Next.js 16 + TypeScript + Tailwind (scaffold)
└── scripts/
    ├── setup_backend.ps1       Reproducible backend setup
    ├── infra.ps1               Local infrastructure management and verification
    └── verify_env.py           Environment verification
```

The remaining domain packages (`market_intelligence`, `meme_intelligence`,
`smart_money`, `security`, `ai_engine`, `risk`, `approvals`, `trading`,
`portfolio`, `notifications`, `monitoring`) are created by the milestones that
implement them, so no directory exists without working, tested code in it.

---

## Troubleshooting

**`ImportError: DLL load failed ... An Application Control policy has blocked this file`**

Windows Smart App Control is blocking an unsigned compiled Python extension.
For SQLAlchemy this is already handled by `scripts/setup_backend.ps1`; re-run
it. If the error names a *different* package, investigate it properly — do not
simply retry and assume it is fixed, and do not disable Smart App Control
(on Windows 11 that is effectively irreversible and this machine will hold
exchange API credentials). See [ADR-005](docs/DECISIONS.md).

**`py -3.12` not found**

Install Python 3.12 from python.org. The project deliberately does not use the
newer interpreters also present on this machine ([ADR-001](docs/DECISIONS.md)).

**PostgreSQL or Redis checks report UNAVAILABLE**

Expected whenever the infrastructure is stopped. Start it:
`.\scripts\infra.ps1 up`.

**`docker : The term 'docker' is not recognized`**

Docker Desktop installs per-user and appends its `bin` directory to the user
`PATH`. A terminal that was already open when it was installed — including an
attached editor terminal — does not see that change. Open a new terminal, or
restart VS Code. `scripts/infra.ps1` does not depend on `PATH`: it locates
`docker.exe` itself, so it keeps working either way.

**`The Docker engine is not reachable`**

Docker Desktop is installed but not running. Start it, wait until it reports
*Engine running*, then re-run the command.

**`required variable REDIS_PASSWORD is missing a value`**

Working as intended — Compose refuses to start an unauthenticated Redis
([ADR-011](docs/DECISIONS.md)). Set `REDIS_PASSWORD` in `.env`. The same applies
to `POSTGRES_PASSWORD`.

**`Port 5433 is already in use`**

Something other than this project's containers holds the port. `infra.ps1`
names the process. Stop it, or change the published port in
`docker-compose.yml` **and** `POSTGRES_PORT` in `.env` to match.

**PostgreSQL authentication failed**

Check that `POSTGRES_PASSWORD` in `.env` is the value the container was *first*
started with. The role is created once, on first start, from whatever
`POSTGRES_PASSWORD` was then; changing the variable afterwards does not change
the stored password. To start over with a new password:
`.\scripts\infra.ps1 destroy` then `up` — this deletes all local data in the
container, and nothing on port 5432.

Also confirm you are connecting to **5433**. `POSTGRES_PORT=5432` would be
aiming at the separate native install, whose credentials this project does not
know.

---

## Documentation

| Document | Contents |
| --- | --- |
| [`docs/SPEC_FOUNDATION_V1.md`](docs/SPEC_FOUNDATION_V1.md) | Governing specification |
| [`docs/DECISIONS.md`](docs/DECISIONS.md) | Architecture decisions and environment constraints |
| [`docs/MILESTONES.md`](docs/MILESTONES.md) | Milestone plan, scope and exit criteria |
| [`docs/AUDIT_M0.md`](docs/AUDIT_M0.md) | M0 compliance and safety audit, and acceptance-criteria standing |
| [`CHANGELOG.md`](CHANGELOG.md) | Change history |
| [`AGENTS.md`](AGENTS.md) | Instructions for AI coding agents |

Architecture, API, configuration, security, testing and backup guides are
written as the milestones that implement them land — not in advance.

---

## License

Private project. Not for redistribution.
