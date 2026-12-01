# Changelog

All meaningful changes to Crypto Intelligence HQ, newest first.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
loosely; versions track Foundation milestones rather than releases.

Dates are UTC.

---

## [Unreleased] — Foundation v1.0 in progress

M2 part B (persistence) and M3–M10 are not started. See
[`docs/MILESTONES.md`](docs/MILESTONES.md).

---

## M2 part A — Local infrastructure — 2026-12-01 — in review

Docker Compose for local infrastructure: PostgreSQL and Redis, with management
and verification tooling. **Specification deliverable 23, moved here from M10**
by owner decision, because M2's persistence work cannot be built or honestly
verified without services this project controls (ADR-011).

No application container, no Dockerfile, no migrations, no models and no Redis
application client — those are M2 part B and are deliberately absent.

### Added

- `docker-compose.yml` — exactly two services. PostgreSQL 17.10 published on
  `127.0.0.1:5433`; Redis 8.4 on `127.0.0.1:6379`. Named volumes, pinned image
  tags, container healthchecks, `no-new-privileges`, capped log files. No
  credential in the file: both passwords are interpolated from the git-ignored
  `.env` using the `${VAR:?message}` **required** form, so Compose refuses to
  resolve the configuration when either is unset.
- `docker/redis/redis.conf` — tracked, and contains no credential. The password
  is appended at runtime inside the container from `REDIS_PASSWORD`. Sets
  `appendonly yes`, `stop-writes-on-bgsave-error yes` and
  `maxmemory-policy noeviction`.
- `scripts/infra.ps1` — `config`, `up`, `down`, `status`, `wait`, `verify`,
  `logs`, `psql`, `redis-cli`, `destroy`. Locates `docker.exe` without relying
  on `PATH`; refuses to start on a missing, placeholder, too-short or
  whitespace-containing credential; asserts the exposure rules against the
  **merged** configuration so a local override cannot widen them; waits for
  real container health; then verifies with credentialed queries. `destroy`
  requires the project name to be typed.
- `backend/tests/test_infra_compose.py` — 30 static assertions over the tracked
  files. No Docker required, so they run on a machine with the engine stopped.
- `docs/DECISIONS.md` — **ADR-011**, recording the owner's four M2 decisions,
  what is deliberately out of scope, and the consequences. ADR-002 gains a
  dated update note: its "owner action required" (install a Redis provider) is
  now done, and its fail-closed rules still stand.

### Changed

- **`POSTGRES_PORT` now defaults to 5433**, in `.env.example` and in
  `Settings.postgres_port`. The default points at this project's own container,
  so a forgotten `POSTGRES_PORT` cannot aim the application at the separate
  native install on 5432.
- **`REDIS_PASSWORD` is no longer blank in `.env.example`.** It carries an
  obviously fake placeholder that `infra.ps1` rejects, so copying the example
  file is not enough to start.
- `scripts/verify_env.py` probes **5433**, not 5432, and names
  `scripts/infra.ps1 up` as the remedy. Probing 5432 would have reported a
  healthy database the application does not use — a check that passes while
  meaning nothing.
- `.gitignore` ignores `/docker-compose.override.yml` and `.yaml`: Compose
  merges that file automatically, making it exactly where a local credential or
  a wider port binding would be written.
- `docs/MILESTONES.md` — M2 split into part A (infrastructure, deliverable 23)
  and part B (persistence, deliverables 4–7). M10 keeps deliverables 21, 22 and
  24, unchanged.
- `README.md` — prerequisites, a table naming which PostgreSQL server is which,
  an infrastructure setup step replacing the manual `psql` role creation, and
  five new troubleshooting entries.

### Verified

- `pytest` — **263 passed**, 0 failed (233 pre-existing + 30 new).
- `pytest -m security` — 160 passed, 103 deselected.
- `ruff check` and `ruff format --check` — clean, 36 files.
- `mypy --strict` — no issues in 18 source files.
- `scripts/verify_env.py` — 12 passed, 0 failed, 2 unavailable (optional), exit
  code 0. The two unavailable items are the not-yet-started listeners.
