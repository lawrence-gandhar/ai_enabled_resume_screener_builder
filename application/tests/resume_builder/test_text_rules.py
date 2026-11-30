import pytest

from app.modules.resume_builder.cv.grounding import ground
from app.modules.resume_builder.cv.schema import CVContent
from app.modules.resume_builder.matching.evidence import quote_found
from app.modules.resume_builder.matching.redaction import redact
from app.modules.resume_builder.matching.scoring import Verdict, score
from app.modules.resume_builder.resumes.chunking import split


def test_chunks_cover_all_text_within_size():
    text = "\n\n".join(f"Paragraph {i} " + "word " * 60 for i in range(12))
    chunks = split(text, size=500, overlap=80)
    assert all(0 < len(c) <= 500 for c in chunks)
    assert all(any(f"Paragraph {i} " in c for c in chunks) for i in range(12))


def test_one_very_long_line_is_split_and_blank_text_gives_nothing():
    assert all(len(c) <= 500 for c in split("x" * 3000, size=500, overlap=50))
    assert split("   \n\n ") == []


@pytest.mark.parametrize(("verdicts", "expected"), [
    ([("must", "met"), ("nice", "met")], 10),
    ([("must", "not_met"), ("nice", "not_met")], 1),
    ([("must", "met"), ("nice", "not_met")], 8),   # 3/4 -> 1 + round(6.75)
    ([("must", "not_met"), ("nice", "met")], 3),   # 1/4 -> 1 + round(2.25)
    ([("must", "partial")], 6),                    # 0.5 -> 1 + round-half-up(4.5)
    ([], 1),
])
def test_score_formula(verdicts, expected):
    assert score([Verdict(kind, kind, verdict) for kind, verdict in verdicts]) == expected


RESUME = "Asha Rao\nasha.rao@example.com +91 98765 43210\nBuilt   Python services,\n2019 - 2024 at Acme Ltd."


@pytest.mark.parametrize(("quote", "found"), [
    ("built python services", True), ("“Built Python services”", True), ("services, 2019 - 2024", True),
    ("led a team of ten", False), ("", False), ("a", False), ("ython serv", False),
])
def test_quote_must_appear_as_whole_words(quote, found):
    assert quote_found(quote, RESUME) is found


def test_contact_details_are_removed_but_dates_stay():
    clean = redact(RESUME + " https://github.com/asha Rao", "Asha Rao")
    for secret in ("Asha", "Rao", "example.com", "98765", "github"):
        assert secret not in clean
    assert "2019 - 2024" in clean and "Python" in clean and "Acme" in clean


SOURCE = ("Asha Rao. Senior Developer at Acme Ltd, Jan 2019 - Mar 2024. Built payment services in Python "
          "handling 2000 requests. Skills: Python, SQL. BSc Computer Science, Pune University, 2018.")


def cv(**changes) -> CVContent:
    values = dict(
        headline="Senior Developer", summary="Developer who built payment services in Python.",
        skills=["Python", "SQL"],
        experience=[dict(title="Senior Developer", employer="Acme Ltd", start="Jan 2019", end="Mar 2024",
                         highlights=["Built payment services in Python handling 2000 requests"])],
        education=[dict(qualification="BSc Computer Science", institution="Pune University", year="2018")],
        certifications=[])
    return CVContent.model_validate(values | changes)


def test_supported_facts_are_kept():
    content, removed = ground(cv(), SOURCE)
    assert content == cv() and removed == []


def test_invented_facts_are_removed_and_listed():
    invented = cv(
        headline="Chief Architect", skills=["Python", "Kubernetes"], certifications=["AWS Architect"],
        experience=[
            dict(title="Senior Developer", employer="Acme Ltd", start="Jan 2015", end="Mar 2024",
                 highlights=["Built payment services in Python handling 9000 requests",
                             "Managed global marketing budgets and hiring"]),
            dict(title="CTO", employer="Globex", start="", end="", highlights=[])],
        education=[dict(qualification="PhD Physics", institution="MIT", year="2018")],
        summary="Developer with 15 years of experience.")
    content, removed = ground(invented, SOURCE)
    assert content.headline == "" and content.summary == "" and content.skills == ["Python"]
    assert content.certifications == [] and content.education == []
    [job] = content.experience
    assert job.start == "" and job.end == "Mar 2024" and job.highlights == []
    text = " | ".join(removed)
    for thing in ("Chief Architect", "Kubernetes", "AWS Architect", "Globex", "PhD Physics", "9000", "Jan 2015", "15 years"):
        assert thing in text
