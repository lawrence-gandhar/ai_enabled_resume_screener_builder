import asyncio

from ai_kit.graph.outcome import Skip
from ai_kit.graph.pipeline import pipeline
from ai_kit.llm.base import ModelError


def run(coro):
    return asyncio.run(coro)


async def never_paused(batch_id):
    return False


def steps_that_record(log, fail_at=None, error=None):
    def make(name):
        async def step(state):
            log.append(name)
            if name == fail_at:
                raise error
            return {name: True}

        return step

    return [make(name) for name in ("one", "two", "three")]


def test_every_outcome_is_reported_as_it_happens():
    seen = []

    async def on_outcome(state, outcome):
        seen.append((state["resume_id"], outcome["status"]))

    run(pipeline(steps_that_record([]), item_key="resume_id", is_paused=never_paused, on_outcome=on_outcome)(STATE))
    run(pipeline(steps_that_record([], "one", ModelError("model_unauthorized")), item_key="resume_id",
                 is_paused=never_paused, on_outcome=on_outcome)(STATE))
    run(pipeline(steps_that_record([], "one", Skip()), item_key="resume_id", is_paused=never_paused,
                 on_outcome=on_outcome)(STATE))
    assert seen == [("r1", "done"), ("r1", "failed"), ("r1", "skipped")]


STATE = {"batch_id": "b", "resume_id": "r1"}


def test_a_pipeline_runs_every_step_in_order_and_reports_done():
    log = []
    update = run(pipeline(steps_that_record(log), item_key="resume_id", is_paused=never_paused)(STATE))
    assert log == ["one", "two", "three"]
    assert update == {"outcomes": [{"item_id": "r1", "status": "done", "code": ""}]}


def test_a_failure_stops_later_steps_and_is_recorded_once():
    log, recorded = [], []

    async def on_failure(state, code):
        recorded.append((state["resume_id"], code))

    steps = steps_that_record(log, "two", ModelError("model_unauthorized"))
    update = run(pipeline(steps, item_key="resume_id", is_paused=never_paused, on_failure=on_failure)(STATE))
    assert log == ["one", "two"]
    assert update == {"outcomes": [{"item_id": "r1", "status": "failed", "code": "model_unauthorized"}]}
    assert recorded == [("r1", "model_unauthorized")]


def test_a_step_can_skip_an_item_that_no_longer_exists():
    log = []
    update = run(pipeline(steps_that_record(log, "one", Skip()), item_key="resume_id", is_paused=never_paused)(STATE))
    assert log == ["one"]
    assert update == {"outcomes": [{"item_id": "r1", "status": "skipped", "code": ""}]}


def test_later_steps_see_what_earlier_steps_returned():
    seen = {}

    async def first(state):
        return {"text": "read"}

    async def second(state):
        seen.update(state)
        return {}

    run(pipeline([first, second], item_key="resume_id", is_paused=never_paused)(STATE))
    assert seen["text"] == "read" and seen["resume_id"] == "r1"


def test_a_paused_batch_stops_before_the_next_step():
    from typing import Annotated, TypedDict

    from ai_kit.graph.outcome import Outcome, collect
    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.graph import END, START, StateGraph

    class State(TypedDict):
        batch_id: str
        resume_id: str
        outcomes: Annotated[list[Outcome], collect]

    log, paused = [], {"on": False}

    async def is_paused(batch_id):
        return paused["on"]

    steps = steps_that_record(log)

    async def pausing_first(state):
        paused["on"] = True
        return await steps[0](state)

    graph = StateGraph(State)
    graph.add_node("worker", pipeline([pausing_first, steps[1]], item_key="resume_id", is_paused=is_paused))
    graph.add_edge(START, "worker")
    graph.add_edge("worker", END)
    result = run(graph.compile(checkpointer=InMemorySaver()).ainvoke(
        {**STATE, "outcomes": []}, {"configurable": {"thread_id": "t"}}))
    assert "__interrupt__" in result and log == ["one"]