- `scripts/infra.ps1 status` — located Docker off-`PATH`, confirmed engine
  29.10.1 running, reported both containers absent and port 5432 held by the
  native service, exit code 0.
- **Fail-closed proven by real Compose output**, not asserted: with `.env`
  absent, `docker compose` refused to interpolate both
  `services.postgres.environment.POSTGRES_PASSWORD` and
  `services.redis.environment.REDIS_PASSWORD`, quoting the custom messages.
- **Exposure rules proven against the merged configuration**: with throwaway
  values supplied, `docker compose config` resolved to services
  `postgres, redis`, `host_ip` `127.0.0.1` on every published port, published
  ports `5433, 6379`, no `5432`, and no `0.0.0.0` anywhere.
- Image tags `postgres:17.10-alpine` and `redis:8.4-alpine` confirmed to exist
  in the registry before being committed.

### Fixed

- **`infra.ps1` aborted on its own diagnostics.** Under
  `$ErrorActionPreference = 'Stop'`, redirecting a native command's stderr with
  `2>&1` wraps each line in a `NativeCommandError` and makes it *terminating* —
  so `docker compose ps` failing to interpolate a missing credential killed the
  read-only `status` command, and `docker volume inspect` on a not-yet-created
  volume would have thrown instead of returning a non-zero exit code. Native
  calls now run through one helper that overrides the preference locally and
  reports the exit code, which is the actual contract. Found by running the
  script, not by reading it.
- Two of the new tests failed on first run and were fixed rather than relaxed:
  the wildcard-interface check tripped on the compose file's own explanatory
  comment (comments are now stripped before scanning), and the image-pin check
  demanded three version components, which would have rejected the correct
  `postgres:17.10` and `redis:8.4` patch pins.

### Security notes

- No credential is committed. `docker-compose.yml` and
  `docker/redis/redis.conf` contain none, and the Redis config is asserted free
  of `requirepass`, `masterauth` and `user` directives by both a test and a
  runtime check.
- Redis authentication cannot be skipped. `${REDIS_PASSWORD:?...}` is a startup
  refusal, not a default. `verify` separately proves an **unauthenticated** PING
  is refused with `NOAUTH` — without that, a passing PING would say nothing
  about whether the password is enforced.
- The Redis password never crosses the host command line. The container expands
  `$$REDIS_PASSWORD` from its own environment, and the healthcheck and helpers
  use `REDISCLI_AUTH` rather than `-a`, so it does not appear in `docker
  inspect` output or an in-container process listing. Tests assert the `$$`
  escaping in both the command and the healthcheck.
- **`docker compose config` output contains the interpolated passwords** —
  verified by command. `infra.ps1` holds it in memory for its checks and never
  prints it; `config` prints findings only. `.env` is never echoed; the script
  reports variable *names*, booleans and lengths, never values.
- Both services are bound to `127.0.0.1`. Nothing is published on `0.0.0.0`,
  and nothing is published on 5432.
- The owner's native PostgreSQL on 5432 was not connected to, reconfigured,
  read, migrated or stopped. It was observed only as a listening port.
- The separate `Crypto-Arbitrage-Trade` project was not touched. Docker started
  with no containers, volumes or custom networks, and every object this stack
  creates carries a `crypto-intel-hq` name.
- No live-trading or blockchain-execution capability was added. The
  infrastructure stack is asserted to contain no exchange, node or AI-provider
  service.

### Known limitations

- **Nothing has been started yet.** Per the review boundary, no container was
  created, no image pulled and no database initialized. `up` and `verify` are
  unrun, so "both services healthy" and "Redis connects successfully" are
  **not** verified.
- **`.env` does not exist on this machine**, so the infrastructure cannot start
  until the owner creates it with real `POSTGRES_PASSWORD` and `REDIS_PASSWORD`
  values. Credentials are never requested in chat and never written by this
  project.
- Requiring the Redis credential at *application* startup is deferred to M2
  part B, where the Redis client is introduced; today no application code
  connects to Redis at all.
- Docker Desktop's `PATH` entry has not reached existing shells. `infra.ps1`
  works regardless; a bare `docker` command needs a new terminal.
- Backup and restore procedures for these volumes are not written (M10,
  deliverable 24).

