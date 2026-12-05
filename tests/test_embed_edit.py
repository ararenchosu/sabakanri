"""/埋め込み編集: picker filtering, labels, draft load, save-merge."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import discord

from cogs.embed_post import (
    EDITABLE_PICKER_LIMIT,
    LABEL_MAX,
    UNTITLED_LABEL,
    draft_from_embed,
    filter_editable_messages,
    is_editable_embed_message,
    merge_draft_into_embed,
    picker_option_description,
    picker_option_label,
)
from utils.timeutil import format_jst

BOT_ID = 111
OTHER_ID = 222
BASE = datetime(2025, 12, 5, 0, 0, tzinfo=timezone.utc)


class FakeAuthor:
    def __init__(self, user_id: int) -> None:
        self.id = user_id


class FakeMessage:
    """Minimal stand-in for discord.Message (no connection needed)."""

    def __init__(self, message_id, author_id, embeds, created_at):
        self.id = message_id
        self.author = FakeAuthor(author_id)
        self.embeds = embeds
        self.created_at = created_at


def make_embed(**kwargs) -> discord.Embed:
    return discord.Embed(**kwargs)


def bot_message(message_id: int, minutes: int, **embed_kwargs) -> FakeMessage:
    return FakeMessage(
        message_id,
        BOT_ID,
        [make_embed(**embed_kwargs)],
        BASE + timedelta(minutes=minutes),
    )


# -- filtering -------------------------------------------------------


def test_filter_keeps_only_bot_messages_with_embeds():
    embed = make_embed(title="お知らせ")
    messages = [
        FakeMessage(1, BOT_ID, [embed], BASE),
        FakeMessage(2, OTHER_ID, [embed], BASE + timedelta(minutes=1)),
        FakeMessage(3, BOT_ID, [], BASE + timedelta(minutes=2)),
        FakeMessage(4, BOT_ID, [embed], BASE + timedelta(minutes=3)),
    ]
    result = filter_editable_messages(messages, BOT_ID)
    assert [m.id for m in result] == [4, 1]


def test_is_editable_embed_message_guards():
    embed = make_embed(title="x")
    assert is_editable_embed_message(FakeMessage(1, BOT_ID, [embed], BASE), BOT_ID)
    assert not is_editable_embed_message(
        FakeMessage(2, OTHER_ID, [embed], BASE), BOT_ID
    )
    assert not is_editable_embed_message(FakeMessage(3, BOT_ID, [], BASE), BOT_ID)
    assert not is_editable_embed_message(
        FakeMessage(4, BOT_ID, [embed], BASE), None
    )


def test_filter_caps_at_25_and_orders_newest_first():
    messages = [bot_message(i, i, title=f"投稿{i}") for i in range(30)]
    shuffled = list(reversed(messages))  # oldest-first input on purpose
    result = filter_editable_messages(shuffled, BOT_ID)
    assert len(result) == EDITABLE_PICKER_LIMIT == 25
    ids = [m.id for m in result]
    assert ids == sorted(ids, reverse=True)
    assert ids[0] == 29 and ids[-1] == 5  # the newest 25 survive


# -- picker labels -----------------------------------------------------


def test_label_prefers_title():
    embed = make_embed(title="タイトル", description="本文です")
    assert picker_option_label(embed) == "タイトル"


def test_label_falls_back_to_first_description_line():
    embed = make_embed(description="1行目です\n2行目です")
    assert picker_option_label(embed) == "1行目です"


def test_label_falls_back_to_untitled():
    assert picker_option_label(make_embed()) == UNTITLED_LABEL
    assert picker_option_label(make_embed(description="   ")) == UNTITLED_LABEL


def test_label_is_truncated_to_select_limit():
    embed = make_embed(title="あ" * (LABEL_MAX + 50))
    label = picker_option_label(embed)
    assert len(label) == LABEL_MAX
    assert label.endswith("…")


def test_option_description_shows_jst_time():
    message = bot_message(1, 0, title="x")  # 2025-12-05 00:00 UTC
    assert picker_option_description(message) == "2025/12/05 09:00 投稿"


def test_format_jst_converts_utc_to_jst():
    assert format_jst(datetime(2025, 12, 5, 7, 30, tzinfo=timezone.utc)) == (
        "2025/12/05 16:30"
    )


# -- draft loading -----------------------------------------------------


def test_draft_from_embed_loads_managed_fields():
    embed = make_embed(
        title="イベント",
        description="明日開催",
        color=0xFF0000,
    )
    embed.set_image(url="https://example.com/banner.png")
    embed.set_footer(text="運営")
    draft = draft_from_embed(embed)
    assert draft.title == "イベント"
    assert draft.body == "明日開催"
    assert draft.color == 0xFF0000
    assert draft.image_url == "https://example.com/banner.png"
    assert draft.footer == "運営"


def test_draft_from_embed_handles_missing_fields():
    draft = draft_from_embed(make_embed())
    assert draft.title == ""
    assert draft.body == ""
    assert draft.image_url is None
    assert draft.footer is None


# -- save merge (preservation) -----------------------------------------


def rich_original() -> discord.Embed:
    embed = make_embed(
        title="旧タイトル",
        description="旧本文",
        color=0x111111,
        url="https://example.com/page",
        timestamp=datetime(2025, 1, 1, tzinfo=timezone.utc),
    )
    embed.set_author(name="投稿者", url="https://example.com/author")
    embed.set_thumbnail(url="https://example.com/thumb.png")
    embed.set_image(url="https://example.com/old.png")
    embed.set_footer(text="旧フッター")
    embed.add_field(name="項目", value="値", inline=False)
    return embed


def test_merge_applies_draft_and_preserves_unmanaged_elements():
    original = rich_original()
    draft = draft_from_embed(original)
    draft.set_text("title", "新タイトル")
    draft.set_text("body", "新本文")
    draft.set_color_hex("#00FF00")
    merged = merge_draft_into_embed(original, draft)
    # Editor-managed fields are replaced.
    assert merged.title == "新タイトル"
    assert merged.description == "新本文"
    assert merged.color.value == 0x00FF00
    assert merged.image.url == "https://example.com/old.png"
    assert merged.footer.text == "旧フッター"
    # Everything else survives untouched.
    assert merged.fields[0].name == "項目"
    assert merged.fields[0].value == "値"
    assert merged.author.name == "投稿者"
    assert merged.thumbnail.url == "https://example.com/thumb.png"
    assert merged.url == "https://example.com/page"
    assert merged.timestamp == original.timestamp
    # The original embed object itself is not mutated.
    assert original.title == "旧タイトル"


def test_merge_clears_image_and_footer_when_draft_clears_them():
    original = rich_original()
    draft = draft_from_embed(original)
    draft.set_image_url("")
    draft.set_text("footer", "")
    merged = merge_draft_into_embed(original, draft)
    assert merged.image.url is None
    assert "image" not in merged.to_dict()
    assert merged.footer.text is None
    assert "footer" not in merged.to_dict()
    assert merged.fields[0].name == "項目"  # fields still preserved
