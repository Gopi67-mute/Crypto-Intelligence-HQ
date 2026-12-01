"""ASGI entry point.

Run the development server from the repository root:

    .\\.venv\\Scripts\\python.exe -m uvicorn app.main:app --reload \\
        --app-dir backend

Or validate configuration without starting a server:

    .\\.venv\\Scripts\\python.exe -m app.core.config

If configuration is invalid -- or requests live execution -- importing this
module raises and the server does not start. That is the intended behaviour:
fail closed (specification sec. 7, AGENTS.md sec. 2 rule 10).
"""

from __future__ import annotations

from app.core.app_factory import create_app

__all__ = ["app"]

app = create_app()
