from ai_kit.quotes import quote_found
import pytest

TEXT = "Asha Rao\nasha.rao@example.com +91 98765 43210\nBuilt   Python services,\n2019 - 2024 at Acme Ltd."


@pytest.mark.parametrize(("quote", "found"), [
    ("built python services", True), ("“Built Python services”", True), ("services, 2019 - 2024", True),
    ("led a team of ten", False), ("", False), ("a", False), ("ython serv", False),
])
def test_quote_must_appear_as_whole_words(quote, found):
    assert quote_found(quote, TEXT) is found
