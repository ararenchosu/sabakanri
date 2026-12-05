"""Default settings, feature registry and constants.

Every feature belongs to exactly one category.  Feature ON/OFF state is
stored per guild in the database; the values here are only the defaults
used for a guild that has never changed them.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Feature:
    """One toggleable feature."""

    key: str
    name: str
    category: str
    description: str
    default_enabled: bool = True


# Category key -> display name (order matters for menus).
CATEGORIES: dict[str, str] = {
    "moderation": "運営",
    "foundation": "土台",
}

FEATURES: tuple[Feature, ...] = (
    Feature("warnings", "警告管理", "moderation", "警告の追加・一覧・削除（ケース管理）"),
    Feature("timeout", "タイムアウト", "moderation", "メンバーを一定時間タイムアウトする"),
    Feature("kick", "キック", "moderation", "メンバーをサーバーからキックする"),
    Feature("ban", "バン", "moderation", "メンバーのバンとバン解除"),
    Feature("audit_log", "監査ログ", "moderation", "運営操作をDBに記録する"),
    Feature("embed_post", "埋め込み投稿", "foundation", "/埋め込み投稿 でEmbedを投稿する"),
    Feature("embed_schedule", "埋め込み定期再投稿", "moderation", "登録したEmbedを毎日複数時刻に自動で再投稿する"),
    Feature("info_panel", "案内パネル", "foundation", "カテゴリ案内用の常設パネル"),
)

FEATURES_BY_KEY: dict[str, Feature] = {f.key: f for f in FEATURES}

# Free-form per-guild settings (key -> default value, stored as text).
DEFAULT_SETTINGS: dict[str, str] = {
    "audit_log_channel_id": "",  # empty = DB only, no channel post
    "mod_role_id": "",  # empty = administrators only for moderation
}

DEFAULT_EMBED_COLOR = 0x5865F2

# Guilds that remove the bot keep their data for this many days so a
# re-invite restores the previous configuration.  See
# database.repositories.GuildPresenceRepository.
DATA_RETENTION_DAYS = 30
