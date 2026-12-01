"""Rating stored CVs in the background. Criteria worded unlike any skill need the model."""

import pytest

from app.modules.resume_builder.matching.models import CriterionAnswer, Rating, RatingState
from app.modules.resume_builder.models import Requirement, Resume
from tests.resume_builder.fakes import pdf
from tests.resume_builder.replies import numbered
from tests.resume_builder.test_services import requirement_form

# Criterion text to the CV words that prove it.
PROOF = {"Builds APIs": "Built payment APIs", "Leads people": "Led a team"}


class Brain:
    """Reads the CV named by the file's marker and judges criteria by looking for their proof."""

    def __init__(self) -> None:
        self.cvs: dict[str, dict] = {}
        self.judged: list[tuple[list[str], str]] = []
        self.omit: set[str] = set()
        self.during = None  # called once, in the middle of the first judging

    def __call__(self, schema: str, prompt: str) -> dict:
        if schema == "Extraction":
            return next(answer for marker, answer in self.cvs.items() if marker in prompt)
        text = prompt.split("\n\nRESUME")[1]
        asked = numbered(prompt)
        self.judged.append(([criterion for _, criterion in asked], text))
        verdicts = []
        for number, criterion in asked:
            if criterion in self.omit:
                continue
            quote = PROOF.get(criterion, "")
            met = bool(quote) and quote in text
            verdicts.append({"criterion": number, "verdict": "met" if met else "not_met", "quote": quote})
        return {"verdicts": verdicts}


class Interrupting:
    """Lets a test act while the model is being asked."""

    def __init__(self, model, brain) -> None:
        self.model, self.brain = model, brain

    async def generate(self, system, user, schema):
        if schema.__name__ == "Judgement" and self.brain.during:
            act, self.brain.during = self.brain.during, None
            await act()
        return await self.model.generate(system, user, schema)


@pytest.fixture
def brain(world):
    found = Brain()
    world.model.reply = found
    return found


async def work(s, world):
    while world.queue.jobs:
        kind, item = world.queue.jobs.pop(0)
        await s.run_job(kind, item)


async def upload(s, world, brain, marker: str, *proofs: str, skills=(), email="asha@example.com"):
    highlights = list(proofs) or ["Wrote reports"]
    brain.cvs[marker] = {"name": "Asha Rao", "email": email, "skills": [{"name": n} for n in skills],
                         "experience": [{"title": "Engineer", "employer": "Acme", "highlights": highlights}]}
    lines = ["Asha Rao", email, "Engineer", "Acme", *highlights, *skills, marker]
    resume = await s.resumes.upload("admin", f"{marker}.pdf", pdf(*lines))
    await s.resumes.analyze("admin", [resume.id])
    await work(s, world)
    done = await s.resumes.get(resume.id)
    assert done.status == "ready", done.error_code
    return done


async def require(s, world, must="Builds APIs", nice="", run_jobs=True):
    requirement = await s.requirements.create("admin", requirement_form(must_have=must, nice_to_have=nice))
    if run_jobs:
        await work(s, world)
    return requirement


async def scores(s, requirement_id) -> dict:
    """Scores by CV ID; the combined score is under None."""
    return {r.resume_id: r.score for r in await s.rating_store.ratings(requirement_id)}


def test_each_cv_has_a_score_and_the_person_a_combined_one(run, world, brain):
    async def scenario(s):
        one = await upload(s, world, brain, "alpha", "Built payment APIs")
        two = await upload(s, world, brain, "beta", "Led a team")
        requirement = await require(s, world, "Builds APIs\nLeads people")
        return one, two, await scores(s, requirement.id)

    one, two, found = run(scenario)
    assert found == {one.id: 6, two.id: 6, None: 10}


def test_the_model_sees_the_stored_reading_without_the_person(run, world, brain):
    async def scenario(s):
        await upload(s, world, brain, "alpha", "Built payment APIs")
        await require(s, world)

    run(scenario)
    [(_, text)] = brain.judged
    assert "Experience: Engineer, Acme" in text and "alpha" not in text  # the marker is only in the file
    assert "Asha" not in text and "asha@example.com" not in text


def test_rating_again_asks_the_model_nothing(run, world, brain):
    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs")
        await require(s, world)
        calls = len(world.model.prompts)
        await s.run_job("rate", resume.id)
        return calls, await s.ratings.rate_now("admin")

    calls, queued = run(scenario)
    assert len(world.model.prompts) == calls and queued == 0


def test_a_requirement_with_known_criteria_is_ranked_at_once(run, world, brain):
    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs")
        await require(s, world)
        calls = len(world.model.prompts)
        second = await require(s, world, "builds apis", run_jobs=False)
        return resume, calls, await scores(s, second.id), list(world.queue.jobs)

    resume, calls, found, jobs = run(scenario)
    assert found == {resume.id: 10, None: 10} and jobs == [] and len(world.model.prompts) == calls


def test_a_new_cv_is_the_only_one_judged(run, world, brain):
    async def scenario(s):
        await upload(s, world, brain, "alpha", "Built payment APIs")
        await require(s, world, "Builds APIs\nLeads people")
        brain.judged.clear()
        await upload(s, world, brain, "beta", "Led a team")

    run(scenario)
    [(asked, text)] = brain.judged
    assert asked == ["Builds APIs", "Leads people"] and "Led a team" in text and "payment" not in text