---

## M1 — Backend core — 2026-12-01

Configuration, logging, errors, the application factory and health endpoints.
Still no database, Redis, authentication, risk engine or trading logic — those
belong to later milestones and are deliberately absent.

### Added

- `backend/app/core/config.py` — settings loaded from environment, `.env` and
  `config/config.yaml` (in that precedence order), validated at startup with
  actionable, non-secret messages. Field names match `.env.example`
  one-for-one. Includes `enforce_safety_invariants`, the fail-closed
  live-execution guard, and a `python -m app.core.config` validation command
  usable as a deployment gate.
- `backend/app/core/secrets.py` — redaction primitives: key-name
  classification, recursive structural redaction, URL password masking, and a
  `SecretRegistry` that scrubs secrets by value.
- `backend/app/core/logging.py` — structlog + stdlib logging configured
  together, so uvicorn and third-party output is structured and redacted too.
  JSON and console renderers.
- `backend/app/core/correlation.py` — context-local correlation IDs, with
  sanitization of client-supplied values.
- `backend/app/core/errors.py` — typed exception hierarchy with stable error
  codes, and a `safe_to_expose` flag so internal detail cannot leak through an
  error body.
- `backend/app/core/health.py` — component health registry. Checks run
  concurrently, time out, and fail closed.
- `backend/app/core/middleware.py` — correlation-ID and request-logging
  middleware.
- `backend/app/core/app_factory.py` — `create_app()`; validates configuration
  before the app exists, then wires middleware, handlers, routes and health.
- `backend/app/api/error_handlers.py` — the single error envelope.
- `backend/app/api/v1/health.py` — `/api/v1/health` (liveness, no dependency
  I/O) and `/api/v1/health/ready` (readiness, 503 when a required component is
  unhealthy).
- `backend/app/api/v1/system.py` — `/api/v1/system` and
  `/api/v1/system/integrations`.
- `backend/app/dependencies.py`, `backend/app/main.py`, `backend/app/api/v1/router.py`.
- `config/config.yaml` — non-secret structured settings. Risk limits are
  deliberately **not** here; they get their own file in M4.
- `pyproject.toml` — pytest, coverage, ruff and mypy configuration.
- `.gitattributes` — line-ending normalization, ending the CRLF churn that
  produced warnings on every `git add`.
- 233 tests across 7 files, including a static guardrail
  (`test_no_live_execution_code.py`) that scans the backend for
  order-placement, transaction-signing and withdrawal calls.

### Verified

- `pytest` — **233 passed, 0 failed**, 97% statement coverage of `backend/app`.
- `ruff check` and `ruff format --check` — clean, 27 files.
- `mypy --strict` — no issues in 18 source files.
- Real `uvicorn` server — liveness, readiness, system, integrations and
  `openapi.json` all 200; unknown route 404; correlation ID on every response;
  no configured secret in any response body or in the server log.
- **Live-mode startup refused three ways** (`LIVE_EXECUTION_ENABLED=true`,
  `TRADING_MODE=live`, `SOLANA_EXECUTION_MODE=real`): exit code 1, server never
  listened.

### Fixed

- **Injected settings were ignored by routes.** `create_app(settings)` attached
  settings to `app.state`, but routes resolved them through the cached
  process-wide `get_settings()`, so an application built with explicit settings
  silently read the ambient environment instead. This was a correctness bug as
  well as a test-isolation hazard; 15 tests exposed it. `get_settings_dep` now
  resolves from the request's application state.
- **A route-inventory test was silently vacuous.** FastAPI 0.165 nests included
  routers in an internal `_IncludedRouter` rather than flattening them into
  `app.routes`, so the test read an empty set and its "not mounted" assertions
  could never fail. It now reads the generated OpenAPI schema (ADR-009).
- **Over-redaction destroyed a diagnostic.** A startup log field named
  `secrets_registered_for_redaction` matched the credential key patterns, so
  the *count* was replaced with `***REDACTED***`. Renamed to
  `redaction_registry_size`.
