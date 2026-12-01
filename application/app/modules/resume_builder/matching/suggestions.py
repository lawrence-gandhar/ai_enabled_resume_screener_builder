"""Likely matches for a choosing list, from what is stored. No score is shown and no model is called."""

from collections.abc import Mapping
from dataclasses import dataclass

from app.modules.resume_builder.matching.criteria import criteria_of
from app.modules.resume_builder.matching.database import cv_verdicts
from app.modules.resume_builder.matching.ratings import skills_of
from app.modules.resume_builder.matching.scoring import score
from app.modules.resume_builder.models import Requirement, Resume
from app.modules.resume_builder.people.keys import criterion_key


@dataclass(frozen=True)
class Suggestion:
    value: str  # what ticking it posts
    title: str
    detail: str
    met: list[str]  # criteria already known to be met
    to_ask: int  # criteria the model would be asked


def _suggest(value: str, title: str, detail: str, requirement: Requirement, resume: Resume,
             answers: Mapping[str, object]) -> tuple[int, Suggestion]:
    verdicts = cv_verdicts(criteria_of(requirement), skills_of(resume), answers)
    met = [v.criterion for v in verdicts if v.verdict == "met"]
    asked = {criterion_key(v.criterion) for v in verdicts if v.verdict == "not_checked"}
    return score(verdicts), Suggestion(value, title, detail, met, len(asked))


def _ordered(found: list[tuple[int, Suggestion]]) -> list[Suggestion]:
    """Best known match first; equal ones keep the order given."""
    return [suggestion for _, suggestion in sorted(found, key=lambda item: -item[0])]


def cvs_for(requirement: Requirement, resumes: list[Resume], answers: Mapping[str, Mapping[str, object]],
            names: Mapping[str, str]) -> list[Suggestion]:
    """CVs for one requirement; give them newest first."""
    return _ordered([_suggest(r.id, names.get(r.person_id, r.display_name), r.filename, requirement, r,
                              answers[r.id]) for r in resumes])


def requirements_for(resume: Resume, requirements: list[Requirement],
                     answers: Mapping[str, object]) -> list[Suggestion]:
    """Requirements for one CV; give them newest first."""
    return _ordered([_suggest(r.id, r.title, r.description[:120], r, resume, answers) for r in requirements])
