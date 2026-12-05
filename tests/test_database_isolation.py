"""Guild isolation: data written for guild A must never leak to B."""

from __future__ import annotations

from conftest import run
from database.db import SCHEMA_VERSION
from database.repositories import (
    AuditRepository,
    GuildPresenceRepository,
    SettingsRepository,
    WarningRepository,
)

GUILD_A = 111111111111111111
GUILD_B = 222222222222222222
USER = 333333333333333333
MOD = 444444444444444444


def test_schema_version_applied(db):
    assert run(db.schema_version()) == SCHEMA_VERSION


def test_warnings_are_guild_isolated(db):
    repo = WarningRepository(db)
    run(repo.add_warning(GUILD_A, USER, MOD, "spam"))
    run(repo.add_warning(GUILD_A, USER, MOD, "abuse"))
    run(repo.add_warning(GUILD_B, USER, MOD, "other guild"))

    a = run(repo.list_warnings(GUILD_A, USER))
    b = run(repo.list_warnings(GUILD_B, USER))
    assert [w.case_id for w in a] == [1, 2]
    assert [w.reason for w in b] == ["other guild"]
    # Case ids are numbered per guild, not globally.
    assert b[0].case_id == 1


def test_warning_remove_does_not_cross_guilds(db):
    repo = WarningRepository(db)
    run(repo.add_warning(GUILD_A, USER, MOD, "a"))
    run(repo.add_warning(GUILD_B, USER, MOD, "b"))
    assert run(repo.remove_warning(GUILD_A, 1)) is True
    assert run(repo.count_warnings(GUILD_A, USER)) == 0
    assert run(repo.count_warnings(GUILD_B, USER)) == 1
    assert run(repo.remove_warning(GUILD_A, 99)) is False


def test_settings_are_guild_isolated(db):
    repo = SettingsRepository(db)
    run(repo.set_setting(GUILD_A, "mod_role_id", "999"))
    assert run(repo.get_setting(GUILD_A, "mod_role_id")) == "999"
    assert run(repo.get_setting(GUILD_B, "mod_role_id", "")) == ""


def test_audit_log_is_guild_isolated(db):
    repo = AuditRepository(db)
    run(repo.add_entry(GUILD_A, MOD, "member.kick", USER, "reason=x"))
    run(repo.add_entry(GUILD_B, MOD, "member.ban", USER, ""))
    a_entries = run(repo.list_entries(GUILD_A))
    b_entries = run(repo.list_entries(GUILD_B))
    assert [e.action for e in a_entries] == ["member.kick"]
    assert [e.action for e in b_entries] == ["member.ban"]


def test_presence_retention(db):
    repo = GuildPresenceRepository(db)
    assert run(repo.left_at(GUILD_A)) is None
    assert run(repo.is_retention_expired(GUILD_A, 30)) is False
    run(repo.mark_left(GUILD_A))
    assert run(repo.left_at(GUILD_A)) is not None
    # Just left: not expired yet; a 0-day window would be expired.
    assert run(repo.is_retention_expired(GUILD_A, 30)) is False
    assert run(repo.is_retention_expired(GUILD_A, 0)) is True
    run(repo.mark_joined(GUILD_A))
    assert run(repo.left_at(GUILD_A)) is None
