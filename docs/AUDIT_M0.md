# Milestone 0 — Compliance and Safety Audit

**Date:** 2026-12-01 (UTC)
**Scope:** Milestone 0 only — repository foundation and environment baseline.
**Auditing against:** [`SPEC_FOUNDATION_V1.md`](SPEC_FOUNDATION_V1.md) and
[`AGENTS.md`](../AGENTS.md).
**Method:** every finding below was produced by a command that actually ran.
No result is inferred, and no integration is reported as working on the
strength of its code merely existing.

---

## 1. Verdict

Milestone 0 **passes**, with two defects found and fixed during the audit, one
flagged item accepted as correct by design, and three owner prerequisites
outstanding before Milestone 2 can complete.

Nothing in the repository can place an order, sign a transaction, or move
funds. No secret is committed.

---

## 2. Defects found by this audit

### D-01 — `setup_backend.ps1` rejected a correctly installed Python 3.12 — **FIXED**

**Severity:** high (blocked the only supported install path on a clean machine)

Running the setup script end-to-end — rather than assuming it worked because
its individual steps had been run by hand — failed with
*"Python 3.12 is required (ADR-001) but was not found"* while Python 3.12.10
was demonstrably installed and listed in the very error message.

**Cause.** `py -0p` returns an **array** of lines. Applied to an array,
PowerShell's `-match` / `-notmatch` operators *filter* — returning the matching
or non-matching elements — instead of returning a boolean. The non-3.12 lines
formed a non-empty array, which is truthy, so the guard always threw.

**Fix.** Collapse the output with `| Out-String` before the comparison, and
match the exact launcher tag `-V:3.12`. A comment at the site records the trap
so it is not reintroduced.

**Verified:** script re-run end-to-end, exit code 0, environment verification
13/13.

**Why it matters beyond this script:** the same array-filtering trap silently
inverts boolean guards. In a risk or approval check, a guard that is always
truthy is a guard that never blocks. This pattern is now documented.

### D-02 — `.gitignore` typo left `lib/` and `lib64/` untracked-by-accident — **FIXED**

**Severity:** low

The Python ignore block contained `lib60/`, a corruption of the standard
`lib/` + `lib64/` entries, so neither real path was ignored. Corrected to both.

No impact on secret handling; the entry concerns build output only.

---

## 3. Flagged and accepted

### A-01 — A Telegram-token-shaped string exists in `.env.example` — **accepted, correct by design**

A secret-shape scan of all 30 files git would commit produced exactly one hit:

```
.env.example:132  TELEGRAM_BOT_TOKEN=0000000000:FAKE-PLACEHOLDER-BOT-TOKEN-DO-NOT-USE
```

It matches the `\d{8,10}:[A-Za-z0-9_-]{35}` Telegram token shape **deliberately**,
so the required format is self-documenting. The value is all-zero digits plus
`FAKE-PLACEHOLDER-BOT-TOKEN-DO-NOT-USE` and cannot authenticate to anything.
This is exactly what specification §11 and AGENTS.md §6 require: a clearly fake
placeholder. **No action.**

---

## 4. Safety invariants (AGENTS.md §2)

Each verified by scanning all 6 code/config files in the repository, excluding
`.venv`, `node_modules`, `.git` and `.next`.

| # | Invariant | Status | Evidence |
| --- | --- | --- | --- |
| 1 | Never enable live trading | **PASS** | No match for `new_order`, `newOrder`, `create_order`, `place_order`, `POST /api/v3/order` anywhere. No execution code exists at all. |
| 2 | Never request or expose secrets | **PASS** | No credential was requested in chat. `.env` was never created, read or printed. |
| 3 | Secrets only in ignored `.env`; commit only `.env.example` | **PASS** | §5 below. |
| 4 | No withdrawal permissions | **PASS** | No match for `withdraw`. `.env.example` instructs read-only keys and documents the Binance testnet. |
| 5 | Human approval mandatory for every entry | **PASS (vacuous)** | No proposal or execution path exists yet. Enforced in M5/M6. |
| 6 | Approval bound to immutable short-lived proposal | n/a | M5. Design recorded in `MILESTONES.md`. |
| 7 | Re-validate after approval, before execution | n/a | M5/M6. |
| 8 | Deterministic risk has final authority; AI untrusted | **PASS (design)** | ADR recorded; `risk/` is specified as pure, network-free and AI-free. No AI code exists. |
| 9 | Protective exits independent of dashboard/Telegram/LLM | n/a | M6. Stated as an explicit M6 exit criterion. |
| 10 | Fail closed | **PASS (design)** | ADR-002 makes an unavailable Redis **block** new proposals rather than degrade silently. |
| 11 | Never claim unverified success | **PASS** | D-01 was found precisely because the setup script was executed instead of assumed. ADR-005's first revision was corrected rather than left standing. `verify_env.py` reports absent infrastructure as `UNAVAILABLE`, never as a pass. |
| 12 | No private-endpoint scraping; documented APIs only | **PASS** | `FOMO_DISCOVERY_ENABLED=false` by default; `.env.example` and ADR notes state Fomo is not assumed to offer an official trading API. |

Invariants marked n/a belong to milestones not yet started; each is carried as a
named exit criterion in [`MILESTONES.md`](MILESTONES.md) rather than left
implicit.

---

## 5. Secret-handling audit

