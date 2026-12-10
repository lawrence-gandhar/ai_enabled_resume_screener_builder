"""Fetching a profile from IEMS: what is asked, what is made of the answer, and how failures are named."""

import asyncio

import httpx
import pytest
from service_kit.db import Base, create_engine_and_sessions
from sqlalchemy import select

from app.modules.resume_builder.people.iems import CONFIDENTIAL, SOURCE, IemsClient, IemsError, read
from app.modules.resume_builder.people.models import Person, PersonExperience, PersonSkill
from app.modules.resume_builder.people.repository import PeopleRepository
from app.modules.resume_builder.people.service import PeopleService

DATA = {
    "profile": {"completion_percentage": 100, "status": "complete"},
    "personal_information": {"full_name": "Diwakar Ojha", "email": "d@x.com", "designation": "Programmer Analyst",
                             "department": {"id": 1, "name": "PHP"}, "total_experience_months": 56},
    "professional_summary": "Dynamic programmer.\n        Expertise in Laravel\n        Strong with SQL",
    "departments_and_technologies": [{"department": "PHP", "technologies": [{"name": "Laravel"}, {"name": "CakePHP"}]}],
    "technical_skills": {"primary_skills": ["MERN Stack"], "frameworks_and_libraries": ["Laravel"], "databases": ["MySQL"]},
    "certifications": [{"name": "Claude Code in Action", "issued_by": "Anthropic", "issue_date": "2026-05-02"}],
    "projects": [{"name": "REDA", "domain": "Web", "roles": ["Tester"], "first_assigned": "2026-05-01",
                  "last_assigned": "2026-05-01", "project_technologies": ["Laravel", "Django"]}],
    "professional_experience": [
        {"designation": "Programmer Analyst", "company_name": "Dotsquares", "location": "Jaipur", "start_date": "2022-04-02",
         "end_date": None, "is_current": True, "confidential": False, "responsibilities": ["Review code"]},
        {"designation": "Developer", "company_name": "Old Co", "start_date": "2019-01-01", "end_date": "2022-03-01",
         "is_current": False, "confidential": True, "responsibilities": []}],
}


def test_the_iems_data_becomes_profile_fields_and_rows_by_kind():
    found = read(DATA)
    assert found.fields == {"name": "Diwakar Ojha", "headline": "Programmer Analyst · PHP", "location": "Jaipur",
                            "summary": "Dynamic programmer.\nExpertise in Laravel\nStrong with SQL"}
    skills = {(s["name"], s["category"]) for s in found.items["skill"]}
    assert {("MERN Stack", "Primary"), ("MySQL", "Databases"), ("CakePHP", "PHP")} <= skills
    assert found.items["certification"] == [{"name": "Claude Code in Action", "issuer": "Anthropic", "year": "2026-05-02"}]
    [project] = found.items["project"]
    assert project["highlights"] == ["Role: Tester", "Assigned 2026-05-01"] and project["technologies"] == ["Laravel", "Django"]
    current, previous = found.items["experience"]
    assert current["end"] == "Present" and previous["end"] == "2022-03-01" and found.confidential_employers == {"Old Co"}
    assert {"heading": SOURCE, "entry": "Total experience: 4 years 8 months"} in found.items["section"]


def test_a_profile_with_nothing_in_it_gives_empty_rows_and_no_fields_to_overwrite():
    found = read({"personal_information": {"email": "x@x.com"}})
    assert found.fields == {} and all(rows == [] for rows in found.items.values())


def client(handler, **kwargs) -> IemsClient:
    return IemsClient("http://iems.test/", "secret-key", transport=httpx.MockTransport(handler), **kwargs)


def ask(handler):
    return asyncio.run(client(handler).profile(" D@x.com "))


def test_the_request_names_the_email_and_carries_the_key_as_a_bearer_token():
    seen = {}

    def handler(request):
        seen.update(url=str(request.url), auth=request.headers["authorization"], accept=request.headers["accept"])
        return httpx.Response(200, json={"success": True, "data": DATA})

    assert ask(handler) == DATA
    assert seen == {"url": "http://iems.test/api/v1/user-professional-profile?email=D%40x.com",
                    "auth": "Bearer secret-key", "accept": "application/json"}


@pytest.mark.parametrize(("status", "code"), [(401, "iems_unauthorized"), (404, "iems_not_found"), (422, "iems_invalid"),
                                              (429, "iems_rate_limited"), (503, "iems_disabled"), (500, "iems_unavailable")])
