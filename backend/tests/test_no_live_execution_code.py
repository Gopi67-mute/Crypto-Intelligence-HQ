"""Static guardrail: no live-execution code may exist in the backend.

`test_safety_fail_closed` proves configuration cannot *request* live trading.
This file proves there is nothing for such a flag to switch on: the backend
contains no order-placement, transaction-signing or withdrawal call.

Scanning source text is a blunt instrument, but it is the right one here. It
fails the moment anyone -- human or agent -- adds a real order call, including
in a module nobody thought to review, and it keeps failing until the call is
removed. It enforces AGENTS.md sec. 2 rules 1 and 4 continuously rather than
at review time.

When a legitimate need arises to name one of these (a comment, a mock, an
adapter interface), add a precise allowance to `_ALLOWED` with a reason. Do
not weaken a pattern.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.core.config import repo_root

pytestmark = pytest.mark.security

BACKEND_APP = repo_root() / "backend" / "app"

# Calls that would place a real order, move funds, or broadcast a transaction.
_FORBIDDEN_PATTERNS: dict[str, str] = {
    "binance order placement (REST path)": r"/api/v3/order|/fapi/v1/order",
    "binance order placement (SDK)": r"\b(new_order|newOrder|create_order|place_order)\b",
    "binance order helpers": r"\border_market_buy\b|\border_market_sell\b|\border_limit_buy\b|\border_limit_sell\b",
    "withdrawal": r"\bwithdraw\b(?!al_)|/sapi/v1/capital/withdraw",
    "solana transaction broadcast": r"\bsend_transaction\b|\bsendTransaction\b|\bsend_raw_transaction\b|\bsendRawTransaction\b",
    "solana transaction signing": r"\bsign_transaction\b|\bsignTransaction\b|\bfrom_private_key\b|\bKeypair\.from_secret_key\b",
    "jupiter swap execution": r"/swap-instructions|\bexecute_swap\b",
}

# Exact, justified allowances. Each entry is (relative path, pattern name).
# A match is permitted ONLY when its file and pattern both appear here.
_ALLOWED: set[tuple[str, str]] = set()


def _python_sources() -> list[Path]:
    return sorted(BACKEND_APP.rglob("*.py"))


def test_backend_sources_exist() -> None:
    """Guard against the scan silently passing because it found no files."""
    sources = _python_sources()
    assert sources, f"no Python sources found under {BACKEND_APP}"
    assert len(sources) >= 10, (
        f"expected the backend package to contain at least 10 modules, "
        f"found {len(sources)}; has the scan root moved?"
    )


@pytest.mark.parametrize(
    ("description", "pattern"),
    sorted(_FORBIDDEN_PATTERNS.items()),
)
def test_no_live_execution_call_in_backend(description: str, pattern: str) -> None:
    """No backend module may contain a live execution or withdrawal call."""
    compiled = re.compile(pattern)
    offences: list[str] = []

    for source in _python_sources():
        relative = source.relative_to(repo_root()).as_posix()
        if (relative, description) in _ALLOWED:
            continue
        text = source.read_text(encoding="utf-8")
        for line_number, line in enumerate(text.splitlines(), start=1):
            if compiled.search(line):
                offences.append(f"{relative}:{line_number}: {line.strip()}")

    assert not offences, (
        f"Forbidden live-execution pattern ({description}) found.\n"
        "This application is paper-trading only and must contain no "
        "order-placement, signing or withdrawal call (AGENTS.md sec. 2).\n"
        + "\n".join(offences)
    )


def test_live_execution_is_reported_as_not_implemented() -> None:
    """The system endpoint's claim is a constant, not a configuration echo.

    If `live_execution_implemented` were read from settings, configuration
    could make the application misreport its own capability.
    """
    source = (BACKEND_APP / "api" / "v1" / "system.py").read_text(encoding="utf-8")
    assert "live_execution_implemented=False" in source, (
        "system.py must hard-code live_execution_implemented=False rather than "
        "deriving it from configuration"
    )
