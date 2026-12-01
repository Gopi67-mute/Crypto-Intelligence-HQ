# Crypto Intelligence HQ — Foundation v1.0 Master Implementation Specification

> **Project:** Crypto Intelligence HQ
> **Project Number:** 03
> **Version:** 1.0
> **Date:** 29 November 2026
> **Status:** Architecture Locked — Ready for Implementation
>
> **This document is the single source of truth for the initial engineering
> implementation.** It was supplied by the project owner on 30 November 2026 and
> is recorded here verbatim. Do not edit it to reflect implementation drift —
> instead record divergences in [DECISIONS.md](DECISIONS.md) and seek approval.

---

## 1. Project mission

Build a production-oriented, modular cryptocurrency intelligence and trading
platform that combines:

- Complete cryptocurrency market monitoring.
- Solana meme coin discovery and research.
- Pump.fun and Fomo-compatible discovery integrations.
- Smart-money and wallet activity analysis.
- RugCheck and Solscan security intelligence.
- Binance Spot market analysis and trading infrastructure.
- Binance USD-M Futures market analysis and trading infrastructure.
- AI-assisted research using Claude and OpenAI.
- Deterministic risk management.
- Human-in-the-loop trade authorization.
- Automated position monitoring and protective exits.
- Portfolio management and performance analytics.

The platform must be extensible, secure, auditable and independently testable.

The objective is not to build a simple trading bot. It is to build a complete
cryptocurrency intelligence and trading application.

## 2. Locked architecture decisions

| Decision | Locked value |
| --- | --- |
| Application | Local web application |
| Operating environment | Windows |
| Frontend | Next.js + TypeScript |
| Backend | Python + FastAPI |
| Architecture | Modular monolith |
| Database | PostgreSQL |
| Cache and queue | Redis |
| Notifications | Telegram Bot API |
| Approval interface | Dashboard + Telegram |
| Exchange | Binance Spot + USD-M Futures |
| Blockchain | Solana |
| AI providers | Claude + OpenAI |
| Initial trading mode | Paper trading |
| Solana execution | Simulated |
| Live execution | Disabled |

Architecture must support all planned modules from the beginning.

Do not implement everything as one large Python file.

Do not introduce microservices unnecessarily.

## 3. Application architecture

The application consists of five major layers.

### Layer A — Frontend

Next.js, TypeScript and Tailwind CSS.

Responsibilities: dashboard and navigation; market overview; token discovery;
meme coin intelligence; smart-money tracking; security analysis; Spot and
Futures monitoring; AI research interface; trade approval interface; portfolio
and performance analytics; risk configuration; system monitoring.

Frontend communicates with the backend through authenticated REST APIs and
WebSocket connections.

### Layer B — Backend API

Python + FastAPI.

Responsibilities: authentication and authorization; API routing; business logic
coordination; input validation; database access; WebSocket event delivery;
integration management; system health monitoring.

### Layer C — Intelligence Engine

Independent modules:

1. Market Scanner
2. Meme Coin Scanner
3. Smart Money Intelligence
4. Token Security Analyzer
5. Technical Analysis Engine
6. AI Research Engine
7. Signal Generation Engine
8. Risk Management Engine
9. Portfolio Engine
10. Trade Orchestrator

All modules must communicate through defined interfaces and typed data models.

### Layer D — Exchange and blockchain adapters

**Binance:** Spot market data; Spot paper trading; Futures market data; Futures
demo trading integration; account and position reconciliation interfaces.

**Solana:** RPC integration; token metadata; wallet activity; transaction
monitoring; RugCheck integration; Solscan integration; Jupiter integration
interface; simulated swap execution.

**Fomo:** discovery adapter interface; integration only through documented and
authorized data sources; no private endpoint scraping; no assumption that
Fomo.family provides an official trading API.

### Layer E — Persistence and infrastructure

- PostgreSQL for persistent application data.
- Redis for caching, background jobs and event coordination.
- Structured application logs.
- Configuration management.
- Database migrations.
- Backup and recovery procedures.

## 4. Frontend navigation

1. Overview
2. Global Market Intelligence
3. Market Scanner
4. Meme Coin HQ
5. Pump.fun Discovery
6. Fomo Discovery
7. Smart Money Tracker
8. Solana Security Center
9. Binance Spot
10. Binance Futures
11. AI Research Center
12. Trade Signals
13. Trade Approvals
14. Active Positions
15. Order Management
16. Portfolio
17. Performance Analytics
18. Risk Management
19. Notifications
20. System Health
21. Settings

All pages must use a consistent design system.

Design direction: professional dark trading terminal; responsive desktop and
mobile layouts; clear information hierarchy; high information density without
clutter; consistent typography; accessible controls; real-time status
indicators; loading, error and empty states; **no fabricated market
information**.

## 5. Backend module specification

Create separate Python packages for:

**`core/`** — application initialization; environment configuration; dependency
injection; logging; exception handling; authentication; authorization; shared
utilities.

