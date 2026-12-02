"""Who takes which requirement's test, and the link each one is given."""

import pytest
from service_kit.errors import AppError

from app.config import ConfigError, load_settings
from app.modules.interview_management.participants.assignments import AssignmentService
from tests.interview_management.test_links import Requirements


@pytest.fixture
def assigned(run, settings_values):
    """Run a scenario with requirements a and b, and participants Asha and Ben."""
    def runner(scenario):
        async def prepared(s):
            requirements = Requirements("a", "b")
            settings = load_settings(**settings_values)
            service = AssignmentService(s.repository, requirements, s.audit, settings)
            people = [await s.participants.create(
                "admin", {"name": name, "username": name.lower() + "1", "kind": "staff", "password": ""})
                for name in ("Ben", "Asha")]
            ben, asha = (row.id for row, _ in people)
            return await scenario(service, requirements, asha, ben, s)

        return run(prepared)

    return runner


async def names(service, requirement_id):
    return [p.name for _, p in await service.for_requirement(requirement_id)]


def test_saving_changes_only_the_shown_participants(assigned):
    async def scenario(service, requirements, asha, ben, s):
        await service.set_for_requirement("admin", "a", [asha, ben, "ghost"], [ben, asha, "ghost"])
        assert await names(service, "a") == ["Asha", "Ben"] and await names(service, "b") == []
        await service.set_for_requirement("admin", "a", [asha], [])
        assert await names(service, "a") == ["Ben"]
        assert await service.counts() == {"a": 1}
        events = [e for e in await s.audit.recent(10) if e.action == "participant.assign"]
        assert len(events) == 2 and events[0].target == "Role a"

    assigned(scenario)


def test_an_unchanged_assignment_keeps_its_link(assigned):
    async def scenario(service, requirements, asha, ben, s):
        await service.set_for_requirement("admin", "a", [asha], [asha])
        first = (await service.for_requirement("a"))[0][0].id
        await service.set_for_requirement("admin", "a", [asha, ben], [asha, ben])
        assert first in [a.id for a, _ in await service.for_requirement("a")]
        assert len([e for e in await s.audit.recent(10) if e.action == "participant.assign"]) == 2
        await service.set_for_requirement("admin", "a", [asha, ben], [asha, ben])
        assert len([e for e in await s.audit.recent(10) if e.action == "participant.assign"]) == 2

    assigned(scenario)


def test_a_deleted_requirement_is_hidden_from_its_participants(assigned):
    async def scenario(service, requirements, asha, ben, s):
        await service.set_for_requirement("admin", "a", [asha], [asha])
        await service.set_for_requirement("admin", "b", [asha], [asha])
        found = await service.for_participant(asha)
        assert [r.id for _, r in found] == ["b", "a"]  # newest assignment first
        gone = next(a.id for a, r in found if r.id == "a")
        requirements.items = [r for r in requirements.items if r.id != "a"]
        assert [r.id for _, r in await service.for_participant(asha)] == ["b"]
        assert await service.open(asha, gone) is None and await service.counts() == {"b": 1}
        with pytest.raises(AppError, match="That requirement no longer exists"):
            await service.set_for_requirement("admin", "a", [ben], [ben])

    assigned(scenario)


def test_open_refuses_another_participants_assignment(assigned):
    async def scenario(service, requirements, asha, ben, s):
        await service.set_for_requirement("admin", "a", [asha], [asha])
        link = (await service.for_requirement("a"))[0][0].id
        assert (await service.open(asha, link)).title == "Role a"
        assert await service.open(ben, link) is None and await service.open(asha, "nothing") is None

    assigned(scenario)


@pytest.mark.parametrize("address", ["tests.example", "ftp://tests.example", "https://", "javascript:alert(1)"])
def test_an_unusable_portal_address_stops_start_up(settings_values, address):
    with pytest.raises(ConfigError, match="portal_url"):
        load_settings(**settings_values, portal_url=address)
