"""The batch graph: one worker for every CV, all collected into the batch's outcomes."""

from typing import Annotated, Any, TypedDict

from ai_kit.graph.fanout import dispatch
from ai_kit.graph.isolated import Step
from ai_kit.graph.outcome import Outcome, collect
from langgraph.graph import END, START, StateGraph

from app.modules.resume_builder.batches.models import AnalysisBatch


class BatchState(TypedDict):
    batch_id: str
    resume_ids: list[str]
    outcomes: Annotated[list[Outcome], collect]


def build_graph(worker: Step, saver: Any):
    """START -> one `cv_worker` per CV, each given only the batch id and its own CV -> END.

    The batch is closed by the runner once every worker has finished or been recorded as failed."""
    graph = StateGraph(BatchState)
    graph.add_node("cv_worker", worker)
    graph.add_conditional_edges(
        START, lambda state: dispatch("cv_worker", [{"batch_id": state["batch_id"], "resume_id": resume_id}
                                                    for resume_id in state["resume_ids"]]), ["cv_worker"])
    graph.add_edge("cv_worker", END)
    return graph.compile(checkpointer=saver)


def initial(batch: AnalysisBatch, item_ids: list[str] | None = None) -> dict:
    return {"batch_id": batch.id, "resume_ids": list(batch.resume_ids if item_ids is None else item_ids),
            "outcomes": []}
