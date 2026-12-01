# Architecture Decision Record — Crypto Intelligence HQ

Decisions are append-only. Superseded entries stay, marked **Superseded**.
Locked decisions from [SPEC_FOUNDATION_V1.md](SPEC_FOUNDATION_V1.md) §2 are not
re-litigated here; this file records the implementation choices the
specification leaves open, plus environment constraints discovered on the
target machine.

---

## ADR-000 — Environment baseline (recorded 2026-11-30)

Inspection of the target Windows machine, performed before any file was
written. Verified by command, not assumed.

| Component | Found | Notes |
| --- | --- | --- |
| OS | Windows 11 Home Single Language 10.0.26300 | Matches locked environment |
| Python | 3.15.0 (default), 3.14, 3.12 available | See ADR-001 |
| Node.js | v24.14.1 | Supports Next.js 15 |
| npm | 11.10.0 | |
| Git | 2.52.0.windows.1 | Repository initialized at Milestone 0 |
| PostgreSQL | 17, service `postgresql-x64-17`, **Running** | Native install, port 5432 |
| Redis | **Not installed** | See ADR-002 |
| Docker | **Not installed** | See ADR-002 |

PostgreSQL `pg_hba.conf` uses `scram-sha-256` for all local and loopback
connections. A password is therefore required. The password must be placed in
the git-ignored `.env` by the project owner; it is never requested in chat, and
never written to source, logs or documentation.

The repository contained only `AGENTS.md` before Milestone 0. **No existing
work conflicted with the specification and nothing was deleted, renamed or
overwritten.**

---

## ADR-001 — Backend runs on Python 3.12, not the system default 3.15

**Status:** Accepted

**Context.** Three interpreters are installed; `python` resolves to 3.15.0.
The backend stack (SQLAlchemy, asyncpg, pydantic-core, argon2, and the native
test tooling) depends on compiled extension modules. Python 3.15 is too recent
for several of these to ship prebuilt Windows wheels, which forces source
builds that need a C/Rust toolchain and are a recurring source of
hard-to-diagnose install failures.

**Decision.** Create the backend virtual environment at `.venv` explicitly from
Python 3.12 (`py -3.12 -m venv .venv`). Never rely on the bare `python` on
`PATH`.

**Consequences.** Reproducible installs from prebuilt wheels; a documented,
pinned interpreter. Contributors must have 3.12 available. Revisit when the
dependency set publishes 3.15 wheels.

---

## ADR-002 — Redis and Docker are absent; Redis integration ships fail-closed

**Status:** Accepted (owner action required to complete)

**Context.** The specification locks Redis as the cache and background-job
coordinator (§2, §3 Layer E) and lists Docker Compose for local infrastructure
as deliverable 23 (§14). Neither Redis nor Docker is installed on this machine,
and there is no official native Windows build of Redis.

**Decision.**

1. Redis is integrated behind a client wrapper whose health check reports an
   explicit `UNAVAILABLE` status with a reason. It never fabricates success.
2. Consistent with the fail-closed rule (§7), an unavailable Redis **blocks new
   trade proposals and new entries**. It does not degrade silently and does not
   fall back to an in-process cache for anything risk- or approval-related.
3. Docker Compose is still authored as the specified local-infrastructure
   deliverable, providing Redis. PostgreSQL 17 already runs natively on 5432,
   so the Compose PostgreSQL service is optional and published on an alternate
   port to avoid colliding with the native service.

**Owner action required.** Install one Redis provider before the Foundation
acceptance criterion "Redis connects successfully" can be met. Recommended:
Docker Desktop, which also satisfies deliverable 23. Alternatives: Memurai
(native Windows service) or WSL2 + `redis-server`.

**Consequences.** Milestones can proceed and be tested before Redis exists, but
Foundation v1.0 cannot be declared complete until a real connection is
verified.

