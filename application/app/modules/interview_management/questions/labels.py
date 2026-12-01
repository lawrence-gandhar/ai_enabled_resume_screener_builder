"""Option labels a model writes into the text, which would be wrong once the options are shuffled."""

import re

# "A) ", "a. ", "B: " or "(C) " followed by the option itself.
LABEL = re.compile(r"\s*(?:\(([A-Da-d])\)|([A-Da-d])[).:])\s+(\S.*)", re.DOTALL)


def without_labels(options: list[str]) -> list[str]:
    """The options without their labels, only when all four carry A, B, C and D in order."""
    found = [LABEL.match(option) for option in options]
    if len(options) != 4 or not all(found) or "".join((m[1] or m[2]).upper() for m in found) != "ABCD":
        return list(options)
    return [m[3].strip() for m in found]
