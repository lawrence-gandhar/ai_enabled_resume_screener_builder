import pytest

from app.modules.resume_builder.errors import Rejected
from app.modules.resume_builder.matching.models import CriterionAnswer, Rating, RatingState
from tests.resume_builder.replies import reply
from tests.resume_builder.test_services import PYTHON_CV, ingest, requirement_form


def answer(resume_id: str, verdict: str = "met") -> CriterionAnswer:
    return CriterionAnswer(resume_id=resume_id, key="k" * 64, text="Python", verdict=verdict, quote="Python")


def computed(*rows: Rating):
    async def compute() -> list[Rating]:
        return list(rows)

    return compute


async def rated(s):
    """One read CV and one requirement, with an answer, a state and a rating stored."""
    resume = await ingest(s, *PYTHON_CV)
    requirement = await s.requirements.create("admin", requirement_form())
    await s.rating_store.save_answers(resume.id, [answer(resume.id)])
    await s.rating_store.select(requirement.id, resume.id)
    await s.rating_store.replace_ratings(requirement.id, resume.person_id, computed(
        Rating(requirement_id=requirement.id, person_id=resume.person_id, score=9, met=1, unchecked=0)))
    return resume, requirement


async def counts(s) -> list[int]:
    return [len(await s.repository.find(model)) for model in (CriterionAnswer, RatingState, Rating)]


def test_saving_an_answer_again_replaces_it(run, world):
    world.model.reply = reply

    async def scenario(s):
        resume, _ = await rated(s)
        await s.rating_store.save_answers(resume.id, [answer(resume.id, "partial")])
        found = await s.rating_store.answers([resume.id])
        return await counts(s), found[resume.id]["k" * 64].verdict

    totals, verdict = run(scenario)
    assert totals[0] == 1 and verdict == "partial"


def test_deleting_a_cv_removes_its_answers_state_and_ratings(run, world):
    world.model.reply = reply

    async def scenario(s):
        resume, requirement = await rated(s)
        await s.rating_store.replace_ratings(requirement.id, resume.person_id, computed(
            Rating(requirement_id=requirement.id, person_id=resume.person_id, resume_id=resume.id,
                   score=9, met=1, unchecked=0)))
        await s.repository.delete_resume(resume.id)
        saved = await s.rating_store.save_answers(resume.id, [answer(resume.id)])
        return await counts(s), saved

    assert run(scenario) == ([0, 0, 0], False)


def test_deleting_a_requirement_keeps_the_answers(run, world):
    world.model.reply = reply

    async def scenario(s):
        resume, requirement = await rated(s)
        await s.requirements.delete("admin", requirement.id)
        await s.rating_store.replace_ratings(requirement.id, resume.person_id, computed(
            Rating(requirement_id=requirement.id, person_id=resume.person_id, score=9, met=1, unchecked=0)))
        return await counts(s)

    assert run(scenario) == [1, 0, 0]


def test_deleting_a_person_removes_their_ratings(run, world):
    world.model.reply = reply

    async def scenario(s):
        resume, _ = await rated(s)
        await s.people.delete("admin", resume.person_id)
        return await counts(s)

    assert run(scenario) == [0, 0, 0]


@pytest.mark.parametrize(("entered", "saved"), [("", 7), ("1", 1), ("10", 10)])
def test_pass_score_is_saved(run, entered, saved):
    async def scenario(s):
        return (await s.requirements.create("admin", requirement_form(pass_score=entered))).pass_score

    assert run(scenario) == saved


@pytest.mark.parametrize("entered", ["0", "11", "high"])
def test_pass_score_outside_the_range_is_refused(run, entered):
    async def scenario(s):
        with pytest.raises(Rejected) as error:
            await s.requirements.create("admin", requirement_form(pass_score=entered))
        return error.value.errors["pass_score"]

    assert run(scenario) == "Enter a whole number from 1 to 10."
