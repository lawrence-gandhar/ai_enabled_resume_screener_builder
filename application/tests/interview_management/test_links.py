import pytest
from service_kit.errors import AppError

from app.module import RequirementInfo
from app.modules.interview_management.documents.links import LinkService
from tests.resume_builder.fakes import pdf


class Requirements:
    def __init__(self, *ids):
        self.items = [RequirementInfo(i, f"Role {i}", "", ("Python",), (), 7) for i in ids]

    async def list(self):
        return list(self.items)

    async def find(self, requirement_id):
        return next((r for r in self.items if r.id == requirement_id), None)


@pytest.fixture
def linked(run):
    """Run a scenario with a link service, requirements a and b, and two documents."""
    def runner(scenario):
        async def prepared(s):
            requirements = Requirements("a", "b")
            links = LinkService(s.repository, requirements, s.audit)
            one = await s.documents.upload("admin", "one.pdf", pdf("The first document about Python services."))
            two = await s.documents.upload("admin", "two.pdf", pdf("The second document about SQL databases."))
            return await scenario(links, requirements, one.id, two.id, s)

        return run(prepared)

    return runner


def titles(found, document_id):
    return [r.id for r in found.get(document_id, [])]


def test_one_document_serves_many_requirements_and_the_reverse(linked):
    async def scenario(links, requirements, one, two, s):
        await links.set_for_document("admin", one, ["a", "b"], ["a", "b"])
        await links.set_for_requirement("admin", "a", [one, two], [one, two])
        return await links.by_document(), await links.by_requirement(), one, two

    by_document, by_requirement, one, two = linked(scenario)
    assert titles(by_document, one) == ["a", "b"] and titles(by_document, two) == ["a"]
    assert by_requirement == {"a": {one, two}, "b": {one}}


def test_saving_changes_only_what_was_shown(linked):
    async def scenario(links, requirements, one, two, s):
        await links.set_for_document("admin", one, ["a", "b"], ["a", "b"])
        await links.set_for_document("admin", one, ["a"], [])
        first = await links.by_document()
        await links.set_for_requirement("admin", "b", [two], [two])
        return first, await links.by_requirement(), one, two

    first, by_requirement, one, two = linked(scenario)
    assert titles(first, one) == ["b"] and by_requirement == {"b": {one, two}}


def test_unknown_ids_are_ignored(linked):
    async def scenario(links, requirements, one, two, s):
        await links.set_for_document("admin", one, ["a", "gone"], ["a", "gone", "b"])  # b was not shown
        await links.set_for_requirement("admin", "a", [two, "missing"], [two, "missing"])
        return await links.by_requirement(), one, two

    by_requirement, one, two = linked(scenario)
    assert by_requirement == {"a": {one, two}}


def test_only_a_change_is_recorded(linked):
    async def scenario(links, requirements, one, two, s):
        await links.set_for_document("admin", one, ["a"], ["a"])
        await links.set_for_document("admin", one, ["a"], ["a"])
        return [e for e in await s.audit.recent(50, 0) if e.action == "document.link"]

    [event] = linked(scenario)
    assert event.target == "one.pdf"


def test_a_deleted_requirement_disappears(linked):
    async def scenario(links, requirements, one, two, s):
        await links.set_for_document("admin", one, ["a", "b"], ["a", "b"])
        requirements.items.pop(0)
        with pytest.raises(AppError) as missing:
            await links.set_for_requirement("admin", "a", [two], [two])
        return await links.by_document(), await links.by_requirement(), missing.value.status_code, one

    by_document, by_requirement, status, one = linked(scenario)
    assert titles(by_document, one) == ["b"] and set(by_requirement) == {"b"} and status == 404


def test_a_missing_document_cannot_be_linked(linked):
    async def scenario(links, requirements, one, two, s):
        with pytest.raises(AppError) as missing:
            await links.set_for_document("admin", "0" * 32, ["a"], ["a"])
        return missing.value.status_code

    assert linked(scenario) == 404
