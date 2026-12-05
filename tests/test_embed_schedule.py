"""Embed schedules: parse_times, is_due, repository, migration v2."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from conftest import run
from cogs.embed_post import is_due, parse_times, run_key_for
from database.db import MIGRATIONS, SCHEMA_VERSION, Database
from database.repositories import EmbedScheduleRepository

GUILD_A = 111111111111111111
GUILD_B = 222222222222222222
CHANNEL = 555555555555555555
ADMIN = 444444444444444444

EMBED_JSON = '{"title": "お知らせ", "description": "本文", "color": 5793266}'

JST = timezone(timedelta(hours=9))


# -- parse_times ------------------------------------------------------


def test_parse_times_single():
    assert parse_times("07:00") == ["07:00"]


def test_parse_times_multiple_sorted_and_normalised():
    assert parse_times("21:00, 7:05,12:30") == ["07:05", "12:30", "21:00"]


def test_parse_times_japanese_separator():
    assert parse_times("07:00、12:00") == ["07:00", "12:00"]


def test_parse_times_dedupes():
    assert parse_times("07:00, 07:00, 7:00") == ["07:00"]


def test_parse_times_exactly_five_ok():
    assert parse_times("01:00,02:00,03:00,04:00,05:00") == [
        "01:00", "02:00", "03:00", "04:00", "05:00",
    ]


@pytest.mark.parametrize(
    "bad",
    [
        "7時",          # not HH:MM at all
        "07-00",        # wrong separator
        "07:0",         # minute must be two digits
        "0700",         # missing colon
        "07:00,",       # trailing comma -> empty entry
        "abc",
        "07:00, xyz",
    ],
)
def test_parse_times_invalid_format(bad):
    with pytest.raises(ValueError):
        parse_times(bad)


@pytest.mark.parametrize("bad", ["24:00", "25:30", "12:60", "00:99"])
def test_parse_times_out_of_range(bad):
    with pytest.raises(ValueError):
        parse_times(bad)


def test_parse_times_too_many():
    with pytest.raises(ValueError):
        parse_times("01:00,02:00,03:00,04:00,05:00,06:00")


@pytest.mark.parametrize("bad", ["", "   "])
def test_parse_times_empty(bad):
    with pytest.raises(ValueError):
        parse_times(bad)


# -- is_due -----------------------------------------------------------


def _jst(day: int, hhmm: str) -> datetime:
    hour, minute = (int(p) for p in hhmm.split(":"))
    return datetime(2026, 12, day, hour, minute, tzinfo=JST)


def test_is_due_at_registered_time():
    now = _jst(5, "07:00")
    assert is_due(["07:00", "21:00"], now, None) is True


def test_is_due_not_at_other_time():
    now = _jst(5, "07:01")
    assert is_due(["07:00"], now, None) is False


def test_is_due_already_run_this_minute():
    now = _jst(5, "07:00")
    assert is_due(["07:00"], now, run_key_for(now)) is False


def test_is_due_run_yesterday_does_not_block_today():
    now = _jst(5, "07:00")
    yesterday_key = run_key_for(_jst(4, "07:00"))
    assert yesterday_key != run_key_for(now)
    assert is_due(["07:00"], now, yesterday_key) is True


def test_is_due_accepts_tuple_times():
    now = _jst(5, "21:00")
    assert is_due(("07:00", "21:00"), now, "2026-12-05:07:00") is True


# -- repository -------------------------------------------------------


def test_schedule_create_and_get(db):
    repo = EmbedScheduleRepository(db)
    created = run(
        repo.create(GUILD_A, CHANNEL, EMBED_JSON, ["07:00", "21:00"], ADMIN)
    )
    assert created.id >= 1
    assert created.guild_id == GUILD_A
    assert created.channel_id == CHANNEL
    assert created.message_id is None
    assert created.times == ("07:00", "21:00")
    assert created.enabled is True
    assert created.created_by == ADMIN
    assert created.last_run_key is None
    assert created.embed_dict()["title"] == "お知らせ"

    fetched = run(repo.get(GUILD_A, created.id))
    assert fetched == created


def test_schedule_guild_isolation(db):
    repo = EmbedScheduleRepository(db)
    a = run(repo.create(GUILD_A, CHANNEL, EMBED_JSON, ["07:00"], ADMIN))
    b = run(repo.create(GUILD_B, CHANNEL, EMBED_JSON, ["08:00"], ADMIN))

    assert run(repo.get(GUILD_B, a.id)) is None
    assert [s.id for s in run(repo.list_for_guild(GUILD_A))] == [a.id]
    assert [s.id for s in run(repo.list_for_guild(GUILD_B))] == [b.id]

    # Cross-guild writes must not touch the other guild's row.
    assert run(repo.update_times(GUILD_B, a.id, ["09:00"])) is False
    assert run(repo.get(GUILD_A, a.id)).times == ("07:00",)
    assert run(repo.delete(GUILD_B, a.id)) is False
    assert run(repo.get(GUILD_A, a.id)) is not None


def test_schedule_update_times_and_run(db):
    repo = EmbedScheduleRepository(db)
    s = run(repo.create(GUILD_A, CHANNEL, EMBED_JSON, ["07:00"], ADMIN))
    assert run(repo.update_times(GUILD_A, s.id, ["12:00", "21:00"])) is True
    assert run(repo.get(GUILD_A, s.id)).times == ("12:00", "21:00")

    assert run(repo.update_run(GUILD_A, s.id, 999888)) is True
    after = run(repo.get(GUILD_A, s.id))
    assert after.message_id == 999888
    assert after.last_run_key is None  # untouched when not given

    assert run(repo.update_run(GUILD_A, s.id, 111222, "2026-12-05:12:00"))
    after = run(repo.get(GUILD_A, s.id))
    assert after.message_id == 111222
    assert after.last_run_key == "2026-12-05:12:00"


def test_schedule_delete(db):
    repo = EmbedScheduleRepository(db)
    s = run(repo.create(GUILD_A, CHANNEL, EMBED_JSON, ["07:00"], ADMIN))
    assert run(repo.delete(GUILD_A, s.id)) is True
    assert run(repo.get(GUILD_A, s.id)) is None
    assert run(repo.delete(GUILD_A, s.id)) is False


def test_schedule_list_all_enabled(db):
    repo = EmbedScheduleRepository(db)
    run(repo.create(GUILD_A, CHANNEL, EMBED_JSON, ["07:00"], ADMIN))
    run(repo.create(GUILD_B, CHANNEL, EMBED_JSON, ["08:00"], ADMIN))
    all_enabled = run(repo.list_all_enabled())
    assert {s.guild_id for s in all_enabled} == {GUILD_A, GUILD_B}


# -- migration v1 -> v2 -----------------------------------------------


def test_migration_v1_to_v2_keeps_existing_data(tmp_path):
    """A v1 database upgrades to v2 without losing v1 rows."""
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE schema_version (version INTEGER NOT NULL)"
    )
    for statement in MIGRATIONS[1]:
        conn.execute(statement)
    conn.execute("INSERT INTO schema_version (version) VALUES (1)")
    conn.execute(
        "INSERT INTO warnings "
        "(guild_id, case_id, user_id, moderator_id, reason, created_at) "
        "VALUES (?, 1, ?, ?, 'spam', '2026-12-01T00:00:00+00:00')",
        (GUILD_A, 333, ADMIN),
    )
    conn.commit()
    conn.close()

    database = Database(path)
    run(database.connect())
    try:
        assert run(database.schema_version()) == SCHEMA_VERSION == 2
        # v1 data survived the upgrade.
        from database.repositories import WarningRepository

        warnings = run(WarningRepository(database).list_warnings(GUILD_A, 333))
        assert [w.reason for w in warnings] == ["spam"]
        # And the new table is fully usable.
        repo = EmbedScheduleRepository(database)
        created = run(
            repo.create(GUILD_A, CHANNEL, EMBED_JSON, ["07:00"], ADMIN)
        )
        assert run(repo.get(GUILD_A, created.id)) == created
    finally:
        run(database.close())
