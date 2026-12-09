"""Attempts: one timed go at a test, marked on the server."""

import asyncio
import random
from datetime import UTC, datetime, timedelta

import pytest
from ai_kit.errors import Rejected
from service_kit.errors import AppError

from app.modules.interview_management.exams.attempts import AttemptService
from app.modules.interview_management.exams.setup import SetupService
from app.modules.interview_management.models import Attempt, AttemptQuestion, Question
from tests.interview_management.test_links import Requirements
from tests.interview_management.test_setup import question

START = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)


class Clock:
    def __init__(self):
        self.now = START

    def __call__(self):
        return self.now

    def after(self, **time):
        self.now = START + timedelta(**time)


class Exam:
    """Requirement a: an open test of three questions, twenty minutes, pass rating 6. Two participants."""

    def __init__(self, s):
        self.s, self.clock, self.requirements = s, Clock(), Requirements("a")
        self.setups = SetupService(s.repository, self.requirements, s.audit)
        self.attempts = AttemptService(s.repository, self.requirements, self.setups, s.audit, clock=self.clock,
                                       rng=random.Random(3))

    async def prepare(self):
        await self.s.repository.add(*[question("a", n) for n in range(3)])
        await self.setups.save("admin", "a", {"question_count": "3", "minutes": "20", "pass_rating": "6"})
        await self.setups.open("admin", "a")
        self.asha, self.ben = [(await self.s.participants.create(
            "admin", {"name": name, "username": name, "kind": "staff", "password": ""}))[0]
            for name in ("asha", "ben")]
        return self

    async def start(self):
        attempt = await self.attempts.start(self.asha, "a")
        return attempt, await self.attempts.questions(attempt.id)

    async def finished(self, attempt_id):
        return await self.s.repository.get(Attempt, attempt_id)

    async def actions(self):
        return [e.action for e in await self.s.audit.recent(50) if e.action.startswith("test.")][::-1]


@pytest.fixture
def exam(run):
    def runner(scenario):
        async def main(s):
            return await scenario(await Exam(s).prepare())

        return run(main)

    return runner


def right(rows) -> dict[str, int]:
    return {row.id: row.correct for row in rows}


def wrong(row) -> int:
    return (row.correct + 1) % 4


def test_a_started_attempt_stores_the_source(exam):
    async def scenario(e):
        _, rows = await e.start()
        assert [(r.passage, r.quote, r.document_id, r.document_name) for r in rows] == [
            ("p", "q", None, "guide.pdf")] * 3

    exam(scenario)


def test_a_started_attempt_has_its_own_deadline_and_copy(exam):
    async def scenario(e):
        attempt, rows = await e.start()
        assert (attempt.status, attempt.number, attempt.minutes, attempt.pass_rating, attempt.total) == (
            "open", 1, 20, 6, 3)
        assert attempt.requirement_title == "Role a" and [r.position for r in rows] == [0, 1, 2]
        assert e.attempts.seconds_left(attempt) == 1200 and all(r.chosen is None for r in rows)
        assert (await e.actions())[-1] == "test.start"

    exam(scenario)


def test_an_attempt_copies_its_questions(exam):
    async def scenario(e):
        attempt, rows = await e.start()
        before = [(r.text, r.options, r.correct, r.marks) for r in rows]
        bank = await e.s.repository.find(Question)
        await e.s.repository.change(Question, bank[0].id, text="Changed?", options=["w", "x", "y", "z"], marks=9)
        await e.s.repository.change(Question, bank[1].id, status="rejected")
        await e.s.repository.remove(Question, Question.id == bank[2].id)
        await e.setups.save("admin", "a", {"question_count": "1", "minutes": "5", "pass_rating": "10"})
        assert [(r.text, r.options, r.correct, r.marks) for r in await e.attempts.questions(attempt.id)] == before
        done = await e.attempts.submit(e.asha.id, attempt.id, right(rows))
        assert (done.marks, done.total, done.rating_tenths, done.pass_rating, done.minutes) == (3, 3, 100, 6, 20)

    exam(scenario)


