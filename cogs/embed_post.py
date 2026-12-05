"""/埋め込み投稿: administrators build a bot embed in a preview editor.

The command opens an ephemeral editor that shows a live preview of the
draft embed.  Each field is edited separately (text fields via a
single-field modal, the colour via a preset select or a custom HEX
modal, the target via a channel select) and the preview is redrawn
after every change, so the admin sees the finished embed before
posting it.
"""

from __future__ import annotations

from dataclasses import dataclass

import discord
from discord import app_commands
from discord.ext import commands

from config.defaults import DEFAULT_EMBED_COLOR
from services.permissions import is_admin
from utils.validation import is_valid_http_url, parse_color

TITLE_MAX = 256
BODY_MAX = 4000
FOOTER_MAX = 2048

DEFAULT_TITLE = "お知らせ"
DEFAULT_BODY = "本文はまだ入力されていません。下のメニューから「本文を編集」を選んで入力してください。"

CUSTOM_COLOR_VALUE = "custom"

# (display name, colour int) — 12 presets offered in the colour select.
PRESET_COLORS: tuple[tuple[str, int], ...] = (
    ("赤", 0xED4245),
    ("オレンジ", 0xE67E22),
    ("黄色", 0xFEE75C),
    ("緑", 0x57F287),
    ("水色", 0x3498DB),
    ("青", 0x5865F2),
    ("紫", 0x9B59B6),
    ("ピンク", 0xEB459E),
    ("白", 0xFFFFFF),
    ("グレー", 0x95A5A6),
    ("黒", 0x23272A),
    ("茶色", 0xA0522D),
)


def format_hex(color: int) -> str:
    """Format a colour int as ``#RRGGBB``."""
    return f"#{color:06X}"


def preset_color_value(color: int) -> str:
    """Select-menu value for a preset colour (its ``#RRGGBB`` text)."""
    return format_hex(color)


def find_preset_color(value: str) -> int | None:
    """Return the preset colour for a select *value*, else ``None``."""
    for _name, color in PRESET_COLORS:
        if preset_color_value(color) == value:
            return color
    return None


@dataclass
class EmbedDraft:
    """The embed being edited; lives in the editor view instance."""

    title: str = DEFAULT_TITLE
    body: str = DEFAULT_BODY
    color: int = DEFAULT_EMBED_COLOR
    image_url: str | None = None
    footer: str | None = None

    # -- validation / mutation --------------------------------------
    def set_text(self, field: str, value: str) -> None:
        """Set a text field (``title`` / ``body`` / ``footer``).

        Title and body may not be emptied (the preview must stay a
        valid embed); an empty footer clears the footer.
        Raises ``ValueError`` with a user-facing message on bad input.
        """
        text = value.strip()
        if field == "title":
            if not text:
                raise ValueError("タイトルは空欄にできません。")
            if len(text) > TITLE_MAX:
                raise ValueError(f"タイトルは{TITLE_MAX}文字以内にしてください。")
            self.title = text
        elif field == "body":
            if not text:
                raise ValueError("本文は空欄にできません。")
            if len(text) > BODY_MAX:
                raise ValueError(f"本文は{BODY_MAX}文字以内にしてください。")
            self.body = text
        elif field == "footer":
            if len(text) > FOOTER_MAX:
                raise ValueError(f"フッターは{FOOTER_MAX}文字以内にしてください。")
            self.footer = text or None
        else:  # pragma: no cover - internal guard
            raise ValueError(f"不明な項目です: {field}")

    def set_image_url(self, value: str) -> None:
        """Set (or clear, when empty) the image URL after validation."""
        text = value.strip()
        if not text:
            self.image_url = None
            return
        if not is_valid_http_url(text):
            raise ValueError("画像URLの形式が不正です（http/httpsのURLを入力してください）。")
        self.image_url = text

    def apply_preset_color(self, value: str) -> bool:
        """Apply a colour-select *value*.

        Returns ``True`` when a preset was applied, ``False`` when the
        value is the custom-HEX option (caller opens the HEX modal).
        Raises ``ValueError`` for unknown values.
        """
        if value == CUSTOM_COLOR_VALUE:
            return False
        color = find_preset_color(value)
        if color is None:
            raise ValueError("色の形式が不正です。")
        self.color = color
        return True

    def set_color_hex(self, text: str) -> None:
        """Apply a custom HEX colour (``#RRGGBB``)."""
        if not text or not text.strip():
            raise ValueError("色のHEXを入力してください（例: #FF0000）。")
        self.color = parse_color(text, self.color)

    # -- rendering ----------------------------------------------------
    def build_embed(self) -> discord.Embed:
        """Build the Discord embed, validating every limit first."""
        if len(self.title) > TITLE_MAX:
            raise ValueError(f"タイトルは{TITLE_MAX}文字以内にしてください。")
        if len(self.body) > BODY_MAX:
            raise ValueError(f"本文は{BODY_MAX}文字以内にしてください。")
        if self.footer is not None and len(self.footer) > FOOTER_MAX:
            raise ValueError(f"フッターは{FOOTER_MAX}文字以内にしてください。")
        if self.image_url is not None and not is_valid_http_url(self.image_url):
            raise ValueError("画像URLの形式が不正です。")
        embed = discord.Embed(
            title=self.title,
            description=self.body,
            color=self.color,
        )
        if self.image_url:
            embed.set_image(url=self.image_url)
        if self.footer:
            embed.set_footer(text=self.footer)
        return embed


