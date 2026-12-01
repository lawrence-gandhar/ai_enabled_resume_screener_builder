"""The score is computed here, never by the model, so every point can be explained."""

from dataclasses import dataclass

WEIGHTS = {"must": 3, "nice": 1}
VALUES = {"met": 1.0, "partial": 0.5, "not_met": 0.0, "not_checked": 0.0}


@dataclass(frozen=True)
class Verdict:
    criterion: str
    kind: str  # must or nice
    verdict: str  # met, partial, not_met or not_checked
    quote: str = ""


def score(verdicts: list[Verdict]) -> int:
    total = sum(WEIGHTS[v.kind] for v in verdicts)
    if not total:
        return 1
    earned = sum(WEIGHTS[v.kind] * VALUES[v.verdict] for v in verdicts)
    return 1 + int(9 * earned / total + 0.5)
