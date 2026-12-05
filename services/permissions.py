"""Permission checks.

Pure functions over a member-like object exposing
``guild_permissions`` (a ``discord.Permissions``) and ``roles``; this
keeps them unit-testable without a live guild.
"""

from __future__ import annotations

from typing import Protocol


class MemberLike(Protocol):
    """Structural type for anything permission checks accept."""

    id: int
    guild_permissions: object
    roles: list


def is_admin(member: MemberLike) -> bool:
    """True when the member has the Administrator permission."""
    perms = member.guild_permissions
    return bool(getattr(perms, "administrator", False))


def has_mod_permission(member: MemberLike, mod_role_id: int | None = None) -> bool:
    """True for admins, moderators, or holders of the mod role.

    A member counts as moderation staff when they are an administrator
    or hold any of: moderate_members / kick_members / ban_members.
    When *mod_role_id* is configured, holding that role also qualifies.
    """
    if is_admin(member):
        return True
    perms = member.guild_permissions
    if any(
        bool(getattr(perms, flag, False))
        for flag in ("moderate_members", "kick_members", "ban_members")
    ):
        return True
    if mod_role_id:
        return any(getattr(r, "id", None) == mod_role_id for r in member.roles)
    return False
