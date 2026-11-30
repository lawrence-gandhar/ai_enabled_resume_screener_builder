import base64

import pytest


@pytest.fixture
def settings_values() -> dict:
    return {
        "environment": "test",
        "admin_username": "admin",
        "admin_password": "correct-horse-battery",
        "secret_key": "s" * 40,
        "encryption_key": base64.b64encode(b"k" * 32).decode(),
        "encryption_key_id": "key-1",
        "database_url": "sqlite+aiosqlite:///:memory:",
        "redis_url": "redis://localhost:6379/0",
        "cookie_secure": False,
    }