# Field key -> (modal title, label, style, max_length)
_FIELD_SPECS: dict[str, tuple[str, str, discord.TextStyle, int]] = {
    "title": ("タイトルを編集", "タイトル", discord.TextStyle.short, TITLE_MAX),
    "body": ("本文を編集", "本文", discord.TextStyle.paragraph, BODY_MAX),
    "footer": ("フッターを編集", "フッター（空欄で削除）", discord.TextStyle.paragraph, FOOTER_MAX),
    "image": ("画像を設定", "画像URL（空欄で削除）", discord.TextStyle.short, 1000),
}


def _draft_field_value(draft: EmbedDraft, field: str) -> str:
    if field == "title":
        return draft.title
    if field == "body":
        return draft.body
    if field == "footer":
        return draft.footer or ""
    if field == "image":
        return draft.image_url or ""
    return ""


class _SingleFieldModal(discord.ui.Modal):
    """Modal holding exactly one field of the draft, pre-filled."""

    def __init__(self, editor: "EmbedEditorView", field: str) -> None:
        modal_title, label, style, max_length = _FIELD_SPECS[field]
        super().__init__(title=modal_title)
        self._editor = editor
        self._field = field
        self._input: discord.ui.TextInput = discord.ui.TextInput(
            label=label,
            style=style,
            max_length=max_length,
            required=field in ("title", "body"),
            default=_draft_field_value(editor.draft, field),
        )
        self.add_item(self._input)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        """Apply the value to the draft and redraw the preview."""
        try:
            if self._field == "image":
                self._editor.draft.set_image_url(self._input.value)
            else:
                self._editor.draft.set_text(self._field, self._input.value)
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        self._editor.mode = None
        await self._editor._redraw_from_modal(interaction)


class _CustomHexModal(discord.ui.Modal, title="色をHEXで指定"):
    """Small modal for a custom ``#RRGGBB`` colour."""

    def __init__(self, editor: "EmbedEditorView") -> None:
        super().__init__()
        self._editor = editor
        self._input: discord.ui.TextInput = discord.ui.TextInput(
            label="色（#RRGGBB）",
            max_length=7,
            required=True,
            default=format_hex(editor.draft.color),
        )
        self.add_item(self._input)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        """Apply the HEX colour and redraw the preview."""
        try:
            self._editor.draft.set_color_hex(self._input.value)
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        self._editor.mode = None
        await self._editor._redraw_from_modal(interaction)


class _ActionSelect(discord.ui.Select):
    """Main editor menu: edit actions plus post / cancel."""

    def __init__(self, editor: "EmbedEditorView") -> None:
        super().__init__(
            placeholder="編集する項目を選んでください",
            custom_id="universal:embed_post:action",
            row=0,
            options=[
                discord.SelectOption(label="タイトルを編集", value="edit_title"),
                discord.SelectOption(label="本文を編集", value="edit_body"),
                discord.SelectOption(label="色を選ぶ", value="choose_color"),
                discord.SelectOption(label="画像を設定", value="edit_image"),
                discord.SelectOption(label="フッターを編集", value="edit_footer"),
                discord.SelectOption(label="投稿先を選ぶ", value="choose_channel"),
                discord.SelectOption(label="投稿する", value="post", emoji="✅"),
                discord.SelectOption(label="キャンセル", value="cancel", emoji="✖️"),
            ],
        )
        self._editor = editor

    async def callback(self, interaction: discord.Interaction) -> None:
        value = self.values[0] if self.values else ""
        await self._editor.handle_action(interaction, value)


