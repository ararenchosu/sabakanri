"""Guild settings service: defaults merged with stored overrides."""

from __future__ import annotations

from config.defaults import DEFAULT_SETTINGS, FEATURES_BY_KEY
from database.repositories import SettingsRepository


class SettingsService:
    """Reads/writes per-guild settings and feature toggles."""

    def __init__(self, repo: SettingsRepository) -> None:
        self._repo = repo

    async def get(self, guild_id: int, key: str) -> str:
        """Return a setting, falling back to the built-in default."""
        default = DEFAULT_SETTINGS.get(key, "")
        return await self._repo.get_setting(guild_id, key, default)

    async def set(self, guild_id: int, key: str, value: str) -> None:
        """Store a setting for one guild."""
        if key not in DEFAULT_SETTINGS:
            raise KeyError(f"unknown setting: {key}")
        await self._repo.set_setting(guild_id, key, value)

    async def is_feature_enabled(self, guild_id: int, feature: str) -> bool:
        """Return the effective toggle: stored value or the default."""
        if feature not in FEATURES_BY_KEY:
            raise KeyError(f"unknown feature: {feature}")
        stored = await self._repo.get_feature_enabled(guild_id, feature)
        if stored is None:
            return FEATURES_BY_KEY[feature].default_enabled
        return stored

    async def set_feature_enabled(
        self, guild_id: int, feature: str, enabled: bool
    ) -> None:
        """Store a feature toggle for one guild."""
        if feature not in FEATURES_BY_KEY:
            raise KeyError(f"unknown feature: {feature}")
        await self._repo.set_feature_enabled(guild_id, feature, enabled)

    async def toggle_feature(self, guild_id: int, feature: str) -> bool:
        """Flip a feature toggle and return the new state."""
        new_value = not await self.is_feature_enabled(guild_id, feature)
        await self.set_feature_enabled(guild_id, feature, new_value)
        return new_value
