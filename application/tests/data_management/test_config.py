import base64

import pytest

from app.config import ConfigError, load_settings


def test_valid_values_load(settings_values):
    settings = load_settings(**settings_values)
    assert settings.admin_username == "admin"
    assert "correct-horse" not in repr(settings)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("admin_username", ""),
        ("admin_password", "change-me-please-now"),
        ("secret_key", "x" * 31),
        ("secret_key", "change-me" + "x" * 40),
        ("encryption_key", "not base64 !!"),
        ("encryption_key", base64.b64encode(b"k" * 16).decode()),
        ("database_url", "postgresql+psycopg://u:change-me@postgres/db"),
    ],
)
def test_unsafe_value_is_rejected_without_echoing_it(settings_values, field, value):
    settings_values[field] = value
    with pytest.raises(ConfigError) as error:
        load_settings(**settings_values)
    assert field in str(error.value)
    if value:
        assert value not in str(error.value)


def test_admin_password_has_no_minimum_length(settings_values):
    settings_values["admin_password"] = "abc"
    assert load_settings(**settings_values).admin_password.get_secret_value() == "abc"


def test_missing_value_is_rejected(settings_values, monkeypatch):
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    del settings_values["admin_password"]
    with pytest.raises(ConfigError, match="admin_password"):
        load_settings(**settings_values)
