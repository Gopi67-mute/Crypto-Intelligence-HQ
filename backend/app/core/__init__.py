"""Core application concerns: configuration, logging, errors, wiring.

This package must not import from any domain package. Domain packages depend
on `core`, never the reverse.
"""

from __future__ import annotations