def test_starting_twice_gives_the_same_attempt(exam):
    async def scenario(e):
        first, second = await asyncio.gather(e.attempts.start(e.asha, "a"), e.attempts.start(e.asha, "a"))
        third = await e.attempts.start(e.asha, "a")
        assert first.id == second.id == third.id
        assert len(await e.s.repository.find(Attempt)) == 1
        assert len(await e.s.repository.find(AttemptQuestion)) == 3

    exam(scenario)


def test_answers_are_saved_and_can_change(exam):
    async def scenario(e):
        attempt, rows = await e.start()
        assert await e.attempts.answer(e.asha.id, attempt.id, rows[0].id, wrong(rows[0]))
        assert await e.attempts.answer(e.asha.id, attempt.id, rows[0].id, rows[0].correct)
        assert await e.attempts.answer(e.asha.id, attempt.id, rows[1].id, wrong(rows[1]))
        done = await e.attempts.submit(e.asha.id, attempt.id, {})
        assert (done.status, done.marks, done.rating_tenths) == ("submitted", 1, 33)
        assert not await e.attempts.answer(e.asha.id, attempt.id, rows[2].id, rows[2].correct)
        assert (await e.attempts.questions(attempt.id))[2].chosen is None

    exam(scenario)


def test_foreign_ids_and_bad_options_are_refused(exam):
    async def scenario(e):
        attempt, rows = await e.start()
        other = await e.attempts.start(e.ben, "a")
        others = await e.attempts.questions(other.id)
        for who, which, row, option in ((e.ben.id, attempt.id, rows[0].id, 0), (e.asha.id, attempt.id, others[0].id, 0),
                                        (e.asha.id, attempt.id, rows[0].id, 4), (e.asha.id, attempt.id, rows[0].id, -1),
                                        (e.asha.id, "nothing", rows[0].id, 0)):
            assert not await e.attempts.answer(who, which, row, option)
        with pytest.raises(AppError):
            await e.attempts.submit(e.ben.id, attempt.id, right(rows))
        assert (await e.finished(attempt.id)).status == "open"
        done = await e.attempts.submit(e.asha.id, attempt.id, right(others) | {rows[0].id: 7})
        assert done.marks == 0
        assert all(r.chosen is None for r in await e.attempts.questions(other.id))

    exam(scenario)


@pytest.mark.parametrize(("seconds", "marks", "status"), [(1200, 3, "submitted"), (1209, 3, "expired"),
                                                         (1211, 1, "expired")])
def test_nothing_late_counts(exam, seconds, marks, status):
    async def scenario(e):
        attempt, rows = await e.start()
        await e.attempts.answer(e.asha.id, attempt.id, rows[0].id, rows[0].correct)
        e.clock.after(seconds=seconds)
        accepted = await e.attempts.answer(e.asha.id, attempt.id, rows[1].id, rows[1].correct)
        assert accepted is (seconds <= 1210)
        done = await e.attempts.submit(e.asha.id, attempt.id, right(rows))
        assert (done.marks, done.status) == (marks, status)
        assert e.attempts.time_taken(done) == 1200 and e.attempts.seconds_left(done) == 0

    exam(scenario)


def test_time_taken_is_what_was_used(exam):
    async def scenario(e):
        attempt, rows = await e.start()
        e.clock.after(minutes=7, seconds=5)
        assert e.attempts.seconds_left(attempt) == 775
        assert e.attempts.time_taken(await e.attempts.submit(e.asha.id, attempt.id, {})) == 425

    exam(scenario)


def test_an_abandoned_attempt_is_marked_when_next_seen(exam):
    async def scenario(e):
        attempt, rows = await e.start()
        await e.attempts.answer(e.asha.id, attempt.id, rows[0].id, rows[0].correct)
        e.clock.after(minutes=20, seconds=10)
        assert (await e.attempts.latest(e.asha.id, "a")).status == "open"
        e.clock.after(days=2)
        seen = await e.attempts.latest(e.asha.id, "a")
        assert (seen.status, seen.marks, seen.rating_tenths) == ("expired", 1, 33)
        assert e.attempts.time_taken(seen) == 1200 and (await e.actions())[-1] == "test.submit"

    exam(scenario)