**`market_intelligence/`** — market data collection; market-wide statistics;
price and volume monitoring; technical indicators; market regime
classification; volatility calculations; watchlists.

**`meme_intelligence/`** — Pump.fun discovery; token discovery; Fomo-compatible
discovery; trending token analysis; token lifecycle monitoring; social momentum
analysis.

**`smart_money/`** — wallet monitoring; wallet classification; transaction
history; buy/sell activity; wallet performance statistics; wallet concentration
analysis.

**`security/`** — RugCheck adapter; Solscan adapter; mint authority checks;
freeze authority checks; holder concentration; liquidity analysis; contract and
metadata analysis; risk scoring.

**`ai_engine/`** — Claude provider; OpenAI provider; provider abstraction;
prompt management; structured response validation; research summaries; market
analysis; token analysis; signal explanations.

> AI output must never override deterministic risk controls.

**`trading/`** — Spot engine; Futures engine; Solana execution interface; paper
execution engine; order manager; position manager; trade lifecycle management;
exchange reconciliation.

**`risk/`** — position sizing; risk per trade; maximum leverage; maximum
exposure; daily drawdown; maximum slippage; volatility-based adjustments;
circuit breakers; emergency controls.

**`approvals/`** — trade proposal generation; approval requests; approval
authentication; rejection; expiration; duplicate-action prevention; approval
audit trail.

**`notifications/`** — Telegram bot; dashboard notifications; critical alerts;
system health alerts.

## 6. Human-in-the-loop approval

Every trade entry must require explicit human authorization.

Approval must work from the web dashboard and the Telegram bot.

Every trade proposal must contain: unique proposal ID; asset and trading venue;
Spot or Futures designation; direction; proposed entry price; proposed position
size; proposed leverage (if applicable); estimated fees; stop-loss; take-profit;
maximum estimated loss; risk/reward ratio; signal timestamp; expiration
timestamp; security analysis; risk assessment; reason for the proposed trade.

### Approval workflow

```
DISCOVERED
  → ANALYZING
  → RISK_VALIDATION
  → PENDING_APPROVAL
  → APPROVED or REJECTED
  → FINAL_VALIDATION
  → PAPER_EXECUTION
  → POSITION_MONITORING
  → CLOSED
```

Additional states: `EXPIRED`, `CANCELLED`, `BLOCKED`, `FAILED`,
`RECONCILIATION_REQUIRED`.

### Approval security requirements

- Authenticate the user.
- Verify Telegram user ID and chat ID.
- Use single-use approval tokens.
- Bind approval to an immutable proposal version.
- Reject expired proposals.
- Reject duplicate approvals.
- Never allow approval of a modified proposal.
- Record every decision.
- Require fresh approval if material trade parameters change.

## 7. Risk management

Risk management must be deterministic and independent of AI.

Configurable limits for: maximum risk per trade; maximum asset allocation;
maximum total exposure; maximum leverage; maximum daily loss; maximum weekly
drawdown; maximum slippage; maximum concurrent positions; maximum open orders;
maximum approval age.

Implement:

1. Position sizing based on stop distance.
2. Volatility-adjusted exposure.
3. Leverage restrictions.
4. Portfolio-level exposure checks.
5. Daily loss circuit breaker.
6. Data freshness validation.
7. Emergency trading pause.
8. Position reconciliation.
9. Fail-closed behavior.

A risk check failure must block new entries.

Emergency exit conditions must not depend on Telegram availability.

Protective exits must be monitored independently of the frontend.

Do not assume an exchange-side stop order has been placed until its successful
acceptance and status have been verified.

## 8. Database design

Use PostgreSQL with SQLAlchemy and Alembic migrations.

Entities: `users`, `user_sessions`, `application_settings`, `api_integrations`,
`assets`, `tokens`, `exchanges`, `market_snapshots`, `candles`, `wallets`,
`wallet_transactions`, `token_security_reports`, `signals`,
`signal_evaluations`, `trade_proposals`, `trade_approvals`, `orders`,
`order_fills`, `positions`, `risk_events`, `portfolio_snapshots`,
`performance_metrics`, `notifications`, `system_events`, `audit_logs`.

Requirements: UUID primary keys where appropriate; UTC timestamps; database
constraints; indexed frequently queried fields; explicit relationships;
transaction-safe updates; migration-based schema changes; no storing private
keys or exchange secrets in ordinary database columns.

Every trade proposal, approval and execution event must be traceable.

## 9. API design

Versioned API routes, prefix `/api/v1`.

Initial endpoint groups: `/health`, `/system`, `/auth`, `/dashboard`,
`/market`, `/assets`, `/tokens`, `/meme`, `/wallets`, `/security`,
`/binance/spot`, `/binance/futures`, `/ai`, `/signals`, `/proposals`,
`/approvals`, `/orders`, `/positions`, `/portfolio`, `/risk`, `/analytics`,
`/notifications`, `/settings`.

WebSocket endpoints for: market updates; signal updates; approval status;
position updates; system events.

