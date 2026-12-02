import pytest
from ai_kit.errors import Rejected

from app.modules.settings.fields import FIELDS, KEY_FIELDS, validate

GOOD = {
    "gateway_url": "http://gateway:8000",
    "chat_key": "",
    "embed_key": "",
    "chat_model": "chat",
    "embed_model": "embed",
    "timeout": "60",
    "context_size": "8192",
    "max_upload_mb": "10",
    "max_pages": "20",
    "interview_max_pages": "300",
    "portal_url": "http://portal:8001",
}
NUMBERS = [f for f in FIELDS if f.kind == "int"]


def test_field_order_and_sections():
    assert [f.name for f in FIELDS] == list(GOOD)
    assert {f.section for f in FIELDS} == {"api", "files", "portal"}
    assert KEY_FIELDS == ("chat_key", "embed_key")


def test_good_form_is_cleaned():
    assert validate(GOOD) == GOOD


@pytest.mark.parametrize("field", NUMBERS, ids=lambda f: f.name)
def test_limits_are_enforced(field):
    for value, ok in ((field.low - 1, False), (field.low, True), (field.high, True), (field.high + 1, False)):
        form = {**GOOD, field.name: str(value)}
        if ok:
            assert validate(form)[field.name] == str(value)
        else:
            with pytest.raises(Rejected) as err:
                validate(form)
            assert list(err.value.errors) == [field.name]


@pytest.mark.parametrize("name", ["gateway_url", "portal_url"])
@pytest.mark.parametrize("value", ["ftp://x", "x", ""])
def test_address_must_be_http_or_https(name, value):
    with pytest.raises(Rejected) as err:
        validate({**GOOD, name: value})
    assert name in err.value.errors


def test_trailing_slash_is_removed():
    out = validate({**GOOD, "gateway_url": " http://g:1/ ", "portal_url": "https://p/"})
    assert out["gateway_url"] == "http://g:1"
    assert out["portal_url"] == "https://p"


@pytest.mark.parametrize("name", ["chat_model", "embed_model"])
def test_models_must_not_be_blank_when_given_empty_form_values(name):
    for value in ("", "   "):
        with pytest.raises(Rejected) as err:
            validate({**GOOD, name: value})
        assert name in err.value.errors


def test_numbers_must_be_whole_numbers():
    with pytest.raises(Rejected) as err:
        validate({**GOOD, "timeout": "abc"})
    assert "timeout" in err.value.errors


def test_every_bad_field_is_reported_at_once():
    form = {**GOOD, "gateway_url": "x", "chat_model": "", "timeout": "1", "max_pages": "0"}
    with pytest.raises(Rejected) as err:
        validate(form)
    assert set(err.value.errors) == {"gateway_url", "chat_model", "timeout", "max_pages"}
    assert all(err.value.errors.values())