def test_submitting_twice_changes_nothing(exam):
    async def scenario(e):
        attempt, rows = await e.start()
        first = await e.attempts.submit(e.asha.id, attempt.id, {rows[0].id: rows[0].correct})
        e.clock.after(minutes=3)
        second = await e.attempts.submit(e.asha.id, attempt.id, right(rows))
        assert (second.marks, second.submitted_at) == (1, first.submitted_at)
        assert (await e.actions()).count("test.submit") == 1

    exam(scenario)


def test_one_attempt_unless_another_is_allowed(exam):
    async def scenario(e):
        attempt, rows = await e.start()
        with pytest.raises(Rejected, match="not_latest"):
            await e.attempts.allow_retake("admin", attempt.id)
        await e.attempts.submit(e.asha.id, attempt.id, {})
        with pytest.raises(Rejected, match="no_attempt"):
            await e.attempts.start(e.asha, "a")
        await e.attempts.allow_retake("admin", attempt.id)
        await e.attempts.allow_retake("admin", attempt.id)
        second, _ = await e.start()
        assert second.number == 2 and second.id != attempt.id
        await e.attempts.submit(e.asha.id, second.id, {})
        with pytest.raises(Rejected, match="no_attempt"):
            await e.attempts.start(e.asha, "a")
        with pytest.raises(Rejected, match="not_latest"):
            await e.attempts.allow_retake("admin", attempt.id)
        assert (await e.actions()).count("test.retake") == 1
        assert len(await e.s.repository.find(Attempt)) == 2

    exam(scenario)


def test_start_refuses_a_second_attempt_by_default(exam):
    async def scenario(e):
        attempt, _ = await e.start()
        await e.attempts.submit(e.asha.id, attempt.id, {})
        with pytest.raises(Rejected, match="no_attempt"):
            await e.attempts.start(e.asha, "a")

    exam(scenario)


def test_unlimited_start_makes_attempt_two_and_three_and_leaves_one_unchanged(exam):
    async def scenario(e):
        async def snapshot(attempt_id):
            row = await e.finished(attempt_id)
            chosen = [r.chosen for r in await e.attempts.questions(attempt_id)]
            return row.marks, row.rating_tenths, row.submitted_at, row.status, chosen

        first, rows = await e.start()
        await e.attempts.submit(e.asha.id, first.id, {rows[0].id: rows[0].correct})
        before = await snapshot(first.id)
        numbers = []
        for _ in range(2):
            attempt = await e.attempts.start(e.asha, "a", unlimited=True)
            numbers.append(attempt.number)
            await e.attempts.submit(e.asha.id, attempt.id, {})
        assert numbers == [2, 3]
        assert await snapshot(first.id) == before

    exam(scenario)


def test_closing_stops_new_starts_only(exam):
    async def scenario(e):
        attempt, rows = await e.start()
        await e.setups.close("admin", "a")
        with pytest.raises(Rejected, match="not_open"):
            await e.attempts.start(e.ben, "a")
        assert (await e.attempts.start(e.asha, "a")).id == attempt.id
        assert await e.attempts.answer(e.asha.id, attempt.id, rows[0].id, 0)

    exam(scenario)


def test_deleting_a_participant_removes_attempts(exam):
    async def scenario(e):
        await e.start()
        await e.attempts.start(e.ben, "a")
        await e.s.participants.delete("admin", e.asha.id)
        assert [a.participant_id for a in await e.s.repository.find(Attempt)] == [e.ben.id]
        assert len(await e.s.repository.find(AttemptQuestion)) == 3

    exam(scenario)


def test_leaving_the_test_submits_it_and_is_recorded(exam):
    async def scenario(e):
        attempt, rows = await e.start()
        assert await e.attempts.answer(e.asha.id, attempt.id, rows[0].id, rows[0].correct)
        done = await e.attempts.submit(e.asha.id, attempt.id, {}, violation="tab_hidden")
        assert (done.status, done.marks) == ("submitted", 1)  # answers saved so far still count
        assert "test.violation" in await e.actions()

    exam(scenario)
