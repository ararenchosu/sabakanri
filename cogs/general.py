"""General commands: /ヘルプ and /ボット情報."""

from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from config.defaults import CATEGORIES, FEATURES
from utils.embeds import make_embed

CATEGORY_DESCRIPTIONS: dict[str, str] = {
    "moderation": "警告・タイムアウト・キック・バン・監査ログなど、サーバー運営のための機能です。",
    "foundation": "埋め込み投稿や案内パネルなど、どのサーバーでも使う土台機能です。",
}


def category_embed(category_key: str) -> discord.Embed:
    """Build the help embed for one category."""
    embed = make_embed(
        f"ヘルプ：{CATEGORIES[category_key]}",
        CATEGORY_DESCRIPTIONS.get(category_key, ""),
    )
    for feature in FEATURES:
        if feature.category == category_key:
            embed.add_field(
                name=feature.name, value=feature.description, inline=False
            )
    return embed


class HelpView(discord.ui.View):
    """Category picker for /ヘルプ (select-menu only)."""

    def __init__(self) -> None:
        super().__init__(timeout=180)
        self.category_key: str = "moderation"
        self._rebuild()

    def _rebuild(self) -> None:
        self.clear_items()
        select = discord.ui.Select(
            placeholder="カテゴリを選んでください",
            custom_id="universal:help:category",
            options=[
                discord.SelectOption(
                    label=name,
                    value=key,
                    default=(key == self.category_key),
                )
                for key, name in CATEGORIES.items()
            ],
        )
        select.callback = self._on_select  # type: ignore[method-assign]
        self.add_item(select)

    async def _on_select(self, interaction: discord.Interaction) -> None:
        values = interaction.data.get("values", [])  # type: ignore[attr-defined]
        if values:
            self.category_key = str(values[0])
        await self._redraw(interaction)

    async def _redraw(self, interaction: discord.Interaction) -> None:
        """Rebuild items and edit the original response (never raises)."""
        try:
            if not interaction.response.is_done():
                await interaction.response.defer()
            self._rebuild()
            await interaction.edit_original_response(
                embed=category_embed(self.category_key), view=self
            )
        except discord.NotFound:
            return


class General(commands.Cog):
    """Help and bot information commands."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="ヘルプ", description="機能カテゴリ別のヘルプを表示します")
    @app_commands.guild_only()
    async def help_command(self, interaction: discord.Interaction) -> None:
        """Show the category help with a select menu."""
        view = HelpView()
        await interaction.response.send_message(
            embed=category_embed(view.category_key), view=view, ephemeral=True
        )

    @app_commands.command(name="ボット情報", description="このBOTの情報を表示します")
    @app_commands.guild_only()
    async def info_command(self, interaction: discord.Interaction) -> None:
        """Show basic bot / guild statistics."""
        bot = self.bot
        embed = make_embed("ボット情報")
        embed.add_field(name="サーバー数", value=str(len(bot.guilds)))
        embed.add_field(
            name="コマンド数", value=str(len(bot.tree.get_commands()))
        )
        if interaction.guild is not None:
            embed.add_field(
                name="このサーバー", value=interaction.guild.name
            )
            enabled = []
            for feature in FEATURES:
                if await bot.settings_service.is_feature_enabled(  # type: ignore[attr-defined]
                    interaction.guild.id, feature.key
                ):
                    enabled.append(feature.name)
            embed.add_field(
                name="有効な機能",
                value="、".join(enabled) if enabled else "なし",
                inline=False,
            )
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    """Load this cog."""
    await bot.add_cog(General(bot))
