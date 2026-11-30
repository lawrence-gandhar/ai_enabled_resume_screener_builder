"""Removes who a person is before their resume is judged."""

import re

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_LINK = re.compile(r"(?:https?://|www\.|(?:linkedin|github)\.com/)\S+", re.IGNORECASE)
_NUMBER = re.compile(r"\+?\d[\d ().-]{7,}\d")


def redact(text: str, name: str = "") -> str:
    text = _LINK.sub("[link]", _EMAIL.sub("[email]", text))
    # Nine digits or more is a phone number; fewer keeps ranges such as 2019 - 2024.
    text = _NUMBER.sub(lambda m: "[phone]" if sum(c.isdigit() for c in m.group()) >= 9 else m.group(), text)
    for part in (p for p in re.split(r"\W+", name) if len(p) > 1):
        text = re.sub(rf"(?<!\w){re.escape(part)}(?!\w)", "[name]", text, flags=re.IGNORECASE)
    return text
