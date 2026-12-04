"""The exam gateway: what other modules may do with the exam flow."""

import dataclasses
from datetime import UTC, datetime, timedelta

import pytest
from ai_kit.errors import Rejected
from ai_kit.files import FileStore

from app.module import QuestionView
from app.modules.interview_management.gateway import InterviewGateway
from app.modules.interview_management.models import Attempt, AttemptQuestion, Participant
from tests.interview_management.test_links import Requirements
from tests.interview_management.test_setup import question
from tests.resume_builder.fakes import pdf


@pytest.fixture
def gateway(run, world):
    """Run a scenario with a gateway; requirement a is open with three questions, b has too few."""
    def runner(scenario):
        world.requirements = Requirements("a", "b")

        async def main(s):
            await s.repository.add(*[question("a", n) for n in range(3)], question("b", 0))
            await s.setups.save("admin", "a", {"question_count": "3", "minutes": "20", "pass_rating": "6"})
            await s.setups.open("admin", "a")
            await s.setups.save("admin", "b", {"question_count": "3", "minutes": "20", "pass_rating": "6"})
            people = {}
            for name, kind in (("asha", "staff"), ("ben", "staff"), ("cyrus", "candidate")):
                person, password = await s.participants.create(
                    "admin", {"name": name.title(), "username": name, "kind": kind, "password": ""})
                people[name] = (person, password)
            return await scenario(InterviewGateway(s, FileStore(world.settings.interview_files_path)), s, people)

        return run(main)

    return runner


def test_running_tests_lists_only_open_tests_with_enough_questions(gateway):
    async def scenario(g, s, people):
        return await g.running_tests()

    found = gateway(scenario)
    assert [(t.requirement_id, t.title, t.question_count, t.minutes, t.pass_rating) for t in found] == [
        ("a", "Role a", 3, 20, 6)]


def test_assigned_returns_only_the_participants_requirements(gateway):
    async def scenario(g, s, people):
        asha, ben = people["asha"][0].id, people["ben"][0].id
        await s.assignments.set_for_requirement("admin", "a", [asha, ben], [asha])
        await s.assignments.set_for_requirement("admin", "b", [asha, ben], [ben])
        return await g.assigned(asha), await g.assigned(ben)

    assert gateway(scenario) == ({"a"}, {"b"})


def test_start_twice_after_submit_gives_numbers_1_2_and_keeps_1(gateway):
    async def scenario(g, s, people):
        asha = people["asha"][0].id
        first = await g.start(asha, "a")
        assert (await g.start(asha, "a")).id == first.id
        rows = await g.questions(asha, first.id)
        done = await g.submit(asha, first.id, {})
        second = await g.start(asha, "a")
        with pytest.raises(Rejected) as refused:
            await g.start(asha, "b")
        return first, done, second, rows, await g.attempts(asha), refused.value.code

    first, done, second, rows, settled, code = gateway(scenario)
    assert (first.number, first.status, first.seconds_left > 0, len(rows)) == (1, "open", True, 3)
    assert (done.status, done.marks, done.passed) == ("submitted", 0, False)
    assert second.number == 2 and code == "not_open"
    assert [a.id for a in settled] == [done.id]


def test_questions_carry_no_answer_key(gateway):
    async def scenario(g, s, people):
        attempt = await g.start(people["asha"][0].id, "a")
        return await g.questions(people["asha"][0].id, attempt.id)

    rows = gateway(scenario)
    assert {f.name for f in dataclasses.fields(QuestionView)} == {
        "id", "position", "text", "options", "marks", "chosen"}
    assert all(not hasattr(row, "correct") for row in rows)


def test_another_participants_attempt_is_none_everywhere(gateway):
    async def scenario(g, s, people):
        asha, ben = people["asha"][0].id, people["ben"][0].id
        attempt = await g.start(asha, "a")
        rows = await g.questions(asha, attempt.id)
        return (await g.questions(ben, attempt.id), await g.save_answer(ben, attempt.id, rows[0].id, 1),
                await g.submit(ben, attempt.id, {}), await g.attempt(ben, attempt.id),
                await g.review(ben, attempt.id), (await g.attempt(asha, attempt.id)).status)

    assert gateway(scenario) == (None, False, None, None, None, "open")


def test_review_of_open_attempt_is_none(gateway):
    async def scenario(g, s, people):
        asha = people["asha"][0].id
        attempt = await g.start(asha, "a")
        return await g.review(asha, attempt.id), await g.attempts(asha)

    assert gateway(scenario) == (None, [])


