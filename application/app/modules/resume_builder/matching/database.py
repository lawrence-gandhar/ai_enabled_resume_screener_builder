"""Verdicts from what is already stored, without the model."""

from collections.abc import Iterable, Mapping

from app.modules.resume_builder.matching.scoring import Verdict
from app.modules.resume_builder.people.keys import criterion_key, skill_key

# Higher wins. "Not met" ranks below "not checked": it is only final once every CV was checked.
RANK = {"met": 3, "partial": 2, "not_checked": 1, "not_met": 0}


def _skill_verdict(criterion: dict, skills: Iterable[str]) -> Verdict | None:
    wanted = skill_key(criterion["text"])
    found = next((name for name in skills if wanted and skill_key(name) == wanted), None)
    return None if found is None else Verdict(criterion["text"], criterion["kind"], "met", found)


def best(verdicts: Iterable[Verdict]) -> Verdict:
    return max(verdicts, key=lambda v: RANK[v.verdict])


def cv_verdicts(criteria: list[dict], skills: list[str], answers: Mapping[str, object]) -> list[Verdict]:
    """One CV: a listed skill, else its saved answer, else not checked."""
    results = []
    for criterion in criteria:
        found = _skill_verdict(criterion, skills)
        if found is None:
            answer = answers.get(criterion_key(criterion["text"]))
            verdict, quote = (answer.verdict, answer.quote) if answer else ("not_checked", "")
            found = Verdict(criterion["text"], criterion["kind"], verdict, quote)
        results.append(found)
    return results


def combine(criteria: list[dict], per_cv: list[list[Verdict]],
            profile_skills: list[str]) -> tuple[list[Verdict], int]:
    """The best answer per criterion over all CVs and the profile. Also counts those not checked."""
    results = []
    for index, criterion in enumerate(criteria):
        found = _skill_verdict(criterion, profile_skills)
        if found is None:
            unchecked = Verdict(criterion["text"], criterion["kind"], "not_checked")
            found = best([cv[index] for cv in per_cv] or [unchecked])
        results.append(found)
    return results, sum(v.verdict == "not_checked" for v in results)
