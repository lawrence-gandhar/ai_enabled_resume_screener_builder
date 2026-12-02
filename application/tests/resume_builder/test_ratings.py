"""Rating stored CVs in the background. Criteria worded unlike any skill need the model."""

import pytest

from app.modules.resume_builder.matching.models import CriterionAnswer, Rating
from app.modules.resume_builder.models import Resume
from app.modules.resume_builder.people.models import PersonSkill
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


async def require(s, must="Builds APIs", nice=""):
    return await s.requirements.create("admin", requirement_form(must_have=must, nice_to_have=nice))


async def choose(s, world, requirement, *resumes, run_jobs=True):
    found = await s.ratings.choose("admin", [(requirement.id, resume.id) for resume in resumes])
    if run_jobs:
        await work(s, world)
    return found


async def states(s) -> list[tuple[str, str]]:
    return [(p.status, p.error_code) for p in await s.rating_store.pairs()]


async def scores(s, requirement_id) -> dict:
    """Scores by CV ID; the combined score is under None."""
    return {r.resume_id: r.score for r in await s.rating_store.ratings(requirement_id)}


def test_saving_and_analyzing_choose_nothing(run, world, brain):
    async def scenario(s):
        await upload(s, world, brain, "alpha", skills=("Python",))
        requirement = await require(s, "python\nBuilds APIs")
        return await scores(s, requirement.id), list(world.queue.jobs), await s.rating_store.pairs()

    assert run(scenario) == ({}, [], []) and brain.judged == []


def test_each_chosen_cv_has_a_score_and_the_person_a_combined_one(run, world, brain):
    async def scenario(s):
        one = await upload(s, world, brain, "alpha", "Built payment APIs")
        two = await upload(s, world, brain, "beta", "Led a team")
        requirement = await require(s, "Builds APIs\nLeads people")
        await choose(s, world, requirement, one, two)
        return one, two, await scores(s, requirement.id)

    one, two, found = run(scenario)
    assert found == {one.id: 6, two.id: 6, None: 10}


def test_only_chosen_cvs_are_scored_and_combined(run, world, brain):
    async def scenario(s):
        dev = await upload(s, world, brain, "dev", "Built payment APIs")
        await upload(s, world, brain, "hr", skills=("Python",))
        requirement = await require(s, "Builds APIs\nPython")
        await choose(s, world, requirement, dev)
        return dev, await scores(s, requirement.id)

    dev, found = run(scenario)
    assert found == {dev.id: 6, None: 6}
    assert all("Wrote reports" not in text for _, text in brain.judged)


def test_a_skill_added_by_the_ba_counts_in_the_combined_score(run, world, brain):
    async def scenario(s):
        dev = await upload(s, world, brain, "dev", "Built payment APIs")
        await s.repository.add(PersonSkill(person_id=dev.person_id, name="Python", origin="ba", key="python"))
        requirement = await require(s, "Builds APIs\nPython")
        await choose(s, world, requirement, dev)
        return await scores(s, requirement.id)

    assert run(scenario)[None] == 10


def test_the_model_sees_the_stored_reading_without_the_person(run, world, brain):
    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs")
        await choose(s, world, await require(s), resume)

    run(scenario)
    [(_, text)] = brain.judged
    assert "Experience: Engineer, Acme" in text and "alpha" not in text  # the marker is only in the file
    assert "Asha" not in text and "asha@example.com" not in text


def test_one_cv_for_several_requirements_asks_a_shared_criterion_once(run, world, brain):
    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs", "Led a team")
        first, second = await require(s), await require(s, "builds apis.\nLeads people")
        found = await s.ratings.choose("admin", [(first.id, resume.id), (second.id, resume.id)])
        jobs = list(world.queue.jobs)
        await work(s, world)
        return resume, found, jobs, await scores(s, second.id), await states(s)

    resume, found, jobs, rated, after = run(scenario)
    assert found == (2, 1) and jobs == [("rate", resume.id)] and rated[None] == 10
    assert sorted(c for asked, _ in brain.judged for c in asked).count("Leads people") == 1
    assert sum(c.lower().startswith("builds apis") for asked, _ in brain.judged for c in asked) == 1
    assert after == [("ready", ""), ("ready", "")]


def test_choosing_twice_queues_one_job_and_asks_once(run, world, brain):
    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs")
        requirement = await require(s)
        await choose(s, world, requirement, resume, run_jobs=False)
        await choose(s, world, requirement, resume, run_jobs=False)
        jobs = list(world.queue.jobs)
        await work(s, world)
        third = await choose(s, world, requirement, resume, run_jobs=False)
        return resume, jobs, third, list(world.queue.jobs)

    resume, jobs, third, after = run(scenario)
    assert jobs == [("rate", resume.id)] and len(brain.judged) == 1 and third == (1, 0) and after == []


def test_a_listed_skill_needs_no_model(run, world, brain):
    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", skills=("Python",))
        requirement = await require(s, "python")
        found = await choose(s, world, requirement, resume, run_jobs=False)
        return resume, found, await scores(s, requirement.id), await states(s)

    resume, found, rated, after = run(scenario)
    assert found == (1, 0) and rated == {resume.id: 10, None: 10} and after == [("ready", "")]
    assert brain.judged == [] and world.queue.jobs == []


