"""Shared schemas and utilities for Caliber AI services.

Keep top-level exports lightweight (no storage/network SDK imports here) so
packages like ``caliber-agent`` only pull in pure Pydantic schemas.
"""

__all__: list[str] = []
