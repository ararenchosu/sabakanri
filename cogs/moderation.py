"""Moderation base: warnings, timeout, kick, ban, unban.

Every action is permission-checked, feature-toggle checked, and
written to the audit log.  All data is scoped to the guild.
"""

from __future__ import annotations

from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import commands

from services.permissions import has_mod_permission
from utils.embeds import make_embed


class Moderation(commands.Cog):
    """Moderation commands (staff only)."""

    warning_group = app_commands.Group(
        name="警告", description="警告ケースの管理（運営のみ）"
    )

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    # -- shared guards ---------------------------------------------------
    async def _guard(
        self, interaction: discord.Interaction, feature: str
    ) -> bool:
        """Check guild context, staff permission and the feature toggle."""
        if interaction.guild is None or not isinstance(
            interaction.user, discord.Member
        ):
            await interaction.response.send_message(
                "サーバー内で実行してください。", ephemeral=True
            )
            return False
        mod_role_raw = await self.bot.settings_service.get(  # type: ignore[attr-defined]
            interaction.guild.id, "mod_role_id"
        )
        mod_role_id = int(mod_role_raw) if mod_role_raw.isdigit() else None
        if not has_mod_permission(interaction.user, mod_role_id):
            await interaction.response.send_message(
                "運営権限がありません。", ephemeral=True
            )
            return False
        if not await self.bot.settings_service.is_feature_enabled(  # type: ignore[attr-defined]
            interaction.guild.id, feature
        ):
            await interaction.response.send_message(
                "その機能はこのサーバーでOFFになっています。", ephemeral=True
            )
            return False
        return True

    async def _audit(
        self,
        interaction: discord.Interaction,
        action: str,
        target_id: int,
        detail: str = "",
    ) -> None:
        assert interaction.guild is not None
        await self.bot.audit_service.log(  # type: ignore[attr-defined]
            interaction.guild.id, interaction.user.id, action,
            target_id, detail,
        )

    # -- warnings ----------------------------------------------------------
    @warning_group.command(name="追加", description="メンバーに警告を追加します")
    @app_commands.describe(対象="警告するメンバー", 理由="警告の理由")
    @app_commands.guild_only()
    async def warn_add(
        self,
        interaction: discord.Interaction,
        対象: discord.Member,
        理由: str,
    ) -> None:
        """Add a warning case."""
        if not await self._guard(interaction, "warnings"):
            return
        assert interaction.guild is not None
        warning = await self.bot.warning_repo.add_warning(  # type: ignore[attr-defined]
            interaction.guild.id, 対象.id, interaction.user.id, 理由
        )
        await self._audit(
            interaction, "warning.add", 対象.id,
            f"case={warning.case_id} reason={理由}",
        )
        await interaction.response.send_message(
            f"⚠️ {対象.mention} に警告を追加しました"
            f"（ケース #{warning.case_id}：{理由}）",
            ephemeral=True,
        )

    @warning_group.command(name="一覧", description="メンバーの警告一覧を表示します")
    @app_commands.describe(対象="確認するメンバー")
    @app_commands.guild_only()
    async def warn_list(
        self, interaction: discord.Interaction, 対象: discord.Member
    ) -> None:
        """List warning cases for a member."""
        if not await self._guard(interaction, "warnings"):
            return
        assert interaction.guild is not None
        warnings = await self.bot.warning_repo.list_warnings(  # type: ignore[attr-defined]
            interaction.guild.id, 対象.id
        )
        if not warnings:
            await interaction.response.send_message(
                f"{対象.mention} の警告はありません。", ephemeral=True
            )
            return
        embed = make_embed(f"警告一覧：{対象.display_name}")
        for warning in warnings:
            embed.add_field(
                name=f"ケース #{warning.case_id}",
                value=(
                    f"理由：{warning.reason}\n"
                    f"担当：<@{warning.moderator_id}>\n"
                    f"日時：{warning.created_at}"
                ),
                inline=False,
            )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @warning_group.command(name="削除", description="警告ケースを削除します")
    @app_commands.describe(ケース番号="削除するケース番号")
    @app_commands.guild_only()
    async def warn_remove(
        self, interaction: discord.Interaction, ケース番号: int
    ) -> None:
        """Remove one warning case by its per-guild case id."""
        if not await self._guard(interaction, "warnings"):
            return
        assert interaction.guild is not None
        removed = await self.bot.warning_repo.remove_warning(  # type: ignore[attr-defined]
            interaction.guild.id, ケース番号
        )
        if not removed:
            await interaction.response.send_message(
                f"ケース #{ケース番号} は存在しません。", ephemeral=True
            )
            return
        await self._audit(
            interaction, "warning.remove", 0, f"case={ケース番号}"
        )
        await interaction.response.send_message(
            f"ケース #{ケース番号} を削除しました。", ephemeral=True
        )

    # -- timeout / kick / ban ------------------------------------------------
    @app_commands.command(
        name="タイムアウト", description="メンバーをタイムアウトします（運営のみ）"
    )
    @app_commands.describe(
        対象="対象メンバー", 分="タイムアウト時間（分、1〜40320）", 理由="理由"
    )
    @app_commands.guild_only()
    async def timeout_command(
        self,
        interaction: discord.Interaction,
        対象: discord.Member,
        分: int,
        理由: str = "理由なし",
    ) -> None:
        """Timeout a member for the given number of minutes."""
        if not await self._guard(interaction, "timeout"):
            return
        if not 1 <= 分 <= 40320:
            await interaction.response.send_message(
                "時間は1〜40320分で指定してください。", ephemeral=True
            )
            return
        if not interaction.response.is_done():
            await interaction.response.defer(ephemeral=True)
        try:
            await 対象.timeout(timedelta(minutes=分), reason=理由)
        except discord.Forbidden:
            await interaction.followup.send(
                "権限不足でタイムアウトできませんでした。", ephemeral=True
            )
            return
        await self._audit(
            interaction, "member.timeout", 対象.id,
            f"minutes={分} reason={理由}",
        )
        await interaction.followup.send(
            f"🔇 {対象.mention} を{分}分タイムアウトしました。", ephemeral=True
        )

    @app_commands.command(name="キック", description="メンバーをキックします（運営のみ）")
    @app_commands.describe(対象="対象メンバー", 理由="理由")
    @app_commands.guild_only()
    async def kick_command(
        self,
        interaction: discord.Interaction,
        対象: discord.Member,
        理由: str = "理由なし",
    ) -> None:
        """Kick a member."""
        if not await self._guard(interaction, "kick"):
            return
        if not interaction.response.is_done():
            await interaction.response.defer(ephemeral=True)
        try:
            await 対象.kick(reason=理由)
        except discord.Forbidden:
            await interaction.followup.send(
                "権限不足でキックできませんでした。", ephemeral=True
            )
            return
        await self._audit(interaction, "member.kick", 対象.id, f"reason={理由}")
        await interaction.followup.send(
            f"👢 {対象.mention} をキックしました。", ephemeral=True
        )

    @app_commands.command(name="バン", description="メンバーをバンします（運営のみ）")
    @app_commands.describe(対象="対象メンバー", 理由="理由")
    @app_commands.guild_only()
    async def ban_command(
        self,
        interaction: discord.Interaction,
        対象: discord.Member,
        理由: str = "理由なし",
    ) -> None:
        """Ban a member."""
        if not await self._guard(interaction, "ban"):
            return
        if not interaction.response.is_done():
            await interaction.response.defer(ephemeral=True)
        try:
            await 対象.ban(reason=理由)
        except discord.Forbidden:
            await interaction.followup.send(
                "権限不足でバンできませんでした。", ephemeral=True
            )
            return
        await self._audit(interaction, "member.ban", 対象.id, f"reason={理由}")
        await interaction.followup.send(
            f"🔨 {対象.mention} をバンしました。", ephemeral=True
        )

    @app_commands.command(
        name="バン解除", description="ユーザーIDを指定してバンを解除します（運営のみ）"
    )
    @app_commands.describe(ユーザーid="バン解除するユーザーのID", 理由="理由")
    @app_commands.guild_only()
    async def unban_command(
        self,
        interaction: discord.Interaction,
        ユーザーid: str,
        理由: str = "理由なし",
    ) -> None:
        """Unban a user by id."""
        if not await self._guard(interaction, "ban"):
            return
        if not ユーザーid.isdigit():
            await interaction.response.send_message(
                "ユーザーIDは数字で指定してください。", ephemeral=True
            )
            return
        assert interaction.guild is not None
        if not interaction.response.is_done():
            await interaction.response.defer(ephemeral=True)
        user = discord.Object(id=int(ユーザーid))
        try:
            await interaction.guild.unban(user, reason=理由)  # type: ignore[arg-type]
        except discord.NotFound:
            await interaction.followup.send(
                "そのユーザーはバンされていません。", ephemeral=True
            )
            return
        except discord.Forbidden:
            await interaction.followup.send(
                "権限不足でバン解除できませんでした。", ephemeral=True
            )
            return
        await self._audit(
            interaction, "member.unban", int(ユーザーid), f"reason={理由}"
        )
        await interaction.followup.send(
            f"バンを解除しました（ID: {ユーザーid}）。", ephemeral=True
        )


async def setup(bot: commands.Bot) -> None:
    """Load this cog."""
    await bot.add_cog(Moderation(bot))
