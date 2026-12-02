import re

import pytest
from ai_kit.errors import Rejected
from ai_kit.llm.base import ModelError

from app.module import RequirementInfo
from app.modules.interview_management.models import GenerationRun, Question
from tests.resume_builder.fakes import pdf

ROLE = RequirementInfo("a", "Developer", "", ("Python",), ("SQL",), 7)
PYTHON = "Python is a programming language used for services and data work."
SQL = "SQL is a language used to ask a database for rows."


class Requirements:
    def __init__(self):
        self.items = [ROLE]

    async def list(self):
        return list(self.items)

    async def find(self, requirement_id):
        return next((r for r in self.items if r.id == requirement_id), None)


class Model:
    """Writes numbered, well-grounded questions from the first passage, as many as asked."""

    def __init__(self):
        self.made, self.change = 0, lambda question: question

    def __call__(self, schema, prompt):
        wanted = int(re.search(r"QUESTIONS WANTED: (\d+)", prompt)[1])
        quote = " ".join(re.search(r"\[1\] (.*)", prompt)[1].split()[:6])
        questions = []
        for _ in range(wanted):
            self.made += 1
            questions.append(self.change({
                "question": f"Question {self.made}?", "options": ["one", "two", "three", "four"], "correct": 1,
                "passage": 1, "quote": quote}))
        return {"questions": questions}


@pytest.fixture
def generating(run, world):
    """Run a scenario with requirement `a` and a vectorized, linked document for Python and SQL."""
    world.requirements, writer = Requirements(), Model()
    world.model.reply = writer

    def runner(scenario):
        async def prepared(s):
            documents = []
            for name, text in (("python.pdf", PYTHON), ("sql.pdf", SQL)):
                document = await s.documents.upload("admin", name, pdf(text))
                await s.documents.vectorize("admin", [document.id])
                documents.append(document)
            await work(s, world)
            ids = [d.id for d in documents]
            await s.links.set_for_requirement("admin", "a", ids, ids)
            return await scenario(s, writer, documents)

        return run(prepared)

    return runner


async def work(s, world):
    while world.queue.jobs:
        kind, item = world.queue.jobs.pop(0)
        await s.run_job(kind, item)


async def generate(s, world, count="4"):
    made = await s.questions.start("admin", "a", count)
    await work(s, world)
    return await s.repository.get(GenerationRun, made.id)


async def stored(s):
    return await s.repository.find(Question, order=Question.created_at)


def test_questions_are_spread_over_the_lines(generating, world):
    async def scenario(s, writer, documents):
        return await generate(s, world, "5"), await stored(s)

    run, questions = generating(scenario)
    assert (run.status, run.requested, run.added, run.discarded) == ("ready", 5, 5, 0)
    assert [q.line for q in questions] == ["Python"] * 3 + ["SQL"] * 2
    first = questions[0]
    assert (first.status, first.marks, first.correct, first.document_name) == ("draft", 1, 0, "python.pdf")
    assert first.quote in first.passage and first.document_id


def test_a_large_share_is_asked_for_in_small_calls(generating, world):
    async def scenario(s, writer, documents):
        return await generate(s, world, "14")

    run = generating(scenario)
    asked = [int(re.search(r"QUESTIONS WANTED: (\d+)", user)[1]) for _, user in world.model.prompts]
    assert asked == [5, 2, 5, 2] and run.added == 14


def test_only_linked_current_documents_are_used(generating, world):
    async def scenario(s, writer, documents):
        python, sql = documents
        other = await s.documents.upload("admin", "other.pdf", pdf("Unlinked text about gardening and soil care."))
        await s.documents.vectorize("admin", [other.id])
        await work(s, world)
        await s.repository.change(type(sql), sql.id, vector_model="old-model")
        await generate(s, world, "2")

    generating(scenario)
    prompts = "\n".join(user for _, user in world.model.prompts)
    assert "Python is a programming" in prompts
    assert "gardening" not in prompts and "ask a database" not in prompts


def test_bad_drafts_are_counted_not_saved(generating, world):
    async def scenario(s, writer, documents):
        writer.change = lambda q: q | {"quote": "words that are nowhere at all"}
        return await generate(s, world, "4"), await stored(s)

    run, questions = generating(scenario)
    # two lines, two questions each, asked three times
    assert (run.status, run.added, run.discarded) == ("ready", 0, 12) and questions == []


def test_a_repeat_is_discarded(generating, world):
    async def scenario(s, writer, documents):
        writer.change = lambda q: q | {"question": "The same question?"}
        return await generate(s, world, "4"), await stored(s)

    run, questions = generating(scenario)
    assert (run.added, run.discarded) == (1, 9) and len(questions) == 1


def test_a_second_run_asks_to_avoid_earlier_questions_and_sees_other_pieces(generating, world):
    async def scenario(s, writer, documents):
        await generate(s, world, "1")
        await generate(s, world, "2")

    generating(scenario)
    first, python_again = world.model.prompts[0][1], world.model.prompts[2][1]
    assert world.model.prompts[1][1].count("SQL") >= 1  # the line without questions goes first next time
    again = next(user for _, user in world.model.prompts[1:] if "REQUIREMENT LINE: Python" in user)
    assert "Question 1?" in again
    passage = lambda user: re.search(r"\[1\] (.*)", user)[1]
    assert passage(again) != passage(first) and python_again


