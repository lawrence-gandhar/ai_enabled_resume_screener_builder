from types import SimpleNamespace

import pytest

from app.modules.resume_builder.matching.criteria import criteria_of
from app.modules.resume_builder.matching.cv_text import render
from app.modules.resume_builder.matching.database import combine, cv_verdicts
from app.modules.resume_builder.matching.scoring import Verdict, score
from app.modules.resume_builder.people.keys import criterion_key
from app.modules.resume_builder.people.schema import Extraction


def must(text: str) -> dict:
    return {"kind": "must", "text": text}


def test_spelling_does_not_change_a_criterion():
    assert criterion_key("REST APIs") == criterion_key("rest-apis")


@pytest.mark.parametrize(("first", "second"), [
    ("2.5 years", "25 years"), ("C", "C++"), ("C++", "C#"), ("Java", "JavaScript")])
def test_different_criteria_stay_different(first, second):
    assert criterion_key(first) != criterion_key(second)


def test_only_a_whole_skill_meets_a_criterion():
    assert cv_verdicts([must("Java")], ["JavaScript"], {})[0].verdict == "not_checked"
    [found] = cv_verdicts([must("react js")], ["React.js"], {})
    assert (found.verdict, found.quote) == ("met", "React.js")


def test_a_saved_answer_is_used_when_no_skill_matches():
    answers = {criterion_key("Leads teams"): SimpleNamespace(verdict="partial", quote="led two people")}
    found = cv_verdicts([must("leads teams"), {"kind": "nice", "text": "Docker"}], [], answers)
    assert found == [Verdict("leads teams", "must", "partial", "led two people"),
                     Verdict("Docker", "nice", "not_checked")]


@pytest.mark.parametrize(("first", "second", "expected", "unchecked"), [
    ("not_met", "met", "met", 0), ("partial", "not_checked", "partial", 0),
    ("not_met", "not_checked", "not_checked", 1), ("not_met", "not_met", "not_met", 0)])
def test_combined_takes_the_best_answer(first, second, expected, unchecked):
    criteria = [must("Python")]
    per_cv = [[Verdict("Python", "must", value, f"q-{value}")] for value in (first, second)]
    [found], count = combine(criteria, per_cv, [])
    assert (found.verdict, count) == (expected, unchecked)
    assert found.quote == f"q-{expected}"


def test_a_profile_skill_meets_a_combined_criterion():
    [found], count = combine([must("Python")], [[Verdict("Python", "must", "not_met")]], ["python"])
    assert (found.verdict, found.quote, count) == ("met", "python", 0)


def test_not_checked_adds_nothing_to_the_score():
    assert score([Verdict("a", "must", "met"), Verdict("b", "must", "not_checked")]) == 6


def test_cv_text_lists_the_stored_facts_without_the_person():
    found = Extraction(
        name="Asha Rao", email="asha@example.com", phone="+91 98765 43210", location="Pune",
        links=["github.com/asha"], headline="Developer", summary="Asha Rao builds services.",
        skills=[{"name": "Python", "years": "5 years"}],
        experience=[{"title": "Engineer", "employer": "Acme", "start": "2020", "end": "2024",
                     "highlights": ["Built payment APIs"]}],
        education=[{"qualification": "BSc", "institution": "Pune University", "year": "2019"}],
        certifications=[{"name": "CKA"}], projects=[{"name": "Ledger", "technologies": ["Go"]}],
        sections=[{"heading": "Languages", "entries": ["Hindi"]}])
    text = render(found, found.name)
    lines = text.splitlines()
    for line in ("Developer", "Skill: Python (5 years)", "Experience: Engineer, Acme, 2020 to 2024",
                 "Built payment APIs", "Education: BSc, Pune University, 2019", "Certification: CKA",
                 "Project: Ledger", "Technologies: Go", "Languages: Hindi"):
        assert line in lines
    for private in ("Asha", "example.com", "98765", "Pune\n", "github"):
        assert private not in text


def test_the_years_criterion_means_the_same_everywhere():
    requirement = SimpleNamespace(must_have=["Python"], nice_to_have=["SQL"], min_years=3)
    assert criteria_of(requirement) == [
        must("Python"), must("At least 3 years of work experience"), {"kind": "nice", "text": "SQL"}]
