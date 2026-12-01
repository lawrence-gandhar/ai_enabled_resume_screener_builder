import pytest
from ai_kit.errors import Rejected
from service_kit.errors import AppError

from app.module import RequirementInfo
from app.modules.interview_management.models import Question
from app.modules.interview_management.questions.service import QuestionService, parse_edit, question_key
from tests.resume_builder.fakes import pdf

ROLE = RequirementInfo("a", "Developer", "", ("Python",), (), 7)


class Requirements:
    async def list(self):
        return [ROLE]

    async def find(self, requirement_id):
        return ROLE if requirement_id == ROLE.id else None


def question(text="What is Python?", status="draft", requirement_id="a", document_id=None) -> Question:
    return Question(requirement_id=requirement_id, line="Python", text=text, key=question_key(text),
                    options=["A language", "A snake", "A car", "A city"], correct=0, status=status,
                    quote="Python is a language", passage="Python is a language used for services.",
                    document_id=document_id, document_name="guide.pdf")


def form(**changes) -> dict:
    values = {"text": "What is Python?", "option_0": "A language", "option_1": "A snake", "option_2": "A car",
              "option_3": "A city", "correct": "0", "marks": "1"}
    return values | changes


@pytest.fixture
def reviewing(run):
    """Run a scenario with a review service over requirement `a`."""
    def runner(scenario):
        async def prepared(s):
            service = QuestionService(s.repository, Requirements(), s.audit, queue=None, sources=None)
            return await scenario(service, s)

        return run(prepared)

    return runner


def test_a_repeat_is_recognised_whatever_the_case_and_spacing():
    assert question_key("What is  Python?") == question_key("what is python")
    assert question_key("What is Python?") != question_key("What is Java?")


def test_approve_and_reject_change_the_status(reviewing):
    async def scenario(questions, s):
        one, two = question("One?"), question("Two?")
        await s.repository.add(one, two)
        await questions.approve("admin", "a", one.id)
        await questions.reject("admin", "a", two.id)
        events = [e.action for e in await s.audit.recent(10, 0)]
        return await questions.counts("a"), await questions.list("a", "approved"), events

    counts, approved, events = reviewing(scenario)
    assert counts == {"draft": 0, "approved": 1, "rejected": 1}
    assert [q.text for q in approved] == ["One?"]
    assert {"question.approve", "question.reject"} <= set(events)


def test_a_question_is_only_reached_through_its_own_requirement(reviewing):
    async def scenario(questions, s):
        one = question()
        await s.repository.add(one)
        with pytest.raises(AppError) as missing:
            await questions.approve("admin", "other", one.id)
        return missing.value.status_code, await questions.counts("a")

    status, counts = reviewing(scenario)
    assert status == 404 and counts["draft"] == 1


@pytest.mark.parametrize(("changes", "field"), [
    ({"text": "  "}, "text"), ({"option_2": ""}, "option_2"), ({"option_3": " a LANGUAGE "}, "option_3"),
    ({"correct": "4"}, "correct"), ({"correct": ""}, "correct"), ({"marks": "0"}, "marks"),
    ({"marks": "101"}, "marks"), ({"marks": "1.5"}, "marks"),
])
def test_editing_checks_every_field(changes, field):
    with pytest.raises(Rejected) as error:
        parse_edit(form(**changes))
    assert field in error.value.errors


def test_editing_keeps_status_and_refuses_a_repeat(reviewing):
    async def scenario(questions, s):
        one, two = question("One?", "approved"), question("Two?")
        await s.repository.add(one, two)
        await questions.edit("admin", "a", one.id, form(text="Better one?", correct="2", marks="3"))
        changed = await questions.get("a", one.id)
        with pytest.raises(Rejected) as error:
            await questions.edit("admin", "a", one.id, form(text="two"))
        await questions.edit("admin", "a", two.id, form(text="Two?", marks="2"))  # its own text is no repeat
        return changed, error.value.errors

    changed, errors = reviewing(scenario)
    assert (changed.text, changed.correct, changed.marks, changed.status) == ("Better one?", 2, 3, "approved")
    assert errors == {"text": "Another question says the same."}


def test_deleting_a_document_keeps_approved_questions(reviewing):
    async def scenario(questions, s):
        document = await s.documents.upload("admin", "guide.pdf", pdf("Python is a language used for services."))
        await s.repository.add(*[question(f"{status}?", status, document_id=document.id)
                                 for status in ("draft", "approved", "rejected")])
        await s.documents.delete("admin", document.id)
        return await s.repository.find(Question)

    [kept] = reviewing(scenario)
    assert (kept.status, kept.document_id, kept.document_name) == ("approved", None, "guide.pdf")
    assert kept.quote == "Python is a language"
