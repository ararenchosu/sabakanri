"""Embed construction helpers."""

from __future__ import annotations

import discord

from config.defaults import DEFAULT_EMBED_COLOR


def make_embed(
    title: str,
    description: str | None = None,
    *,
    color: int = DEFAULT_EMBED_COLOR,
) -> discord.Embed:
    """Build a plain embed with the bot's default colour."""
    embed = discord.Embed(title=title, description=description, color=color)
    return embed