def test_a_pair_chosen_while_a_job_runs_is_rated(run, world, brain):
    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs", "Led a team")
        later = await require(s, "Leads people")

        async def add():
            await choose(s, world, later, resume, run_jobs=False)

        brain.during = add
        s.rate._judge._model = Interrupting(world.model, brain)
        await choose(s, world, await require(s), resume)
        return resume, await scores(s, later.id), await states(s)

    resume, found, after = run(scenario)
    assert found == {resume.id: 10, None: 10} and after == [("ready", ""), ("ready", "")]
    assert len(brain.judged) == 2


def test_a_pair_chosen_as_a_job_finishes_is_not_a_failure(run, world, brain):
    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs", "Led a team")
        later = await require(s, "Leads people")
        await choose(s, world, await require(s), resume, run_jobs=False)
        lookup, added = s.ratings.missing, []

        async def missing(*args):
            result = await lookup(*args)
            if not result and not added:
                added.append(True)
                await choose(s, world, later, resume, run_jobs=False)
            return result

        s.ratings.missing = missing
        world.queue.jobs.clear()
        await s.run_job("rate", resume.id)
        await work(s, world)
        return await states(s)

    assert run(scenario) == [("ready", ""), ("ready", "")]


def test_unknown_or_unanalyzed_choices_are_skipped(run, world, brain):
    async def scenario(s):
        good = await upload(s, world, brain, "alpha", "Built payment APIs")
        new = await s.resumes.upload("admin", "new.pdf", pdf("Not analyzed yet, some text"))
        requirement = await require(s)
        return await s.ratings.choose("admin", [
            (requirement.id, good.id), (requirement.id, new.id), (requirement.id, "0" * 32), ("0" * 32, good.id)])

    assert run(scenario) == (1, 1)


def test_editing_a_requirement_makes_scores_provisional_without_the_model(run, world, brain):
    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs")
        requirement = await require(s)
        await choose(s, world, requirement, resume)
        calls = len(world.model.prompts)
        await s.requirements.update("admin", requirement.id,
                                    requirement_form(must_have="Builds APIs\nLeads people", nice_to_have=""))
        combined = [r for r in await s.rating_store.ratings(requirement.id) if r.resume_id is None]
        return combined[0], calls, list(world.queue.jobs)

    combined, calls, jobs = run(scenario)
    assert combined.unchecked == 1 and len(world.model.prompts) == calls and jobs == []


def test_deleting_a_cv_recomputes_the_combined_score_without_the_model(run, world, brain):
    async def scenario(s):
        one = await upload(s, world, brain, "alpha", "Built payment APIs")
        two = await upload(s, world, brain, "beta", "Led a team")
        requirement = await require(s, "Builds APIs\nLeads people")
        await choose(s, world, requirement, one, two)
        calls = len(world.model.prompts)
        await s.resumes.delete("admin", two.id)
        left = await scores(s, requirement.id)
        await s.resumes.delete("admin", one.id)
        return one, calls, left, await scores(s, requirement.id), await s.rating_store.pairs()

    one, calls, left, none, pairs = run(scenario)
    assert left == {one.id: 6, None: 6} and none == {} and pairs == [] and len(world.model.prompts) == calls


def test_removing_a_pair_clears_its_score_and_keeps_answers(run, world, brain):
    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs")
        requirement = await require(s)
        await choose(s, world, requirement, resume)
        await s.ratings.remove("admin", requirement.id, resume.id)
        events = [e.action for e in await s.audit.recent(20)]
        return (await scores(s, requirement.id), await s.rating_store.pairs(),
                len(await s.repository.find(CriterionAnswer)), events)

    found, pairs, answers, events = run(scenario)
    assert found == {} and pairs == [] and answers == 1 and "match.remove" in events


def test_a_criterion_the_model_skips_is_not_saved(run, world, brain):
    brain.omit = {"Leads people"}

    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs", "Led a team")
        requirement = await require(s, "Builds APIs\nLeads people")
        await choose(s, world, requirement, resume)
        before = [a.text for a in await s.repository.find(CriterionAnswer)]
        failed = await states(s)
        brain.omit = set()
        await choose(s, world, requirement, resume)
        return before, failed, await states(s), await scores(s, requirement.id)

    before, failed, after, found = run(scenario)
    assert before == ["Builds APIs"] and failed == [("failed", "model_bad_reply")]
    assert after == [("ready", "")] and found[None] == 10


def test_a_batch_step_fails_when_the_model_leaves_criteria_out(run, world, brain):
    from ai_kit.llm.base import ModelError

    brain.omit = {"Leads people"}

    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs", "Led a team")
        requirement = await require(s, "Builds APIs\nLeads people")
        await choose(s, world, requirement, resume, run_jobs=False)
        try:
            await s.rate.rate(resume.id)
        except ModelError as error:
            return error.code, await states(s)
        return "", await states(s)

    code, found = run(scenario)
    assert code == "model_bad_reply" and found == [("failed", "model_bad_reply")]


