"""Backend test suite.

Categories (specification sec. 12, AGENTS.md sec. 9) are expressed as pytest
markers declared in pyproject.toml: unit, integration, security, simulation.

No test in this suite places a real order, broadcasts a real Solana
transaction, requires real money, or needs live trading permissions.
"""

from __future__ import annotations
