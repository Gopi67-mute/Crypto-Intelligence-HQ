# Foundation v1.0 — Milestone Plan

Derived from [SPEC_FOUNDATION_V1.md](SPEC_FOUNDATION_V1.md) §14 (24 deliverables)
and §16 (acceptance criteria). Specification rule 5 requires one milestone at a
time; rule 6 requires tests after each. Work stops at each boundary for review.

Status key: **done** · **in review** · **blocked** · **not started**

---

| # | Milestone | Spec deliverables | Status |
| --- | --- | --- | --- |
| M0 | Repository foundation and environment baseline | 1, 24 (partial) | **done** |
| M1 | Backend core: config, logging, errors, app factory, health | 3, 8, 21 | **done** |
| M2 | Local infrastructure and persistence | 4, 5, 6, 7, 23 | **in review** (part A) |
| M3 | Authentication and authorization foundation | 9 | not started |
| M4 | Deterministic risk engine | 15 | not started |
| M5 | Approval workflow and audit trail | 14 | not started |
| M6 | Paper execution, orders, positions, protective exits | 16 | not started |
| M7 | Adapter interfaces and mock implementations | 17, 18, 19, 20 | not started |
| M8 | WebSocket infrastructure, notifications, Telegram foundation | 12, 13 | not started |
| M9 | Frontend application and 21-page navigation | 2, 10, 11 | not started |
| M10 | Observability, docs, acceptance report | 21, 22, 24 | not started |

Testing (deliverable 22) is not a milestone — tests ship inside every milestone,
per specification §12 and AGENTS.md §9.

---

## M0 — Repository foundation and environment baseline — **done**

Git repository, ignore rules, example environment file, specification of
record, decision log, this plan, README, changelog, pinned and locked
dependency manifests, reproducible setup script, environment verification
script, verified Python 3.12 virtual environment.

**Verified by command:** `scripts/verify_env.py` — 13 passed, 0 failed,
1 optional component unavailable (Redis, ADR-002), exit code 0, stable across
four consecutive runs.

**Resolved during M0:** Windows Smart App Control blocked SQLAlchemy's compiled
modules; fixed by a pure-Python install encoded in `scripts/setup_backend.ps1`
(ADR-005). A pre-existing Next.js 16 scaffold was found and adopted rather than
replaced (ADR-006).

**Exit criteria:** environment inspected and recorded; no secrets tracked;
dependency install reproducible and verified by command. **Met.**

## M1 — Backend core — **done**

Delivered: settings loaded from environment, `.env` and `config/config.yaml`
with startup validation that fails closed on live-execution values (ADR-003);
structured JSON logging with correlation IDs and two-layer secret redaction
(ADR-007); typed exception hierarchy and a single error envelope; FastAPI
application factory with graceful shutdown; dependency-injection wiring;
component health registry; `/api/v1/health`, `/api/v1/health/ready`,
`/api/v1/system`, `/api/v1/system/integrations`.

**Verified by command:**

- `pytest` — **233 passed**, 0 failed, 97% statement coverage of `backend/app`.
- `ruff check` / `ruff format --check` — clean.
- `mypy --strict` — no issues in 18 source files.
- Real `uvicorn` server — all endpoints 200/404 as specified, correlation ID
  returned on every response, no configured secret in any response body or in
  the server log.
- Live-mode startup refused three ways (`LIVE_EXECUTION_ENABLED=true`,
  `TRADING_MODE=live`, `SOLANA_EXECUTION_MODE=real`): exit code 1, server never
  listened.

**Exit criteria:** `uvicorn` serves a passing health check; configuration
validation proven to fail closed. **Both met.**

**Deliberately out of scope,** per the M1 boundary: no database or Redis
connection, no authentication, no risk engine, no trading logic. The database
and Redis are declared `not_yet_covered` by the readiness endpoint rather than
reported healthy.

## M2 — Local infrastructure and persistence

Split into two reviewable parts. Deliverable 23 was moved here from M10 by
[ADR-011](DECISIONS.md), because part B cannot be built or honestly verified
without the services part A provides. All other M10 deliverables are unchanged.

### M2 part A — local infrastructure (deliverable 23) — **in review**

Docker Compose running exactly two services: PostgreSQL 17 published on
`127.0.0.1:5433`, and Redis with **mandatory** authentication. Named volumes,
pinned image tags, container healthchecks, loopback-only exposure, no
credential in any tracked file. `scripts/infra.ps1` manages it and verifies
readiness with real credentialed queries rather than assuming that a started
container is a ready one.

The pre-existing native PostgreSQL service on port 5432 is left untouched: not
reconfigured, not connected to, not migrated, not stopped.

**Deliberately out of scope here:** no application container or Dockerfile, no
migrations, no models, no Redis application client. Those are part B.

**Tests:** `backend/tests/test_infra_compose.py` — 30 static assertions over
the tracked files (service inventory, loopback-only binds, 5432 never
published, required-credential syntax, no credential in a tracked file, named
volumes, pinned tags, healthchecks present, `noeviction`, UTC, SCRAM). They
need no Docker, so they run in CI and on a machine where the engine is stopped.

**Exit criteria:** `infra.ps1 up` brings both services to healthy and
`infra.ps1 verify` passes every credentialed check, including the proof that an
unauthenticated Redis connection is refused.

**Owner prerequisite:** `.env` created from `.env.example` with real
`POSTGRES_PASSWORD` and `REDIS_PASSWORD`. Credentials are never requested in
chat and never written by this project, so this step cannot be automated.

