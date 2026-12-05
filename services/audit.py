"""Audit log service used by every moderation action."""

from __future__ import annotations

import logging

from database.repositories import AuditRepository

logger = logging.getLogger("universal_bot.audit")


class AuditService:
    """Writes audit entries; failures are logged, never raised."""

    def __init__(self, repo: AuditRepository) -> None:
        self._repo = repo

    async def log(
        self,
        guild_id: int,
        actor_id: int,
        action: str,
        target_id: int | None = None,
        detail: str = "",
    ) -> None:
        """Append one audit entry for a guild."""
        try:
            await self._repo.add_entry(
                guild_id, actor_id, action, target_id, detail
            )
        except Exception:  # audit must never break the command itself
            logger.exception(
                "failed to write audit entry guild=%s action=%s",
                guild_id,
                action,
            )
