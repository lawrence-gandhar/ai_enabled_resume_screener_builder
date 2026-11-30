import base64
import binascii

from pydantic import Field, SecretStr, field_validator
from service_kit.config import ServiceSettings, required


class DataManagementSettings(ServiceSettings):
    encryption_key: SecretStr
    encryption_key_id: str
    db_connect_timeout: int = Field(10, ge=1, le=120)
    # Comma separated. Empty allows any host except the application's own database.
    allowed_db_hosts: str = ""

    @field_validator("encryption_key", "encryption_key_id")
    @classmethod
    def _encryption_present(cls, value):
        return required(value)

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
