"""Stand-ins for the model server and job queue, plus real PDF builders."""

import io
from math import hypot, sumprod

from ai_kit.llm.base import ModelError
from ai_kit.vectors import Piece
from pypdf import PdfWriter
import weasyprint

# One dimension per topic, so similarity is predictable.
TOPICS = ("python", "java", "sql", "docker", "nursing", "sales")


def vector(text: str) -> list[float]:
    lowered = text.lower()
    counts = [float(lowered.count(topic)) for topic in TOPICS]
    return counts + [0.01] * (768 - len(counts))


class FakeEmbedder:
    model = "fake-embed"

    def __init__(self) -> None:
        self.failure: str | None = None
        self.calls = 0

    async def embed_documents(self, texts):
        self.calls += 1
        if self.failure:
            raise ModelError(self.failure)
        return [vector(t) for t in texts]

    async def embed_queries(self, texts):
        return await self.embed_documents(texts)


class FakeModel:
    """Replies come from a function of (schema name, prompt)."""

    def __init__(self, reply=None) -> None:
        self.reply = reply
        self.failure: str | None = None
        self.prompts: list[tuple[str, str]] = []

    async def generate(self, system, user, schema):
        self.prompts.append((system, user))
        if self.failure:
            raise ModelError(self.failure)
        return schema.model_validate(self.reply(schema.__name__, user))

    async def check(self):
        if self.failure:
            raise ModelError(self.failure)


class RecordingQueue:
    def __init__(self) -> None:
        self.jobs: list[tuple[str, str]] = []
        self.fail = False

    async def enqueue(self, kind: str, item_id: str) -> None:
        if self.fail:
            raise ConnectionError("queue down")
        self.jobs.append((kind, item_id))


def pdf(*lines: str) -> bytes:
    body = "".join(f"<p>{line}</p>" for line in lines)
    return weasyprint.HTML(string=f"<html><body>{body}</body></html>").write_pdf()


def blank_pdf(pages: int = 1) -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=200, height=200)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


class MemoryVectorStore:
    """The pgvector store's behaviour, without a database."""

    def __init__(self) -> None:
        self.rows: dict[str, tuple[str, list[tuple[str, list[float]]]]] = {}

    async def replace(self, resume_id, model, chunks, vectors):
        self.rows[resume_id] = (model, list(zip(chunks, vectors)))

    async def delete(self, resume_id):
        self.rows.pop(resume_id, None)

    def count(self, resume_id) -> int:
        return len(self.rows.get(resume_id, ("", []))[1])

    async def search(self, owner_ids, model, vector, limit):
        found = [(_distance(vector, other), owner_id, position, content)
                 for owner_id in owner_ids if self.rows.get(owner_id, ("", []))[0] == model
                 for position, (content, other) in enumerate(self.rows[owner_id][1])]
        return [Piece(owner_id, content) for _, owner_id, _, content in sorted(found)[:limit]]


def _distance(one: list[float], two: list[float]) -> float:
    lengths = hypot(*one) * hypot(*two)
    return 1 - (sumprod(one, two) / lengths if lengths else 0)
