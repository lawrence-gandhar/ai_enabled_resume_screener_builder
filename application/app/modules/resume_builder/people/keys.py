"""How two spellings of the same thing are recognised."""

import hashlib
import re
import unicodedata


def skill_key(text: str) -> str:
    """Case, spacing and punctuation are ignored; + and # are kept so C, C++ and C# differ."""
    folded = unicodedata.normalize("NFKC", text).casefold()
    return "".join(c for c in folded if c.isalnum() or c in "+#")


def criterion_key(text: str) -> str:
    """Matched like a skill, but 2.5 and 25 differ. Hashed, because a criterion may be of any length."""
    parts = re.split(r"(?<=\d)\.(?=\d)", unicodedata.normalize("NFKC", text))
    return hashlib.sha256(".".join(skill_key(part) for part in parts).encode()).hexdigest()
