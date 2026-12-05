"""/埋め込み投稿: administrators post a bot embed via a modal."""

from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from config.defaults import DEFAULT_EMBED_COLOR
from services.permissions import is_admin
from utils.validation import is_valid_http_url, parse_color


class EmbedPostModal(discord.ui.Modal, title="埋め込み投稿"):
    """Modal collecting the embed fields."""

    title_input: discord.ui.TextInput = discord.ui.TextInput(
        label="タイトル", max_length=256, required=True
    )
    body_input: discord.ui.TextInput = discord.ui.TextInput(
        label="本文",
        style=discord.TextStyle.paragraph,
        max_length=4000,
        required=True,
    )
    color_input: discord.ui.TextInput = discord.ui.TextInput(
        label="色（#RRGGBB、空欄でデフォルト）",
        max_length=7,
        required=False,
    )
    image_input: discord.ui.TextInput = discord.ui.TextInput(
        label="画像URL（任意）", max_length=500, required=False
    )
    footer_input: discord.ui.TextInput = discord.ui.TextInput(
        label="フッター（任意）", max_length=2048, required=False
    )

    def __init__(
        self, bot: commands.Bot, channel: discord.abc.Messageable
    ) -> None:
        super().__init__()
        self.bot = bot
        self.channel = channel

    async def on_submit(self, interaction: discord.Interaction) -> None:
        """Validate input, post the embed, reply with its message id."""
        try:
            color = parse_color(
                self.color_input.value or None, DEFAULT_EMBED_COLOR
            )
        except ValueError as exc:
            await interaction.response.send_message(
                str(exc), ephemeral=True
            )
            return
        image_url = (self.image_input.value or "").strip()
        if image_url and not is_valid_http_url(image_url):
            await interaction.response.send_message(
                "画像URLの形式が不正です。", ephemeral=True
            )
            return

        embed = discord.Embed(
            title=self.title_input.value,
            description=self.body_input.value,
            color=color,
        )
        if image_url:
            embed.set_image(url=image_url)
        footer = (self.footer_input.value or "").strip()
        if footer:
            embed.set_footer(text=footer)

        try:
            message = await self.channel.send(embed=embed)
        except discord.Forbidden:
            await interaction.response.send_message(
                "投稿先チャンネルへの送信権限がありません。", ephemeral=True
            )
            return

        if interaction.guild is not None:
            await self.bot.audit_service.log(  # type: ignore[attr-defined]
                interaction.guild.id,
                interaction.user.id,
                "embed_post.create",
                detail=f"channel={getattr(self.channel, 'id', '')} "
                f"message={message.id}",
            )
        # The message id is the admin's record for later edit/delete.
        await interaction.response.send_message(
            f"投稿しました。メッセージID: `{message.id}`",
            ephemeral=True,
        )


class EmbedPost(commands.Cog):
    """/埋め込み投稿 command (administrators only)."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(
        name="埋め込み投稿",
        description="BOT名義でEmbedを投稿します（管理者のみ）",
    )
    @app_commands.describe(投稿先="投稿先チャンネル（省略時はこのチャンネル）")
    @app_commands.guild_only()
    async def embed_post(
        self,
        interaction: discord.Interaction,
        投稿先: discord.TextChannel | None = None,
    ) -> None:
        """Open the embed-post modal."""
        if not isinstance(interaction.user, discord.Member) or not is_admin(
            interaction.user
        ):
            await interaction.response.send_message(
                "このコマンドは管理者のみ使用できます。", ephemeral=True
            )
            return
        if not await self.bot.settings_service.is_feature_enabled(  # type: ignore[attr-defined]
            interaction.guild.id, "embed_post"  # type: ignore[union-attr]
        ):
            await interaction.response.send_message(
                "埋め込み投稿はこのサーバーでOFFになっています。", ephemeral=True
            )
            return
        channel = 投稿先 or interaction.channel
        if channel is None:
            await interaction.response.send_message(
                "投稿先チャンネルが見つかりません。", ephemeral=True
            )
            return
        await interaction.response.send_modal(
            EmbedPostModal(self.bot, channel)
        )


async def setup(bot: commands.Bot) -> None:
    """Load this cog."""
    await bot.add_cog(EmbedPost(bot))