- **`.gitignore` was silently excluding source files.** The M0 pattern
  `secrets.*` matched `backend/app/core/secrets.py` — the redaction module,
  the most security-critical file in M1 — so it was absent from the staged
  file list. Replaced with root-anchored secret *data* patterns
  (`/secrets.json`, `/secrets.yaml`, …).

  An audit for the same class of fault found more latent cases: unanchored
  `lib/`, `data/`, `build/`, `dist/`, `env/`, `ENV/`, `out/`, `var/` and
  friends match at every depth, so `frontend/src/lib/` (a standard Next.js
  directory M9 will create) and `backend/tests/data/` fixtures would have been
  dropped too. All build-artefact directory names are now anchored to the
  repository root. Verified in both directions: conventional source paths are
  tracked, and `.env`, keys, wallets, caches, `node_modules`, `.venv`,
  `/data/`, `/logs/`, `/backups/` and build output remain ignored.

  This fault class is worth naming: git reports nothing when a file is
  ignored, so a dropped source file is invisible in `git status` and survives
  review. It is more dangerous than a committed build artefact.

  It also had a second, quieter effect: **ruff honours `.gitignore`**, so
  `secrets.py` was being skipped by lint and format checks as well
  (`ruff format --check` covered 27 of 28 files). With the ignore rules fixed
  it is back in scope and passes. mypy does not honour `.gitignore`, so strict
  type checking had covered it throughout.

### Security notes

- Live execution remains unimplemented. The configuration guard refuses live
  values; `test_no_live_execution_code` independently proves there is no live
  code path for a flag to switch on.
- Error bodies never echo submitted values (a rejected input may itself be a
  credential), and never forward provider or internal detail.
- Health and system endpoints expose no connection string, credential or
  masked fragment of one. Integration status is reported as
  `configured` / `not_configured` / `disabled`, with an explicit legend stating
  that `configured` is **not** a claim that the integration was contacted.
- The request log deliberately omits query strings, a common accidental carrier
  of tokens.
- Configuration refuses to start with the `.env.example` placeholder signing
  key, or one shorter than 32 characters.

### Known limitations

- No database or Redis connection. Readiness reports both as
  `not_yet_covered` rather than healthy.
- No authentication: the health and system endpoints are unauthenticated. They
  are designed to expose nothing sensitive, and auth arrives in M3.
- `/api/v1/system` and `/api/v1/system/integrations` are not rate-limited.
- Latency percentiles, background-task supervision and startup reconciliation
  are configured for but not implemented (M10).

---

## M0 — Repository foundation and environment baseline — 2026-12-01

First milestone. Establishes the canonical repository, the governing
specification, decision records and a verified, reproducible development
environment. **No application code yet** — by design, so that no module
directory exists without working, tested code in it.

### Added

- `.gitignore` — excludes secrets, keys, wallets, virtual environments, build
  output, logs, local databases and agent-local state. Only `.env.example` is
  tracked.
- `.env.example` — every setting required by the specification, with fake
  placeholders and inline safety notes. Includes the redundant
  `TRADING_MODE` / `LIVE_EXECUTION_ENABLED` / `SOLANA_EXECUTION_MODE` guards.
- `README.md` — prerequisites, setup, verification, repository layout,
  troubleshooting, and an explicit build-status table. States plainly that no
  backend runs yet.
- `CHANGELOG.md` — this file.
- `docs/SPEC_FOUNDATION_V1.md` — the Foundation v1.0 specification, recorded
  verbatim as the single source of truth.
- `docs/DECISIONS.md` — architecture decision record, ADR-000 to ADR-006.
- `docs/MILESTONES.md` — the 11-milestone plan mapping all 24 specification
  deliverables, with per-milestone test requirements and exit criteria.
- `docs/AUDIT_M0.md` — Milestone 0 compliance and safety audit: safety
  invariants, secret handling, repository hygiene, specification rules, and the
  honest current standing of every §16 acceptance criterion.
- `backend/requirements.txt` — range-constrained runtime dependencies, each
  with a stated justification.
- `backend/requirements-dev.txt` — test and static-analysis dependencies,
  including `respx`, `fakeredis` and `freezegun` so that every external
  integration can be tested without network access, real money or live
  trading permissions.
