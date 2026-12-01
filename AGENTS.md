# AGENTS.md --- Crypto Intelligence HQ

> Project-wide instructions for AI coding agents (Claude Code, Codex,
> and other repository-aware assistants).
>
> **Project:** Crypto Intelligence HQ\
> **Project number:** 03\
> **Document version:** 1.0\
> **Status:** Architecture locked; Foundation v1.0 implementation

---

## 1. Mission and source of truth

Build Crypto Intelligence HQ as a secure, auditable, modular
cryptocurrency intelligence application with:

- A local web dashboard.
- A Python backend and deterministic risk engine.
- Telegram notifications and human approval.
- Broad crypto market intelligence.
- Solana token and meme-coin discovery and security analysis.
- Binance Spot and USD-M Futures research and paper/demo-trading
  infrastructure.
- AI-assisted research using Claude and OpenAI.

The approved **Foundation v1.0 Master Implementation Specification** is
the primary product and architecture reference. If it is present in the
repository, read it before implementation. If it is not present, ask the
user to provide or approve adding it; do not silently invent missing
product decisions.

The locked decisions are:

---

Area Decision

---

Deployment Local Windows development initially

Application Web application

Frontend Next.js + TypeScript

Backend Python + FastAPI

Architecture Modular monolith

Database PostgreSQL

Cache / background coordination Redis

Approval interfaces Web dashboard and Telegram

Markets Solana, Binance Spot, Binance USD-M
Futures

AI providers Claude and OpenAI through provider
adapters

Initial operating mode Paper trading; Solana swaps
simulated

Live execution Disabled; requires a separate
explicit future authorization

---

Do not change these decisions without explaining the reason, impact,
migration implications, and obtaining the user's approval.

## 2. Non-negotiable safety rules

1.  **Never enable live trading.** Do not add, activate, or test
    real-money order placement or real Solana swaps.
2.  **Never request or expose secrets.** Do not ask the user to paste
    API keys, bot tokens, passwords, seed phrases, or private keys into
    chat, source code, logs, screenshots, or commits.
3.  Keep secrets in an ignored local `.env` file or an approved secret
    store. Commit only `.env.example` with clearly fake placeholders.
4.  Never enable withdrawal permissions on exchange credentials. For
    development, prefer public market-data access and official test/demo
    environments.
5.  **Human approval is mandatory for every proposed trade entry.** No
    AI model, scanner, scheduled task, API endpoint, or Telegram command
    may bypass it.
6.  Approval must be bound to an immutable, short-lived proposal
    containing the exact venue, instrument, side, size, leverage (if
    applicable), price constraints, stop, target, and risk budget.
7.  Revalidate price, data freshness, balance, exposure, and risk limits
    after approval and immediately before any paper execution. If
    material parameters change, invalidate the approval and request a
    new one.
8.  Deterministic risk controls have final authority. AI output is
    untrusted input and must never set or override risk limits,
    authorize trades, or execute orders.
9.  Protective exits and emergency risk handling must not depend on the
    dashboard, Telegram, or an LLM being online.
10. Fail closed: stale data, missing security checks, unavailable risk
    service, uncertain order state, or failed validation must block new
    entries.
11. Never claim an integration, test, order, approval, or security check
    succeeded unless its result was actually verified.
12. Do not scrape private endpoints, bypass access controls, or assume
    an external service offers an official API. Use documented and
    authorized interfaces only.

## 3. Repository safety and workflow

Before making changes:

- Inspect the current working directory, Git status, existing files,
  project structure, runtime versions, virtual environments, and
  installed dependencies.
- Identify the canonical repository. Do not create duplicate project
  directories such as `project (1)` or `project (2)`.
- Read relevant existing code and documentation before editing.
- Preserve existing user work. Never delete, overwrite, rename, or
  mass-reformat files without explicit authorization.
- If the repository differs from the specification, report the
  difference and propose a safe migration plan before changing it.

Work in small, reviewable milestones:

1.  State the intended change and files affected.
2.  Implement only the approved milestone.
3.  Run focused tests, then relevant broader tests.
4.  Report commands and actual results, including failures.
5.  Update documentation and changelog where appropriate.
6.  Stop at the milestone boundary and request review when the task
    requires approval.

