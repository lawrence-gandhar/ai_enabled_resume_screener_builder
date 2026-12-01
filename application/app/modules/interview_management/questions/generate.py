"""The job behind Generate: which lines, from which pieces, and what is kept."""

from ai_kit.errors import Rejected
from ai_kit.jobs import guarded
from ai_kit.llm.base import Embedder
from ai_kit.vectors import Piece, VectorStore
from sqlalchemy.exc import IntegrityError

from app.module import RequirementDirectory, RequirementInfo
from app.modules.interview_management.models import Document, GenerationRun, Question
from app.modules.interview_management.questions.service import question_key
from app.modules.interview_management.questions.sources import Sources
from app.modules.interview_management.questions.writer import Accepted, Writer
from app.modules.interview_management.repository import Repository

PER_CALL = 5  # questions asked for at once
NEAREST = 12  # pieces found for a line
PIECES = 4  # of those, given to the model at once
AVOID = 20  # earlier questions listed in the prompt


def share(total: int, lines: list[str]) -> list[tuple[str, int]]:
    """Dealt out one at a time in the order given; lines that get none are left out."""
    each, extra = divmod(total, len(lines))
    found = [(line, each + (number < extra)) for number, line in enumerate(lines)]
    return [(line, count) for line, count in found if count]


def window(nearest: list[Piece], offset: int) -> list[Piece]:
    """A few pieces starting further along each time, so later questions come from other text."""
    return [nearest[(offset + n) % len(nearest)] for n in range(min(PIECES, len(nearest)))]


class GenerationJob:
    def __init__(self, repository: Repository, requirements: RequirementDirectory, sources: Sources,
                 vectors: VectorStore, embedder: Embedder, writer: Writer) -> None:
        self._repository, self._requirements, self._sources = repository, requirements, sources
        self._vectors, self._embedder, self._writer = vectors, embedder, writer

    async def run(self, run_id: str) -> None:
        current = await self._repository.get(GenerationRun, run_id)
        if current is None or current.status == "ready":
            return

        async def work() -> None:
            await self._write(await self._repository.get(GenerationRun, run_id))
            await self._repository.change(GenerationRun, run_id, status="ready", error_code="")

        await guarded(self._repository, GenerationRun, run_id, "questions", work)

    async def _write(self, run: GenerationRun) -> None:
        requirement = await self._requirements.find(run.requirement_id)
        if requirement is None:
            raise Rejected("not_found")
        names = {d.id: d.filename for d in await self._sources.usable(requirement.id)}
        if not names:
            raise Rejected("no_documents")
        remaining = run.requested - run.added
        if remaining <= 0:
            return
        existing = await self._repository.find(
            Question, Question.requirement_id == requirement.id, order=Question.created_at)
        runs = await self._repository.find(GenerationRun, GenerationRun.requirement_id == requirement.id)
        passed_over = sum(r.discarded for r in runs)  # also moves on after a run that kept nothing
        lines = list(dict.fromkeys([*requirement.must_have, *requirement.nice_to_have]))
        # Lines with the fewest questions go first, so that small runs reach every line in turn.
        lines.sort(key=lambda line: sum(q.line == line for q in existing))
        keys = {q.key for q in existing}
        added, discarded = run.added, run.discarded
        for line, wanted in share(remaining, lines):
            [vector] = await self._embedder.embed_queries([line])
            nearest = await self._vectors.search(list(names), self._embedder.model, vector, NEAREST)
            if not nearest:
                raise Rejected("no_documents")
            written = [q.text for q in existing if q.line == line]
            for start in range(0, wanted, PER_CALL):
                asked = min(PER_CALL, wanted - start)
                drafts = await self._writer.write(
                    requirement.title, line, window(nearest, len(written) + passed_over), asked, written[-AVOID:])
                kept = 0
                for draft in drafts:
                    if draft and kept < asked and await self._save(requirement, line, draft, keys, names):
                        kept += 1
                        written.append(draft.text)
                    else:
                        discarded += 1
                        passed_over += 1
                added += kept
                # Written after every call: shows progress, and keeps a long run from looking abandoned.
                await self._repository.change(GenerationRun, run.id, added=added, discarded=discarded)

    async def _save(self, requirement: RequirementInfo, line: str, draft: Accepted, keys: set[str],
                    names: dict[str, str]) -> bool:
        key = question_key(draft.text)
        document_id = draft.piece.owner_id
        if key in keys or await self._repository.get(Document, document_id) is None:
            return False  # a repeat, or its document was deleted while we worked
        try:
            await self._repository.add(Question(
                requirement_id=requirement.id, line=line, text=draft.text, key=key, options=draft.options,
                correct=draft.correct, quote=draft.quote, passage=draft.piece.content,
                document_id=document_id, document_name=names[document_id]))
        except IntegrityError:
            return False
        keys.add(key)
        return True
