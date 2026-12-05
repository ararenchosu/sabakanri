"""Permission logic with fake members (no live guild needed)."""

from __future__ import annotations

from dataclasses import dataclass, field

import discord

from services.permissions import has_mod_permission, is_admin


@dataclass
class FakeRole:
    id: int


@dataclass
class FakeMember:
    id: int = 1
    perms: int = 0
    roles: list = field(default_factory=list)

    @property
    def guild_permissions(self) -> discord.Permissions:
        return discord.Permissions(self.perms)


def member_with(*flags: str, roles: list | None = None) -> FakeMember:
    perms = discord.Permissions.none()
    for flag in flags:
        setattr(perms, flag, True)
    return FakeMember(perms=perms.value, roles=roles or [])


def test_plain_member_is_not_admin_or_mod():
    member = member_with()
    assert is_admin(member) is False
    assert has_mod_permission(member) is False


def test_administrator_passes_everything():
    member = member_with("administrator")
    assert is_admin(member) is True
    assert has_mod_permission(member) is True


def test_mod_permissions_pass_mod_check_but_not_admin():
    for flag in ("moderate_members", "kick_members", "ban_members"):
        member = member_with(flag)
        assert is_admin(member) is False
        assert has_mod_permission(member) is True


def test_mod_role_holder_passes_when_configured():
    member = member_with(roles=[FakeRole(id=999)])
    assert has_mod_permission(member, mod_role_id=999) is True
    assert has_mod_permission(member, mod_role_id=123) is False
    assert has_mod_permission(member, mod_role_id=None) is False


def test_unrelated_permission_does_not_pass():
    member = member_with("send_messages", "read_message_history")
    assert has_mod_permission(member) is False
