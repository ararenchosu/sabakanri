"""SQLite connection handling and versioned migrations.

All application tables include ``guild_id`` and every query in the
repository layer is scoped by it, so data from different guilds can
never mix.  The repository layer is the only code allowed to run SQL;
cogs and services go through it, which keeps a future PostgreSQL port
contained to this package.
"""

from __future__ import annotations

import logging
from pathlib import Path

import aiosqlite

logger = logging.getLogger("universal_bot.database")

SCHEMA_VERSION = 2

# Migration number -> SQL statements, applied in order, each inside one
# transaction together with the schema_version update.
MIGRATIONS: dict[int, tuple[str, ...]] = {
    1: (
        """
        CREATE TABLE IF NOT EXISTS guild_settings (
            guild_id INTEGER NOT NULL,
            key      TEXT    NOT NULL,
            value    TEXT    NOT NULL,
            PRIMARY KEY (guild_id, key)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS guild_features (
            guild_id INTEGER NOT NULL,
            feature  TEXT    NOT NULL,
            enabled  INTEGER NOT NULL,
            PRIMARY KEY (guild_id, feature)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS warnings (
            guild_id     INTEGER NOT NULL,
            case_id      INTEGER NOT NULL,
            user_id      INTEGER NOT NULL,
            moderator_id INTEGER NOT NULL,
            reason       TEXT    NOT NULL,
            created_at   TEXT    NOT NULL,
            PRIMARY KEY (guild_id, case_id)
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_warnings_guild_user "
        "ON warnings (guild_id, user_id)",
        """
        CREATE TABLE IF NOT EXISTS audit_log (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id   INTEGER NOT NULL,
            actor_id   INTEGER NOT NULL,
            action     TEXT    NOT NULL,
            target_id  INTEGER,
            detail     TEXT    NOT NULL DEFAULT '',
            created_at TEXT    NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_audit_guild "
        "ON audit_log (guild_id, id)",
        """
        CREATE TABLE IF NOT EXISTS guild_presence (
            guild_id INTEGER PRIMARY KEY,
            left_at  TEXT
        )
        """,
    ),
    2: (
        # Embed schedules: multi-time daily recurring reposts of a
        # stored embed (see cogs.embed_post).  embed_json is the full
        # discord.Embed.to_dict() payload, times_json a JSON list of
        # "HH:MM" strings (JST).  last_run_key is "YYYY-MM-DD:HH:MM"
        # of the most recent repost, so a restart never double-posts.
        """
        CREATE TABLE IF NOT EXISTS embed_schedules (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id     INTEGER NOT NULL,
            channel_id   INTEGER NOT NULL,
            message_id   INTEGER,
            embed_json   TEXT    NOT NULL,
            times_json   TEXT    NOT NULL,
            enabled      INTEGER NOT NULL DEFAULT 1,
            created_by   INTEGER NOT NULL,
            created_at   TEXT    NOT NULL,
            last_run_key TEXT
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_embed_schedules_guild "
        "ON embed_schedules (guild_id, id)",
    ),
}


class Database:
    """Async SQLite database with versioned migrations."""

    def __init__(self, path: str | Path) -> None:
        self._path = str(path)
        self._conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        """Open the connection and apply pending migrations."""
        self._conn = await aiosqlite.connect(self._path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL")
        await self._conn.execute("PRAGMA foreign_keys=ON")
        await self.migrate()
        logger.info("database connected: %s", self._path)

    async def close(self) -> None:
        """Close the connection if open."""
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    @property
    def conn(self) -> aiosqlite.Connection:
        """The live connection (raises if not connected)."""
        if self._conn is None:
            raise RuntimeError("database is not connected")
        return self._conn

    async def migrate(self) -> None:
        """Apply migrations newer than the stored schema version."""
        conn = self.conn
        await conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_version "
            "(version INTEGER NOT NULL)"
        )
        async with conn.execute("SELECT version FROM schema_version") as cur:
            row = await cur.fetchone()
        current = int(row["version"]) if row else 0
        for version in sorted(MIGRATIONS):
            if version <= current:
                continue
            for statement in MIGRATIONS[version]:
                await conn.execute(statement)
            if current == 0 and version == min(MIGRATIONS):
                await conn.execute(
                    "INSERT INTO schema_version (version) VALUES (?)",
                    (version,),
                )
            else:
                await conn.execute(
                    "UPDATE schema_version SET version = ?", (version,)
                )
            await conn.commit()
            current = version
            logger.info("applied migration to schema version %s", version)

    async def schema_version(self) -> int:
        """Return the current schema version (0 when uninitialised)."""
        async with self.conn.execute(
            "SELECT version FROM schema_version"
        ) as cur:
            row = await cur.fetchone()
        return int(row["version"]) if row else 0
