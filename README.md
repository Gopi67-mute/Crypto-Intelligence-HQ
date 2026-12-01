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
| M2 — Persistence (models, migrations, Redis) | ⬜ not started |
| M3 — Authentication foundation | ⬜ not started |
| M4 — Deterministic risk engine | ⬜ not started |
| M5 — Approval workflow and audit trail | ⬜ not started |
| M6 — Paper execution and positions | ⬜ not started |
| M7 — Adapter interfaces and mocks | ⬜ not started |
| M8 — WebSocket, notifications, Telegram | ⬜ not started |
| M9 — Frontend application | ⬜ scaffold adopted, pages not built |
| M10 — Observability, Compose, acceptance report | ⬜ not started |

Full plan: [`docs/MILESTONES.md`](docs/MILESTONES.md).

The backend starts and serves health and system endpoints. It does **not** yet
connect to PostgreSQL or Redis, authenticate anyone, or contain any risk,
approval or trading logic. Nothing in this README describes functionality that
does not exist.

---

## Prerequisites

| Requirement | Verified on this machine | Notes |
| --- | --- | --- |
| Windows 11 | 10.0.26300 | Locked target environment |
| Python 3.12 | 3.12.10 | **Required**; not 3.13+ — see [ADR-001](docs/DECISIONS.md) |
| Node.js 20+ | 24.14.1 | For the Next.js frontend |
| PostgreSQL 16+ | 17 (service running) | Local install, port 5432 |
| Redis | ❌ **not installed** | Required before M2 — see below |
| Git | 2.52.0 | |

### Redis is not yet available

Redis is a locked architectural dependency (cache, background coordination,
event fan-out) but is not installed, and there is no official native Windows
build. Install **one** of:

1. **Docker Desktop** — recommended; also satisfies the Docker Compose
   deliverable in M10.
2. **Memurai** — native Windows service, Redis-compatible.
3. **WSL2** + `sudo apt install redis-server`.

Until then, the backend reports Redis as `UNAVAILABLE` and — per the fail-closed
rule — an unavailable Redis **blocks new trade proposals**. It does not
degrade silently. See [ADR-002](docs/DECISIONS.md).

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
13 passed, 0 failed, 1 unavailable (optional)
```

The one unavailable item is the Redis listener, until you install Redis.

### 2. Local configuration

```powershell
Copy-Item .env.example .env
```

Then edit `.env` and set local values. `.env` is git-ignored and must never be
committed.

- Generate `SECRET_KEY`:
  ```powershell
  .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(64))"
  ```
- Set `POSTGRES_PASSWORD` to the password of the application database role
  created in step 3.
- Leave every API key blank for now. The application runs on public market data
  and reports unconfigured integrations as `UNAVAILABLE`.

**Never** paste real credentials into chat, commits, logs, screenshots or
issues. Never put a Solana private key or seed phrase in this repository.

### 3. Application database

PostgreSQL on this machine uses `scram-sha-256`, so a password is required. Run
this yourself and choose your own password — it is not stored in the repository:

```powershell
& "C:\Program Files\PostgreSQL\17\bin\psql.exe" -U postgres -h 127.0.0.1
```

Then, at the `postgres=#` prompt:

```sql
CREATE ROLE crypto_intel_app WITH LOGIN PASSWORD 'choose-your-own-password';
CREATE DATABASE crypto_intel_hq OWNER crypto_intel_app;
\c crypto_intel_hq
GRANT ALL ON SCHEMA public TO crypto_intel_app;
\q
```

Put the same password in `.env` as `POSTGRES_PASSWORD`. Migrations arrive in M2.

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
the PostgreSQL and Redis listeners are reachable. It reports only what it
observed: absent optional infrastructure is reported as `UNAVAILABLE`, never as
a pass. Exit code 0 means all required checks passed.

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
├── config/
│   └── config.yaml             Non-secret structured settings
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

**Redis checks report UNAVAILABLE**

Expected until you install Redis — see *Redis is not yet available* above.

**PostgreSQL authentication failed**

Confirm the role and database from step 3 exist and that `POSTGRES_PASSWORD` in
`.env` matches. The service must be running:
`Get-Service postgresql-x64-17`.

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
