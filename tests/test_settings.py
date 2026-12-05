"""Settings service: defaults, toggles and unknown-key errors."""

from __future__ import annotations

import pytest

from conftest import run
from database.repositories import SettingsRepository
from services.settings import SettingsService

GUILD_A = 111
GUILD_B = 222


@pytest.fixture()
def service(db):
    return SettingsService(SettingsRepository(db))


def test_feature_defaults(service):
    # All Stage 1 features default to ON.
    assert run(service.is_feature_enabled(GUILD_A, "warnings")) is True
    assert run(service.is_feature_enabled(GUILD_A, "embed_post")) is True


def test_toggle_is_per_guild(service):
    assert run(service.toggle_feature(GUILD_A, "warnings")) is False
    assert run(service.is_feature_enabled(GUILD_A, "warnings")) is False
    # Guild B is unaffected.
    assert run(service.is_feature_enabled(GUILD_B, "warnings")) is True
    assert run(service.toggle_feature(GUILD_A, "warnings")) is True


def test_setting_default_and_override(service):
    assert run(service.get(GUILD_A, "mod_role_id")) == ""
    run(service.set(GUILD_A, "mod_role_id", "12345"))
    assert run(service.get(GUILD_A, "mod_role_id")) == "12345"
    assert run(service.get(GUILD_B, "mod_role_id")) == ""


def test_unknown_keys_rejected(service):
    with pytest.raises(KeyError):
        run(service.is_feature_enabled(GUILD_A, "no_such_feature"))
    with pytest.raises(KeyError):
        run(service.set(GUILD_A, "no_such_setting", "x"))
