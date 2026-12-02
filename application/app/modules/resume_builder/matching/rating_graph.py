"""Rating one CV as a graph of steps that share one state: plan, judge each part, save, score, until done."""

import operator
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from typing import Annotated, TypedDict

from ai_kit.chunking import split
from ai_kit.graph.outcome import Skip
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send, interrupt

from app.modules.resume_builder.matching.cv_text import render
from app.modules.resume_builder.matching.database import best
from app.modules.resume_builder.matching.judge import BATCH, Judge
from app.modules.resume_builder.matching.models import CriterionAnswer, RatingState
from app.modules.resume_builder.matching.ratings import RatingService
from app.modules.resume_builder.matching.repository import RatingRepository
from app.modules.resume_builder.matching.scoring import Verdict
from app.modules.resume_builder.models import Requirement, Resume
from app.modules.resume_builder.people.keys import criterion_key
from app.modules.resume_builder.people.schema import Extraction
from app.modules.resume_builder.repository import Repository

PART_OVERLAP = 200
Pending = Callable[[str], Awaitable[list[tuple[RatingState, Requirement]]]]
Report = Callable[[str, str, str], Awaitable[None]]  # batch id, resume id, what the step is doing


def merge_verdicts(old: list[dict], new: list[dict]) -> list[dict]:
    """Verdicts from the parts of a CV, one per criterion: the best any part gave."""
    merged: dict[str, dict] = {}
    for found in [*(old or []), *(new or [])]:
        key = found["criterion"]
        merged[key] = asdict(best([Verdict(**merged[key]), Verdict(**found)])) if key in merged else found
    return list(merged.values())


class RatingGraphState(TypedDict, total=False):
    resume_id: str  # shared with the batch graph
    batch_id: str  # shared with the batch graph
    round_criteria: list[dict]  # what this round asks, at most BATCH
    parts: int  # how many pieces the CV text has
    part: int  # which piece a judge worker reads
    verdicts: Annotated[list[dict], merge_verdicts]  # plain dicts, so a checkpoint needs no type list
    tried: list[str]  # keys of criteria already asked
    seen: list[str]  # ids of the pairs being rated
    failed: bool
    gone: Annotated[bool, operator.or_]  # the CV was deleted meanwhile; several judge workers may say so at once


