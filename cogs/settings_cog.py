"""The /設定 command: category -> feature -> ON/OFF via select menus.

This is the normal (non-elevator) settings flow: pick a category, pick
a feature, then pick ON or OFF.  Administrators only.
"""

from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from config.defaults import CATEGORIES, FEATURES, FEATURES_BY_KEY
from services.permissions import is_admin
from utils.embeds import make_embed


class SettingsView(discord.ui.View):
    """Three-step select-menu settings view for one guild."""

    def __init__(self, bot: commands.Bot, guild_id: int) -> None:
        super().__init__(timeout=300)
        self.bot = bot
        self.guild_id = guild_id
        self.category_key: str | None = None
        self.feature_key: str | None = None
        self._rebuild()

    # -- state ---------------------------------------------------------
    def _features_in_category(self) -> list[str]:
        if self.category_key is None:
            return []
        return [f.key for f in FEATURES if f.category == self.category_key]

    def _rebuild(self) -> None:
        self.clear_items()
        category_select = discord.ui.Select(
            placeholder="1. カテゴリを選んでください",
            custom_id="universal:settings:category",
            options=[
                discord.SelectOption(
                    label=name,
                    value=key,
                    default=(key == self.category_key),
                )
                for key, name in CATEGORIES.items()
            ],
        )
        category_select.callback = self._on_category  # type: ignore[method-assign]
        self.add_item(category_select)

        feature_keys = self._features_in_category()
        if feature_keys:
            feature_select = discord.ui.Select(
                placeholder="2. 機能を選んでください",
                custom_id="universal:settings:feature",
                options=[
                    discord.SelectOption(
                        label=FEATURES_BY_KEY[key].name,
                        value=key,
                        default=(key == self.feature_key),
                    )
                    for key in feature_keys
                ],
            )
            feature_select.callback = self._on_feature  # type: ignore[method-assign]
            self.add_item(feature_select)

        if self.feature_key is not None:
            toggle_select = discord.ui.Select(
                placeholder="3. ON / OFF を選んでください",
                custom_id="universal:settings:toggle",
                options=[
                    discord.SelectOption(label="ON にする", value="on"),
                    discord.SelectOption(label="OFF にする", value="off"),
                ],
            )
            toggle_select.callback = self._on_toggle  # type: ignore[method-assign]
            self.add_item(toggle_select)

    async def _embed(self) -> discord.Embed:
        lines = ["カテゴリ → 機能 → ON/OFF の順に選んでください。", ""]
        for feature in FEATURES:
            enabled = await self.bot.settings_service.is_feature_enabled(  # type: ignore[attr-defined]
                self.guild_id, feature.key
            )
            mark = "🟢 ON" if enabled else "⚪ OFF"
            lines.append(
                f"[{CATEGORIES[feature.category]}] {feature.name}：{mark}"
            )
        return make_embed("設定", "\n".join(lines))

    # -- callbacks -------------------------------------------------------
    @staticmethod
    def _selected(interaction: discord.Interaction) -> str | None:
        values = interaction.data.get("values", [])  # type: ignore[attr-defined]
        return str(values[0]) if values else None

    async def _on_category(self, interaction: discord.Interaction) -> None:
        value = self._selected(interaction)
        if value in CATEGORIES:
            self.category_key = value
            self.feature_key = None
        await self._redraw(interaction)

    async def _on_feature(self, interaction: discord.Interaction) -> None:
        value = self._selected(interaction)
        if value in FEATURES_BY_KEY:
            self.feature_key = value
        await self._redraw(interaction)

    async def _on_toggle(self, interaction: discord.Interaction) -> None:
        value = self._selected(interaction)
        if self.feature_key is not None and value in ("on", "off"):
            enabled = value == "on"
            await self.bot.settings_service.set_feature_enabled(  # type: ignore[attr-defined]
                self.guild_id, self.feature_key, enabled
            )
            await self.bot.audit_service.log(  # type: ignore[attr-defined]
                self.guild_id,
                interaction.user.id,
                "settings.feature_toggle",
                detail=f"{self.feature_key}={'on' if enabled else 'off'}",
            )
        await self._redraw(interaction)

    async def _redraw(self, interaction: discord.Interaction) -> None:
        """Rebuild items and edit the original response (never raises)."""
        try:
            if not interaction.response.is_done():
                await interaction.response.defer()
            self._rebuild()
            embed = await self._embed()
            await interaction.edit_original_response(embed=embed, view=self)
        except discord.NotFound:
            return


class SettingsCog(commands.Cog):
    """/設定 command (administrators only)."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(
        name="設定", description="サーバー設定をカテゴリ別に変更します（管理者のみ）"
    )
    @app_commands.guild_only()
    async def settings_command(self, interaction: discord.Interaction) -> None:
        """Open the settings view."""
        if not isinstance(interaction.user, discord.Member) or not is_admin(
            interaction.user
        ):
            await interaction.response.send_message(
                "このコマンドは管理者のみ使用できます。", ephemeral=True
            )
            return
        assert interaction.guild is not None
        view = SettingsView(self.bot, interaction.guild.id)
        embed = await view._embed()
        await interaction.response.send_message(
            embed=embed, view=view, ephemeral=True
        )


async def setup(bot: commands.Bot) -> None:
    """Load this cog."""
    await bot.add_cog(SettingsCog(bot))
