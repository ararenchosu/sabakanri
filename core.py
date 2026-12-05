"""Bot class: wiring, lifecycle, guild join/leave handling.

Data retention policy: when the bot leaves a guild its data is NOT
deleted.  ``guild_presence.left_at`` is recorded and the data becomes
eligible for deletion only after ``DATA_RETENTION_DAYS`` (30 days);
re-joining clears ``left_at`` and restores everything as-is.
"""

from __future__ import annotations

import logging
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands

from cogs.panel import InfoPanelView
from database.db import Database
from database.repositories import (
    AuditRepository,
    EmbedScheduleRepository,
    GuildPresenceRepository,
    SettingsRepository,
    WarningRepository,
)
from services.audit import AuditService
from services.settings import SettingsService

logger = logging.getLogger("universal_bot.core")

COG_EXTENSIONS: tuple[str, ...] = (
    "cogs.general",
    "cogs.settings_cog",
    "cogs.panel",
    "cogs.embed_post",
    "cogs.moderation",
)


class UniversalBot(commands.Bot):
    """The universal multi-guild bot."""

    def __init__(self, db_path: str | Path = "data.db") -> None:
        intents = discord.Intents.default()
        intents.members = True  # moderation targets / member lookups
        super().__init__(command_prefix="!", intents=intents)
        self.db = Database(db_path)
        self.settings_repo = SettingsRepository(self.db)
        self.warning_repo = WarningRepository(self.db)
        self.audit_repo = AuditRepository(self.db)
        self.schedule_repo = EmbedScheduleRepository(self.db)
        self.presence_repo = GuildPresenceRepository(self.db)
        self.settings_service = SettingsService(self.settings_repo)
        self.audit_service = AuditService(self.audit_repo)
        self.tree.on_error = self._on_tree_error  # type: ignore[method-assign]

    async def setup_hook(self) -> None:
        """Connect the DB, register persistent views, load cogs, sync."""
        await self.db.connect()
        # Persistent views must be registered on every startup.
        self.add_view(InfoPanelView())
        for extension in COG_EXTENSIONS:
            await self.load_extension(extension)
        await self.tree.sync()
        logger.info("setup complete: %s cogs loaded", len(COG_EXTENSIONS))

    async def close(self) -> None:
        """Close the DB connection after the bot stops."""
        try:
            await super().close()
        finally:
            await self.db.close()

    async def on_ready(self) -> None:
        """Log startup and mark all current guilds as joined."""
        user = self.user
        logger.info(
            "ready as %s (%s) in %s guilds",
            user, getattr(user, "id", "?"), len(self.guilds),
        )
        for guild in self.guilds:
            await self.presence_repo.mark_joined(guild.id)

    async def on_guild_join(self, guild: discord.Guild) -> None:
        """Initialise a new guild (defaults apply automatically)."""
        await self.presence_repo.mark_joined(guild.id)
        logger.info("joined guild %s (%s)", guild.id, guild.name)

    async def on_guild_remove(self, guild: discord.Guild) -> None:
        """Record the leave time; data is kept for the retention window."""
        await self.presence_repo.mark_left(guild.id)
        logger.info(
            "left guild %s (%s); data retained per retention policy",
            guild.id, guild.name,
        )

    async def _on_tree_error(
        self,
        interaction: discord.Interaction,
        error: app_commands.AppCommandError,
    ) -> None:
        """Unified slash-command error handling."""
        if isinstance(error, app_commands.CommandOnCooldown):
            message = "クールダウン中です。少し待ってから再実行してください。"
        elif isinstance(error, app_commands.CheckFailure):
            message = "このコマンドを実行する権限がありません。"
        else:
            logger.exception(
                "command error in %s", interaction.command, exc_info=error
            )
            message = "エラーが発生しました。時間をおいて再実行してください。"
        try:
            if interaction.response.is_done():
                await interaction.followup.send(message, ephemeral=True)
            else:
                await interaction.response.send_message(
                    message, ephemeral=True
                )
        except discord.NotFound:
            return