def test_each_iems_failure_has_its_own_code(status, code):
    with pytest.raises(IemsError) as failed:
        ask(lambda request: httpx.Response(status, json={"success": False}))
    assert failed.value.code == code


def test_a_maintenance_page_a_dropped_connection_and_a_missing_setup_are_not_taken_for_success():
    with pytest.raises(IemsError) as html:
        ask(lambda request: httpx.Response(200, text="<html>maintenance</html>", headers={"content-type": "text/html"}))

    def drop(request):
        raise httpx.ConnectError("down")

    with pytest.raises(IemsError) as down:
        ask(drop)
    with pytest.raises(IemsError) as unset:
        asyncio.run(IemsClient("", "").profile("a@x.com"))
    assert (html.value.code, down.value.code, unset.value.code) == ("iems_unavailable", "iems_unavailable", "iems_not_configured")


class Audit:
    async def record(self, *args, **kwargs):
        pass


def test_a_fetch_adds_iems_rows_keeps_cv_rows_replaces_its_own_and_locks_the_fields_it_set(tmp_path):
    async def scenario():
        engine, sessions = create_engine_and_sessions(f"sqlite+aiosqlite:///{tmp_path}/i.db")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        repository = PeopleRepository(sessions)
        async with sessions.begin() as session:
            person = Person(name="old name", email="d@x.com")
            session.add(person)
            await session.flush()
            session.add(PersonSkill(person_id=person.id, origin="cv", key="laravel", name="Laravel"))  # from a CV
        changed = []
        payload = {"data": DATA}
        service = PeopleService(repository, None, Audit(), client(lambda r: httpx.Response(200, json={"success": True, **payload})),
                                lambda person_id: changed.append(person_id) or asyncio.sleep(0))
        fetched = await service.fetch_profile("admin", person.id)
        added = fetched.rows
        async with sessions() as session:
            skills = {s.name: s.added_by for s in await session.scalars(select(PersonSkill))}
            row = await session.scalar(select(PersonExperience).where(PersonExperience.employer == "Old Co"))
            stored = await session.get(Person, person.id)
        first = (added, skills, row.added_by, stored.name, sorted(stored.locked), changed == [person.id])
        payload["data"] = {**DATA, "technical_skills": {"databases": ["MySQL"]}, "departments_and_technologies": []}
        await service.fetch_profile("admin", person.id)  # the person left Laravel and MERN behind in IEMS
        async with sessions() as session:
            after = {s.name for s in await session.scalars(select(PersonSkill))}
        await engine.dispose()
        return first, after

    first, after = asyncio.run(scenario())
    added, skills, previous_employer, name, locked, notified = first
    assert skills["Laravel"] == "" and skills["MERN Stack"] == SOURCE and skills["CakePHP"] == SOURCE  # CV row left as it was
    assert previous_employer == CONFIDENTIAL and name == "Diwakar Ojha" and notified
    assert locked == ["headline", "location", "name", "summary"] and added == 10  # 3 skills, 2 jobs, 1 certification, 1 project, 3 details: the CV's Laravel is not added again
    assert after == {"Laravel", "MySQL"}  # replaced: only the CV's Laravel and the new MySQL remain


def test_a_person_without_an_email_cannot_be_looked_up(tmp_path):
    async def scenario():
        engine, sessions = create_engine_and_sessions(f"sqlite+aiosqlite:///{tmp_path}/n.db")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        async with sessions.begin() as session:
            person = Person(name="Cleo")
            session.add(person)
        service = PeopleService(PeopleRepository(sessions), None, Audit(), client(lambda r: httpx.Response(200)))
        with pytest.raises(IemsError) as failed:
            await service.fetch_profile("admin", person.id)
        await engine.dispose()
        return failed.value.code

    assert asyncio.run(scenario()) == "iems_no_email"


PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 20


def test_a_photo_must_be_a_small_real_picture_and_no_key_is_sent_for_it():
    seen = {}

    def good(request):
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(200, content=PNG, headers={"content-type": "image/png"})

    assert asyncio.run(client(good).photo("http://iems.test/photo?sig=1")) == PNG and seen["auth"] is None
    for bad in (httpx.Response(404), httpx.Response(200, content=b"<html>not a picture</html>"),
                httpx.Response(200, content=PNG + b"x" * (5 * 1024 * 1024))):
        with pytest.raises(IemsError) as failed:
            asyncio.run(client(lambda request, bad=bad: bad).photo("http://iems.test/photo"))
        assert failed.value.code == "iems_photo"