### M2 part B — persistence (deliverables 4, 5, 6, 7) — not started

Async SQLAlchemy engine and session management; all 25 entities from §8 with
UUID keys, UTC timestamps, constraints and indexes; Alembic baseline migration;
Redis client wrapper with explicit availability status (ADR-002) and a required
credential at application startup (ADR-011); database and Redis health surfaced
in `/api/v1/health`.

**Tests:** migration upgrade and downgrade; constraint enforcement; repository
round-trips; Redis wrapper reports `UNAVAILABLE` without raising when Redis is
absent; startup refuses an unauthenticated Redis configuration.

**Exit criteria:** migrations run against the containerized PostgreSQL 17
instance on 5433; health endpoint reports real component status.

## M3 — Authentication and authorization foundation

Argon2 password hashing; JWT access and refresh tokens; session records and
revocation; owner-only authorization for approval actions; Telegram identity
binding model; per-route rate limiting.

**Tests (security category, §12):** unauthenticated access rejected;
authentication-bypass attempts; privilege escalation to approval routes; token
replay and reuse after revocation; no credential material in responses or logs.

## M4 — Deterministic risk engine

`config/risk_limits.yaml` kept separate from application config; position
sizing from stop distance using `Decimal` (ADR-004); per-trade, per-asset and
portfolio exposure limits; leverage cap; slippage and liquidity constraints;
daily-loss and weekly-drawdown circuit breakers; data-freshness validation;
emergency pause; fail-closed behaviour; `risk_events` recorded with reasons.

Pure functions, no AI input, no network dependency.

**Tests:** each limit at boundary and beyond; sizing correctness including
zero/negative stop distance; stale data blocks entry; unavailable risk service
blocks entry; every rejection records a reason.

**Exit criteria:** acceptance criterion "risk engine blocks invalid proposals"
demonstrated by tests.

## M5 — Approval workflow and audit trail

Proposal state machine over the §6 states; immutable proposal versions
identified by content hash; single-use, expiring approval tokens;
server-side-verified approval binding proposal ID + version + exact parameters;
idempotent approve and reject; re-validation after approval and immediately
before execution; append-only audit history.

**Tests:** full lifecycle; expired proposal rejected; duplicate approval
rejected idempotently; modified proposal invalidates prior approval; replayed
token rejected; forged Telegram callback data rejected; concurrent approvals
resolve to one decision.

## M6 — Paper execution, orders, positions, protective exits

Paper execution engine with explicitly recorded assumptions for spread,
slippage, fees, latency, partial fills and liquidity; order and position
lifecycle; simulated fills clearly distinguished from exchange-confirmed fills;
reconciliation state for uncertain outcomes; protective-exit monitor running
independently of the dashboard, Telegram and any LLM; startup reconciliation
before new proposals are accepted.

**Tests (simulation category, §12):** partial fills, slippage, failed orders,
timeouts entering reconciliation rather than assuming failure, disconnects,
liquidity shocks, restart recovery.

## M7 — Adapter interfaces and mock implementations

Interfaces plus mocks, each reporting real availability status and never
fabricating results: Binance Spot and USD-M Futures market data (kept separate
where API semantics differ) and account/position reconciliation; Solana RPC,
token metadata, wallet activity, Solscan, RugCheck, Jupiter quote interface,
simulated swap; Pump.fun discovery; Fomo discovery (disabled by default,
documented authorized sources only, no private-endpoint scraping); Claude and
OpenAI providers behind one abstraction with structured-output validation.

**Tests:** contract tests per adapter against mocks; timeout, rate-limit and
error handling; `UNAVAILABLE` status when unconfigured; AI responses that fail
schema validation are rejected and cannot reach the risk engine.

## M8 — WebSocket infrastructure, notifications, Telegram foundation

WebSocket endpoints for market, signal, approval, position and system events;
Redis-backed event distribution; dashboard notifications; Telegram bot
foundation, disabled by default, with server-side callback verification and
owner-identity checks. The bot never executes orders.

**Tests:** connection lifecycle and auth; event delivery; Telegram callback
signature and identity verification against mocked updates; no real messages
sent in tests.

## M9 — Frontend application

> **Start by reading `frontend/node_modules/next/dist/docs/`.** The scaffold is
> Next.js 16.4.6 (adopted, see ADR-006), which is newer than the agent
> knowledge cutoff and has breaking changes from earlier versions. The bundled
> documentation is authoritative; do not write components from memory. Build on
> the existing scaffold — do not re-run `create-next-app`.

Next.js + TypeScript (strict) + Tailwind; dark trading-terminal design system;
all 21 navigation pages from §4; typed and validated API client; explicit
loading, empty, stale, unavailable and error states with no fabricated values;
approval UI with explicit confirmation and duplicate-submission protection;
responsive and accessible.

**Tests:** navigation renders; approval component states including
double-submit prevention; unavailable-integration rendering; no secrets in
client bundle.

## M10 — Observability, documentation, acceptance

Latency metrics with p50/p95/p99, signal-to-approval and
approval-to-execution timings, data-feed delay; background-task supervision;
error tracking; backup and restore procedures; API, configuration, security
and testing guides; final implementation report verifying every §16 acceptance
criterion by command output.

> Deliverable 23 (Docker Compose for local infrastructure) was delivered in M2
> part A instead — see [ADR-011](DECISIONS.md). Deliverables 21, 22 and 24
> remain here, unchanged.

**Exit criteria:** the full automated suite passes and each acceptance
criterion is individually evidenced — or recorded as an explicit, documented
gap.
