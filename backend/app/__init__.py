"""Crypto Intelligence HQ -- backend application package.

A modular monolith. Domain packages are added one milestone at a time so that
no package exists without working, tested code inside it.

Present (Milestone 1):
    core    application configuration, logging, errors, app factory
    api     versioned HTTP surface

Planned (see docs/MILESTONES.md):
    market_intelligence, meme_intelligence, smart_money, security, ai_engine,
    risk, approvals, trading, portfolio, notifications, monitoring

SAFETY: this application is paper-trading only. No live order execution or
real Solana swap code path exists. See docs/DECISIONS.md ADR-003.
"""

from __future__ import annotations

__all__ = ["__version__"]

__version__ = "0.1.0"