def test_review_after_submit_has_correct_passage_and_document(gateway):
    async def scenario(g, s, people):
        asha = people["asha"][0].id
        attempt = await g.start(asha, "a")
        rows = await g.questions(asha, attempt.id)
        assert await g.save_answer(asha, attempt.id, rows[0].id, 2)
        await g.submit(asha, attempt.id, {})
        return await g.review(asha, attempt.id)

    items = gateway(scenario)
    assert len(items) == 3 and items[0].chosen == 2 and items[1].chosen is None
    assert all((i.passage, i.quote, i.document_name) == ("p", "q", "guide.pdf") for i in items)
    assert all(0 <= i.correct < 4 and len(i.options) == 4 and i.marks == 1 for i in items)


def test_review_of_old_attempt_has_empty_document_name(gateway):
    async def scenario(g, s, people):
        asha = people["asha"][0].id
        attempt = await g.start(asha, "a")
        await g.submit(asha, attempt.id, {})
        for row in await s.attempts.questions(attempt.id):
            await s.repository.change(AttemptQuestion, row.id, passage="", quote="", document_name="")
        return await g.review(asha, attempt.id)

    assert {i.document_name for i in gateway(scenario)} == {""}


def test_staff_authenticator_refuses_candidates_disabled_and_converted(gateway):
    async def scenario(g, s, people):
        auth = g.staff_authenticator()
        asha, pw = people["asha"]
        ben, ben_pw = people["ben"]
        cy, cy_pw = people["cyrus"]
        assert (await auth.verify("asha", pw)).name == "asha"
        actor = await auth.actor_for(asha.session_stamp)
        assert actor.name == "asha" and actor.session_id == asha.session_stamp
        assert await g.participant_id(asha.session_stamp) == asha.id and await g.participant_id(None) is None
        assert await auth.verify("cyrus", cy_pw) is None and await auth.actor_for(cy.session_stamp) is None
        assert await g.participant_id(cy.session_stamp) is None
        await s.repository.change(Participant, ben.id, enabled=False)
        assert await auth.verify("ben", ben_pw) is None and await auth.actor_for(ben.session_stamp) is None
        await s.repository.change(Participant, ben.id, enabled=True)
        assert await auth.actor_for(ben.session_stamp) is not None
        await s.repository.change(Participant, ben.id, kind="candidate")
        assert await auth.verify("ben", ben_pw) is None and await auth.actor_for(ben.session_stamp) is None
        assert await auth.verify("asha", "wrong") is None
        assert await auth.known_name("asha") == "asha" and await auth.known_name("nobody") == "unknown"
        return await g.staff_members()

    assert len(gateway(scenario)) == 1


def test_staff_members_lists_enabled_staff_only(gateway):
    async def scenario(g, s, people):
        await s.repository.change(Participant, people["ben"][0].id, enabled=False)
        return await g.staff_members(), people["asha"][0].id

    found, asha = gateway(scenario)
    assert found == [(asha, "Asha")]


def test_document_file_returns_name_and_bytes_and_none_when_deleted(gateway):
    async def scenario(g, s, people):
        document = await s.documents.upload("admin", "one.pdf", pdf("A guide about Python services."))
        await s.links.set_for_document("admin", document.id, ["a", "b"], ["a"])
        found = await g.document_file(document.id)
        listed = await g.documents(["a", "b"]), await g.documents(["b"])
        await s.documents.delete("admin", document.id)
        return found, listed, await g.document_file(document.id), await g.document_file("nope"), document.id

    found, (both, only_b), gone, never, document_id = gateway(scenario)
    assert found[0] == "one.pdf" and found[1].startswith(b"%PDF-")
    assert [(d.id, d.name, d.requirement_ids) for d in both] == [(document_id, "one.pdf", ("a",))] and only_b == []
    assert gone is None and never is None


def test_review_waits_for_the_deadline_then_shows_an_expired_attempt(gateway):
    async def scenario(g, s, people):
        asha = people["asha"][0].id
        attempt = await g.start(asha, "a")
        within = await g.review(asha, attempt.id)
        past = datetime.now(UTC) - timedelta(minutes=5)
        await s.repository.change(Attempt, attempt.id, deadline=past)
        return within, await g.review(asha, attempt.id), await g.attempt(asha, attempt.id)

    within, items, view = gateway(scenario)
    assert within is None and len(items) == 3
    assert (view.status, view.seconds_left) == ("expired", 0)


def test_listing_one_persons_attempts_settles_nobody_elses(gateway):
    async def scenario(g, s, people):
        asha, ben = people["asha"][0].id, people["ben"][0].id
        theirs = await g.start(ben, "a")
        await s.repository.change(Attempt, theirs.id, deadline=datetime.now(UTC) - timedelta(minutes=5))
        await g.attempts(asha)
        return (await s.repository.get(Attempt, theirs.id)).status

    assert gateway(scenario) == "open"  # still unsettled: only Ben's own reads settle it
