"""Input validation helpers (pure functions, unit tested)."""

from __future__ import annotations

import re
from urllib.parse import urlparse

_HEX_COLOR_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")


def parse_color(text: str | None, default: int) -> int:
    """Parse ``#RRGGBB`` / ``RRGGBB`` text into an int colour.

    Returns *default* for empty input.  Raises ``ValueError`` for
    malformed non-empty input so callers can show an error message.
    """
    if text is None or not text.strip():
        return default
    match = _HEX_COLOR_RE.match(text.strip())
    if not match:
        raise ValueError(f"色の形式が不正です: {text!r}（例: #FF0000）")
    return int(match.group(1), 16)


def is_valid_http_url(text: str | None) -> bool:
    """Return True when *text* is an http(s) URL."""
    if not text:
        return False
    parsed = urlparse(text.strip())
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)
