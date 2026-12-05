"""Test bootstrap: make the project root importable and build a DB."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from database.db import Database  # noqa: E402


def run(coro):
    """Run a coroutine to completion from a sync test."""
    return asyncio.run(coro)


@pytest.fixture()
def db(tmp_path):
    """A connected temporary Database, closed after the test."""
    database = Database(tmp_path / "test.db")

    async def _setup() -> None:
        await database.connect()

    asyncio.run(_setup())
    yield database
    asyncio.run(database.close())