- `backend/requirements.lock.txt` — 58 exact resolved versions.
- `scripts/setup_backend.ps1` — idempotent, reproducible backend setup; the
  only supported install path.
- `scripts/verify_env.py` — environment verification that reports only observed
  results and marks absent optional infrastructure `UNAVAILABLE` rather than
  passing or failing it.
- Git repository initialized on `main`.

### Environment

- Python 3.12.10 virtual environment at `.venv` (pinned; the machine's default
  3.15 and the available 3.14 are deliberately not used — ADR-001).
- 58 backend packages installed, all from prebuilt wheels except SQLAlchemy.
- Verification: **13 passed, 0 failed, 1 unavailable (optional)**, exit code 0,
  stable across four consecutive runs.

### Fixed

- **Windows Smart App Control blocked SQLAlchemy's compiled Cython modules**,
  causing `import sqlalchemy` and `import alembic` to fail intermittently and
  then persistently (`_result_cy`, later `_util_cy`). Resolved by installing
  SQLAlchemy pure-Python via `DISABLE_SQLALCHEMY_CEXT=1` and
  `--no-binary SQLAlchemy`, now encoded in `scripts/setup_backend.ps1`.
  ADR-005 records the full observed sequence.
- **`setup_backend.ps1` rejected a correctly installed Python 3.12** (audit
  finding D-01). `py -0p` returns an array, and PowerShell's `-notmatch`
  *filters* arrays rather than returning a boolean, so the non-3.12 lines
  formed a truthy non-empty array and the guard always threw. Fixed by
  collapsing the output with `Out-String` and matching the `-V:3.12` launcher
  tag. Found only because the script was executed end-to-end rather than
  assumed to work from its hand-run steps. The same trap silently inverts
  boolean guards, so it is commented at the site — in a risk check, a guard
  that is always truthy never blocks.
- **`.gitignore` contained `lib60/`**, a corruption of the standard `lib/` and
  `lib64/` entries, so neither was ignored (audit finding D-02). Both restored.
- Suppressed an upstream `StarletteDeprecationWarning` inside
  `verify_env.py` so warning noise cannot be mistaken for a check failure.

### Corrected

- The first revision of ADR-005 concluded the block was transient and
  self-healing on retry. **That was wrong** — retrying did not clear it. The
  ADR was rewritten with the real cause and fix, and the superseded reasoning
  retained deliberately, since treating an intermittent failure as
  self-healing is precisely the error class that must never reach an exchange
  or risk component.

### Preserved

- A pre-existing `frontend/` Next.js 16.4.6 scaffold (React 19.3.0, Tailwind
  CSS 4.3.3, TypeScript), created outside this work, was found in the
  repository. It matches the locked frontend decisions, so it was **adopted
  unchanged** rather than regenerated or overwritten, per AGENTS.md §3.
  ADR-006 records the two constraints this places on M9 — notably that the
  bundled Next.js 16 documentation must be read before any frontend code is
  written.
- `AGENTS.md` was already present and is unmodified.

### Known limitations

- **Redis is not installed** and no Docker is available, so the Foundation
  acceptance criterion "Redis connects successfully" cannot yet be met
  (ADR-002). Owner action required.
- The application database role and database are not created; this requires a
  password that is deliberately never requested in chat or stored in the
  repository. Instructions are in the README.
- PostgreSQL *credentials* are untested — verification confirms only that a
  listener accepts TCP connections on port 5432.
- No backend application code, no API, no migrations, no frontend pages.
- `frontend/README.md` is still `create-next-app` boilerplate; it is rewritten
  in M9.
- SQLAlchemy runs without C-accelerated result processing (ADR-005). Accepted
  trade: specification §17 puts correctness before speed.

### Security notes

- No secret, key, token or password is committed. `.env.example` contains only
  fake placeholders.
- `.env` and `.claude/settings.local.json` are confirmed git-ignored.
- No live trading or real-swap code path exists anywhere in the repository.
- No credentials were requested in chat, and `.env` was never read or printed.
- Smart App Control was **not** disabled, despite it being the quickest route
  past the SQLAlchemy failure: it is effectively irreversible on Windows 11 and
  protects the machine that will hold exchange API credentials.
