"""/埋め込み投稿 and /埋め込み編集: bot embeds via a preview editor.

/埋め込み投稿 opens an ephemeral editor that shows a live preview of
the draft embed.  Each field is edited separately (text fields via a
single-field modal, the colour via a preset select or a custom HEX
modal, the target via a channel select) and the preview is redrawn
after every change, so the admin sees the finished embed before
posting it.

/埋め込み編集 lists the bot's own embed messages in the channel it
was run in, loads the chosen one into the same editor, and overwrites
the original message in place on save, preserving embed elements the
editor does not manage (fields, author, thumbnail, ...).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

import discord
from discord import app_commands
from discord.ext import commands

from config.defaults import DEFAULT_EMBED_COLOR
from services.permissions import is_admin
from utils.timeutil import format_jst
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


# -- /埋め込み編集 picker helpers (pure functions, unit tested) ------

EDITABLE_HISTORY_LIMIT = 100
EDITABLE_PICKER_LIMIT = 25
LABEL_MAX = 100
UNTITLED_LABEL = "（無題のEmbed）"


def is_editable_embed_message(message: object, bot_id: int | None) -> bool:
    """True when *message* was posted by this bot and carries an embed."""
    if bot_id is None:
        return False
    author = getattr(message, "author", None)
    if getattr(author, "id", None) != bot_id:
        return False
    return bool(getattr(message, "embeds", None))


def _created_at_key(message: object) -> datetime:
    value = getattr(message, "created_at", None)
    if not isinstance(value, datetime):
        return datetime.min.replace(tzinfo=timezone.utc)
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def filter_editable_messages(
    messages: list,
    bot_id: int | None,
    limit: int = EDITABLE_PICKER_LIMIT,
) -> list:
    """Bot-authored embed messages only, newest first, capped at *limit*."""
    editable = [m for m in messages if is_editable_embed_message(m, bot_id)]
    editable.sort(key=_created_at_key, reverse=True)
    return editable[:limit]


def picker_option_label(embed: discord.Embed) -> str:
    """Select label for one embed: title, else description, else fallback."""
    title = (embed.title or "").strip()
    if title:
        label = title
    else:
        description = (embed.description or "").strip()
        first_line = description.splitlines()[0].strip() if description else ""
        label = first_line or UNTITLED_LABEL
    if len(label) > LABEL_MAX:
        label = label[: LABEL_MAX - 1] + "…"
    return label


def picker_option_description(message: object) -> str:
    """Select description for one message: its posted time in JST."""
    created_at = getattr(message, "created_at", None)
    if isinstance(created_at, datetime):
        return f"{format_jst(created_at)} 投稿"
    return "日時不明"


def draft_from_embed(embed: discord.Embed) -> EmbedDraft:
    """Load the editor-managed fields of an existing *embed* as a draft."""
    color = embed.color.value if embed.color is not None else DEFAULT_EMBED_COLOR
    image = embed.image.url if embed.image is not None else None
    footer = embed.footer.text if embed.footer is not None else None
    return EmbedDraft(
        title=embed.title or "",
        body=embed.description or "",
        color=color,
        image_url=image or None,
        footer=footer or None,
    )


def merge_draft_into_embed(
    original: discord.Embed, draft: EmbedDraft
) -> discord.Embed:
    """Apply the draft onto a copy of *original* and return the copy.

    Only the editor-managed fields (title / body / colour / image /
    footer) are replaced; everything the editor does not handle
    (fields, author, thumbnail, timestamp, url, video, ...) survives
    untouched.
    """
    merged = discord.Embed.from_dict(original.to_dict())
    merged.title = draft.title or None
    merged.description = draft.body or None
    merged.color = discord.Color(draft.color)
    if draft.image_url:
        merged.set_image(url=draft.image_url)
    else:
        merged.set_image(url=None)
    if draft.footer:
        merged.set_footer(text=draft.footer)
    else:
        merged.remove_footer()
    return merged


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
        options = [
            discord.SelectOption(label="タイトルを編集", value="edit_title"),
            discord.SelectOption(label="本文を編集", value="edit_body"),
            discord.SelectOption(label="色を選ぶ", value="choose_color"),
            discord.SelectOption(label="画像を設定", value="edit_image"),
            discord.SelectOption(label="フッターを編集", value="edit_footer"),
        ]
        if not editor.is_edit_mode:
            # Edit mode always overwrites the original message in its
            # own channel, so there is no target to choose.
            options.append(
                discord.SelectOption(label="投稿先を選ぶ", value="choose_channel")
            )
        options += [
            discord.SelectOption(
                label=editor.final_action_label, value="post", emoji="✅"
            ),
            discord.SelectOption(label="キャンセル", value="cancel", emoji="✖️"),
        ]
        super().__init__(
            placeholder="編集する項目を選んでください",
            custom_id="universal:embed_post:action",
            row=0,
            options=options,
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
        *,
        edit_target: discord.Message | None = None,
    ) -> None:
        super().__init__(timeout=900)
        self.bot = bot
        self.guild_id = guild_id
        self.author_id = author_id
        self.target_channel = target_channel
        # Edit mode (/埋め込み編集): the message being overwritten and
        # its original embed, whose unmanaged elements are preserved.
        self.edit_target = edit_target
        self.original_embed: discord.Embed | None = (
            edit_target.embeds[0]
            if edit_target is not None and edit_target.embeds
            else None
        )
        self.draft = (
            draft_from_embed(self.original_embed)
            if self.original_embed is not None
            else EmbedDraft()
        )
        self.mode: str | None = None  # None | "color" | "channel"
        self.message: discord.Message | None = None
        self._rebuild()

    @property
    def is_edit_mode(self) -> bool:
        """True when this editor overwrites an existing message."""
        return self.edit_target is not None

    @property
    def final_action_label(self) -> str:
        """Label of the finishing menu entry (post vs. overwrite)."""
        return "上書き保存する" if self.is_edit_mode else "投稿する"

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

    def _preview_embed(self) -> discord.Embed:
        """The embed shown as the live preview.

        Edit mode previews the merged result (draft applied onto the
        original embed) so preserved elements stay visible.
        """
        if self.is_edit_mode and self.original_embed is not None:
            return merge_draft_into_embed(self.original_embed, self.draft)
        return self.draft.build_embed()

    def _status_text(self) -> str:
        mention = getattr(self.target_channel, "mention", None)
        target = mention or f"#{getattr(self.target_channel, 'name', '不明')}"
        if self.is_edit_mode:
            return (
                "**埋め込み編集エディタ**（プレビュー表示中）\n"
                f"対象: {target} のメッセージ `{self.edit_target.id}`"  # type: ignore[union-attr]
                f" ／ 色: `{format_hex(self.draft.color)}`\n"
                "下のメニューから項目を編集し、最後に「上書き保存する」を"
                "選んでください。エディタで扱わない要素（フィールド等）は"
                "そのまま保持されます。"
            )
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
                embed=self._preview_embed(),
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
                embed=self._preview_embed(),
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
            if self.is_edit_mode:
                text = "埋め込み編集をキャンセルしました。（元のメッセージは変更していません）"
            else:
                text = "埋め込み投稿をキャンセルしました。（投稿していません）"
            await self._finish(interaction, text)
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
        """Post the finished embed, then close the editor as completed.

        In edit mode this instead overwrites the original message.
        """
        if self.is_edit_mode:
            await self._save_edit(interaction)
            return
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

    async def _save_edit(self, interaction: discord.Interaction) -> None:
        """Overwrite the original message with the merged embed."""
        target = self.edit_target
        if target is None or self.original_embed is None:  # pragma: no cover
            return
        try:
            if not interaction.response.is_done():
                await interaction.response.defer()
        except discord.NotFound:
            return
        try:
            self.draft.build_embed()  # length / URL validation only
            merged = merge_draft_into_embed(self.original_embed, self.draft)
        except ValueError as exc:
            try:
                await interaction.followup.send(str(exc), ephemeral=True)
            except discord.NotFound:
                return
            return
        try:
            # No view argument: the posted message keeps no components.
            await target.edit(embed=merged)
        except discord.Forbidden:
            try:
                await interaction.followup.send(
                    "そのメッセージを編集する権限がありません。",
                    ephemeral=True,
                )
            except discord.NotFound:
                return
            return
        except discord.NotFound:
            try:
                await interaction.followup.send(
                    "対象のメッセージが見つかりませんでした"
                    "（削除された可能性があります）。",
                    ephemeral=True,
                )
            except discord.NotFound:
                return
            return
        channel_id = getattr(target.channel, "id", "")
        await self.bot.audit_service.log(  # type: ignore[attr-defined]
            self.guild_id,
            self.author_id,
            "embed_post.edit",
            target_id=target.id,
            detail=f"channel={channel_id} message={target.id}",
        )
        await self._finish(
            interaction,
            f"上書き保存しました。メッセージID: `{target.id}`",
            embed=merged,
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


class _EditableEmbedSelect(discord.ui.Select):
    """Picker menu listing the editable embeds of one channel."""

    def __init__(self, picker: "EmbedEditPickerView", messages: list) -> None:
        super().__init__(
            placeholder="編集するEmbedを選んでください",
            custom_id="universal:embed_edit:picker",
            row=0,
            options=[
                discord.SelectOption(
                    label=picker_option_label(message.embeds[0]),
                    description=picker_option_description(message),
                    value=str(message.id),
                )
                for message in messages
            ],
        )
        self._picker = picker

    async def callback(self, interaction: discord.Interaction) -> None:
        value = self.values[0] if self.values else ""
        await self._picker.handle_select(interaction, value)


class EmbedEditPickerView(discord.ui.View):
    """Session picker for /埋め込み編集; state lives in this instance."""

    def __init__(
        self,
        bot: commands.Bot,
        guild_id: int,
        author_id: int,
        messages: list,
    ) -> None:
        super().__init__(timeout=900)
        self.bot = bot
        self.guild_id = guild_id
        self.author_id = author_id
        self._messages = {str(m.id): m for m in messages}
        self.message: discord.Message | None = None
        self.add_item(_EditableEmbedSelect(self, messages))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        """Only the admin who ran /埋め込み編集 may use the picker."""
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "この選択メニューは実行した管理者だけが操作できます。",
                ephemeral=True,
            )
            return False
        return True

    async def on_timeout(self) -> None:
        """Disable the picker when the session expires."""
        for item in self.children:
            item.disabled = True  # type: ignore[attr-defined]
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except (discord.NotFound, discord.HTTPException):
                return

    async def handle_select(
        self, interaction: discord.Interaction, value: str
    ) -> None:
        """Replace the picker with the preview editor for the choice."""
        target = self._messages.get(value)
        if target is None:
            try:
                await interaction.response.send_message(
                    "対象のメッセージが見つかりませんでした。",
                    ephemeral=True,
                )
            except discord.NotFound:
                return
            return
        editor = EmbedEditorView(
            self.bot,
            self.guild_id,
            self.author_id,
            target.channel,
            edit_target=target,
        )
        try:
            if not interaction.response.is_done():
                await interaction.response.edit_message(
                    content=editor._status_text(),
                    embed=editor._preview_embed(),
                    view=editor,
                )
        except discord.NotFound:
            return
        editor.message = self.message
        self.stop()


class EmbedPost(commands.Cog):
    """/埋め込み投稿 and /埋め込み編集 commands (administrators only)."""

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

    @app_commands.command(
        name="埋め込み編集",
        description="このチャンネルでBOTが投稿したEmbedを選んで編集します（管理者のみ）",
    )
    @app_commands.guild_only()
    async def embed_edit(self, interaction: discord.Interaction) -> None:
        """Pick one of this channel's bot embeds and open it in the editor.

        The target channel is always the channel the command ran in.
        """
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
        channel = interaction.channel
        if channel is None or not hasattr(channel, "history"):
            await interaction.response.send_message(
                "このチャンネルでは使用できません。", ephemeral=True
            )
            return
        # The history fetch is slow: answer the interaction first.
        await interaction.response.defer(ephemeral=True)
        try:
            history = [
                message
                async for message in channel.history(  # type: ignore[union-attr]
                    limit=EDITABLE_HISTORY_LIMIT
                )
            ]
        except discord.Forbidden:
            await interaction.followup.send(
                "このチャンネルの履歴を読む権限がありません。", ephemeral=True
            )
            return
        bot_id = self.bot.user.id if self.bot.user is not None else None
        editable = filter_editable_messages(history, bot_id)
        if not editable:
            await interaction.followup.send(
                "このチャンネルに編集できるEmbedはありません。",
                ephemeral=True,
            )
            return
        view = EmbedEditPickerView(
            self.bot,
            interaction.guild.id,  # type: ignore[union-attr]
            interaction.user.id,
            editable,
        )
        picker_message = await interaction.followup.send(
            content=(
                f"編集できるEmbedが{len(editable)}件あります。"
                "編集するものを選んでください。"
            ),
            view=view,
            ephemeral=True,
            wait=True,
        )
        view.message = picker_message


async def setup(bot: commands.Bot) -> None:
    """Load this cog."""
    await bot.add_cog(EmbedPost(bot))