def test_a_run_with_nothing_accepted_still_moves_on(generating, world):
    async def scenario(s, writer, documents):
        writer.change = lambda q: q | {"quote": "words that are nowhere at all"}
        await generate(s, world, "1")
        await generate(s, world, "1")

    generating(scenario)
    one, two = world.model.prompts[0][1], world.model.prompts[3][1]  # the first call of each run
    assert re.search(r"\[1\] (.*)", one)[1] != re.search(r"\[1\] (.*)", two)[1]


def test_a_model_failure_keeps_what_was_written(generating, world):
    async def scenario(s, writer, documents):
        def fail_on_sql(question):
            if writer.made > 2:
                from ai_kit.llm.base import ModelError
                raise ModelError("model_timeout")
            return question

        writer.change = fail_on_sql
        failed = await generate(s, world, "4")
        writer.change = lambda q: q
        return failed, len(await stored(s)), await generate(s, world, "2")

    failed, kept, again = generating(scenario)
    assert (failed.status, failed.error_code, failed.added) == ("failed", "model_timeout", 2)
    assert kept == 2 and (again.status, again.added) == ("ready", 2)


@pytest.mark.parametrize("count", ["0", "51", "x", "", "-1", "2.5"])
def test_start_refuses_a_bad_count(generating, count):
    async def scenario(s, writer, documents):
        with pytest.raises(Rejected) as error:
            await s.questions.start("admin", "a", count)
        return error.value.code

    assert generating(scenario) == "bad_count"


def test_start_refuses_without_documents_or_while_busy(generating, world):
    async def scenario(s, writer, documents):
        await s.questions.start("admin", "a", "2")
        with pytest.raises(Rejected) as busy:
            await s.questions.start("admin", "a", "2")
        world.queue.jobs.clear()
        ids = [d.id for d in documents]
        await s.links.set_for_requirement("admin", "a", ids, [])
        await s.repository.remove(GenerationRun)
        with pytest.raises(Rejected) as empty:
            await s.questions.start("admin", "a", "2")
        return busy.value.code, empty.value.code, world.queue.jobs

    assert generating(scenario) == ("busy", "no_documents", [])


def test_a_requirement_deleted_before_the_job_runs(generating, world):
    async def scenario(s, writer, documents):
        made = await s.questions.start("admin", "a", "2")
        world.requirements.items.clear()
        await work(s, world)
        return await s.repository.get(GenerationRun, made.id)

    run = generating(scenario)
    assert (run.status, run.error_code) == ("failed", "not_found")


def test_a_redelivered_job_writes_only_what_is_missing(generating, world):
    async def scenario(s, writer, documents):
        made = await s.questions.start("admin", "a", "4")
        await s.repository.change(GenerationRun, made.id, added=3)
        await work(s, world)
        await s.run_job("questions", made.id)  # delivered again after it finished
        return await s.repository.get(GenerationRun, made.id), await stored(s)

    run, questions = generating(scenario)
    assert (run.status, run.added) == ("ready", 4) and len(questions) == 1


def one_at_a_time(writer):
    """A model that returns a single question however many are asked for."""
    return lambda schema, prompt: {"questions": writer(schema, prompt)["questions"][:1]}


def test_what_the_model_leaves_out_is_asked_for_again(generating, world):
    async def scenario(s, writer, documents):
        world.model.reply = one_at_a_time(writer)
        return await generate(s, world, "4")

    run = generating(scenario)
    assert (run.status, run.added) == ("ready", 4)
    assert len(world.model.prompts) == 4  # two for each line


def test_asking_again_stops_after_a_few_calls(generating, world):
    async def scenario(s, writer, documents):
        world.model.reply = one_at_a_time(writer)
        return await generate(s, world, "20")

    run = generating(scenario)
    # ten for each line: two calls for the share and two more
    assert (run.status, run.added, len(world.model.prompts)) == ("ready", 8, 8)


def test_an_empty_reply_moves_on_to_other_text(generating, world):
    async def scenario(s, writer, documents):
        world.model.reply = lambda schema, prompt: {"questions": []}
        return await generate(s, world, "1")

    run = generating(scenario)
    passages = [re.search(r"\[1\] (.*)", user)[1] for _, user in world.model.prompts]
    assert (run.status, run.added, len(passages)) == ("ready", 0, 3) and passages[0] != passages[1]


def unreadable(writer, when):
    def reply(schema, prompt):
        if when(prompt):
            raise ModelError("model_bad_reply")
        return writer(schema, prompt)
    return reply


def test_one_unreadable_reply_does_not_end_the_run(generating, world):
    async def scenario(s, writer, documents):
        world.model.reply = unreadable(writer, lambda prompt: len(world.model.prompts) == 1)
        return await generate(s, world, "4")

    run = generating(scenario)
    assert (run.status, run.added, run.error_code) == ("ready", 4, "")


def test_only_unreadable_replies_say_so_and_the_next_run_differs(generating, world):
    async def scenario(s, writer, documents):
        world.model.reply = unreadable(writer, lambda prompt: True)
        failed = await generate(s, world, "1")
        await generate(s, world, "1")
        return failed

    run = generating(scenario)
    assert (run.status, run.error_code, run.added) == ("failed", "model_bad_reply", 0)
    first, second = world.model.prompts[0][1], world.model.prompts[3][1]
    assert first != second
