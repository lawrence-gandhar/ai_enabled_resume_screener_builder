from app.modules.resume_builder.people.keys import skill_key
from app.modules.resume_builder.people.models import Person, PersonExperience, PersonSkill
from tests.resume_builder.fakes import pdf


def cv(name: str, email: str, headline: str, *skills: str) -> dict:
    return {"name": name, "email": email, "headline": headline, "skills": [{"name": s} for s in skills]}


async def upload(s, world, answer: dict):
    """Upload a CV whose text states exactly what `answer` says, and read it."""
    lines = [answer["name"], answer["email"], answer["headline"], *(k["name"] for k in answer["skills"]),
             f"curriculum vitae number {len(world.queue.jobs)}"]
    world.model.reply = lambda schema, prompt: answer
    resume = await s.resumes.upload("admin", "cv.pdf", pdf(*[line for line in lines if line]))
    await s.run_job("ingest", resume.id)
    done = await s.resumes.get(resume.id)
    assert done.status == "ready", done.error_code
    return done


async def skills(s, person_id):
    return {r.name: r for r in await s.repository.find(PersonSkill, PersonSkill.person_id == person_id)}


def test_two_cvs_with_one_email_make_one_person(run, world):
    async def scenario(s):
        one = await upload(s, world, cv("Asha Rao", "asha@example.com", "Developer", "Python", "SQL"))
        two = await upload(s, world, cv("Asha Rao", "ASHA@Example.com", "Lead developer", "Python", "Docker"))
        people = await s.repository.find(Person)
        return one, two, people, await skills(s, one.person_id)

    one, two, [person], found = run(scenario)
    assert one.person_id == two.person_id == person.id
    assert sorted(found) == ["Docker", "Python", "SQL"]
    assert (person.headline, person.email, person.name) == ("Lead developer", "asha@example.com", "Asha Rao")


def test_cvs_without_an_email_stay_separate(run, world):
    async def scenario(s):
        await upload(s, world, cv("Asha Rao", "", "", "Python"))
        await upload(s, world, cv("Asha Rao", "", "", "SQL"))
        return await s.repository.find(Person)

    assert [p.email for p in run(scenario)] == [None, None]


def test_rebuilding_keeps_row_ids(run, world):
    async def scenario(s):
        resume = await upload(s, world, cv("Asha Rao", "asha@example.com", "", "Python"))
        before = (await skills(s, resume.person_id))["Python"].id
        version = (await s.repository.get(Person, resume.person_id)).profile_version
        await s.profiles.rebuild(resume.person_id)
        after = (await skills(s, resume.person_id))["Python"].id
        return before, after, version, (await s.repository.get(Person, resume.person_id)).profile_version

    before, after, version, newer = run(scenario)
    assert before == after and newer == version + 1


def test_a_newer_cv_does_not_undo_a_hidden_or_corrected_skill(run, world):
    async def scenario(s):
        first = await upload(s, world, cv("Asha Rao", "asha@example.com", "", "Python", "Dokcer"))
        found = await skills(s, first.person_id)
        await s.repository.change(PersonSkill, found["Python"].id, hidden=True)
        await s.repository.change(PersonSkill, found["Dokcer"].id, origin="ba", name="Docker",
                                  key=skill_key("Docker"), replaces=skill_key("Dokcer"))
        await upload(s, world, cv("Asha Rao", "asha@example.com", "New", "Python", "Dokcer", "Docker"))
        return await skills(s, first.person_id)

    found = run(scenario)
    assert sorted(found) == ["Docker", "Python"]
    assert found["Python"].hidden and found["Docker"].origin == "ba"


def test_a_corrected_name_survives_a_newer_cv(run, world):
    async def scenario(s):
        first = await upload(s, world, cv("Asha Rao", "asha@example.com", "", "Python"))
        await s.repository.change(Person, first.person_id, name="Asha R. Rao", locked=["name"])
        await upload(s, world, cv("Cara Lim", "asha@example.com", "", "SQL"))
        return await s.repository.get(Person, first.person_id)

    assert run(scenario).name == "Asha R. Rao"


def test_overlong_values_are_cut_to_fit(run, world):
    async def scenario(s):
        title = "Developer " * 40
        resume = await s.resumes.upload("admin", "cv.pdf", pdf(title))
        world.model.reply = lambda schema, prompt: {"experience": [{"title": title.strip()}]}
        await s.run_job("ingest", resume.id)
        return await s.repository.find(PersonExperience)

    [job] = run(scenario)
    assert len(job.title) == 200