def test_the_photo_link_and_the_employee_id_are_read_and_a_missing_photo_gives_no_link():
    with_photo = {**DATA, "personal_information": {**DATA["personal_information"], "user_id": 175,
                  "profile_photo": {"available": True, "url": "http://iems.test/photo?sig=1"}}}
    found = read(with_photo)
    assert found.photo_url == "http://iems.test/photo?sig=1"
    assert {"heading": SOURCE, "entry": "IEMS employee ID: 175"} in found.items["section"]
    assert read({**DATA, "personal_information": {**DATA["personal_information"], "profile_photo": {"available": False, "url": None}}}).photo_url == ""


def test_a_fetch_saves_the_photo_replaces_it_on_the_next_fetch_and_removes_it_when_iems_has_none(tmp_path):
    from ai_kit.files import FileStore

    async def scenario():
        engine, sessions = create_engine_and_sessions(f"sqlite+aiosqlite:///{tmp_path}/ph.db")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        async with sessions.begin() as session:
            person = Person(name="Dee", email="d@x.com")
            session.add(person)
        picture = {"bytes": PNG, "available": True}

        def handler(request):
            if "photo" in request.url.path:
                return httpx.Response(200, content=picture["bytes"]) if picture["bytes"] else httpx.Response(500)
            info = {**DATA["personal_information"], "profile_photo": {"available": picture["available"], "url": "http://iems.test/photo"}}
            return httpx.Response(200, json={"success": True, "data": {**DATA, "personal_information": info}})

        photos = FileStore(tmp_path / "photos", suffix="")
        service = PeopleService(PeopleRepository(sessions), None, Audit(), client(handler), None, photos)
        results = [(await service.fetch_profile("admin", person.id)).photo, service.photo(person.id)[1]]
        picture["bytes"] = None  # the download fails: the profile is still filled and the old picture stays
        results += [(await service.fetch_profile("admin", person.id)).photo, service.photo(person.id) is not None]
        picture["available"] = False  # IEMS has no photo any more
        results += [(await service.fetch_profile("admin", person.id)).photo, service.photo(person.id)]
        await engine.dispose()
        return results

    assert asyncio.run(scenario()) == ["saved", "image/png", "failed", True, "none", None]


def test_the_whole_iems_profile_is_kept_once_per_person_without_the_expiring_photo_link(tmp_path):
    from app.modules.resume_builder.people.iems import kept_copy

    with_link = {**DATA, "personal_information": {**DATA["personal_information"],
                 "profile_photo": {"available": True, "url": "http://iems.test/photo?signature=abc", "expires_in_seconds": 900}}}
    copy = kept_copy(with_link)
    assert copy["personal_information"]["profile_photo"] == {"available": True, "url": None, "expires_in_seconds": 900}
    assert copy["projects"] == DATA["projects"] and with_link["personal_information"]["profile_photo"]["url"]  # the original is untouched

    async def scenario():
        engine, sessions = create_engine_and_sessions(f"sqlite+aiosqlite:///{tmp_path}/k.db")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        async with sessions.begin() as session:
            person = Person(name="Dee", email="d@x.com")
            session.add(person)
        repository = PeopleRepository(sessions)
        reply = {"data": with_link}
        service = PeopleService(repository, None, Audit(), client(lambda r: httpx.Response(200, json={"success": True, **reply})))
        assert await service.iems_profile(person.id) is None  # nothing fetched yet
        await service.fetch_profile("admin", person.id)
        first = await service.iems_profile(person.id)
        reply["data"] = {**with_link, "professional_summary": "Changed in IEMS."}
        await service.fetch_profile("admin", person.id)
        second = await service.iems_profile(person.id)
        await repository.delete(person.id)
        gone = await service.iems_profile(person.id)
        await engine.dispose()
        return first, second, gone

    first, second, gone = asyncio.run(scenario())
    assert first.data["projects"] == DATA["projects"] and first.data["certifications"] == DATA["certifications"]
    assert first.data["personal_information"]["profile_photo"]["url"] is None
    assert second.data["professional_summary"] == "Changed in IEMS." and second.id == first.id  # replaced, not added
    assert gone is None  # deleting the person deletes it too