| Check | Result |
| --- | --- |
| Paths git would commit | 30 files, enumerated via `git add --all --dry-run` |
| `.env` ignored | **PASS** — `.gitignore:12 (*.env)` |
| `.env.local`, `.env.production` ignored | **PASS** — `.gitignore:10 (.env.*)` |
| `.env.example` **not** ignored | **PASS** — present in the stage list |
| `secrets/`, `*.key`, `id_rsa*`, `*wallet*.json`, `solana-keypair*` ignored | **PASS** |
| `.venv/` ignored | **PASS** — no `.venv` path in the stage list |
| `.claude/settings.local.json` ignored | **PASS** — `.gitignore:138` |
| `frontend/node_modules`, `frontend/.next` ignored | **PASS** — via `frontend/.gitignore` |
| Secret-shaped strings in committable content | 1 hit, adjudicated as A-01 (fake placeholder) |
| `.env` exists on disk | No — never created; its contents were never read |

Patterns scanned: Binance-style 64-char keys, Telegram bot tokens,
`sk-ant-*`, `sk-*`, `AKIA*`, PEM private-key blocks, and base58 Solana secret
keys.

---

## 6. Repository-hygiene audit (AGENTS.md §3)

| Check | Result |
| --- | --- |
| One canonical repository, no `project (1)`-style duplicates | **PASS** — exactly one directory matches `Crypto Intelligence*` |
| Existing work preserved | **PASS** — `AGENTS.md` unmodified (14,568 bytes, mtime 2026-11-30 21:52:14, predating M0) |
| Pre-existing `frontend/` scaffold preserved | **PASS** — adopted unchanged per ADR-006; not regenerated, not overwritten |
| Nothing deleted, renamed or mass-reformatted | **PASS** — M0 only added files; the sole modifications were to files created in M0 |
| Repository/spec conflicts reported, not silently resolved | **PASS** — the frontend scaffold was assessed against §2/§3 and reported in ADR-006 |

---

## 7. Specification compliance — Milestone 0 scope

Deliverables from §14. Only items in M0 scope are judged; the rest are
scheduled, not claimed.

| Deliverable | M0 status |
| --- | --- |
| 1. Repository structure | **Done** — canonical repo, git on `main`, documented layout |
| 24. README and developer documentation | **Partial (as planned)** — README, CHANGELOG, spec of record, ADRs, milestone plan. Architecture/API/config/security/testing/backup guides land with the milestones that implement them |
| 2–23 | Not started — scheduled across M1–M10 |

Specification §15 implementation rules:

| Rule | Status |
| --- | --- |
| 1. Inspect before changing | **PASS** — directory, git state, runtimes, services and `pg_hba.conf` inspected before the first write |
| 2. Never delete/overwrite without authorization | **PASS** |
| 3. No duplicate folders | **PASS** |
| 4. One canonical repository | **PASS** |
| 5. One milestone at a time | **PASS** — M0 only; work stops here for review |
| 6. Run tests after each milestone | **PASS** — `verify_env.py`, 13/13, exit 0, four consecutive runs |
| 7. Fix errors before moving on | **PASS** — SQLAlchemy block (ADR-005) and D-01 both fixed and re-verified |
| 8. Document architectural decisions | **PASS** — ADR-000…ADR-006 |
| 9. Maintain a clear changelog | **PASS** |
| 10. Never hardcode secrets | **PASS** — §5 |
| 11. Never introduce live execution | **PASS** — §4 |
| 12. Never bypass human approval | **PASS (vacuous)** — no execution path exists |
| 13. Never let AI override the risk engine | **PASS (design)** |
| 14. Never claim an untested integration works | **PASS** — no integration is claimed working; all are `UNAVAILABLE` or unbuilt |
| 15. Never fabricate market data or results | **PASS** — no market data is produced or displayed |

---

## 8. Foundation §16 acceptance criteria — current standing

Reported honestly: M0 is 1 of 11 milestones, so most criteria are correctly
*not yet met*.

| Criterion | Status |
| --- | --- |
| Configuration validation passes | Not yet — M1 |
| Backend starts successfully | Not yet — M1 |
| Database connects successfully | **Blocked on owner action** — listener reachable on 5432; role, database and password not yet created |
| Redis connects successfully | **Blocked on owner action** — Redis not installed (ADR-002) |
| Migrations execute successfully | Not yet — M2 |
| Authentication works | Not yet — M3 |
| Risk engine blocks invalid proposals | Not yet — M4 |
| Approval lifecycle tests pass | Not yet — M5 |
| Paper execution works | Not yet — M6 |
| Mock integrations pass | Not yet — M7 |
| WebSocket connection works | Not yet — M8 |
| Frontend starts / dashboard loads | Not yet — M9 (scaffold installed, no pages) |
| API health checks pass | Not yet — M1 |
| Telegram integration testable safely | Not yet — M8 |
| Logging works | **Partially evidenced** — `structlog` emits structured output in verification; application logging is M1 |
| Automated test suite passes | Not yet — `pytest` installed, no suite until M1 |
| **No live order execution is possible** | **MET** — §4 |
| Documentation explains installation and operation | **Installation: met.** Operation: pending, as there is nothing to operate |

---

## 9. Outstanding owner prerequisites

1. **Install Redis** — Docker Desktop (also satisfies the §14 Compose
   deliverable), Memurai, or WSL2 `redis-server`. Required before M2 completes.
2. **Create the application database and role** — SQL in the README. Requires a
   password that is deliberately never requested in chat nor stored in the
   repository.
3. **Create `.env`** from `.env.example` and generate `SECRET_KEY`.

None blocks the start of M1.

---

## 10. Evidence commands

```powershell
.\scripts\setup_backend.ps1                      # exit 0, idempotent
.\.venv\Scripts\python.exe scripts\verify_env.py # 13 passed, 0 failed, 1 unavailable
git add --all --dry-run                          # 30 files, no .env, no .venv
git check-ignore -v -- .env                      # .gitignore:12 (*.env)
```