def test_deleting_a_cv_recomputes_the_combined_score_without_the_model(run, world, brain):
    async def scenario(s):
        one = await upload(s, world, brain, "alpha", "Built payment APIs")
        two = await upload(s, world, brain, "beta", "Led a team")
        requirement = await require(s, world, "Builds APIs\nLeads people")
        calls = len(world.model.prompts)
        await s.resumes.delete("admin", two.id)
        await work(s, world)
        return one, calls, await scores(s, requirement.id)

    one, calls, found = run(scenario)
    assert found == {one.id: 6, None: 6} and len(world.model.prompts) == calls


def test_the_same_criterion_is_asked_once_and_scored_twice(run, world, brain):
    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs")
        requirement = await require(s, world, "Builds APIs", nice="builds apis.")
        return resume, await scores(s, requirement.id)

    resume, found = run(scenario)
    assert [asked for asked, _ in brain.judged] == [["Builds APIs"]] and found[resume.id] == 10


def test_a_listed_skill_needs_no_model(run, world, brain):
    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", skills=("Python",))
        requirement = await require(s, world, "python", run_jobs=False)
        return resume, await scores(s, requirement.id)

    resume, found = run(scenario)
    assert found == {resume.id: 10, None: 10} and brain.judged == [] and world.queue.jobs == []


def test_a_requirement_saved_during_a_job_is_rated_by_the_end(run, world, brain):
    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs", "Led a team")
        later = []

        async def add():
            later.append(await require(s, world, "Leads people", run_jobs=False))

        brain.during = add
        s.rate._judge._model = Interrupting(world.model, brain)
        await require(s, world)
        return resume, await scores(s, later[0].id)

    resume, found = run(scenario)
    assert found == {resume.id: 10, None: 10}


def test_a_criterion_the_model_skips_is_not_saved(run, world, brain):
    brain.omit = {"Leads people"}

    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs", "Led a team")
        requirement = await require(s, world, "Builds APIs\nLeads people")
        before = [a.text for a in await s.repository.find(CriterionAnswer)]
        state = await s.repository.get(RatingState, resume.id)
        brain.omit = set()
        queued = await s.ratings.rate_now("admin")
        await work(s, world)
        after = await s.repository.get(RatingState, resume.id)
        return before, state, queued, after, await scores(s, requirement.id)

    before, state, queued, after, found = run(scenario)
    assert before == ["Builds APIs"] and (state.status, state.error_code) == ("failed", "model_bad_reply")
    assert queued == 1 and after.status == "ready" and found[None] == 10


@pytest.mark.parametrize("target", ["cv", "person", "requirement"])
def test_nothing_is_written_back_for_something_deleted_during_a_job(run, world, brain, target):
    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs")

        async def remove():
            if target == "cv":
                await s.resumes.delete("admin", resume.id)
            elif target == "person":
                await s.people.delete("admin", resume.person_id)
            else:
                [found] = await s.repository.find(Requirement)
                await s.requirements.delete("admin", found.id)

        brain.during = remove
        s.rate._judge._model = Interrupting(world.model, brain)
        await require(s, world)
        rows = await s.repository.find(Rating)
        answers = await s.repository.find(CriterionAnswer)
        return rows, answers, await s.repository.find(Resume)

    rows, answers, resumes = run(scenario)
    assert rows == []
    if target != "requirement":
        assert answers == [] and resumes == []


def test_a_model_outage_keeps_earlier_answers(run, world, brain):
    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs")
        first = await require(s, world)
        world.model.failure = "model_unreachable"
        await require(s, world, "Leads people")
        state = await s.repository.get(RatingState, resume.id)
        return state, await scores(s, first.id), len(await s.repository.find(CriterionAnswer))

    state, found, answers = run(scenario)
    assert (state.status, state.error_code) == ("failed", "model_unreachable")
    assert found[None] == 10 and answers == 1


def test_a_queue_outage_is_recorded_on_the_cv(run, world, brain):
    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs")
        world.queue.fail = True
        await require(s, world, run_jobs=False)
        return await s.repository.get(RatingState, resume.id)

    state = run(scenario)
    assert (state.status, state.error_code) == ("failed", "queue_unavailable")


def test_the_best_ranked_people_are_rated_first(run, world, brain):
    async def scenario(s):
        weak = await upload(s, world, brain, "alpha", email="b@example.com")
        strong = await upload(s, world, brain, "beta", skills=("Python",), email="c@example.com")
        await require(s, world, "python\nLeads people", run_jobs=False)
        return weak, strong, list(world.queue.jobs)

    weak, strong, jobs = run(scenario)
    assert jobs == [("rate", strong.id), ("rate", weak.id)]


def test_a_requirement_saved_as_a_job_finishes_is_not_a_failure(run, world, brain):
    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs")
        await require(s, world, run_jobs=False)
        lookup, empty = s.ratings.missing, []

        async def missing(found):
            result = await lookup(found)
            if not result and not empty:
                empty.append(True)
                await require(s, world, "Leads people", run_jobs=False)
                return result
            return result if not empty else await lookup(found)

        s.ratings.missing = missing
        await s.run_job("rate", resume.id)
        return await s.repository.get(RatingState, resume.id)

    assert run(scenario).error_code == ""
