"""One worker for one item: its steps in order, each pausable and failure-proof, ending in one outcome."""

from collections.abc import Awaitable, Callable, Sequence

from ai_kit.graph.gate import gate
from ai_kit.graph.isolated import Step, isolated
from ai_kit.graph.outcome import Skip

Failure = Callable[[dict, str], Awaitable[None]]
Report = Callable[[dict, dict], Awaitable[None]]


def pipeline(steps: Sequence[Step], *, item_key: str, is_paused: Callable[[str], Awaitable[bool]],
             on_failure: Failure | None = None, on_outcome: Report | None = None,
             batch_key: str = "batch_id") -> Step:
    """Run `steps` for one item. Each step sees the item's state plus what earlier steps returned.

    The node's whole result is one outcome, which is all the batch's state needs from a worker.
    `on_failure(state, code)` is where the caller records the failure on its own rows; `on_outcome(state, outcome)`
    is told of every outcome as it happens, so progress can be shown while the batch runs."""
    wrapped = [gate(is_paused, batch_key=batch_key)(isolated(step, item_key=item_key)) for step in steps]

    async def finish(state: dict, status: str, code: str = "") -> dict:
        outcome = {"item_id": state[item_key], "status": status, "code": code}
        if on_outcome is not None:
            await on_outcome(state, outcome)
        return {"outcomes": [outcome]}

    async def run(state: dict) -> dict:
        local = dict(state)
        for step in wrapped:
            try:
                update = await step(local)
            except Skip:
                return await finish(state, "skipped")
            if update.get("failed"):
                [outcome] = update["outcomes"]
                if on_failure is not None:
                    await on_failure(local, outcome["code"])
                return await finish(state, "failed", outcome["code"])
            local.update(update)
        return await finish(state, "done")

    return run
