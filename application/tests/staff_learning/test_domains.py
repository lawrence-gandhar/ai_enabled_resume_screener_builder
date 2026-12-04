import pytest
from ai_kit.errors import Rejected
from service_kit.errors import AppError, ErrorCode
from sqlalchemy import text

from tests.resume_builder.test_migrations import database, migrate  # noqa: F401


def test_every_requirement_is_a_domain(run):
    async def scenario(s):
        found = await s.domains.all()
        assert [(d.key, d.name, d.kind, d.requirement_ids) for d in found] == [
            ("req:a", "Role a", "requirement", ("a",)), ("req:b", "Role b", "requirement", ("b",)),
            ("req:c", "Role c", "requirement", ("c",))]
        assert (await s.domains.find("req:b")).name == "Role b"
        assert await s.domains.find("req:zzz") is None and await s.domains.find("sub:zzz") is None

    run(scenario)


def test_create_rejects_blank_and_duplicate_names(run):
    async def scenario(s):
        for bad in ("", "   "):
            with pytest.raises(Rejected) as blank:
                await s.domains.create("admin", {"name": bad})
            assert "name" in blank.value.errors
        await s.domains.create("admin", {"name": "Backend", "description": "Servers"})
        with pytest.raises(Rejected) as duplicate:
            await s.domains.create("admin", {"name": " backend "})
        assert "name" in duplicate.value.errors
        other = await s.domains.create("admin", {"name": "Data"})
        with pytest.raises(Rejected):
            await s.domains.rename("admin", other.key, {"name": "BACKEND"})
        renamed = await s.domains.rename("admin", other.key, {"name": "Data", "description": "SQL"})
        assert renamed.description == "SQL"

    run(scenario)


def test_subject_groups_requirements_and_a_requirement_can_be_in_many(run):
    async def scenario(s):
        one = await s.domains.create("admin", {"name": "Backend"})
        two = await s.domains.create("admin", {"name": "Data"})
        assert one.key.startswith("sub:") and one.kind == "subject" and one.requirement_ids == ()
        await s.domains.set_tests("admin", one.key, ["a", "b", "a"])
        await s.domains.set_tests("admin", two.key, ["b"])
        found = {d.name: d.requirement_ids for d in await s.domains.all() if d.kind == "subject"}
        assert found == {"Backend": ("a", "b"), "Data": ("b",)}
        assert [d.kind for d in await s.domains.all()] == ["requirement"] * 3 + ["subject"] * 2
        await s.domains.set_tests("admin", one.key, ["c"])
        assert (await s.domains.find(one.key)).requirement_ids == ("c",)
        with pytest.raises(Rejected):
            await s.domains.set_tests("admin", one.key, ["nope"])

    run(scenario)


def test_delete_subject_keeps_tests_and_attempts(run):
    async def scenario(s):
        async with s.sessions.begin() as session:  # another module's table, stood in for here
            await session.execute(text("CREATE TABLE stand_in_attempt (id TEXT)"))
            await session.execute(text("INSERT INTO stand_in_attempt VALUES ('x'), ('y')"))
        subject = await s.domains.create("admin", {"name": "Backend"})
        await s.domains.set_tests("admin", subject.key, ["a", "b"])
        await s.domains.delete("admin", subject.key)
        assert await s.domains.find(subject.key) is None
        assert len(await s.domains.all()) == 3
        async with s.sessions() as session:
            assert (await session.execute(text("SELECT count(*) FROM stand_in_attempt"))).scalar_one() == 2
            assert (await session.execute(text("SELECT count(*) FROM staff_domain_test"))).scalar_one() == 0
        assert len(s.requirements.items) == 3
        with pytest.raises(AppError) as missing:
            await s.domains.delete("admin", subject.key)
        assert missing.value.code == ErrorCode.NOT_FOUND

    run(scenario)


def test_requirement_domains_cannot_be_deleted_or_renamed(run):
    async def scenario(s):
        for call in (s.domains.delete("admin", "req:a"), s.domains.rename("admin", "req:a", {"name": "New"}),
                     s.domains.set_tests("admin", "req:a", ["b"])):
            with pytest.raises(AppError) as refused:
                await call
            assert refused.value.code == ErrorCode.REQUEST_REJECTED
        assert (await s.domains.find("req:a")).name == "Role a"

    run(scenario)


def test_deleted_requirement_drops_out_of_a_subject(run):
    async def scenario(s):
        subject = await s.domains.create("admin", {"name": "Backend"})
        await s.domains.set_tests("admin", subject.key, ["a", "b"])
        s.requirements.items = [r for r in s.requirements.items if r.id != "a"]
        assert (await s.domains.find(subject.key)).requirement_ids == ("b",)
        assert await s.domains.find("req:a") is None
        assert [d.key for d in await s.domains.all()][:2] == ["req:b", "req:c"]

    run(scenario)


def test_0017_up_and_down(database):  # noqa: F811
    migrate("0016")
    migrate("0017")
    with database.begin() as connection:
        connection.execute(text(
            "INSERT INTO staff_domain (id, name, description, created_at, updated_at) "
            "VALUES ('d', 'Backend', '', '2026-01-01 00:00:00', '2026-01-01 00:00:00')"))
        connection.execute(text("INSERT INTO staff_domain_test (id, domain_id, requirement_id) VALUES ('t', 'd', 'r')"))
        connection.execute(text(
            "INSERT INTO staff_document_visible (id, document_id, created_at) VALUES ('v', 'doc', '2026-01-01 00:00:00')"))
    migrate("head")
    migrate("0016", down=True)
    with database.connect() as connection:
        tables = {row[0] for row in connection.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}
    assert not {"staff_domain", "staff_domain_test", "staff_document_visible"} & tables