class RatingGraph:
    """What the chosen requirements of one CV still need, asked of the model a part and a round at a time.

    The pause gate runs at `plan`, `save` and `score`, not in `judge`: its workers run side by side and a model
    call cannot be cancelled anyway. Every step can run again after a resume: saved answers are never asked again."""

    def __init__(self, repository: Repository, store: RatingRepository, ratings: RatingService, judge: Judge,
                 text_limit: Callable[[], int], pending: Pending, is_paused: Callable[[str], Awaitable[bool]],
                 report: Report) -> None:
        self._repository, self._store, self._ratings, self._judge = repository, store, ratings, judge
        self._text_limit, self._pending, self._is_paused, self._report = text_limit, pending, is_paused, report
        graph = StateGraph(RatingGraphState)
        for name, node in (("plan", self._plan), ("judge", self._judge_part), ("save", self._save),
                           ("score", self._score)):
            graph.add_node(name, node)
        graph.add_edge(START, "plan")
        graph.add_conditional_edges("plan", self._after_plan, ["judge", "score", END])
        graph.add_edge("judge", "save")
        graph.add_conditional_edges("save", self._after_save, ["plan", END])
        graph.add_edge("score", END)
        self._graph = graph.compile()

    async def run(self, resume_id: str, batch_id: str = "") -> bool:
        """True when the model left criteria out and some pair failed for it. Skip if the CV is gone."""
        resume = await self._repository.get(Resume, resume_id)
        if resume is None:
            raise Skip
        if not resume.is_read or not await self._pending(resume_id):
            return False
        result = await self._graph.ainvoke({"resume_id": resume_id, "batch_id": batch_id, "verdicts": [],
                                            "tried": [], "seen": [], "failed": False, "gone": False})
        if result.get("gone"):
            raise Skip
        return bool(result.get("failed"))

    async def _gate(self, state: RatingGraphState) -> None:
        if state.get("batch_id") and await self._is_paused(state["batch_id"]):
            interrupt({"batch_id": state["batch_id"]})

    async def _say(self, state: RatingGraphState, detail: str) -> None:
        if not state.get("batch_id"):
            return
        try:
            await self._report(state["batch_id"], state["resume_id"], detail)
        except Exception:  # noqa: BLE001 - what is shown must never fail the work
            pass

    def _text(self, resume: Resume) -> str:
        return render(Extraction.model_validate(resume.extracted), resume.candidate_name)

    def _pieces(self, text: str) -> list[str]:
        limit = self._text_limit()  # asked for on each rating, so a reloaded context size reaches the next job
        return [text] if len(text) <= limit else split(text, limit, PART_OVERLAP)

    async def _plan(self, state: RatingGraphState) -> dict:
        await self._gate(state)
        resume = await self._repository.get(Resume, state["resume_id"])
        if resume is None:
            return {"gone": True}
        pending = await self._pending(resume.id)  # looked up each round, so a pair chosen meanwhile is included
        if not pending:
            return {"round_criteria": []}
        await self._store.mark([pair.id for pair, _ in pending], "processing")
        missing = await self._ratings.missing(resume, [requirement for _, requirement in pending])
        tried = set(state.get("tried", []))
        todo = [c for c in missing if criterion_key(c["text"]) not in tried][:BATCH]
        seen = list(dict.fromkeys([*state.get("seen", []), *(pair.id for pair, _ in pending)]))
        return {"round_criteria": todo, "seen": seen, "parts": len(self._pieces(self._text(resume))) if todo else 0}

    def _after_plan(self, state: RatingGraphState):
        if state.get("gone"):
            return END
        if not state.get("round_criteria"):
            return "score"
        return [Send("judge", {**state, "part": index}) for index in range(state["parts"])]

    async def _judge_part(self, state: RatingGraphState) -> dict:
        resume = await self._repository.get(Resume, state["resume_id"])
        if resume is None:
            return {"gone": True}
        pieces = self._pieces(self._text(resume))
        index = min(state["part"], len(pieces) - 1)
        await self._say(state, f"judging part {index + 1} of {len(pieces)}")
        verdicts = await self._judge.assess(state["round_criteria"], pieces[index])
        return {"verdicts": [asdict(verdict) for verdict in verdicts]}

    async def _save(self, state: RatingGraphState) -> dict:
        await self._gate(state)
        resume = await self._repository.get(Resume, state["resume_id"])
        if resume is None:
            return {"gone": True}
        await self._say(state, "saving answers")
        asked = {criterion["text"] for criterion in state["round_criteria"]}
        rows = [CriterionAnswer(resume_id=resume.id, key=criterion_key(v["criterion"]), text=v["criterion"],
                                verdict=v["verdict"], quote=v["quote"])
                for v in state["verdicts"] if v["criterion"] in asked and v["verdict"] != "not_checked"]
        if rows and not await self._store.save_answers(resume.id, rows):
            return {"gone": True}  # the CV was deleted
        pending = await self._pending(resume.id)
        await self._ratings.refresh_answered(
            resume.person_id, {criterion_key(row.text) for row in rows}, [requirement.id for _, requirement in pending])
        tried = [*state.get("tried", []), *(criterion_key(text) for text in asked)]
        return {"tried": list(dict.fromkeys(tried))}

    def _after_save(self, state: RatingGraphState):
        return END if state.get("gone") else "plan"

    async def _score(self, state: RatingGraphState) -> dict:
        await self._gate(state)
        resume = await self._repository.get(Resume, state["resume_id"])
        if resume is None:
            return {"gone": True}
        await self._say(state, "scoring")
        tried, failed = set(state.get("tried", [])), False
        wanted = set(state.get("seen", []))
        for pair in [p for p in await self._store.pairs(resume_ids=[resume.id]) if p.id in wanted]:
            requirement = await self._repository.get(Requirement, pair.requirement_id)
            left = await self._ratings.missing(resume, [requirement]) if requirement is not None else []
            if any(criterion_key(c["text"]) in tried for c in left):
                await self._store.mark([pair.id], "failed", "model_bad_reply")  # the model left criteria out
                failed = True
            else:
                await self._store.mark([pair.id], "ready")
        return {"failed": failed}