class _ColorSelect(discord.ui.Select):
    """Preset colour picker (plus the custom-HEX option)."""

    def __init__(self, editor: "EmbedEditorView") -> None:
        options = [
            discord.SelectOption(
                label=name,
                value=preset_color_value(color),
                description=format_hex(color),
                default=(editor.draft.color == color),
            )
            for name, color in PRESET_COLORS
        ]
        options.append(
            discord.SelectOption(
                label="カスタムHEXで指定",
                value=CUSTOM_COLOR_VALUE,
                description="モーダルで #RRGGBB を入力します",
            )
        )
        super().__init__(
            placeholder="色を選んでください",
            custom_id="universal:embed_post:color",
            row=1,
            options=options,
        )
        self._editor = editor

    async def callback(self, interaction: discord.Interaction) -> None:
        value = self.values[0] if self.values else ""
        await self._editor.handle_color(interaction, value)


class _TargetChannelSelect(discord.ui.ChannelSelect):
    """Target channel picker, limited to text channels."""

    def __init__(self, editor: "EmbedEditorView") -> None:
        super().__init__(
            placeholder="投稿先のテキストチャンネルを選んでください",
            custom_id="universal:embed_post:channel",
            row=1,
            channel_types=[discord.ChannelType.text],
            min_values=1,
            max_values=1,
        )
        self._editor = editor

    async def callback(self, interaction: discord.Interaction) -> None:
        await self._editor.handle_channel(interaction, list(self.values))


