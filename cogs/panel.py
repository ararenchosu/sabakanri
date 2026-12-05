"""Persistent information panel.

The panel view is persistent: ``timeout=None`` plus a fixed
``custom_id``, registered once with ``bot.add_view()`` in
``UniversalBot.setup_hook`` so it keeps working after restarts.
"""

from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from config.defaults import CATEGORIES
from cogs.general import CATEGORY_DESCRIPTIONS, category_embed
from services.permissions import is_admin
from utils.embeds import make_embed


class InfoPanelView(discord.ui.View):
    """Persistent category select panel (no buttons)."""

    def __init__(self) -> None:
        super().__init__(timeout=None)
        select = discord.ui.Select(
            placeholder="知りたいカテゴリを選んでください",
            custom_id="universal:info_panel:category",
            options=[
                discord.SelectOption(label=name, value=key)
                for key, name in CATEGORIES.items()
            ],
        )
        select.callback = self._on_select  # type: ignore[method-assign]
        self.add_item(select)

    async def _on_select(self, interaction: discord.Interaction) -> None:
        values = interaction.data.get("values", [])  # type: ignore[attr-defined]
        if not values:
            return
        key = str(values[0])
        try:
            if not interaction.response.is_done():
                await interaction.response.defer(ephemeral=True)
            await interaction.followup.send(
                embed=category_embed(key), ephemeral=True
            )
        except discord.NotFound:
            return


class Panel(commands.Cog):
    """Installs the persistent information panel."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(
        name="案内パネル設置",
        description="カテゴリ案内の常設パネルをこのチャンネルに設置します（管理者のみ）",
    )
    @app_commands.guild_only()
    async def install_panel(self, interaction: discord.Interaction) -> None:
        """Post the persistent panel to the current channel."""
        if not isinstance(interaction.user, discord.Member) or not is_admin(
            interaction.user
        ):
            await interaction.response.send_message(
                "このコマンドは管理者のみ使用できます。", ephemeral=True
            )
            return
        if interaction.channel is None:
            await interaction.response.send_message(
                "チャンネルで実行してください。", ephemeral=True
            )
            return
        embed = make_embed(
            "案内パネル",
            "下のメニューからカテゴリを選ぶと、そのカテゴリの機能説明が表示されます。",
        )
        await interaction.channel.send(embed=embed, view=InfoPanelView())  # type: ignore[union-attr]
        await interaction.response.send_message(
            "案内パネルを設置しました。", ephemeral=True
        )


async def setup(bot: commands.Bot) -> None:
    """Load this cog."""
    await bot.add_cog(Panel(bot))
