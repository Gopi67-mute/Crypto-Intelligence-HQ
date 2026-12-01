"""HTTP API surface.

Routes are versioned under `/api/v1`. Route modules stay thin: they validate
input, call into a domain package, and shape the response. Business logic does
not live here (AGENTS.md sec. 4).
"""

from __future__ import annotations