> **Update, 2026-12-01 — the owner action is done; see [ADR-011](#adr-011--local-infrastructure-runs-in-docker-compose-and-moves-from-m10-into-m2).**
> Docker Desktop 4.101.0 is installed (Docker Engine 29.10.1, Compose v5.8.1,
> WSL2 backend) and the engine runs. Redis is therefore provided by Docker
> Compose, as the recommended option above anticipated. The reasoning in this
> ADR is unchanged and still governs behaviour: the Redis client reports an
> explicit `UNAVAILABLE` status with a reason, never fabricates success, and an
> unavailable Redis blocks new trade proposals rather than degrading silently.
> What changed is only that the provider now exists. ADR-011 adds one rule this
> ADR did not state: Redis must also be **authenticated**, and an unset password
> is a startup refusal rather than an open server.

---

## ADR-003 — Live execution requires a code change, not a configuration flag

**Status:** Accepted

**Context.** §11 requires that live execution "must not be enabled by changing
one ordinary configuration value", and AGENTS.md §2 forbids live trading
outright.

**Decision.** No live order-placement or real-swap code path exists in the
repository at all — there is nothing for a flag to switch on. The execution
interface has exactly two implementations: paper (Binance) and simulated
(Solana). `TRADING_MODE`, `LIVE_EXECUTION_ENABLED` and `SOLANA_EXECUTION_MODE`
exist as redundant startup assertions: configuration validation **refuses to
start** the application if any of them is set to a live value, rather than
honouring it.

**Consequences.** Enabling live trading would require writing a new adapter,
wiring it, and removing the startup assertions — a reviewable change requiring
separate explicit authorization, not a one-line edit.

---

## ADR-004 — Exact decimal arithmetic for all financial quantities

**Status:** Accepted

**Context.** AGENTS.md §5 requires exact-decimal representation for money,
quantities, fees and tick/step calculations.

**Decision.** `decimal.Decimal` end to end: `NUMERIC` columns in PostgreSQL,
Pydantic fields typed `Decimal` with string serialization at the API boundary,
and no `float` in sizing, fee, P&L or exposure code. Exchange filters (tick
size, step size, minimum notional) are applied with `Decimal.quantize` and
explicit rounding direction.

**Consequences.** Slightly more verbose code; no silent accumulation of binary
floating-point error in accounting. Frontend receives decimal strings and must
not coerce them to JavaScript `number` for arithmetic.

---

## ADR-005 — SQLAlchemy is installed pure-Python because Smart App Control blocks its compiled modules

**Status:** Accepted

> **Supersedes the first revision of this ADR.** That revision concluded the
> block was a transient first-touch reputation check whose remedy was "retry
> the command". **That conclusion was wrong** and is corrected below. It is
> recorded here rather than deleted, because the faulty reasoning — treating an
> intermittent failure as self-healing — is exactly the kind of mistake that
> must not be repeated against an exchange or risk component.

**Context.** Smart App Control is **enabled** on this machine
(`HKLM:\SYSTEM\CurrentControlSet\Control\CI\Policy\VerifiedAndReputablePolicyState = 1`,
`SAC_EnforcementReason = 1`). It blocks unsigned compiled binaries that lack
established cloud reputation. Importing SQLAlchemy's Cython extensions failed
with:

```
ImportError: DLL load failed while importing _util_cy:
An Application Control policy has blocked this file.
```

Observed sequence, all by command:

| Attempt | Result |
| --- | --- |
| 1 | `_result_cy` blocked |
| 2–4 | passed, Cython extensions reported active |
| 5 | `_util_cy` blocked (also breaking `alembic`, which imports SQLAlchemy) |
| 6–7 | `_util_cy` still blocked — **retrying did not clear it** |

The block moves between modules and does not reliably clear, so it is neither
transient nor diagnosable as a dependency-version fault. Rust-built
`pydantic_core` and `asyncpg`'s compiled protocol modules were never blocked.

**Decision.** Install SQLAlchemy as pure Python and remove the compiled modules
from the equation entirely:

```powershell
$env:DISABLE_SQLALCHEMY_CEXT = '1'
pip install --force-reinstall --no-deps --no-binary SQLAlchemy "SQLAlchemy==2.1.9"
```

This is viable because SQLAlchemy ships a pure-Python `.py` counterpart beside
every one of its eight compiled modules (verified individually), and
`DISABLE_SQLALCHEMY_CEXT` is the upstream-supported build switch. The result is
a `py3-none-any` wheel containing no `.pyd` files.

This step is **required**, not optional: a plain
`pip install -r backend/requirements.txt` reinstalls the binary wheel and
reintroduces the fault. It is therefore encoded in
`scripts/setup_backend.ps1`, which is the only supported install path, and
`scripts/verify_env.py` reports which variant is active.

Smart App Control is **not** disabled. On Windows 11 turning it off is
effectively one-way (re-enabling requires a Windows reset), and it protects the
machine that will hold exchange API credentials.

**Consequences.**

- SQLAlchemy runs without its C-speed result/row processing. For a local,
  single-operator dashboard this is an acceptable trade; it is a correctness-
  and security-preserving choice, consistent with specification §17
  ("correctness before speed").
- Verified stable: 13/13 checks passing on four consecutive runs, exit code 0.
- `asyncpg` still relies on compiled modules and has **no** pure-Python
  fallback. It is currently unblocked, but if Smart App Control ever blocks it,
  the fallback is `psycopg` (psycopg3), which can use the `libpq.dll` already
  present from the local PostgreSQL 17 install. Recorded here so the option is
  not rediscovered under pressure.
- A `DLL load failed ... Application Control policy` error elsewhere must be
  investigated, never retried-and-assumed-fixed, and never reported as a pass.

---

## ADR-006 — The pre-existing Next.js 16 scaffold is adopted, not replaced

**Status:** Accepted

**Context.** A `frontend/` directory appeared in the repository between
Milestone 0 sessions, created outside this agent's work by
`create-next-app`. It contains Next.js **16.4.6**, React **19.3.0**, Tailwind
CSS **4.3.3**, TypeScript, ESLint, an `src/app` App Router tree with the
default starter page, and an installed `node_modules`. AGENTS.md §3 requires
existing user work to be preserved and conflicts to be reported rather than
silently resolved.

**Assessment against the specification.** The scaffold *matches* the locked
decisions in §2 (Next.js + TypeScript) and the §3 Layer A requirement for
Tailwind CSS. It is not a conflict. It is a head start on Milestone 9.

**Decision.** Adopt it in place. Milestone 9 will build the design system and
the 21 navigation pages on top of this scaffold, replacing only the generated
placeholder content (`src/app/page.tsx`, `globals.css`, the default SVGs in
`public/`). Nothing is deleted or regenerated before then, and
`create-next-app` will not be re-run.

**Two constraints this imposes, both load-bearing for Milestone 9:**

1. `frontend/AGENTS.md` — auto-generated and re-added by `next dev` — states
   that this Next.js version has breaking changes relative to model training
   data, and that the bundled documentation at
   `frontend/node_modules/next/dist/docs/` must be read before writing frontend
   code. **Milestone 9 must begin by reading those bundled docs**, not by
   writing components from memory. Next.js 16 is newer than this agent's
   knowledge cutoff.
2. `frontend/AGENTS.md` is regenerated by `next dev`, so it is committed
   alongside the work rather than fought with.

**Consequences.** Milestone 9 starts from a working, installed toolchain. The
generated `frontend/README.md` still contains `create-next-app` boilerplate and
is rewritten during Milestone 9, not now.

---

## ADR-007 — Secret redaction is enforced in the log formatter, not at call sites

**Status:** Accepted

**Context.** AGENTS.md §5 forbids logging secrets. The obvious implementation —
remember not to log them, and redact fields named like credentials — fails in
the cases that actually matter: a token interpolated into a message string, a
credential echoed inside a provider's error body, a connection string inside an
exception traceback, or a third-party library logging a URL with a key in it.
None of those are caught by key-name matching, and all of them are caught only
by code nobody re-reads.

**Decision.** Two complementary passes, neither of which depends on the author
of a log call doing anything:

1. **By key name**, as a structlog processor: any event field whose key looks
   like a credential is replaced, recursively.
2. **By value**, in the logging *formatter*: every secret loaded from
   configuration is registered in a `SecretRegistry` at startup and scrubbed
   from the fully rendered output line.

Pass 2 is the load-bearing one. It runs last, on the final text, so it covers
tracebacks, foreign loggers and messages built by code that knows nothing about
redaction. Overriding `ProcessorFormatter.format` is deliberate: it is the
single point every log line passes through, so no caller can bypass it.

Registration is automatic — `load_settings()` registers the configured secrets
— so a new credential added to `Settings.secret_values()` is scrubbable without
touching any logging code.

Over-redaction is accepted as the safe failure mode, with a small allowlist for
benign keys (`token_address`, `auth_method`, …) whose values are operationally
useful. One such collision was found in testing: a field named
`secrets_registered_for_redaction` had its *count* redacted, and was renamed.

**Consequences.** Verified by tests that read what the handler actually emitted,
including a secret inside a raised exception's traceback and one logged by a
foreign logger. A secret shorter than 8 characters is not scrubbed, because
blanking a short string would corrupt unrelated log text; configuration
validation enforces a 32-character minimum on the signing key.

---

## ADR-008 — Safety enforcement lives outside Pydantic validators

**Status:** Accepted

**Context.** The live-execution guard (ADR-003) had to reject
`TRADING_MODE=live`, `LIVE_EXECUTION_ENABLED=true` and
`SOLANA_EXECUTION_MODE=real`. The natural place is a Pydantic validator or a
`Literal["paper"]` type.

**Decision.** Neither. The guard is a plain function,
`enforce_safety_invariants(settings)`, called by `load_settings()` after
structural validation. The three fields are typed as ordinary `str`/`bool`.

Reasons:

- A `Literal["paper"]` would reject a live value as a generic *type* error,
  indistinguishable from a typo. The guard instead raises
  `UnsafeConfigurationError` — a distinct type that cannot be swallowed by a
  generic configuration handler — with a message naming every violation and
  stating that enabling live trading requires an authorized code change.
- Pydantic converts `ValueError`/`AssertionError` raised inside validators into
  `ValidationError`, so a validator could not reliably surface a custom
  exception type.
- A plain function is directly unit-testable without constructing a model.

The guard runs **before** the consistency checks, so a configuration that is
both unsafe and incomplete reports the unsafe condition — the more serious one.
Values are stripped and lower-cased first, which only ever widens acceptance of
genuinely safe values (`" PAPER "` is paper) and can never admit a live one; 16
live spellings are covered by tests.

**Consequences.** Startup refusal is verified at three levels: the function, the
`create_app` factory, and a real `uvicorn` process (exit code 1, never
listened). A second guard, `test_no_live_execution_code`, scans the backend
source for order-placement, signing and withdrawal calls, so the configuration
guard is not the only thing standing between the repository and a live order.

---

## ADR-009 — Route inventory is asserted from the OpenAPI schema

**Status:** Accepted (environment note)

**Context.** A test asserts that only implemented endpoint groups are mounted,
so the API never advertises a route whose milestone has not landed. The obvious
implementation reads `app.routes`.

**Decision.** Read `app.openapi()["paths"]` instead.

FastAPI 0.165 does not flatten included routers into `app.routes`; it nests
them in an internal `_IncludedRouter` whose `path` is `None`. A test reading
`app.routes` therefore saw an empty set and would have passed vacuously for the
"not mounted" half of its assertions. The schema is both stable across versions
and the thing the test is actually about.

**Consequences.** Recorded because it is a second instance of the pattern noted
in ADR-006: the pinned dependency versions in this project are newer than the
agent's training data, and API shape must be verified against the installed
version rather than recalled. The failure mode here was a *silently weaker
test*, not an error.

---

## ADR-010 — Product direction: a multi-agent intelligence platform, not a trading bot

**Status:** Accepted (restated by the project owner, 2026-12-01)

**Context.** Specification §1 states the objective is "not to build a simple
trading bot" but "a complete cryptocurrency intelligence and trading
application". The owner has restated this more specifically: Crypto
Intelligence HQ is an **AI-powered, multi-agent crypto intelligence and
automation platform** — not merely a dashboard, and not a single-purpose
trading bot.

**Decision.** Design decisions are evaluated against that framing. Concretely:

- The ten Intelligence Engine modules (§3 Layer C) are **cooperating agents**
  behind typed interfaces, not helper functions inside one scanner. Discovery,
  security analysis, technical analysis, AI research, signal generation,
  portfolio and orchestration remain independently runnable and independently
  testable.
- The Trade Orchestrator coordinates agents; it does not absorb them.
- Automation is a first-class concern: scheduled scanning, continuous
  monitoring and protective-exit supervision run without a human present and
  without the dashboard being open.
- The dashboard is one *interface* to the platform, alongside Telegram and the
  API — never the system of record and never the place logic lives.
- `ai_engine` is a provider-abstracted agent layer (Claude and OpenAI behind
  one interface with structured-output validation), not scattered SDK calls.

**This changes none of the safety boundaries, which are not negotiable:**

- Paper trading only; Solana execution simulated; no live execution code path
  (ADR-003, ADR-008).
- Deterministic risk controls hold final authority. AI output is untrusted
  input and may never set or override a risk limit, authorize a trade, or
  execute an order.
- Every trade entry requires explicit human authorization. No agent, scanner,
  scheduled task, endpoint or bot command may bypass it.
- Fail closed.

"Multi-agent" and "automation" describe how *intelligence* is produced and how
*monitoring* runs. Neither extends to *authorization*. More autonomy upstream
raises, rather than lowers, the importance of the human-approval gate, because
more proposals will arrive without a human having initiated them.

**Consequences.** Milestone scope is unchanged; the plan in
[MILESTONES.md](MILESTONES.md) already allocates each engine module its own
package and tests. This ADR exists so that a later milestone does not quietly
collapse the agent modules into a monolithic scanner for convenience.

---

## ADR-011 — Local infrastructure runs in Docker Compose, and moves from M10 into M2

**Status:** Accepted (owner decision, 2026-12-01)

**Context.** Specification deliverable 23 (§14, "Docker Compose for local
infrastructure") was scheduled in M10, the last milestone. M2 is persistence:
the async engine and session management, the §8 entities, the Alembic baseline,
the Redis client wrapper, and real database and Redis status in
`/api/v1/health`. Its exit criteria are that *migrations run* and that *the
health endpoint reports real component status*.

Neither can be done — or honestly evidenced — without a database and a Redis
that this project controls. Leaving the infrastructure that M2 depends on until
eight milestones later would have left exactly two options: hand-built local
services recorded nowhere, or "verified" claims with no reproducible command
behind them. AGENTS.md §2 rule 11 rules the second one out.

The machine has also changed since [ADR-002](#adr-002--redis-and-docker-are-absent-redis-integration-ships-fail-closed),
which recorded Docker as absent. Verified by command on 2026-12-01: Docker
Desktop **4.101.0** is installed per-user at
`%LOCALAPPDATA%\Programs\DockerDesktop`, the engine is **running** (Docker
**29.10.1**, Compose **v5.8.1**, WSL2 backend), and the Docker state is empty —
no containers, no volumes, no custom networks.

**Decision** (each point approved by the owner before implementation):

1. **Deliverable 23 moves from M10 into M2.** Every other M10 deliverable (21,
   22, 24) is unchanged.

2. **PostgreSQL runs in a container published on `127.0.0.1:5433`, and is the
   application database from now on.** The pre-existing native PostgreSQL 17
   service on **5432 is left completely untouched**: not reconfigured, not
   connected to, not read, not migrated, not stopped. Nothing is migrated out
   of it either — there is nothing to migrate, because the application role and
   database were never created there (ADR-000, and the M0 known limitations).

   5433 rather than reusing 5432 is the whole point: two separate servers with
   separate data directories, so no action this project takes — including
   `destroy`, which deletes volumes — can reach the owner's data. The cost is
   that the machine now runs two PostgreSQL servers, which the README names
   explicitly so the distinction is not rediscovered later under pressure.

3. **Redis authentication is mandatory and fails closed.** `REDIS_PASSWORD` is
   referenced as `${REDIS_PASSWORD:?...}`, so Compose **refuses to resolve the
   configuration** when it is unset; there is no unauthenticated start to fall
   back to. When the application Redis client lands, its credential becomes a
   startup requirement in configuration validation as well. No layer ever
   silently connects to an unauthenticated Redis.

   The password is never written into a tracked file and never crosses the host
   command line. `docker/redis/redis.conf` is committed and contains **no**
   `requirepass`; the container copies it, appends a `requirepass` line built
   from its own environment, and starts from that private copy. The healthcheck
   authenticates through `REDISCLI_AUTH` rather than an `-a` argument, so the
   credential is not visible in an in-container process listing.

4. **`scripts/infra.ps1` is the supported interface**, not raw `docker compose`.
   A Compose file can *state* the safety properties; it cannot enforce them. The
   script adds what the file cannot express: locating Docker when it is not on
   PATH, refusing to start when a credential is missing or still the example
   placeholder, asserting the exposure rules against the **merged**
   configuration (so an untracked `docker-compose.override.yml` cannot quietly
   republish a service on `0.0.0.0` or on 5432), waiting for real health, and
   verifying readiness with actual credentialed queries.

5. **Verification means verification.** `infra.ps1 verify` authenticates to
   PostgreSQL over TCP as the application role, round-trips a write, checks the
   published mapping and the server time zone, PINGs Redis with its password and
   round-trips a value — and separately asserts that an **unauthenticated** PING
   is refused with `NOAUTH`. Without that last check, "PING returned PONG" would
   pass just as happily against an open server, which is the failure this ADR
   exists to prevent.

**Deliberately not in scope.** No application container and no Dockerfile: the
backend runs from `.venv` on the host, where ADR-005's pure-Python SQLAlchemy
constraint applies. No migration runner, no models, no Redis application client
— those are the rest of M2. No exchange, node, proxy or monitoring service.
Nothing in this stack can place an order or sign a transaction, and
`test_infra_compose.py` asserts the service list stays at exactly two.

**Consequences.**

- `POSTGRES_PORT` defaults to **5433** in both `.env.example` and
  `Settings.postgres_port`. The default deliberately points at this project's
  own container, so a missing or forgotten `POSTGRES_PORT` cannot aim the
  application at the owner's unrelated database. `infra.ps1` additionally
  refuses to run when `.env` disagrees with the published port.
- `scripts/verify_env.py` now probes 5433, not 5432. Probing 5432 would have
  reported a healthy database the application does not use — a check that
  passes while meaning nothing.
- `REDIS_PASSWORD` in `.env.example` carries an obviously fake placeholder, and
  `infra.ps1` rejects it, so copying the example file is not enough to start.
- `docker-compose.override.yml` is git-ignored: it is exactly where a local
  credential or a wider port binding would be written.
- The configuration that `docker compose config` resolves **contains the
  interpolated passwords**. Verified by command. `infra.ps1` therefore holds it
  in memory for its checks and never prints it; `config` prints findings only.
- Image tags are pinned to an exact release (`postgres:17.10-alpine`,
  `redis:8.4-alpine`), both confirmed to exist in the registry before being
  committed. A floating tag could change the engine under committed migrations.
- The acceptance criterion "Redis connects successfully" becomes verifiable.
  It is **not yet verified**: `.env` does not exist on this machine, and the
  owner must create it with real credentials. Credentials are never requested
  in chat and never written by this project.