Do not generate the entire platform in one pass. Do not add placeholder
implementations that pretend to work. Interfaces and mocks must be
clearly labelled as such.

## 4. Architecture and boundaries

Use a modular monolith. Keep business logic independent of web routes,
UI components, external SDKs, and provider-specific response formats.

Expected backend domains include:

- `core`: configuration, logging, auth, dependency wiring, errors.
- `market_intelligence`: market data, candles, indicators, volatility,
  regime analysis.
- `meme_intelligence`: token discovery, Pump.fun and authorized
  Fomo-compatible adapters.
- `smart_money`: wallet monitoring and transaction analysis.
- `security`: RugCheck, Solscan, mint/freeze authority, holders and
  liquidity checks.
- `ai_engine`: Claude/OpenAI adapters, prompts, structured outputs and
  research summaries.
- `risk`: position sizing, limits, circuit breakers and exposure
  checks.
- `approvals`: proposal lifecycle, authorization, expiry and audit
  trail.
- `trading`: paper execution, order/position lifecycle and
  reconciliation.
- `portfolio`: balances, exposure and snapshots.
- `notifications`: Telegram and dashboard events.
- `monitoring`: health, metrics, freshness and recovery.

Use explicit interfaces for integrations. External providers must be
replaceable and mockable. Keep Binance Spot and USD-M Futures behavior
separate where their API semantics differ. Keep Solana discovery,
security analysis, transaction construction, and simulated execution as
distinct responsibilities.

Do not introduce microservices unless the user approves a documented
architectural change.

## 5. Coding standards

### Python

- Use type hints for public functions and domain interfaces.
- Use Pydantic models for validated boundaries and SQLAlchemy for
  persistence if specified by the project.
- Keep functions cohesive and avoid large, multi-purpose modules.
- Use structured logging; never log secrets or sensitive authorization
  material.
- Handle network timeouts, retries, rate limits, and provider errors
  explicitly.
- Use bounded retries with backoff only for operations safe to retry.
- Do not blindly retry non-idempotent order or transaction operations.
- Use Decimal or another suitable exact-decimal representation for
  money, quantities, fees, and tick/step calculations; do not rely on
  binary floats for financial accounting.
- Use UTC-aware timestamps internally.
- Make external dependencies injectable for tests.

### TypeScript / frontend

- Use TypeScript with strict checking.
- Keep API contracts typed and validated.
- Represent loading, empty, stale, unavailable, and error states
  explicitly.
- Do not fabricate market values, balances, positions, ratings, or
  execution statuses.
- Do not place secrets in browser code or `NEXT_PUBLIC_` variables.
- Keep approval actions explicit, authenticated, and protected against
  duplicate submissions.
- Ensure responsive layouts and accessible labels, keyboard behavior,
  and focus states.

### General

- Prefer clear names and simple designs over clever abstractions.
- Avoid unnecessary dependencies.
- Pin or constrain dependencies appropriately and document why new
  dependencies are needed.
- Do not suppress type errors, lint warnings, or test failures without
  explaining and obtaining approval where appropriate.
- Keep formatting consistent with the repository's existing tooling.

## 6. Configuration and secrets

- Validate configuration at startup and fail with actionable,
  non-secret error messages.
- Separate application configuration from risk limits.
- Use safe defaults: paper mode, no live execution, no withdrawal
  permissions.
- Do not put real credentials in YAML, JSON, source code, test
  fixtures, screenshots, or documentation.
- `.gitignore` must exclude `.env`, local secret files, private keys,
  database files, logs containing sensitive data, caches, virtual
  environments, build output, and local user data as appropriate.
- `.env.example` must contain only fake values and descriptions.
- Never print the contents of `.env` during environment inspection.

## 7. Trading and risk invariants

All trade proposals must pass deterministic checks, including as
applicable:

