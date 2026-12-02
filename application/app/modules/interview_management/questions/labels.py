"""Option wording that shuffling would break."""

import re

# "A) ", "a. ", "B: " or "(C) " followed by the option itself.
LABEL = re.compile(r"\s*(?:\(([A-Da-d])\)|([A-Da-d])[).:])\s+(\S.*)", re.DOTALL)
# Options that name other options, by position or by letter. Letters count only as capitals.
REFERENCE = re.compile(
    r"(?i:\b(?:all|none|any|both|neither|one) of (?:the )?(?:above|below|these|those|other (?:options|answers))\b"
    r"|\ball (?:the )?above\b|\b(?:options|answers) (?:above|below)\b)"
    r"|\b(?:[Bb]oth|[Nn]either|[Oo]ptions?|[Aa]nswers?)\s+\(?[A-D]\b"
    r"|\b[A-D]\)?\s+(?:and|or|nor|&)\s+\(?[A-D]\b")


def without_labels(options: list[str]) -> list[str]:
    """The options without their labels, only when all four carry A, B, C and D in order."""
    found = [LABEL.match(option) for option in options]
    if len(options) != 4 or not all(found) or "".join((m[1] or m[2]).upper() for m in found) != "ABCD":
        return list(options)
    return [m[3].strip() for m in found]


def keeps_order(options: list[str]) -> bool:
    """Whether the options only make sense in the order they were written."""
    return any(REFERENCE.search(option) for option in options)
