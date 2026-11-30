"""Service settings, read from the environment. Unsafe values stop start-up."""

import base64
import binascii

from pydantic import Field, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PLACEHOLDER = "change-me"


class ConfigError(Exception):
    """Raised with field names and reasons only, never with values."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", hide_input_in_errors=True)

    environment: str = "production"
    admin_username: str
    admin_password: SecretStr
    secret_key: SecretStr
    encryption_key: SecretStr
    encryption_key_id: str
    database_url: SecretStr
    redis_url: SecretStr
    cookie_secure: bool = True
    db_connect_timeout: int = Field(10, ge=1, le=120)
    # Comma separated. Empty allows any host except the service's own database.
    allowed_db_hosts: str = ""

    @field_validator("environment", "admin_username", "admin_password", "secret_key", "encryption_key",
                     "encryption_key_id", "database_url", "redis_url")
    @classmethod
    def _present_and_not_example(cls, value):
        text = value.get_secret_value() if isinstance(value, SecretStr) else value
        if not text.strip():
            raise ValueError("must not be empty")
        if PLACEHOLDER in text:
            raise ValueError("still set to the example value")
        return value

    @field_validator("secret_key")
    @classmethod
    def _secret_length(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("must be at least 32 characters")
        return value

    @field_validator("encryption_key")
    @classmethod
    def _aes_256_key(cls, value: SecretStr) -> SecretStr:
        try:
            raw = base64.b64decode(value.get_secret_value(), validate=True)
        except (binascii.Error, ValueError):
            raw = b""
        if len(raw) != 32:
            raise ValueError("must be base64 of exactly 32 bytes")
        return value


def load_settings(**overrides) -> Settings:
    try:
        return Settings(**overrides)
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}"
            for item in error.errors(include_input=False, include_url=False)
        )
    # Raised outside the except block so the original error is not chained.
    raise ConfigError(f"Invalid configuration: {problems}")
