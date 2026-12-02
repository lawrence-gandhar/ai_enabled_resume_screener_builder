"""Whether words a model quotes are really in the text it was given."""

import re
import unicodedata


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    text = re.sub(r"[\"'“”‘’]", "", text)
    return " ".join(text.split())


def quote_found(quote: str, text: str) -> bool:
    """Whether the words really appear, whole, in the text."""
    wanted = normalise(quote).strip(" .,;:-")
    if len(wanted) < 2:
        return False
    return re.search(rf"(?<!\w){re.escape(wanted)}(?!\w)", normalise(text)) is not None
