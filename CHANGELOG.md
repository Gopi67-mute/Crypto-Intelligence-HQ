# Changelog

All meaningful changes to Crypto Intelligence HQ, newest first.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
loosely; versions track Foundation milestones rather than releases.

Dates are UTC.

---

## [Unreleased] — Foundation v1.0 in progress

Milestones M1–M10 are not started. See
[`docs/MILESTONES.md`](docs/MILESTONES.md).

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
