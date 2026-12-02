"""Rating one CV as a subgraph: plan, judge a part at a time, save, score."""

import pytest
from ai_kit.graph.outcome import Skip

from app.modules.resume_builder.matching.models import CriterionAnswer
from app.modules.resume_builder.matching.cv_text import render
from app.modules.resume_builder.matching.rating_graph import RatingGraph
from app.modules.resume_builder.people.schema import Extraction
from ai_kit.chunking import split
from tests.resume_builder.test_ratings import brain, choose, require, states, upload  # noqa: F401  (fixtures)


def graph_for(s, *, limit=100_000, paused=lambda: False, report=None):
    async def is_paused(batch_id):
        return paused()

    async def quiet(batch_id, resume_id, detail):
        return None

    return RatingGraph(s.repository, s.rating_store, s.ratings, s.rate._judge, lambda: limit, s.rate._pending,
                       is_paused, report or quiet)


async def verdicts_by_text(s) -> dict[str, str]:
    return {a.text: a.verdict for a in await s.repository.find(CriterionAnswer)}


def test_one_round_rates_every_pair_like_before(run, world, brain):
    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs")
        requirement = await require(s)
        await choose(s, world, requirement, resume, run_jobs=False)
        failed = await graph_for(s).run(resume.id)
        return failed, await states(s), await verdicts_by_text(s)

    failed, found, answers = run(scenario)
    assert failed is False and found == [("ready", "")] and answers == {"Builds APIs": "met"}


def test_a_long_cv_is_judged_in_parts_and_merged(run, world, brain):
    details = []

    async def report(batch_id, resume_id, detail):
        details.append(detail)

    filler = [f"Maintained internal reporting tool number {n}" for n in range(30)]

    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs", *filler, "Led a team")
        requirement = await require(s, "Builds APIs\nLeads people")
        await choose(s, world, requirement, resume, run_jobs=False)
        stored = await s.repository.get(type(resume), resume.id)
        text = render(Extraction.model_validate(stored.extracted), stored.candidate_name)
        parts = len(split(text, 500, 200))
        await graph_for(s, limit=500, report=report).run(resume.id, "b1")
        return parts, await verdicts_by_text(s), await states(s)

    parts, answers, found = run(scenario)
    assert parts >= 2
    assert answers == {"Builds APIs": "met", "Leads people": "met"} and found == [("ready", "")]
    judged = sorted(d for d in details if d.startswith("judging"))  # the parts run side by side, in any order
    assert judged == sorted(f"judging part {n} of {parts}" for n in range(1, parts + 1))


def test_nothing_to_ask_does_not_call_the_model(run, world, brain):
    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs")
        requirement = await require(s)
        await choose(s, world, requirement, resume)  # rated by the job
        asked = len(brain.judged)
        await choose(s, world, requirement, resume, run_jobs=False)
        failed = await graph_for(s).run(resume.id)
        return asked, len(brain.judged), failed

    asked, after, failed = run(scenario)
    assert after == asked and failed is False


def test_the_model_leaving_criteria_out_fails_the_pairs_without_looping(run, world, brain):
    brain.omit = {"Leads people"}

    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs", "Led a team")
        requirement = await require(s, "Builds APIs\nLeads people")
        await choose(s, world, requirement, resume, run_jobs=False)
        failed = await graph_for(s).run(resume.id)
        return failed, await states(s), len(brain.judged)

    failed, found, asked = run(scenario)
    assert failed is True and found == [("failed", "model_bad_reply")]
    assert asked <= 4  # a bounded number of asks, not a loop


def test_a_cv_deleted_before_save_raises_skip_and_writes_nothing(run, world, brain):
    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs")
        requirement = await require(s)
        await choose(s, world, requirement, resume, run_jobs=False)

        async def report(batch_id, resume_id, detail):
            if detail == "judging part 1 of 1":
                await s.resumes.delete("admin", resume_id)

        with pytest.raises(Skip):
            await graph_for(s, report=report).run(resume.id, "b1")
        return await s.repository.find(CriterionAnswer)

    assert run(scenario) == []


def test_pause_inside_the_subgraph_stops_and_resume_asks_nothing_saved(run, world, brain):
    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.graph import END, START, StateGraph
    from langgraph.types import Command
    from typing import TypedDict

    class Parent(TypedDict, total=False):
        resume_id: str
        failed: bool

    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs")
        requirement = await require(s)
        await choose(s, world, requirement, resume, run_jobs=False)
        gates = {"n": 0}

        def paused():
            gates["n"] += 1
            return gates["n"] == 2  # the gate at `save`, once judging is done

        sub = graph_for(s, paused=paused)

        async def rate_node(state):
            return {"failed": await sub.run(state["resume_id"], "b1")}

        parent = StateGraph(Parent)
        parent.add_node("rate", rate_node)
        parent.add_edge(START, "rate")
        parent.add_edge("rate", END)
        app = parent.compile(checkpointer=InMemorySaver())
        config = {"configurable": {"thread_id": "t"}}
        first = await app.ainvoke({"resume_id": resume.id}, config)
        asked = len(brain.judged)
        mid = await states(s)
        final = await app.ainvoke(Command(resume=True), config)
        return first, asked, mid, final, len(brain.judged), await states(s), await verdicts_by_text(s)

    first, asked, mid, final, asked_after, end, answers = run(scenario)
    assert "__interrupt__" in first and asked == 1 and mid == [("processing", "")]
    assert final["failed"] is False and asked_after == 1  # nothing was asked a second time
    assert end == [("ready", "")] and answers == {"Builds APIs": "met"}


def test_a_cv_with_several_parts_deleted_mid_run_is_skipped_not_failed(run, world, brain):
    filler = [f"Maintained internal reporting tool number {n}" for n in range(30)]

    class DeletesAfterPlanning:
        """The CV goes right after `plan` read what is missing, so every judge worker finds it gone."""

        def __init__(self, inner, after):
            self._inner, self._after = inner, after

        async def missing(self, *args):
            found = await self._inner.missing(*args)
            await self._after()
            return found

        def __getattr__(self, name):
            return getattr(self._inner, name)

    async def scenario(s):
        resume = await upload(s, world, brain, "alpha", "Built payment APIs", *filler, "Led a team")
        requirement = await require(s, "Builds APIs\nLeads people")
        await choose(s, world, requirement, resume, run_jobs=False)

        async def delete():
            await s.resumes.delete("admin", resume.id)

        graph = graph_for(s, limit=500)
        graph._ratings = DeletesAfterPlanning(s.ratings, delete)
        with pytest.raises(Skip):
            await graph.run(resume.id)

    run(scenario)