- Instrument and venue validity.
- Market-data freshness and timestamp sanity.
- Price/quantity precision and minimum-notional constraints.
- Position sizing based on the defined risk budget and stop distance.
- Per-trade, per-asset, and portfolio-wide exposure limits.
- Leverage cap and margin-mode constraints.
- Slippage and liquidity constraints.
- Daily loss and drawdown circuit breakers.
- Concurrent position and open-order limits.
- Proposal expiry and duplicate-order prevention.

A risk rejection must be recorded with a reason. A failed or uncertain
execution must enter a reconciliation state; never assume a timeout
means the order did not happen.

For paper trading, clearly distinguish simulated fills from
exchange-confirmed fills. Record the assumptions used for spread,
slippage, fees, latency, partial fills, and liquidity. Do not present
paper performance as real trading performance.

For Solana security analysis, a risk score is not a guarantee. Record
source, timestamp, missing checks, and uncertainty. A liquidity or
security emergency must be monitored regardless of whether a position is
profitable; profit-multiple thresholds must never be the sole
rug-detection trigger.

## 8. Approval and audit requirements

- Authenticate dashboard users and Telegram identities.
- Authorize only the configured owner/account to approve.
- Use single-use, expiring approval tokens or equivalent server-side
  authorization.
- Bind approval to a proposal ID, version/hash, and exact parameters.
- Make approval and rejection idempotent.
- Reject stale, modified, duplicated, or already-consumed approvals.
- Record who acted, when, through which interface, and on which
  proposal version.
- Keep an append-only audit history for proposals, decisions, risk
  events, order lifecycle changes, and administrative actions.
- Do not trust callback data supplied by Telegram or the browser
  without server-side verification.

## 9. Testing requirements

Add tests with each feature; do not postpone testing until the end.

Required categories:

- Unit tests for domain logic, calculations, state transitions, and
  validation.
- Integration tests for database, Redis, and adapter contracts.
- API tests for authentication, authorization, validation, and error
  handling.
- Frontend tests for critical navigation and approval states.
- Simulation tests for partial fills, slippage, stale signals, price
  gaps, failed requests, disconnects, duplicate callbacks, and
  restarts.
- Security tests for unauthorized approval, replay, secret leakage,
  injection, and privilege escalation.

Tests must use mocks, fixtures, and official test/demo environments.
They must not place real-money orders or broadcast real Solana
transactions.

Never report tests as passing unless they were run. Include the exact
command and a concise summary of the output.

## 10. Reliability and observability

Implement:

- Structured logs with correlation IDs.
- Health and readiness checks.
- Database and Redis connectivity checks.
- Provider availability and data-freshness status.
- Background task supervision.
- Graceful shutdown.
- Startup recovery and reconciliation before accepting new proposals.
- Backup and restore documentation.
- Metrics for market-data delay, signal processing, approval time,
  execution simulation time, and error rates.
- p50, p95, and p99 latency reporting where measurable.

Do not expose sensitive information in health endpoints or logs.

## 11. Documentation expectations

Keep these documents current as the project develops:

- `README.md`: setup, prerequisites, run and test commands.
- `AGENTS.md`: these repository-wide agent instructions.
- Architecture specification: modules, boundaries, and data flow.
- API documentation: endpoint contracts and authentication.
- Configuration guide: every setting and safe default.
- Security guide: secrets, permissions, threat model, and incident
  steps.
- Testing guide: commands and test-environment requirements.
- Changelog: meaningful changes and migration notes.

Document decisions and known limitations. Do not describe planned
functionality as implemented.

## 12. Completion reports

At the end of each milestone, report:

1.  What was implemented.
2.  Files created and modified.
3.  Dependencies added and why.
4.  Commands executed.
5.  Tests run and actual results.
6.  Security and risk implications.
7.  Known limitations and incomplete integrations.
8.  How to run or verify the milestone.
9.  Recommended next milestone.

Do not proceed to a new milestone when required tests fail or when a
safety invariant is not met. Explain the blocker and propose a fix.

---

## Final instruction

Build Crypto Intelligence HQ for correctness, security, observability,
and maintainability.

Preserve existing work. Make the smallest safe change that completes the
approved task. Keep paper trading and simulated Solana execution as the
only permitted execution modes.

**No live trading. No withdrawal capability. No AI bypass of risk
controls. No trade entry without explicit human approval.**
