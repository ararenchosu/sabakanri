"""Time helpers (all timestamps are UTC ISO-8601 text in the DB)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

JST = timezone(timedelta(hours=9), name="JST")


def format_jst(value: datetime) -> str:
    """Format an aware datetime as ``YYYY/MM/DD HH:MM`` in JST.

    Naive datetimes are treated as UTC.  Used for user-facing labels
    such as the /埋め込み編集 picker entries.
    """
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(JST).strftime("%Y/%m/%d %H:%M")


def now_iso() -> str:
    """Return the current UTC time as an ISO-8601 string."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_iso(value: str) -> datetime:
    """Parse an ISO-8601 string produced by :func:`now_iso`."""
    return datetime.fromisoformat(value)
