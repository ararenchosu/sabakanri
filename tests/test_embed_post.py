"""Embed-post preview editor: draft -> embed, colours, URL checks."""

from __future__ import annotations

import discord
import pytest

from cogs.embed_post import (
    BODY_MAX,
    CUSTOM_COLOR_VALUE,
    FOOTER_MAX,
    PRESET_COLORS,
    TITLE_MAX,
    EmbedDraft,
    find_preset_color,
    format_hex,
    preset_color_value,
)
from config.defaults import DEFAULT_EMBED_COLOR


def test_draft_defaults_build_valid_embed():
    draft = EmbedDraft()
    embed = draft.build_embed()
    assert isinstance(embed, discord.Embed)
    assert embed.title  # placeholder keeps the preview non-empty
    assert embed.description
    assert embed.color.value == DEFAULT_EMBED_COLOR
    assert embed.image.url is None
    assert embed.footer.text is None


def test_draft_full_build():
    draft = EmbedDraft()
    draft.set_text("title", "イベント開催")
    draft.set_text("body", "明日20時からです。")
    draft.set_text("footer", "運営チーム")
    draft.set_image_url("https://example.com/banner.png")
    embed = draft.build_embed()
    assert embed.title == "イベント開催"
    assert embed.description == "明日20時からです。"
    assert embed.footer.text == "運営チーム"
    assert embed.image.url == "https://example.com/banner.png"


def test_draft_footer_can_be_cleared():
    draft = EmbedDraft()
    draft.set_text("footer", "フッター")
    draft.set_text("footer", "")
    assert draft.footer is None
    assert draft.build_embed().footer.text is None


@pytest.mark.parametrize("field", ["title", "body"])
def test_draft_title_and_body_cannot_be_emptied(field):
    draft = EmbedDraft()
    with pytest.raises(ValueError):
        draft.set_text(field, "   ")


def test_draft_length_limits():
    draft = EmbedDraft()
    draft.set_text("title", "あ" * TITLE_MAX)
    draft.set_text("body", "あ" * BODY_MAX)
    draft.set_text("footer", "あ" * FOOTER_MAX)
    draft.build_embed()  # boundary values are accepted
    with pytest.raises(ValueError):
        draft.set_text("title", "あ" * (TITLE_MAX + 1))
    with pytest.raises(ValueError):
        draft.set_text("body", "あ" * (BODY_MAX + 1))
    with pytest.raises(ValueError):
        draft.set_text("footer", "あ" * (FOOTER_MAX + 1))


def test_build_embed_rejects_overlong_direct_values():
    draft = EmbedDraft(title="x" * (TITLE_MAX + 1))
    with pytest.raises(ValueError):
        draft.build_embed()


def test_preset_colors_are_twelve_and_unique():
    assert len(PRESET_COLORS) == 12
    values = [preset_color_value(color) for _name, color in PRESET_COLORS]
    assert len(set(values)) == 12
    for value in values:
        assert value.startswith("#") and len(value) == 7


def test_preset_color_selection():
    draft = EmbedDraft()
    name, color = PRESET_COLORS[0]
    assert find_preset_color(preset_color_value(color)) == color
    assert draft.apply_preset_color(preset_color_value(color)) is True
    assert draft.color == color
    assert draft.build_embed().color.value == color
    assert name  # every preset carries a display name


def test_preset_color_unknown_value_rejected():
    draft = EmbedDraft()
    with pytest.raises(ValueError):
        draft.apply_preset_color("#123456")  # well-formed but not a preset


def test_custom_color_option_is_not_applied_directly():
    draft = EmbedDraft()
    before = draft.color
    assert draft.apply_preset_color(CUSTOM_COLOR_VALUE) is False
    assert draft.color == before  # caller opens the HEX modal instead


def test_custom_hex_validation():
    draft = EmbedDraft()
    draft.set_color_hex("#00FF00")
    assert draft.color == 0x00FF00
    assert format_hex(draft.color) == "#00FF00"
    draft.set_color_hex("ff0000")
    assert draft.color == 0xFF0000


@pytest.mark.parametrize("bad", ["", "   ", "#FFF", "GGGGGG", "red", "#1234567"])
def test_custom_hex_invalid(bad):
    draft = EmbedDraft()
    with pytest.raises(ValueError):
        draft.set_color_hex(bad)


@pytest.mark.parametrize(
    "bad",
    [
        "ftp://example.com/a.png",
        "example.com/a.png",
        "javascript:alert(1)",
        "https://",
        "ただの文字列",
    ],
)
def test_invalid_image_url_rejected(bad):
    draft = EmbedDraft()
    with pytest.raises(ValueError):
        draft.set_image_url(bad)
    assert draft.image_url is None


def test_image_url_set_and_clear():
    draft = EmbedDraft()
    draft.set_image_url("https://example.com/a.png")
    assert draft.image_url == "https://example.com/a.png"
    draft.set_image_url("")
    assert draft.image_url is None
    assert draft.build_embed().image.url is None
