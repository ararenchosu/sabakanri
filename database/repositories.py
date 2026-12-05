"""Repository layer: the only place SQL for application data lives.

Every method takes ``guild_id`` and every query filters on it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from database.db import Database
from utils.timeutil import now_iso, parse_iso


@dataclass(frozen=True)
class Warning:
    """One warning case inside one guild."""

    guild_id: int
    case_id: int
    user_id: int
    moderator_id: int
    reason: str
    created_at: str


@dataclass(frozen=True)
class AuditEntry:
    """One audit-log row."""

    id: int
    guild_id: int
    actor_id: int
    action: str
    target_id: int | None
    detail: str
    created_at: str


class SettingsRepository:
    """Per-guild key/value settings and feature toggles."""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def get_setting(
        self, guild_id: int, key: str, default: str = ""
    ) -> str:
        """Return one setting for a guild, or *default* when unset."""
        async with self._db.conn.execute(
            "SELECT value FROM guild_settings "
            "WHERE guild_id = ? AND key = ?",
            (guild_id, key),
        ) as cur:
            row = await cur.fetchone()
        return str(row["value"]) if row else default

    async def set_setting(self, guild_id: int, key: str, value: str) -> None:
        """Create or update one setting for a guild."""
        await self._db.conn.execute(
            "INSERT INTO guild_settings (guild_id, key, value) "
            "VALUES (?, ?, ?) "
            "ON CONFLICT (guild_id, key) DO UPDATE SET value = excluded.value",
            (guild_id, key, value),
        )
        await self._db.conn.commit()

    async def get_feature_enabled(
        self, guild_id: int, feature: str
    ) -> bool | None:
        """Return the stored toggle, or None when never set."""
        async with self._db.conn.execute(
            "SELECT enabled FROM guild_features "
            "WHERE guild_id = ? AND feature = ?",
            (guild_id, feature),
        ) as cur:
            row = await cur.fetchone()
        return bool(row["enabled"]) if row else None

    async def set_feature_enabled(
        self, guild_id: int, feature: str, enabled: bool
    ) -> None:
        """Create or update a feature toggle for a guild."""
        await self._db.conn.execute(
            "INSERT INTO guild_features (guild_id, feature, enabled) "
            "VALUES (?, ?, ?) "
            "ON CONFLICT (guild_id, feature) "
            "DO UPDATE SET enabled = excluded.enabled",
            (guild_id, feature, 1 if enabled else 0),
        )
        await self._db.conn.commit()


class WarningRepository:
    """Warning cases, numbered per guild starting at 1."""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def add_warning(
        self, guild_id: int, user_id: int, moderator_id: int, reason: str
    ) -> Warning:
        """Add a warning and return it with its per-guild case id."""
        conn = self._db.conn
        async with conn.execute(
            "SELECT COALESCE(MAX(case_id), 0) AS max_id FROM warnings "
            "WHERE guild_id = ?",
            (guild_id,),
        ) as cur:
            row = await cur.fetchone()
        case_id = int(row["max_id"]) + 1
        created_at = now_iso()
        await conn.execute(
            "INSERT INTO warnings "
            "(guild_id, case_id, user_id, moderator_id, reason, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (guild_id, case_id, user_id, moderator_id, reason, created_at),
        )
        await conn.commit()
        return Warning(
            guild_id, case_id, user_id, moderator_id, reason, created_at
        )

    async def list_warnings(
        self, guild_id: int, user_id: int
    ) -> list[Warning]:
        """List warnings for one user in one guild, oldest first."""
        async with self._db.conn.execute(
            "SELECT * FROM warnings WHERE guild_id = ? AND user_id = ? "
            "ORDER BY case_id ASC",
            (guild_id, user_id),
        ) as cur:
            rows = await cur.fetchall()
        return [
            Warning(
                r["guild_id"], r["case_id"], r["user_id"],
                r["moderator_id"], r["reason"], r["created_at"],
            )
            for r in rows
        ]

    async def count_warnings(self, guild_id: int, user_id: int) -> int:
        """Count warnings for one user in one guild."""
        async with self._db.conn.execute(
            "SELECT COUNT(*) AS n FROM warnings "
            "WHERE guild_id = ? AND user_id = ?",
            (guild_id, user_id),
        ) as cur:
            row = await cur.fetchone()
        return int(row["n"])

    async def remove_warning(self, guild_id: int, case_id: int) -> bool:
        """Delete one case in one guild. Returns True when it existed."""
        conn = self._db.conn
        cursor = await conn.execute(
            "DELETE FROM warnings WHERE guild_id = ? AND case_id = ?",
            (guild_id, case_id),
        )
        await conn.commit()
        return cursor.rowcount > 0


class AuditRepository:
    """Append-only audit log, scoped per guild."""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def add_entry(
        self,
        guild_id: int,
        actor_id: int,
        action: str,
        target_id: int | None = None,
        detail: str = "",
    ) -> int:
        """Append one entry and return its row id."""
        conn = self._db.conn
        cursor = await conn.execute(
            "INSERT INTO audit_log "
            "(guild_id, actor_id, action, target_id, detail, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (guild_id, actor_id, action, target_id, detail, now_iso()),
        )
        await conn.commit()
        return int(cursor.lastrowid)

    async def list_entries(
        self, guild_id: int, limit: int = 20
    ) -> list[AuditEntry]:
        """List newest audit entries for one guild."""
        async with self._db.conn.execute(
            "SELECT * FROM audit_log WHERE guild_id = ? "
            "ORDER BY id DESC LIMIT ?",
            (guild_id, limit),
        ) as cur:
            rows = await cur.fetchall()
        return [
            AuditEntry(
                r["id"], r["guild_id"], r["actor_id"], r["action"],
                r["target_id"], r["detail"], r["created_at"],
            )
            for r in rows
        ]


@dataclass(frozen=True)
class EmbedSchedule:
    """One recurring embed repost registration inside one guild.

    ``embed_json`` is the stored ``discord.Embed.to_dict()`` payload
    and ``times`` the daily JST repost times (``"HH:MM"``, sorted).
    ``message_id`` is the currently posted copy (replaced on every
    repost); ``last_run_key`` is ``"YYYY-MM-DD:HH:MM"`` of the last
    completed run, which keeps restarts from posting twice.
    """

    id: int
    guild_id: int
    channel_id: int
    message_id: int | None
    embed_json: str
    times: tuple[str, ...]
    enabled: bool
    created_by: int
    created_at: str
    last_run_key: str | None

    def embed_dict(self) -> dict:
        """Return the stored embed payload as a dict."""
        return json.loads(self.embed_json)


def _row_to_schedule(r) -> EmbedSchedule:
    return EmbedSchedule(
        id=int(r["id"]),
        guild_id=int(r["guild_id"]),
        channel_id=int(r["channel_id"]),
        message_id=int(r["message_id"]) if r["message_id"] is not None else None,
        embed_json=str(r["embed_json"]),
        times=tuple(json.loads(r["times_json"])),
        enabled=bool(r["enabled"]),
        created_by=int(r["created_by"]),
        created_at=str(r["created_at"]),
        last_run_key=str(r["last_run_key"]) if r["last_run_key"] else None,
    )


class EmbedScheduleRepository:
    """Recurring embed repost schedules, scoped per guild.

    The only cross-guild method is :meth:`list_all_enabled`, used by
    the background repost loop; every user-facing query filters on
    ``guild_id``.
    """

    def __init__(self, db: Database) -> None:
        self._db = db

    async def create(
        self,
        guild_id: int,
        channel_id: int,
        embed_json: str,
        times: list[str] | tuple[str, ...],
        created_by: int,
    ) -> EmbedSchedule:
        """Register a schedule and return it (not yet posted)."""
        conn = self._db.conn
        cursor = await conn.execute(
            "INSERT INTO embed_schedules "
            "(guild_id, channel_id, message_id, embed_json, times_json, "
            "enabled, created_by, created_at, last_run_key) "
            "VALUES (?, ?, NULL, ?, ?, 1, ?, ?, NULL)",
            (
                guild_id,
                channel_id,
                embed_json,
                json.dumps(list(times)),
                created_by,
                now_iso(),
            ),
        )
        await conn.commit()
        schedule = await self.get(guild_id, int(cursor.lastrowid))
        assert schedule is not None  # just inserted in this guild
        return schedule

    async def get(
        self, guild_id: int, schedule_id: int
    ) -> EmbedSchedule | None:
        """Return one schedule of a guild, or None."""
        async with self._db.conn.execute(
            "SELECT * FROM embed_schedules "
            "WHERE guild_id = ? AND id = ?",
            (guild_id, schedule_id),
        ) as cur:
            row = await cur.fetchone()
        return _row_to_schedule(row) if row else None

    async def list_for_guild(self, guild_id: int) -> list[EmbedSchedule]:
        """List all schedules of one guild, oldest first."""
        async with self._db.conn.execute(
            "SELECT * FROM embed_schedules WHERE guild_id = ? "
            "ORDER BY id ASC",
            (guild_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_schedule(r) for r in rows]

    async def list_all_enabled(self) -> list[EmbedSchedule]:
        """List every enabled schedule (background loop only)."""
        async with self._db.conn.execute(
            "SELECT * FROM embed_schedules WHERE enabled = 1 "
            "ORDER BY id ASC"
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_schedule(r) for r in rows]

    async def update_times(
        self,
        guild_id: int,
        schedule_id: int,
        times: list[str] | tuple[str, ...],
    ) -> bool:
        """Replace the repost times. Returns True when it existed."""
        conn = self._db.conn
        cursor = await conn.execute(
            "UPDATE embed_schedules SET times_json = ? "
            "WHERE guild_id = ? AND id = ?",
            (json.dumps(list(times)), guild_id, schedule_id),
        )
        await conn.commit()
        return cursor.rowcount > 0

    async def update_run(
        self,
        guild_id: int,
        schedule_id: int,
        message_id: int | None,
        last_run_key: str | None = None,
    ) -> bool:
        """Record the latest posted copy (and run key, when given)."""
        conn = self._db.conn
        if last_run_key is None:
            cursor = await conn.execute(
                "UPDATE embed_schedules SET message_id = ? "
                "WHERE guild_id = ? AND id = ?",
                (message_id, guild_id, schedule_id),
            )
        else:
            cursor = await conn.execute(
                "UPDATE embed_schedules SET message_id = ?, "
                "last_run_key = ? WHERE guild_id = ? AND id = ?",
                (message_id, last_run_key, guild_id, schedule_id),
            )
        await conn.commit()
        return cursor.rowcount > 0

    async def delete(self, guild_id: int, schedule_id: int) -> bool:
        """Delete one schedule record. Returns True when it existed.

        Only the record is removed; an already posted message is left
        untouched in its channel.
        """
        conn = self._db.conn
        cursor = await conn.execute(
            "DELETE FROM embed_schedules WHERE guild_id = ? AND id = ?",
            (guild_id, schedule_id),
        )
        await conn.commit()
        return cursor.rowcount > 0


class GuildPresenceRepository:
    """Tracks when the bot left a guild, for the retention policy.

    Data is NOT deleted when the bot leaves a guild.  Rows only become
    eligible for deletion after ``DATA_RETENTION_DAYS``; a re-join
    clears ``left_at`` and keeps all data.
    """

    def __init__(self, db: Database) -> None:
        self._db = db

    async def mark_joined(self, guild_id: int) -> None:
        """Record that the bot is in the guild (clears left_at)."""
        await self._db.conn.execute(
            "INSERT INTO guild_presence (guild_id, left_at) VALUES (?, NULL) "
            "ON CONFLICT (guild_id) DO UPDATE SET left_at = NULL",
            (guild_id,),
        )
        await self._db.conn.commit()

    async def mark_left(self, guild_id: int) -> None:
        """Record the leave time without deleting any guild data."""
        await self._db.conn.execute(
            "INSERT INTO guild_presence (guild_id, left_at) VALUES (?, ?) "
            "ON CONFLICT (guild_id) DO UPDATE SET left_at = excluded.left_at",
            (guild_id, now_iso()),
        )
        await self._db.conn.commit()

    async def left_at(self, guild_id: int) -> datetime | None:
        """Return when the bot left the guild, or None."""
        async with self._db.conn.execute(
            "SELECT left_at FROM guild_presence WHERE guild_id = ?",
            (guild_id,),
        ) as cur:
            row = await cur.fetchone()
        if row is None or row["left_at"] is None:
            return None
        return parse_iso(str(row["left_at"]))

    async def is_retention_expired(
        self, guild_id: int, retention_days: int
    ) -> bool:
        """True when the guild has been left longer than the retention."""
        left = await self.left_at(guild_id)
        if left is None:
            return False
        deadline = left + timedelta(days=retention_days)
        return datetime.now(timezone.utc) >= deadline