class EmbedEditorView(discord.ui.View):
    """Session editor view; the draft state lives in this instance.

    Not a persistent panel: it belongs to one admin's ephemeral editor
    message and simply times out after 15 minutes.
    """

    def __init__(
        self,
        bot: commands.Bot,
        guild_id: int,
        author_id: int,
        target_channel: discord.abc.Messageable,
    ) -> None:
        super().__init__(timeout=900)
        self.bot = bot
        self.guild_id = guild_id
        self.author_id = author_id
        self.target_channel = target_channel
        self.draft = EmbedDraft()
        self.mode: str | None = None  # None | "color" | "channel"
        self.message: discord.Message | None = None
        self._rebuild()

    # -- access control ------------------------------------------------
    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        """Only the admin who opened the editor may use it."""
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "この編集パネルは開いた管理者だけが操作できます。",
                ephemeral=True,
            )
            return False
        return True

    # -- rendering -------------------------------------------------------
    def _rebuild(self) -> None:
        self.clear_items()
        self.add_item(_ActionSelect(self))
        if self.mode == "color":
            self.add_item(_ColorSelect(self))
        elif self.mode == "channel":
            self.add_item(_TargetChannelSelect(self))

    def _status_text(self) -> str:
        mention = getattr(self.target_channel, "mention", None)
        target = mention or f"#{getattr(self.target_channel, 'name', '不明')}"
        return (
            "**埋め込み投稿エディタ**（プレビュー表示中）\n"
            f"投稿先: {target} ／ 色: `{format_hex(self.draft.color)}`\n"
            "下のメニューから項目を編集し、最後に「投稿する」を選んでください。"
        )

    def _disable_all(self) -> None:
        for item in self.children:
            item.disabled = True  # type: ignore[attr-defined]

    async def _redraw(self, interaction: discord.Interaction) -> None:
        """Defer (once) and edit the editor message; never raises."""
        try:
            if not interaction.response.is_done():
                await interaction.response.defer()
            self._rebuild()
            await interaction.edit_original_response(
                content=self._status_text(),
                embed=self.draft.build_embed(),
                view=self,
            )
        except discord.NotFound:
            return

    async def _redraw_from_modal(self, interaction: discord.Interaction) -> None:
        """Redraw after a modal submit (its response edits the message)."""
        try:
            self._rebuild()
            await interaction.response.edit_message(
                content=self._status_text(),
                embed=self.draft.build_embed(),
                view=self,
            )
        except discord.NotFound:
            return

    async def on_timeout(self) -> None:
        """Disable the editor when the session expires."""
        self._disable_all()
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except (discord.NotFound, discord.HTTPException):
                return

    # -- actions ---------------------------------------------------------
    async def handle_action(self, interaction: discord.Interaction, value: str) -> None:
        """Dispatch one main-menu selection."""
        edit_fields = {
            "edit_title": "title",
            "edit_body": "body",
            "edit_image": "image",
            "edit_footer": "footer",
        }
        if value in edit_fields:
            try:
                await interaction.response.send_modal(
                    _SingleFieldModal(self, edit_fields[value])
                )
            except discord.NotFound:
                return
            return
        if value == "choose_color":
            self.mode = "color"
            await self._redraw(interaction)
            return
        if value == "choose_channel":
            self.mode = "channel"
            await self._redraw(interaction)
            return
        if value == "post":
            await self._post(interaction)
            return
        if value == "cancel":
            await self._finish(
                interaction, "埋め込み投稿をキャンセルしました。（投稿していません）"
            )
            return

    async def handle_color(self, interaction: discord.Interaction, value: str) -> None:
        """Apply a preset colour, or open the custom-HEX modal."""
        try:
            applied = self.draft.apply_preset_color(value)
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        if not applied:  # custom HEX option
            try:
                await interaction.response.send_modal(_CustomHexModal(self))
            except discord.NotFound:
                return
            return
        self.mode = None
        await self._redraw(interaction)

    async def handle_channel(
        self, interaction: discord.Interaction, values: list
    ) -> None:
        """Store the picked channel as the new post target."""
        if values:
            picked = values[0]
            channel_id = getattr(picked, "id", None)
            resolved = None
            guild = interaction.guild
            if guild is not None and channel_id is not None:
                resolved = guild.get_channel(channel_id)
            if resolved is None and channel_id is not None:
                resolved = self.bot.get_channel(channel_id)
            self.target_channel = resolved or picked
        self.mode = None
        await self._redraw(interaction)

    async def _post(self, interaction: discord.Interaction) -> None:
        """Post the finished embed, then close the editor as completed."""
        try:
            if not interaction.response.is_done():
                await interaction.response.defer()
        except discord.NotFound:
            return
        try:
            embed = self.draft.build_embed()
        except ValueError as exc:
            try:
                await interaction.followup.send(str(exc), ephemeral=True)
            except discord.NotFound:
                return
            return
        try:
            message = await self.target_channel.send(embed=embed)  # type: ignore[union-attr]
        except discord.Forbidden:
            try:
                await interaction.followup.send(
                    "投稿先チャンネルへの送信権限がありません。投稿先を変えてください。",
                    ephemeral=True,
                )
            except discord.NotFound:
                return
            return
        await self.bot.audit_service.log(  # type: ignore[attr-defined]
            self.guild_id,
            self.author_id,
            "embed_post.create",
            detail=f"channel={getattr(self.target_channel, 'id', '')} "
            f"message={message.id}",
        )
        # The message id is the admin's record for later edit/delete.
        await self._finish(
            interaction,
            f"投稿しました。メッセージID: `{message.id}`",
            embed=embed,
        )

    async def _finish(
        self,
        interaction: discord.Interaction,
        content: str,
        embed: discord.Embed | None = None,
    ) -> None:
        """Disable the editor and show its final state; never raises."""
        self._disable_all()
        self.stop()
        try:
            if not interaction.response.is_done():
                await interaction.response.defer()
            if embed is None:
                await interaction.edit_original_response(
                    content=content, view=self
                )
            else:
                await interaction.edit_original_response(
                    content=content, embed=embed, view=self
                )
        except discord.NotFound:
            return


class EmbedPost(commands.Cog):
    """/埋め込み投稿 command (administrators only)."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(
        name="埋め込み投稿",
        description="プレビューを見ながらBOT名義でEmbedを作成・投稿します（管理者のみ）",
    )
    @app_commands.describe(投稿先="投稿先チャンネル（省略時はこのチャンネル）")
    @app_commands.guild_only()
    async def embed_post(
        self,
        interaction: discord.Interaction,
        投稿先: discord.TextChannel | None = None,
    ) -> None:
        """Open the ephemeral preview editor."""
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
        view = EmbedEditorView(
            self.bot,
            interaction.guild.id,  # type: ignore[union-attr]
            interaction.user.id,
            channel,
        )
        await interaction.response.send_message(
            content=view._status_text(),
            embed=view.draft.build_embed(),
            view=view,
            ephemeral=True,
        )
        try:
            view.message = await interaction.original_response()
        except discord.NotFound:
            view.message = None


async def setup(bot: commands.Bot) -> None:
    """Load this cog."""
    await bot.add_cog(EmbedPost(bot))