@pytest.mark.parametrize("target", ["cv", "person", "requirement"])
def test_nothing_is_written_back_for_something_deleted_during_a_job(run, world, brain, target):
    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs")
        requirement = await require(s)

        async def remove():
            if target == "cv":
                await s.resumes.delete("admin", resume.id)
            elif target == "person":
                await s.people.delete("admin", resume.person_id)
            else:
                await s.requirements.delete("admin", requirement.id)

        brain.during = remove
        s.rate._judge._model = Interrupting(world.model, brain)
        await choose(s, world, requirement, resume)
        rows = await s.repository.find(Rating), await s.rating_store.pairs()
        answers = await s.repository.find(CriterionAnswer)
        return rows, answers, await s.repository.find(Resume)

    rows, answers, resumes = run(scenario)
    assert rows == ([], [])
    if target != "requirement":
        assert answers == [] and resumes == []


def test_a_model_outage_fails_the_pair_and_rating_again_recovers(run, world, brain):
    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs", "Led a team")
        first, second = await require(s), await require(s, "Leads people")
        await choose(s, world, first, resume)
        world.model.failure = "model_unreachable"
        await choose(s, world, second, resume)
        failed = await states(s)
        kept = await scores(s, first.id), len(await s.repository.find(CriterionAnswer))
        world.model.failure = None
        await choose(s, world, second, resume)
        return failed, kept, await states(s)

    failed, (found, answers), after = run(scenario)
    assert sorted(failed) == [("failed", "model_unreachable"), ("ready", "")]
    assert found[None] == 10 and answers == 1 and after == [("ready", ""), ("ready", "")]


def test_a_queue_outage_is_recorded_on_the_pair(run, world, brain):
    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs")
        world.queue.fail = True
        await choose(s, world, await require(s), resume, run_jobs=False)
        return await states(s)

    assert run(scenario) == [("failed", "queue_unavailable")]


def test_cvs_with_the_skill_are_suggested_first(run, world, brain):
    async def scenario(s):
        with_skill = await upload(s, world, brain, "alpha", skills=("Python",), email="a@example.com")
        without = await upload(s, world, brain, "beta", email="b@example.com")
        requirement = await require(s, "python\nLeads people")
        return with_skill, without, await s.matches.choices(requirement.id)

    with_skill, without, found = run(scenario)
    assert [c.value for c in found] == [with_skill.id, without.id]
    assert (found[0].met, found[0].to_ask, found[1].met, found[1].to_ask) == (["python"], 1, [], 2)


def test_requirements_matching_the_cv_are_suggested_first(run, world, brain):
    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", skills=("Python",))
        match, other = await require(s, "python"), await require(s, "Leads people")
        return match, other, await s.matches.choices_for_cv(resume.id)

    match, other, found = run(scenario)
    assert [c.value for c in found] == [match.id, other.id] and found[0].met == ["python"]


def test_fully_rated_requirements_are_not_offered_again(run, world, brain):
    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", skills=("Python",))
        match, other = await require(s, "python"), await require(s, "Leads people")
        await choose(s, world, match, resume)
        return other, await s.matches.choices_for_cv(resume.id)

    other, found = run(scenario)
    assert [c.value for c in found] == [other.id]


def recompute_log(s) -> list[str]:
    """The requirements whose stored scores get rewritten from now on."""
    written, replace = [], s.rating_store.replace_ratings

    async def spy(requirement_id, *args):
        written.append(requirement_id)
        return await replace(requirement_id, *args)

    s.rating_store.replace_ratings = spy
    return written


def test_choosing_and_removing_rewrite_only_the_requirements_involved(run, world, brain):
    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs", "Led a team")
        for must in ("Writes reports", "Mentors"):
            await choose(s, world, await require(s, must), resume)
        third = await require(s)
        written = recompute_log(s)
        await choose(s, world, third, resume)
        chosen = set(written)
        written.clear()
        await s.ratings.remove("admin", third.id, resume.id)
        return third.id, chosen, set(written)

    third, chosen, removed = run(scenario)
    assert chosen == {third} and removed == {third}


def test_an_answer_updates_every_chosen_requirement_that_shares_it_and_no_other(run, world, brain):
    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs", "Led a team")
        edited, unrelated = await require(s, "Mentors"), await require(s, "Writes reports")
        await choose(s, world, edited, resume)
        await choose(s, world, unrelated, resume)
        await s.requirements.update("admin", edited.id,
                                    requirement_form(must_have="Mentors\nBuilds APIs", nice_to_have=""))
        asking = await require(s)
        written = recompute_log(s)
        await choose(s, world, asking, resume)
        rows = [r for r in await s.rating_store.ratings(edited.id) if r.resume_id is None]
        return edited.id, asking.id, set(written), rows[0].unchecked

    edited, asking, written, unchecked = run(scenario)
    assert written == {edited, asking} and unchecked == 0
