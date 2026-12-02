"""A requirement's test: its settings, and when it can be taken."""

import pytest
from ai_kit.errors import Rejected
from service_kit.errors import AppError

from app.modules.interview_management.exams.setup import SetupService
from app.modules.interview_management.models import Question
from tests.interview_management.test_links import Requirements


def question(requirement_id: str, number: int, status: str = "approved") -> Question:
    return Question(requirement_id=requirement_id, line="Python", text=f"Question {number}?", key=str(number),
                    options=["one", "two", "three", "four"], correct=0, marks=1, status=status, quote="q",
                    passage="p", document_name="guide.pdf")


@pytest.fixture
def prepared(run):
    """Run a scenario with a setup service, requirement a with three approved questions, and one draft."""
    def runner(scenario):
        async def main(s):
            requirements = Requirements("a", "b")
            service = SetupService(s.repository, requirements, s.audit)
            await s.repository.add(*[question("a", n) for n in range(3)], question("a", 9, "draft"))
            return await scenario(service, requirements, s)

        return run(main)

    return runner


def form(**values) -> dict[str, str]:
    return {"question_count": "3", "minutes": "20", "pass_rating": "6"} | values


async def errors(action) -> dict:
    with pytest.raises(Rejected) as refused:
        await action
    return refused.value.errors


def test_defaults_start_from_the_requirement(prepared):
    async def scenario(service, requirements, s):
        found = await service.get("a")
        assert (found.question_count, found.minutes, found.pass_rating, found.is_open) == (10, 30, 7, False)
        assert await service.states() == {} and await service.available("a") is None
        with pytest.raises(AppError, match="That requirement no longer exists"):
            await service.get("gone")

    prepared(scenario)


@pytest.mark.parametrize(("field", "value", "limit"), [
    ("question_count", "0", 50), ("question_count", "51", 50), ("question_count", "2.5", 50),
    ("minutes", "", 180), ("minutes", "181", 180), ("pass_rating", "11", 10), ("pass_rating", "-1", 10),
])
def test_every_setting_is_checked(prepared, field, value, limit):
    async def scenario(service, requirements, s):
        assert await errors(service.save("admin", "a", form(**{field: value}))) == {
            field: f"Enter a whole number from 1 to {limit}."}
        assert await service.states() == {}

    prepared(scenario)


def test_saving_keeps_the_state(prepared):
    async def scenario(service, requirements, s):
        await service.save("admin", "a", form())
        await service.open("admin", "a")
        await service.save("admin", "a", form(minutes="45"))
        found = await service.get("a")
        assert (found.minutes, found.is_open) == (45, True)
        await service.close("admin", "a")
        assert await service.states() == {"a": "closed"} and await service.available("a") is None
        actions = sorted(e.action for e in await s.audit.recent(10))
        assert actions == ["test.close", "test.open", "test.settings", "test.settings"]

    prepared(scenario)


def test_opening_needs_enough_approved_questions(prepared):
    async def scenario(service, requirements, s):
        assert await errors(service.open("admin", "a")) == {
            "open": "Approve at least 10 questions first. 3 are approved."}
        await service.save("admin", "a", form(question_count="4"))
        assert "3 are approved" in (await errors(service.open("admin", "a")))["open"]
        await service.save("admin", "a", form())
        await service.open("admin", "a")
        assert (await service.available("a")).question_count == 3

    prepared(scenario)


def test_too_few_questions_later_makes_the_test_unavailable(prepared):
    async def scenario(service, requirements, s):
        await service.save("admin", "a", form())
        await service.open("admin", "a")
        first = (await s.repository.find(Question, Question.status == "approved"))[0]
        await s.repository.change(Question, first.id, status="rejected")
        assert await service.available("a") is None and await service.states() == {"a": "open"}

    prepared(scenario)


def test_a_deleted_requirement_is_unavailable(prepared):
    async def scenario(service, requirements, s):
        await service.save("admin", "a", form())
        await service.open("admin", "a")
        requirements.items = []
        assert await service.available("a") is None
        with pytest.raises(AppError):
            await service.open("admin", "a")

    prepared(scenario)
