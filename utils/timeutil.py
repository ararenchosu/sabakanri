"""Time helpers (all timestamps are UTC ISO-8601 text in the DB)."""

from __future__ import annotations

from datetime import datetime, timezone


def now_iso() -> str:
    """Return the current UTC time as an ISO-8601 string."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_iso(value: str) -> datetime:
    """Parse an ISO-8601 string produced by :func:`now_iso`."""
    return datetime.fromisoformat(value)