Implement: Pydantic validation; consistent response structures; pagination;
rate limiting; authentication; authorization; error handling; API
documentation.

Never expose private integration credentials through API responses.

## 10. Telegram bot

Must support: start and authentication; system status; market alerts; token
alerts; security reports; trade proposals; approve; reject; cancel pending
proposal; active paper positions; portfolio summary; risk status; emergency
pause; resume after authorized review.

Use secure callback validation.

The bot must not directly execute orders. It must communicate with the backend
approval service.

## 11. Configuration

Create `config/config.yaml`, `config/risk_limits.yaml`, `.env.example`,
`.gitignore`.

Configuration must separate: application settings; market-data settings;
Binance settings; Solana settings; AI provider settings; Telegram settings; risk
limits; paper-trading settings.

Use environment variables for secrets.

Never commit: `.env`, API keys, API secrets, Telegram bot tokens, Solana private
keys, database passwords.

Provide a configuration validation mechanism.

Default to paper mode.

Live execution must not be enabled by changing one ordinary configuration
value.

## 12. Testing strategy

Pytest for backend; component and integration tests for frontend.

**Unit:** position sizing; risk calculations; signal validation; proposal
expiration; approval authentication; state transitions; token risk scoring.

**Integration:** database; Redis; Binance adapters; Solana adapters; RugCheck;
Solscan; Telegram.

**Simulation:** Spot paper trading; Futures paper trading; Solana simulated
swaps; slippage; partial fills; failed orders; network disconnections;
liquidity shocks.

**Security:** authentication bypass attempts; unauthorized approvals; duplicate
requests; secret leakage; invalid API inputs; privilege escalation; replay
attacks.

All external integrations must support mocked tests.

Tests must not require real money or live trading permissions.

## 13. Monitoring and reliability

Implement: structured logs; health endpoints; integration status; database
health; Redis health; market-data freshness; background task monitoring; error
tracking; WebSocket connection monitoring; execution latency metrics; approval
latency metrics; backup procedures.

Measure: p50, p95 and p99 latency; signal-to-approval time;
approval-to-execution time; data-feed delay.

Implement graceful shutdown and startup recovery.

On restart, reconcile persistent application state before allowing new trade
proposals.

Never assume an order failed merely because the local process timed out.

## 14. Foundation v1.0 implementation scope

Build the complete application foundation, including all module interfaces.

Deliver:

1. Repository structure.
2. Frontend application.
3. FastAPI backend.
4. PostgreSQL integration.
5. Redis integration.
6. Database models.
7. Alembic migrations.
8. Configuration validation.
9. Authentication foundation.
10. Dashboard navigation.
11. API contracts.
12. WebSocket infrastructure.
13. Telegram integration foundation.
14. Approval workflow foundation.
15. Risk engine foundation.
16. Paper execution engine.
17. Binance adapter interfaces.
18. Solana adapter interfaces.
19. Fomo discovery adapter interface.
20. Claude and OpenAI provider interfaces.
21. Logging and monitoring.
22. Automated testing.
23. Docker Compose for local infrastructure.
24. README and developer documentation.

All external integrations should have clear interfaces and mock
implementations.

Where credentials or third-party access are unavailable, create tested adapters
with explicit unavailable status. Do not fabricate successful integration
results.

## 15. Implementation rules

1. Inspect the existing project directory before making changes.
2. Never delete or overwrite existing work without explicit authorization.
3. Never create duplicate project folders unnecessarily.
4. Maintain one canonical repository.
5. Build one milestone at a time.
6. Run tests after each milestone.
7. Fix errors before moving forward.
8. Document architectural decisions.
9. Maintain a clear changelog.
10. Never hardcode secrets.
11. Never introduce live execution.
12. Never bypass human approval.
13. Never allow AI to override the risk engine.
14. Never claim an integration works without testing it.
15. Never fabricate market data or execution results.

If an existing file conflicts with this specification, report the conflict
before modifying it.

## 16. Foundation acceptance criteria

Foundation v1.0 is complete only when:

- Frontend starts successfully.
- Backend starts successfully.
- Database connects successfully.
- Redis connects successfully.
- Migrations execute successfully.
- Dashboard loads.
- API health checks pass.
- WebSocket connection works.
- Configuration validation passes.
- Authentication works.
- Telegram integration can be tested safely.
- Approval lifecycle tests pass.
- Risk engine blocks invalid proposals.
- Paper execution works.
- Mock integrations pass.
- Logging works.
- Automated test suite passes.
- No live order execution is possible.
- Documentation explains installation and operation.

Provide a final implementation report with: files created; files modified;
architecture decisions; installed dependencies; commands to run; test results;
known limitations; remaining tasks.

## 17. Development philosophy

Build for correctness before speed.

Build for security before convenience.

Build for reliability before automation.

Build for measurable performance rather than assumptions.

The application must remain understandable, maintainable and testable as it
grows.

---

**FOUNDATION V1.0 IS THE SINGLE SOURCE OF TRUTH FOR THE INITIAL ENGINEERING
IMPLEMENTATION.**
