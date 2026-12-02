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


def test_cvs_analyzed_at_once_defaults_to_2_and_stays_between_1_and_32():
    assert AISettings(**REQUIRED).analysis_concurrency == 2
    assert AISettings(**REQUIRED, analysis_concurrency=32).analysis_concurrency == 32
    for bad in (0, 33):
        with pytest.raises(ValidationError):
            AISettings(**REQUIRED, analysis_concurrency=bad)
