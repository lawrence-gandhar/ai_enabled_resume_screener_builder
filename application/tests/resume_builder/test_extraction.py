import asyncio

from app.modules.resume_builder.people.extractor import Extractor
from app.modules.resume_builder.people.models import Person
from tests.resume_builder.fakes import FakeModel, pdf
from tests.resume_builder.replies import reply

TEXT = ("Asha Rao\nASHA@Example.com\nBackend developer\n\nDeveloper at Acme Ltd, 2020 to 2023\n"
        "Built Python services for payment reporting\n\nBSc Computing, City College\n\nLanguages\nHindi")


def read(answer, text=TEXT, part_size=10_000):
    model = FakeModel(lambda schema, prompt: answer(prompt) if callable(answer) else answer)
    found, unverified = asyncio.run(Extractor(model, lambda: part_size).read(text))
    return found, unverified, model


def test_an_invented_skill_is_dropped_and_reported():
    found, unverified, _ = read({"skills": [{"name": "Python"}, {"name": "Rust", "category": "Systems"}]})
    assert [s.name for s in found.skills] == ["Python"]
    assert "Skill: Rust" in unverified


def test_the_email_is_lower_cased():
    found, _, _ = read({"name": "Asha Rao", "email": "ASHA@Example.com"})
    assert found.email == "asha@example.com" and found.name == "Asha Rao"


def test_supported_details_are_kept():
    found, unverified, _ = read({
        "headline": "Backend developer",
        "experience": [{"title": "Developer", "employer": "Acme Ltd", "start": "2020", "end": "2023",
                        "highlights": ["Built Python services for payment reporting", "Managed forty engineers"]}],
        "education": [{"qualification": "BSc Computing", "institution": "City College", "year": "1999"}],
        "sections": [{"heading": "Languages", "entries": ["Hindi", "Klingon"]}]})
    [job] = found.experience
    assert job.highlights == ["Built Python services for payment reporting"] and job.end == "2023"
    assert found.education[0].year == "" and found.sections[0].entries == ["Hindi"]
    assert found.headline == "Backend developer"
    assert any("Klingon" in item for item in unverified) and any("forty" in item for item in unverified)


def test_a_job_at_an_invented_employer_is_dropped():
    found, unverified, _ = read({"experience": [{"title": "Developer", "employer": "Initech"}]})
    assert found.experience == [] and "Experience: Developer at Initech" in unverified


def test_a_long_cv_is_read_in_parts_and_combined():
    text = "\n\n".join(["Python " * 12, "filler " * 12, "Kubernetes and Python " * 4])

    def answer(prompt):
        return {"skills": [{"name": s} for s in ("Python", "Kubernetes") if s in prompt]}

    found, _, model = read(answer, text, part_size=100)
    assert len(model.prompts) == 3
    assert sorted(s.name for s in found.skills) == ["Kubernetes", "Python"]


def test_a_cv_with_nothing_readable_fails_and_creates_no_person(run, world):
    world.model.reply = lambda schema, prompt: {"name": "Nobody Here", "skills": [{"name": "Rust"}]}

    async def scenario(s):
        resume = await s.resumes.upload("admin", "a.pdf", pdf("Some text with no useful details at all"))
        await s.run_job("ingest", resume.id)
        return await s.resumes.get(resume.id), await s.repository.find(Person)

    resume, people = run(scenario)
    assert (resume.status, resume.error_code) == ("failed", "nothing_read") and people == []


def test_ingest_saves_what_was_read(run, world):
    world.model.reply = reply

    async def scenario(s):
        resume = await s.resumes.upload("admin", "a.pdf", pdf("Asha Rao", "asha@example.com", "Python work"))
        await s.run_job("ingest", resume.id)
        return await s.resumes.get(resume.id)

    resume = run(scenario)
    assert resume.status == "ready" and [k["name"] for k in resume.extracted["skills"]] == ["Python"]
    assert (resume.candidate_name, resume.candidate_email) == ("Asha Rao", "asha@example.com")
    assert resume.unverified == []
