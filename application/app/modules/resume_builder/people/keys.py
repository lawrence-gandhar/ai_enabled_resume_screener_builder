"""How two spellings of the same thing are recognised."""

import unicodedata


def skill_key(text: str) -> str:
    """Case, spacing and punctuation are ignored; + and # are kept so C, C++ and C# differ."""
    folded = unicodedata.normalize("NFKC", text).casefold()
    return "".join(c for c in folded if c.isalnum() or c in "+#")
