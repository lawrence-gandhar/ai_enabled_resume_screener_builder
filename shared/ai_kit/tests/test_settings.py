import pytest
from pydantic import ValidationError

from ai_kit.settings import AISettings

REQUIRED = {"admin_username": "a", "admin_password": "p", "secret_key": "s" * 40, "database_url": "d",
            "redis_url": "r"}


def test_files_may_be_up_to_100_mb_which_is_the_default():
    assert AISettings(**REQUIRED).max_upload_mb == 100
    assert AISettings(**REQUIRED, max_upload_mb=100).max_upload_mb == 100
    with pytest.raises(ValidationError):
        AISettings(**REQUIRED, max_upload_mb=101)
