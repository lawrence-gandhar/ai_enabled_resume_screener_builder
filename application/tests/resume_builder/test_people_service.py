import pytest
from service_kit.errors import AppError

from app.modules.resume_builder.models import Resume
from app.modules.resume_builder.people.kinds import KINDS
from app.modules.resume_builder.people.models import Person
from tests.resume_builder.test_profile import cv, skills, upload


async def two_cvs(s, world):
    one = await upload(s, world, cv("Asha Rao", "asha@example.com", "", "Python"))
    two = await upload(s, world, cv("Asha Rao", "asha@example.com", "", "Docker"))
    return one, two


def test_a_profile_holds_every_kind_and_the_files(run, world):
    async def scenario(s):
        one, _ = await two_cvs(s, world)
        return await s.people.profile(one.person_id), await s.people.list()

    profile, [person] = run(scenario)
    assert set(profile.items) == set(KINDS) and len(profile.resumes) == 2
    assert profile.person.id == person.id and sorted(r.name for r in profile.items["skill"]) == ["Docker", "Python"]


def test_deleting_one_cv_removes_only_what_it_alone_supported(run, world):
    async def scenario(s):
        one, two = await two_cvs(s, world)
        await s.resumes.delete("admin", two.id)
        return sorted(await skills(s, one.person_id)), await s.repository.find(Person)

    found, people = run(scenario)
    assert found == ["Python"] and len(people) == 1


def test_a_person_with_no_cvs_left_stays(run, world):
    async def scenario(s):
        one = await upload(s, world, cv("Asha Rao", "asha@example.com", "", "Python"))
        await s.resumes.delete("admin", one.id)
        return await skills(s, one.person_id), await s.people.get(one.person_id)

    found, person = run(scenario)
    assert found == {} and person.email == "asha@example.com"


def test_deleting_a_person_removes_everything(run, world):
    async def scenario(s):
        one, two = await two_cvs(s, world)
        await s.people.delete("admin", one.person_id)
        with pytest.raises(AppError):
            await s.people.get(one.person_id)
        rows = [row for kind in KINDS.values() for row in await s.repository.find(kind.table)]
        events = await s.audit.recent(20)
        return rows, await s.repository.find(Resume), world.vectors.count(one.id) + world.vectors.count(two.id), events

    rows, resumes, vectors, events = run(scenario)
    assert rows == [] and resumes == [] and vectors == 0
    assert not list(world.settings.files_path.glob("*"))
    assert "person.delete" in {e.action for e in events}


def test_a_late_job_for_a_deleted_person_creates_nothing(run, world):
    async def scenario(s):
        one = await upload(s, world, cv("Asha Rao", "asha@example.com", "", "Python"))
        await s.repository.change(Resume, one.id, extracted=None)
        await s.resumes.analyze("admin", [one.id])
        await s.people.delete("admin", one.person_id)
        await s.run_job("ingest", one.id)
        return await s.repository.find(Person)

    assert run(scenario) == []


def test_reading_a_migrated_cv_again_fills_the_same_person(run, world):
    async def scenario(s):
        one = await upload(s, world, cv("Asha Rao", "asha@example.com", "", "Python"))
        await s.repository.change(Resume, one.id, extracted=None)
        await s.profiles.rebuild(one.person_id)
        emptied = await skills(s, one.person_id)
        await s.resumes.analyze("admin", [one.id])
        await s.run_job("ingest", one.id)
        return emptied, await s.resumes.get(one.id), one.person_id, await s.repository.find(Person)

    emptied, again, person_id, people = run(scenario)
    assert emptied == {} and again.person_id == person_id and len(people) == 1
