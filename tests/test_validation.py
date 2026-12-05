"""Validation helpers: colours and URLs, incl. boundary values."""

from __future__ import annotations

import pytest

from utils.validation import is_valid_http_url, parse_color


def test_parse_color_valid():
    assert parse_color("#FF0000", 0) == 0xFF0000
    assert parse_color("00ff00", 0) == 0x00FF00
    assert parse_color("#000000", 9) == 0


def test_parse_color_empty_uses_default():
    assert parse_color("", 123) == 123
    assert parse_color(None, 123) == 123
    assert parse_color("   ", 123) == 123


@pytest.mark.parametrize(
    "bad", ["#FFF", "GGGGGG", "#1234567", "red", "#12 456"]
)
def test_parse_color_invalid(bad):
    with pytest.raises(ValueError):
        parse_color(bad, 0)


def test_is_valid_http_url():
    assert is_valid_http_url("https://example.com/a.png") is True
    assert is_valid_http_url("http://example.com") is True
    assert is_valid_http_url("ftp://example.com") is False
    assert is_valid_http_url("example.com") is False
    assert is_valid_http_url("") is False
    assert is_valid_http_url(None) is False
