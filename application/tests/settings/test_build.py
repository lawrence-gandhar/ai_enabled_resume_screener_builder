"""What `build` takes from the application settings, and the real gateway check."""

import asyncio

from ai_kit.llm.live import GatewayConfig

from app.config import load_settings
from app.modules.settings import check_gateway, env_defaults
from app.modules.settings.fields import FIELDS


def test_defaults_hold_every_field_as_text_with_keys_in_plain(settings_values):
    settings = load_settings(**settings_values, llm_url="http://gateway:4000", llm_chat_key="sk-chat",
                             llm_embed_key="sk-embed", llm_timeout=120, max_pages=33)
    defaults = env_defaults(settings)
    assert set(defaults) == {field.name for field in FIELDS}
    assert all(isinstance(value, str) for value in defaults.values())
    assert (defaults["gateway_url"], defaults["chat_key"], defaults["embed_key"]) == (
        "http://gateway:4000", "sk-chat", "sk-embed")
    assert (defaults["timeout"], defaults["max_pages"]) == ("120", "33")


def test_gateway_check_returns_the_error_code():
    unset = GatewayConfig("", "", "", "chat", "embed", 5)
    unreadable = GatewayConfig("http://gateway:4000", "", "", "chat", "embed", 5, keys_unreadable=True)
    assert asyncio.run(check_gateway(unset)) == "model_not_configured"
    assert asyncio.run(check_gateway(unreadable)) == "model_keys_unreadable"
