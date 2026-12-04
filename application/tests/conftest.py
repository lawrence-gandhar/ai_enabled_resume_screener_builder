import base64

import pytest


@pytest.fixture
def settings_values(tmp_path) -> dict:
    return {
        "environment": "test",
        "admin_username": "admin",
        "admin_password": "correct-horse-battery",
        "secret_key": "s" * 40,
        "encryption_key": base64.b64encode(b"k" * 32).decode(),
        "encryption_key_id": "key-1",
        "database_url": f"sqlite+aiosqlite:///{tmp_path}/app.db",
        "redis_url": "redis://localhost:6379/0",
        "cookie_secure": False,
        "files_dir": str(tmp_path / "files"),
        "interview_files_dir": str(tmp_path / "interview-files"),
        "academy_files_dir": str(tmp_path / "academy-files"),
    }
